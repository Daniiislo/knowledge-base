"""Opt-in transport for a trusted, explicitly selected Roslyn helper."""

from collections.abc import Callable, Mapping
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Thread
from time import monotonic

from tools.source_map.models import (
    BatchFileFacts, CallSite, CallTarget, CsharpMarkupFacts, DeclarationRelation, Diagnostic, FileFacts, HttpCall,
)


Transport = Callable[[bytes], bytes]
_BATCH_BYTES = 16 * 1024 * 1024
_OUTPUT_BYTES = 32 * 1024 * 1024
_FILE_LIMIT = 4096
_REFERENCE_LIMIT = 512
_TIMEOUT_SECONDS = 60
_HELPER_NAME = "RoslynHelper.dll"
_DECLARATION_KINDS = frozenset({
    "class", "interface", "struct", "record", "enum", "delegate",
    "method", "local_function", "constructor", "property", "event", "enum_member",
    "field", "operator", "destructor", "accessor", "lambda",
})
_RELATIONS = frozenset({"method", "defines", "declares_local"})
# A method reference names a method without calling it, for example to register it as a route handler.
_CALL_KINDS = frozenset({"invocation", "constructor", "method_reference"})
_CALL_TARGET_KINDS = frozenset({"method", "local_function", "constructor", "operator", "accessor"})
# The framework calls the code behind a route. That code can also be written at the route itself.
_HANDLER_KINDS = frozenset({"method", "local_function", "lambda"})
_ROUTE = re.compile(r"(?:ANY|DELETE|GET|HEAD|OPTIONS|PATCH|POST|PUT) /[^?#\s]*(?:\?\}[^?#\s]*)*")
_ACCEPTS = frozenset({"boolean", "guid", "integer", "letters", "other", "version"})
# A type stands in for a constructor that it declares itself or that nobody wrote.
_CREATED_KINDS = frozenset({"class", "struct", "record"})
# Allowed source and target kinds for a relation between two declarations.
_RELATED = {"implements": frozenset({*((kind, "interface") for kind in _CREATED_KINDS), ("method", "method")}),
            "overrides": frozenset({("method", "method")})}
_REASONS = frozenset({
    "external_metadata_target", "implicit_member", "dynamic_call", "missing_type_information",
    "unresolved", "ambiguous_compiler_target", "inapplicable_compiler_candidate",
    "no_compiler_target", "external_or_implicit_target", "multiple_source_declarations",
    "outside_supplied_trees", "outside_output_scope", "target_declaration_not_indexed",
    "call_has_compilation_error", "unknown_build_configuration",
})
_DIAGNOSTICS = frozenset({"dynamic_route", "syntax_error", "unknown_build_configuration"})
_NEWLINE = re.compile(r"\r\n|[\r\n\x85\u2028\u2029]")


class RoslynAdapterError(ValueError):
    """The opt-in Roslyn backend cannot produce a safe, coherent batch."""


def _bad(field: str) -> RoslynAdapterError:
    return RoslynAdapterError(f"Invalid Roslyn helper response ({field})")


def _text(value: object, field: str) -> str:
    if (not isinstance(value, str) or not value or len(value) > 4096
            or any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF
                   for char in value)):
        raise _bad(field)
    return value


def _optional_text(value: object, field: str) -> str | None:
    # Optional display fields may contain multiline or very long source syntax.
    # Omit them without weakening the required identity/location checks.
    try:
        return _text(value, field)
    except RoslynAdapterError:
        return None


def _choice(value: object, allowed: frozenset[str], field: str) -> str:
    text = _text(value, field)
    if text not in allowed:
        raise _bad(field)
    return text


def _index(value: object, stop: int, field: str) -> int:
    if type(value) is not int or not 0 <= value < stop:
        raise _bad(field)
    return value


def _items(item: dict, field: str) -> list[dict]:
    value = item.get(field)
    if not isinstance(value, list) or any(not isinstance(record, dict) for record in value):
        raise _bad(field)
    return value


