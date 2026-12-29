"""Run the trusted Go type-checker helper against an approved in-memory batch."""

from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from tools.source_map.models import (
    BatchFileFacts, CallSite, CallTarget, DeclarationRelation, Diagnostic, FileFacts, HttpCall,
)
from tools.source_map.pipeline.batch import BatchAdapter


SUFFIXES = frozenset({".go", ".mod"})
_REQUIRED = frozenset({"helper", "goroot"})
_PLATFORM = {"goos": "linux", "goarch": "amd64", "tags": ""}
_TIMEOUT_SECONDS = 180
_MAX_OUTPUT = 64 * 1024 * 1024
_KINDS = frozenset({"module", "function", "method", "struct", "interface", "type", "type_alias",
                    "field", "variable", "constant"})
_CALLABLE = frozenset({"function", "method"})
# Allowed source and target kinds. A type declared from another type, such as "type A B", keeps the kind "type".
_RELATED = {"implements": frozenset({("struct", "interface"), ("struct", "type"), ("type", "interface"),
                                     ("type", "type"), ("method", "method")}),
            "method": frozenset({("struct", "method"), ("type", "method")})}
_REASONS = frozenset({"standard_library_target", "external_target", "dynamic_call", "missing_type_information",
                      "outside_scope", "inline_handler"})
_DIAGNOSTICS = frozenset({"syntax_error", "module_context_missing", "excluded_by_build_constraint",
                          "unsupported_module_file", "implementation_context_missing",
                          "generic_implementation_unsupported", "dynamic_route"})
_ROUTE = re.compile(r"(?:ANY|DELETE|GET|OPTIONS|PATCH|POST|PUT) /.*")


def _require(condition: object) -> None:
    if not condition:
        raise ValueError("Go helper returned invalid source-map facts")