def _location(item: dict, lines: list[bytes]) -> tuple[int, int]:
    line = _index(item.get("line"), len(lines) + 1, "line")
    if not line:
        raise _bad("line")
    source_line = lines[line - 1]
    column = _index(item.get("byte_column"), len(source_line) + 2, "byte_column")
    if not column or (column <= len(source_line) and source_line[column - 1] & 0xC0 == 0x80):
        raise _bad("byte_column")
    return line, column


def _relative(path: object) -> bool:
    return (isinstance(path, str) and path.lower().endswith(".cs")
            and not any(char in path for char in "\\:\0")
            and all(part not in ("", ".", "..") for part in path.split("/")))


def _context_values(values: tuple[str, ...] | None, *, dotted: bool) -> tuple[str, ...] | None:
    # Pass identifiers, not arbitrary compiler flags or C# snippets.
    if values is None:
        return None
    if not isinstance(values, tuple) or len(values) > 256:
        raise RoslynAdapterError("Roslyn compilation context must be a bounded list of names")
    identifier = r"[A-Za-z_][A-Za-z0-9_]*"
    grammar = re.compile(identifier + (rf"(?:\.{identifier})*" if dotted else ""))
    if (any(not isinstance(value, str) or len(value) > 256 or not grammar.fullmatch(value)
            for value in values) or len(set(values)) != len(values)):
        raise RoslynAdapterError("Roslyn compilation context requires unique literal names")
    return values


def _request(sources: Mapping[str, bytes], references: tuple[str, ...], *,
             defines: tuple[str, ...] | None = None,
             global_usings: tuple[str, ...] | None = None,
             projects: tuple[dict, ...] | None = None,
             support_sources: Mapping[str, bytes] | None = None) -> tuple[bytes, dict[str, str]]:
    support = support_sources or {}
    if len(sources) + len(support) > _FILE_LIMIT or any(not _relative(path) for path in (*sources, *support)):
        raise RoslynAdapterError("Roslyn requires a bounded, repository-relative C# file set")
    if any(not isinstance(data, bytes) for data in (*sources.values(), *support.values())):
        raise RoslynAdapterError("Roslyn requires source bytes")
    source_folded = {path.casefold() for path in sources}
    support_folded = {path.casefold() for path in support}
    if len(source_folded) != len(sources) or len(support_folded) != len(support):
        raise RoslynAdapterError("Duplicate C# source path under case-insensitive spelling")
    if not source_folded.isdisjoint(support_folded):
        raise RoslynAdapterError("Compilation-support C# files must be disjoint from emitted sources")
    if sum(map(len, sources.values())) + sum(map(len, support.values())) > _BATCH_BYTES:
        raise RoslynAdapterError("Roslyn source batch exceeds the byte limit")
    if support and projects is None:
        raise RoslynAdapterError("Compilation-support C# files require project context")
    try:
        decoded = {path: sources[path].decode("utf-8") for path in sorted(sources)}
        support_decoded = {path: support[path].decode("utf-8") for path in sorted(support)}
        payload = {"files": [{"path": path, "text": body} for path, body in decoded.items()],
                   "references": references}
        for key, values in (("defines", _context_values(defines, dotted=False)),
                            ("global_usings", _context_values(global_usings, dotted=True))):
            if values is not None:
                payload[key] = values
        if projects is not None:
            owned: set[str] = set()
            owned_folded: set[str] = set()
            support_owned: set[str] = set()
            support_owned_folded: set[str] = set()
            for project in projects:
                for path in project["paths"]:
                    if path.casefold() in owned_folded:
                        raise RoslynAdapterError("Duplicate C# source ownership across projects")
                    owned_folded.add(path.casefold())
                    owned.add(path)
                for path in project.get("support_paths", ()):
                    if path.casefold() in support_owned_folded:
                        raise RoslynAdapterError("Duplicate C# compilation-support ownership across projects")
                    support_owned_folded.add(path.casefold())
                    support_owned.add(path)
            if owned != sources.keys():
                raise RoslynAdapterError("C# context ownership does not match the approved C# source scope")
            if support_owned != support_decoded.keys():
                raise RoslynAdapterError("C# context support ownership does not match the approved compilation-support scope")
            for project in projects:
                linked_sup = project.get("linked_support_paths", ())
                if any(p not in support_owned or p in project.get("support_paths", ()) for p in linked_sup):
                    raise RoslynAdapterError("Linked C# compilation-support sources must be owned by another project")
            payload["projects"] = projects
        if support_decoded:
            # Omit support_files when empty so older helpers keep working unchanged for default empty scope.
            payload["support_files"] = [{"path": path, "text": body} for path, body in support_decoded.items()]
        request = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except UnicodeError as exc:
        raise RoslynAdapterError("Roslyn requires UTF-8 source and paths") from exc
    if len(request) > _BATCH_BYTES:
        raise RoslynAdapterError("Roslyn input protocol exceeds the byte limit")
    return request, decoded