def _integer(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _text(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 4096 and value.isprintable()


def explicit_adapter(options: dict[str, str]) -> BatchAdapter:
    if not _REQUIRED <= options.keys() <= _REQUIRED | _PLATFORM.keys():
        raise ValueError("go-types requires helper and goroot, and accepts goos, goarch and tags")
    helper, goroot = Path(options["helper"]), Path(options["goroot"])
    if (any(not path.is_absolute() or str(path).startswith(("//", "\\\\")) or path.resolve() != path
            for path in (helper, goroot))
            or not helper.is_file() or not (goroot / "src").is_dir() or not (goroot / "VERSION").is_file()):
        raise ValueError("go-types requires a trusted local helper file and Go installation as absolute paths")
    platform = {**_PLATFORM, **{key: value for key, value in options.items() if key in _PLATFORM}}
    if any(not re.fullmatch(r"[a-z0-9]+", platform[key]) for key in ("goos", "goarch")) or not re.fullmatch(
            r"(?:[A-Za-z0-9_.]+(?:,[A-Za-z0-9_.]+)*)?", platform["tags"]):
        raise ValueError("go-types requires a plain goos, goarch and comma-separated tags")
    tags = sorted(set(filter(None, platform["tags"].split(","))))

    def extract(sources: Mapping[str, bytes]) -> dict[str, BatchFileFacts]:
        payload = json.dumps({"files": {path: source.decode("utf-8") for path, source in sources.items()},
                              "tags": tags}, ensure_ascii=False).encode("utf-8")
        # Inherited Go settings could select another toolchain, a module cache, or a wrapper command.
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
        env.update(GOROOT=str(goroot), GOOS=platform["goos"], GOARCH=platform["goarch"], CGO_ENABLED="0",
                   GO111MODULE="off", GOTOOLCHAIN="local", GOPROXY="off")
        try:
            done = subprocess.run([str(helper)], input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  env=env, cwd=helper.parent, timeout=_TIMEOUT_SECONDS, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Go helper could not complete") from exc
        if done.returncode:
            raise ValueError("Go helper could not complete")
        try:
            # Rebuild facts from the helper's rows. Nothing it returns is trusted without a check.
            _require(len(done.stdout) <= _MAX_OUTPUT)
            rows = json.loads(done.stdout)
            _require(isinstance(rows, dict) and rows.keys() == sources.keys())
            lines = {path: source.split(b"\n") for path, source in sources.items()}
            facts = {}
            for path, record in rows.items():
                _require(isinstance(record, dict) and record.keys() == {
                    "declarations", "members", "imports", "packages", "sites", "relations", "routes", "requests",
                    "diagnostics"})
                entry = facts[path] = FileFacts("go", [])
                for index, (kind, name, qualified, line) in enumerate(record["declarations"]):
                    _require(kind in _KINDS and _text(name) and _text(qualified) and _integer(line, 1, len(lines[path])))
                    entry.declarations.append((kind, name, line))
                    entry.metadata[index] = {"qualified_name": qualified}
                last = len(entry.declarations) - 1
                for owner, member, relation in record["members"]:
                    _require(relation in {"field", "method"} and owner != member
                             and _integer(owner, 0, last) and _integer(member, 0, last))
                    entry.relationships.append((owner, member, relation))
                for name, line in record["imports"]:
                    _require(_text(name) and _integer(line, 1, len(lines[path])))
                    entry.namespace_imports.append((name, line))
                for name, line, members in record["packages"]:
                    _require(_text(name) and _integer(line, 1, len(lines[path])) and isinstance(members, list)
                             and all(_integer(member, 0, last) for member in members))
                    entry.namespace_memberships.append((name, line, members))
                # Routes come after every other declaration, so the indexes in the helper's rows stay valid.
                for name, line, *_ in record["routes"]:
                    _require(_text(name) and _ROUTE.fullmatch(name) and _integer(line, 1, len(lines[path])))
                    entry.metadata[len(entry.declarations)] = {"qualified_name": name}
                    entry.declarations.append(("route", name, line))
                for reason, line, column in record["diagnostics"]:
                    _require(reason in _DIAGNOSTICS and _integer(line, 1, len(lines[path]))
                             and _integer(column, 1, len(lines[path][line - 1]) + 1))
                    entry.diagnostics.append(Diagnostic(reason, line, column))
                entry.http_calls = [HttpCall(*row) for row in record["requests"]]
                for call in entry.http_calls:
                    _require(_integer(call.line, 1, len(lines[path]))
                             and _integer(call.byte_column, 1, len(lines[path][call.line - 1]) + 1))

            result = {}
            for path, record in rows.items():
                targets, reasons = [], []
                sites = [(*row, "invocation", False) for row in record["sites"]]
                # The framework calls the handler of a route with one argument, the request context.
                sites += [(len(record["declarations"]) + index, receiver, name, line, column, 1, target, reason,
                           "route_handler", conditional)
                          for index, (_, _, receiver, name, line, column, target, reason, conditional)
                          in enumerate(record["routes"])]
                for caller, receiver, name, line, column, count, target, reason, kind, conditional in sites:
                    _require(caller is None or _integer(caller, 0, len(facts[path].declarations) - 1))
                    _require(_text(name) and _integer(line, 1, len(lines[path]))
                             and _integer(column, 1, len(lines[path][line - 1]) + 1) and _integer(count, 0, 200_000)
                             and isinstance(conditional, bool))
                    if target is None:
                        _require(reason in _REASONS)
                    else:
                        _require(reason is None and isinstance(target, list) and len(target) == 2 and target[0] in facts
                                 and _integer(target[1], 0, len(facts[target[0]].declarations) - 1)
                                 and facts[target[0]].declarations[target[1]][0] in _CALLABLE)
                        target = CallTarget(*target)
                    # A receiver is display text only, so drop an unusual one instead of failing the scan.
                    facts[path].call_sites.append(
                        CallSite(caller, receiver if _text(receiver) else None, name, line, column, count, kind, conditional))
                    targets.append(target)
                    reasons.append(reason)
                relations = []
                for relation, source, target, line in record["relations"]:
                    for end in (source, target):
                        _require(isinstance(end, list) and len(end) == 2 and end[0] in facts
                                 and _integer(end[1], 0, len(facts[end[0]].declarations) - 1))
                    kinds = tuple(facts[name].declarations[index][0] for name, index in (source, target))
                    _require(relation in _RELATED and kinds in _RELATED[relation]
                             and path in (source[0], target[0]) and _integer(line, 1, len(lines[path])))
                    relations.append(DeclarationRelation(CallTarget(*source), CallTarget(*target), relation, line))
                result[path] = BatchFileFacts(facts[path], tuple(targets), tuple(reasons), relations=tuple(relations))
            return result
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise ValueError("Go helper returned invalid source-map facts") from exc

    def identity() -> str:
        # Hash contents rather than paths, so the same helper and Go version match across machines.
        document = {"helper": hashlib.sha256(helper.read_bytes()).hexdigest(),
                    "go": (goroot / "VERSION").read_text(encoding="utf-8"),
                    "goos": platform["goos"], "goarch": platform["goarch"], "tags": tags}
        return hashlib.sha256(json.dumps(document, sort_keys=True).encode("utf-8")).hexdigest()

    return BatchAdapter("go", SUFFIXES, extract, identity=identity)