def _decode(response: bytes, approved: dict[str, str], project_count: int | None = None,
            support_file_count: int | None = None,
            private_dependency_count: int | None = None) -> dict[str, dict]:
    if not isinstance(response, bytes) or len(response) > _OUTPUT_BYTES:
        raise _bad("response size")
    try:
        payload = json.loads(response.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise _bad("JSON") from exc
    if not isinstance(payload, dict):
        raise _bad("payload")
    if project_count is not None and payload.get("project_count") != project_count:
        raise RoslynAdapterError("The installed Roslyn helper does not support C# project context")
    if support_file_count is not None and payload.get("support_file_count") != support_file_count:
        raise RoslynAdapterError("The installed Roslyn helper does not support C# compilation-support files")
    if private_dependency_count is not None and payload.get("private_dependency_count") != private_dependency_count:
        raise RoslynAdapterError("The installed Roslyn helper does not support private C# project dependencies")
    result = {}
    for row in _items(payload, "files"):
        path = row.get("path")
        if not isinstance(path, str) or path not in approved or path in result:
            raise _bad("file path")
        result[path] = row
    if result.keys() != approved.keys():
        raise _bad("file set")
    return result


def _markup_method_shape(record: dict) -> tuple[str, tuple[str, ...]] | None:
    # Do not derive framework binding from unknown/compiler-error parameter types.
    parameters = record.get("parameters")
    returns = record.get("return_type")
    if (record.get("visibility") not in ("public", "protected")
            or record.get("static") is not False or record.get("explicit_interface") is not False
            or type(record.get("generic_arity")) is not int or record["generic_arity"] != 0
            or not isinstance(parameters, list) or len(parameters) != 2 or returns is None):
        return None
    types = []
    for parameter in parameters:
        if (not isinstance(parameter, dict) or parameter.get("ref_kind") != "none"
                or parameter.get("optional") is not False or parameter.get("is_params") is not False
                or parameter.get("declared_type") is None):
            return None
        types.append(_text(parameter["declared_type"], "method parameter type"))
    return _text(returns, "method return type"), tuple(types)


def _facts(row: dict, lines: list[bytes]) -> FileFacts:
    facts = FileFacts("csharp", [])
    markup_shapes = {}
    for record in _items(row, "declarations"):
        kind = _choice(record.get("kind"), _DECLARATION_KINDS, "declaration kind")
        name = _text(record.get("name"), "declaration name")
        line, byte_column = _location(record, lines)
        metadata = {"byte_column": byte_column}
        for label in ("qualified_name", "namespace"):
            optional = _optional_text(record.get(label), label)
            if optional is not None:
                metadata[label] = optional
        arity = record.get("generic_arity")
        if arity is not None:
            arity = _index(arity, 4097, "generic arity")
            if arity:
                metadata["generic_arity"] = arity
        index = len(facts.declarations)
        if kind == "method" and (shape := _markup_method_shape(record)) is not None:
            markup_shapes[index] = shape
        facts.metadata[index] = metadata
        facts.declarations.append((kind, name, line))
    for record in _items(row, "members"):
        count = len(facts.declarations)
        owner = _index(record.get("owner"), count, "member owner")
        member = _index(record.get("member"), count, "member declaration")
        relation = _choice(record.get("relation"), _RELATIONS, "member relation")
        if owner == member:
            raise _bad("member owner")
        facts.relationships.append((owner, member, relation))
    # Routes come after every other declaration, so the indexes in the helper's rows stay valid. Older helpers have none.
    for record in _items(row, "routes") if "routes" in row else ():
        name, accepts = _text(record.get("name"), "route name"), record.get("accepts")
        line, byte_column = _location(record, lines)
        if not _ROUTE.fullmatch(name) or not isinstance(accepts, dict) or type(record.get("ignore_case")) is not bool:
            raise _bad("route")
        facts.metadata[len(facts.declarations)] = {
            "byte_column": byte_column, "qualified_name": name, **({"ignore_case": True} if record["ignore_case"] else {}),
            **({"accepts": {_text(key, "route parameter"): _choice(value, _ACCEPTS, "route parameter")
                            for key, value in sorted(accepts.items())}} if accepts else {})}
        facts.declarations.append(("route", name, line))
    if "requests" in row:
        facts.http_calls = []
        for record in _items(row, "requests"):
            caller, conditional = record.get("caller"), record.get("conditional")
            if caller is not None:
                caller = _index(caller, len(facts.declarations), "request sender")
            if type(conditional) is not bool:
                raise _bad("conditional request")
            # The shared batch check accepts only a known method, a short name for the server and a plain path.
            facts.http_calls.append(HttpCall(caller, *_location(record, lines), *(
                None if record.get(key) is None else _text(record[key], "request") if record[key] or key != "base" else ""
                for key in ("method", "base", "address")), conditional))
    for record in _items(row, "diagnostics"):
        reason = _choice(record.get("reason"), _DIAGNOSTICS, "diagnostic reason")
        facts.diagnostics.append(Diagnostic(reason, *_location(record, lines)))
    eligible = (row.get("configuration_known") is True and row.get("syntax_valid") is True
                and not any(entry.reason in {"syntax_error", "unknown_build_configuration"}
                            for entry in facts.diagnostics))
    facts.csharp_markup = CsharpMarkupFacts(eligible, markup_shapes)
    return facts


def _calls(own_path: str, row: dict, lines: list[bytes], facts: FileFacts,
           inventory: dict[str, FileFacts]) -> BatchFileFacts:
    targets: list[CallTarget | None] = []
    reasons: list[str | None] = []
    routes = _items(row, "routes") if "routes" in row else []
    # The framework calls the handler of a route with one argument, the request.
    handlers = [{"caller": len(facts.declarations) - len(routes) + index, "name": record.get("handler_name"), "argument_count": 1,
                 "line": record.get("handler_line"), "byte_column": record.get("handler_byte_column"), "kind": "route_handler",
                 **{key: record.get(key) for key in ("target_path", "target_index", "reason", "conditional")}}
                for index, record in enumerate(routes)]
    for record, kinds in [*((record, _CALL_KINDS) for record in _items(row, "calls")),
                          *((record, frozenset({"route_handler"})) for record in handlers)]:
        caller = record.get("caller")
        if caller is not None:
            caller = _index(caller, len(facts.declarations), "call owner")
        line, byte_column = _location(record, lines)
        name = _text(record.get("name"), "call name")
        receiver = _optional_text(record.get("receiver"), "receiver")
        raw_kind = record.get("kind")
        kind = _choice("invocation" if raw_kind is None else raw_kind, kinds, "call kind")
        conditional = record.get("conditional", False)
        if not isinstance(conditional, bool):
            raise _bad("conditional call")
        arguments = _index(record.get("argument_count"), _BATCH_BYTES, "argument count")
        facts.call_sites.append(CallSite(caller, receiver, name, line, byte_column,
                                        arguments, kind, conditional))

        path, index = record.get("target_path"), record.get("target_index")
        reason = record.get("reason")
        if path is None and index is None:
            targets.append(None)
            reasons.append(_choice(reason, _REASONS, "unresolved reason") if reason is not None
                           else "unresolved")
            continue
        if not isinstance(path, str) or path not in inventory or reason is not None:
            raise _bad("call target")
        declarations = inventory[path].declarations
        index = _index(index, len(declarations), "call target index")
        if declarations[index][0] not in (_CALL_TARGET_KINDS | _CREATED_KINDS if kind == "constructor"
                                          else _HANDLER_KINDS if kind == "route_handler" else _CALL_TARGET_KINDS):
            raise _bad("call target kind")
        targets.append(CallTarget(path, index))
        reasons.append(None)
    relations = []
    # Older helpers do not report relations.
    for record in _items(row, "relations") if "relations" in row else ():
        source = _index(record.get("source"), len(facts.declarations), "relation source")
        path, relation = record.get("target_path"), record.get("relation")
        if not isinstance(path, str) or path not in inventory:
            raise _bad("relation target")
        index = _index(record.get("target_index"), len(inventory[path].declarations), "relation target")
        kinds = facts.declarations[source][0], inventory[path].declarations[index][0]
        if not isinstance(relation, str) or kinds not in _RELATED.get(relation, ()):
            raise _bad("relation")
        relations.append(DeclarationRelation(CallTarget(own_path, source), CallTarget(path, index), relation,
                                             facts.declarations[source][2]))
    return BatchFileFacts(facts, tuple(targets), tuple(reasons), relations=tuple(relations))


def extract_roslyn(sources: Mapping[str, bytes], *, transport: Transport,
                   defines: tuple[str, ...] | None = None,
                   global_usings: tuple[str, ...] | None = None) -> dict[str, BatchFileFacts]:
    """Normalize the helper response; never import its IDs, paths or free-form diagnostics."""
    return _extract(sources, (), transport, defines=defines, global_usings=global_usings)


def _extract(sources: Mapping[str, bytes], references: tuple[str, ...],
             transport: Transport, *, defines: tuple[str, ...] | None = None,
             global_usings: tuple[str, ...] | None = None,
             projects: tuple[dict, ...] | None = None,
             support_sources: Mapping[str, bytes] | None = None,
             expected_support_hashes: Mapping[str, str] | None = None) -> dict[str, BatchFileFacts]:
    if not sources:
        return {}
    support = support_sources or {}
    if expected_support_hashes is not None:
        actual_hashes = {path: hashlib.sha256(data).hexdigest() for path, data in support.items()}
        if actual_hashes != dict(expected_support_hashes):
            raise RoslynAdapterError("Compilation-support inputs do not match the approved context hashes")
    request, decoded = _request(sources, references, defines=defines, global_usings=global_usings,
                                projects=projects, support_sources=support)
    private_dep_count = (
        sum(len(project.get("private_dependencies", ())) for project in projects)
        if projects is not None else 0
    )
    rows = _decode(
        transport(request), decoded,
        len(projects) if projects is not None else None,
        len(support) if support else None,
        private_dep_count if private_dep_count else None,
    )
    lines = {path: [line.encode("utf-8") for line in _NEWLINE.split(body)]
             for path, body in decoded.items()}
    inventory = {path: _facts(rows[path], lines[path]) for path in decoded}
    return {path: _calls(path, rows[path], lines[path], facts, inventory)
            for path, facts in inventory.items()}


def _host_environment() -> dict[str, str]:
    # Do not inherit optional .NET startup hooks, profilers, or extra assemblies.
    required = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
    return {name: value for name, value in os.environ.items() if name.upper() in required}


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired as exc:
            raise RoslynAdapterError("Roslyn helper did not stop") from exc


def _run(command: tuple[str, ...], directory: Path, payload: bytes) -> bytes:
    """Bound output while draining it concurrently with the input write."""
    try:
        process = subprocess.Popen(command, cwd=directory, env=_host_environment(),
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise RoslynAdapterError("Could not start the explicit Roslyn helper") from exc
    output: list[bytes] = []
    failure: list[OSError] = []

    def send() -> None:
        try:
            with process.stdin:
                process.stdin.write(payload)
        except OSError as exc:
            failure.append(exc)

    def receive() -> None:
        try:
            with process.stdout:
                output.append(process.stdout.read(_OUTPUT_BYTES + 1))
        except OSError as exc:
            failure.append(exc)

    deadline = monotonic() + _TIMEOUT_SECONDS
    writer = Thread(target=send, daemon=True)
    reader = Thread(target=receive, daemon=True)
    writer.start()
    reader.start()
    try:
        reader.join(max(0, deadline - monotonic()))
        if reader.is_alive():
            raise RoslynAdapterError("Roslyn helper exceeded its time limit")
        if output and len(output[0]) > _OUTPUT_BYTES:
            raise RoslynAdapterError("Roslyn helper exceeded its output limit")
        try:
            code = process.wait(timeout=max(0, deadline - monotonic()))
        except subprocess.TimeoutExpired as exc:
            raise RoslynAdapterError("Roslyn helper exceeded its time limit") from exc
        writer.join(max(0, deadline - monotonic()))
        if code or failure or writer.is_alive() or not output:
            raise RoslynAdapterError("Roslyn helper failed")
        return output[0]
    finally:
        _stop(process)


def _approved_references(directory: Path) -> tuple[str, ...]:
    refs = []
    for entry in sorted(directory.iterdir()):
        if entry.suffix.lower() != ".dll":
            continue
        if entry.resolve(strict=True) != entry or not entry.is_file():
            raise RoslynAdapterError("Roslyn references must be regular DLLs directly in the provided directory")
        refs.append(str(entry))
        if len(refs) > _REFERENCE_LIMIT:
            raise RoslynAdapterError("Too many Roslyn reference DLLs")
    if not refs:
        raise RoslynAdapterError("No Roslyn reference DLLs in the provided SDK directory")
    return tuple(refs)


def _explicit_local_path(path: Path) -> Path:
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")):
        raise RoslynAdapterError("Provide explicit absolute local Roslyn SDK paths")
    resolved = path.resolve(strict=True)
    if str(resolved).startswith(("\\\\", "//")):
        raise RoslynAdapterError("Provide explicit absolute local Roslyn SDK paths")
    return resolved


def accepts_project_context(options: Mapping[str, str]) -> bool:
    """Ask a trusted helper to acknowledge one tiny project, because older helpers ignore the field."""
    host = Path(options["dotnet"]) if "dotnet" in options else None
    probe = ({"name": "Probe", "paths": ["Probe.cs"], "dependencies": []},)
    try:
        extract = create_roslyn_extractor(Path(options["helper"]), Path(options["references"]), host, projects=probe)
        return extract({"Probe.cs": b"class Probe { }"}).keys() == {"Probe.cs"}
    except (OSError, ValueError):
        return False


def accepts_compilation_support(options: Mapping[str, str]) -> bool:
    """Verify that a trusted helper acknowledges non-emitted compilation-support files."""
    host = Path(options["dotnet"]) if "dotnet" in options else None
    probe = ({"name": "Probe", "paths": ["Probe.cs"], "support_paths": ["Support.cs"], "dependencies": []},)
    try:
        _, extract_support = create_roslyn_extractors(
            Path(options["helper"]), Path(options["references"]), host, projects=probe,
        )
        return extract_support({"Probe.cs": b"class Probe { Support? s; }"},
                               {"Support.cs": b"class Support { }"}).keys() == {"Probe.cs"}
    except (OSError, ValueError):
        return False


def accepts_private_dependencies(options: Mapping[str, str]) -> bool:
    """Verify that a trusted helper honors private project references without leaking them transitively."""
    host = Path(options["dotnet"]) if "dotnet" in options else None
    probe = (
        {"name": "App", "paths": ["App.cs"], "dependencies": ["Mid"]},
        {"name": "Mid", "paths": ["Mid.cs"], "dependencies": [], "private_dependencies": ["Sec"]},
        {"name": "Sec", "paths": ["Sec.cs"], "dependencies": []},
    )
    try:
        extract = create_roslyn_extractor(Path(options["helper"]), Path(options["references"]), host, projects=probe)
        res = extract({"App.cs": b"class App {}", "Mid.cs": b"class Mid {}", "Sec.cs": b"class Sec {}"})
        return res.keys() == {"App.cs", "Mid.cs", "Sec.cs"}
    except (OSError, ValueError):
        return False


def create_roslyn_extractors(helper_path: Path, reference_dir: Path, dotnet_path: Path | None, *,
                             defines: tuple[str, ...] | None = None,
                             global_usings: tuple[str, ...] | None = None,
                             projects: tuple[dict, ...] | None = None,
                             expected_support_hashes: Mapping[str, str] | None = None) -> tuple[
    Callable[[Mapping[str, bytes]], dict[str, BatchFileFacts]],
    Callable[[Mapping[str, bytes], Mapping[str, bytes]], dict[str, BatchFileFacts]],
]:
    """Build standard and compilation-support extractors using only the explicit local helper, host and SDK refs."""
    _context_values(defines, dotted=False)
    _context_values(global_usings, dotted=True)
    try:
        helper = _explicit_local_path(helper_path)
        dotnet = _explicit_local_path(dotnet_path) if dotnet_path is not None else None
        references = _approved_references(_explicit_local_path(reference_dir))
    except (OSError, RuntimeError) as exc:
        raise RoslynAdapterError("Provide an existing trusted helper, dotnet host and SDK references") from exc
    if dotnet is None:
        native_name = "RoslynHelper.exe" if os.name == "nt" else "RoslynHelper"
        if helper.name != native_name or not helper.is_file():
            raise RoslynAdapterError(f"Provide the trusted self-contained {native_name} executable")
        command = (str(helper),)
    else:
        if helper.name != _HELPER_NAME or not helper.is_file():
            raise RoslynAdapterError(f"Provide the explicit {_HELPER_NAME} SDK helper")
        if dotnet.name.casefold() not in {"dotnet", "dotnet.exe"} or not dotnet.is_file():
            raise RoslynAdapterError("Provide the explicit dotnet host executable")
        command = str(dotnet), str(helper)

    def extract(sources: Mapping[str, bytes]) -> dict[str, BatchFileFacts]:
        return _extract(
            sources, references, lambda payload: _run(command, helper.parent, payload),
            defines=defines, global_usings=global_usings, projects=projects,
            expected_support_hashes=expected_support_hashes,
        )

    def extract_with_support(sources: Mapping[str, bytes],
                             support_sources: Mapping[str, bytes]) -> dict[str, BatchFileFacts]:
        return _extract(
            sources, references, lambda payload: _run(command, helper.parent, payload),
            defines=defines, global_usings=global_usings, projects=projects,
            support_sources=support_sources, expected_support_hashes=expected_support_hashes,
        )

    return extract, extract_with_support


def create_roslyn_extractor(helper_path: Path, reference_dir: Path, dotnet_path: Path | None, *,
                            defines: tuple[str, ...] | None = None,
                            global_usings: tuple[str, ...] | None = None,
                            projects: tuple[dict, ...] | None = None) -> Callable[
    [Mapping[str, bytes]], dict[str, BatchFileFacts]
]:
    """Build a batch adapter using only the explicit local helper, host and SDK refs."""
    return create_roslyn_extractors(
        helper_path, reference_dir, dotnet_path,
        defines=defines, global_usings=global_usings, projects=projects,
    )[0]
