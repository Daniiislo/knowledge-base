"""Resolve Web Forms declarations only against authorized source-map nodes."""

from collections import defaultdict
import posixpath
import re

from ..extractors.csharp import CsharpResolutionFacts
from ..extractors.webforms import Attribute, Reference, WebFormsFacts
from ..models import ResolvedFile


_MAIN_DIRECTIVES = {".aspx": "page", ".ascx": "control", ".master": "master"}
_SUFFIXES = {
    "code_behind": {".cs"}, "master_page": {".master"},
    "registers_control": {".ascx"}, "uses_control": {".ascx"},
    "script": {".js", ".mjs", ".cjs"}, "stylesheet": {".css"},
}
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PATH_SEGMENT = re.compile(r"[\w. -]+", flags=re.UNICODE)


def _identifier(value: str | None) -> bool:
    return value is not None and _IDENTIFIER.fullmatch(value) is not None


def _qualified_identifier(value: str | None) -> bool:
    return value is not None and all(_identifier(part) for part in value.split("."))


def _type_spelling(value: str) -> str:
    return "".join(value.split()).removeprefix("global::").removesuffix("?")


def _reference(kind: str, name: str, attr: Attribute) -> Reference:
    return Reference(kind, name, attr.location, attr.value, attr.reason)


class _Resolver:
    def __init__(self, graph: dict, files: list[ResolvedFile]):
        self.files = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
        self.nodes = {node["id"]: node for node in graph["nodes"] if node["kind"] != "file"}
        self.folded_paths: dict[str, list[str]] = defaultdict(list)
        self.project_roots: dict[str, int] = defaultdict(int)
        for path in self.files:
            self.folded_paths[path.casefold()].append(path)
            if path.lower().endswith(".csproj"):
                self.project_roots[posixpath.dirname(path)] += 1

        self.classes: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.methods: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.cs_files: dict[str, CsharpResolutionFacts] = {}
        self.signatures = {}
        for file in files:
            facts = file.facts.resolver_data
            if not isinstance(facts, CsharpResolutionFacts):
                continue
            if facts.configuration_sensitive_file or any(d.reason == "syntax_error" for d in file.facts.diagnostics):
                continue
            self.cs_files[file.path] = facts
            for index, signature in facts.signatures.items():
                if index not in facts.configuration_callables:
                    self.signatures[file.symbol_ids[index]] = signature
            for symbol_id in file.symbol_ids:
                node = self.nodes[symbol_id]
                if node["kind"] == "class" and not node.get("generic_arity"):
                    self.classes[file.path, node.get("qualified_name")].append(node)

        for edge in graph["edges"]:
            if edge["relation"] == "method" and (method := self.nodes.get(edge["target"])) is not None:
                if method["kind"] == "method":
                    self.methods[edge["source"], method["name"]].append(method)

    def application_root(self, directory: str) -> tuple[str | None, str | None]:
        while True:
            count = self.project_roots[directory]
            if count:
                return (directory, None) if count == 1 else (None, "ambiguous_application_root")
            if not directory:
                return None, "unknown_application_root"
            directory = posixpath.dirname(directory)

    def target_path(self, source: str, reference: Reference) -> tuple[str | None, str | None]:
        if reference.reason:
            return None, reference.reason
        path = reference.value
        if path is None or not path or path.startswith("/") or "\\" in path:
            return None, "non_literal_reference"
        directory = posixpath.dirname(source)
        relative = path
        root = None
        if path.startswith("~/"):
            if not reference.server:
                return None, "non_literal_reference"
            root, reason = self.application_root(directory)
            if reason:
                return None, reason
            directory = root
            relative = path[2:]
        if not all(_PATH_SEGMENT.fullmatch(part) for part in relative.split("/")):
            return None, "non_literal_reference"

        candidate = posixpath.normpath(posixpath.join(directory, relative))
        if candidate in {".", ".."} or candidate.startswith(("../", "/")):
            return None, "non_literal_reference"
        if root and not candidate.startswith(root + "/"):
            return None, "outside_application_root"
        if posixpath.splitext(candidate)[1].lower() not in _SUFFIXES[reference.kind]:
            return None, "unsupported_target_extension"
        if candidate in self.files:
            return candidate, None
        variants = self.folded_paths.get(candidate.casefold(), [])
        if len(variants) > 1:
            return None, "ambiguous_target_path"
        if variants:
            return variants[0], None
        return None, "target_not_in_scan"

    def code_behind_type(self, behind: str | None, reference: Reference) -> tuple[dict | None, str | None]:
        if reference.reason:
            return None, reference.reason
        if not _qualified_identifier(reference.value):
            return None, "non_literal_reference"
        if not behind or behind not in self.cs_files:
            return None, "code_behind_not_verified"
        matches = self.classes[behind, reference.value]
        if len(matches) != 1:
            return None, "ambiguous_code_behind_type" if matches else "no_declared_code_behind_type"
        if matches[0].get("configuration_dependent"):
            return None, "code_behind_not_verified"
        return matches[0], None

    def event_handler(self, owner: dict | None, reference: Reference) -> tuple[dict | None, str | None]:
        if reference.reason:
            return None, reference.reason
        if not _identifier(reference.value):
            return None, "non_literal_reference"
        if owner is None:
            return None, "code_behind_not_verified"
        matches = self.methods[owner["id"], reference.value]
        if len(matches) > 1:
            return None, "ambiguous_event_handler"
        if matches:
            method = matches[0]
            signature = self.signatures.get(method["id"])
            if (signature and signature.supported and not signature.static and not signature.generic
                    and len(signature.parameters) == 2
                    and signature.visibility in {"public", "protected"}):
                returns = [use["name"] for use in method.get("type_uses", []) if use["role"] == "return_type"]
                sender, arguments = (_type_spelling(p.declared_type) for p in signature.parameters)
                event_args = reference.event_args
                # This verifies declared shape, not full C# delegate compatibility.
                qualified_args = ("System.EventArgs" if event_args == "EventArgs"
                                  else f"System.Web.UI.WebControls.{event_args}")
                if event_args == "ImageClickEventArgs":
                    qualified_args = "System.Web.UI.ImageClickEventArgs"
                if (returns == ["void"] and sender in {"object", "Object", "System.Object"}
                        and arguments in {event_args, qualified_args}):
                    return method, None
        return None, "no_declared_event_handler"

    def file_edges(self, path: str, facts: WebFormsFacts) -> list[dict]:
        references: list[dict] = []
        edges: list[dict] = []
        source = self.files[path]

        def record(reference: Reference, target: dict | None, reason: str | None = None) -> None:
            line, column = reference.location
            entry = {"kind": reference.kind, "attribute": reference.attribute, "line": line, "byte_column": column}
            if target is None or facts.malformed:
                references.append({**entry, "resolution": "unresolved",
                                   "reason": "markup_not_verified" if facts.malformed else reason})
                return
            references.append({**entry, "resolution": "resolved", "target": target["id"]})
            edges.append({"source": source["id"], "target": target["id"], "path": path,
                          "relation": reference.kind, "line": line, "byte_column": column,
                          "attribute": reference.attribute, "confidence": "INFERRED"})

        owner = None
        expected = _MAIN_DIRECTIVES[posixpath.splitext(path)[1].lower()]
        main = [item for item in facts.directives if item.name in _MAIN_DIRECTIVES.values()]
        if len(main) == 1 and main[0].name == expected:
            attrs = main[0].attributes
            language = attrs.get("language")
            supported_language = language is None or (language.value or "").casefold() == "c#"
            code_attrs = [(name, attrs[name]) for name in ("codebehind", "codefile") if name in attrs]
            behind = None
            for name, attr in code_attrs:
                ref = _reference("code_behind", name, attr)
                if len(code_attrs) != 1 or not supported_language:
                    record(ref, None, "ambiguous_code_behind" if supported_language else "unsupported_behind_language")
                    continue
                behind, reason = self.target_path(path, ref)
                record(ref, self.files.get(behind), reason)
            if (inherit := attrs.get("inherits")) is not None:
                ref = _reference("code_behind_type", "inherits", inherit)
                owner, reason = self.code_behind_type(behind, ref)
                record(ref, owner, reason)
            if expected != "control" and (master := attrs.get("masterpagefile")) is not None:
                ref = _reference("master_page", "masterpagefile", master)
                target_path, reason = self.target_path(path, ref)
                record(ref, self.files.get(target_path), reason)

        # More than one local declaration of a prefix/name cannot establish a unique control.
        registrations: dict[str, list[Reference]] = defaultdict(list)
        unresolved_prefixes: set[str] = set()
        for directive in facts.directives:
            if directive.name != "register":
                continue
            attrs = directive.attributes
            prefix, name, attr = (attrs.get(k) for k in ("tagprefix", "tagname", "src"))
            if prefix is not None and _identifier(prefix.value) and {"assembly", "namespace"}.intersection(attrs):
                unresolved_prefixes.add(prefix.value.lower())
            if (prefix is not None and name is not None and attr is not None
                    and _identifier(prefix.value) and _identifier(name.value)
                    and not {"assembly", "namespace"}.intersection(attrs)):
                key = f"{prefix.value}:{name.value}".lower()
                if not key.startswith("asp:"):
                    registrations[key].append(_reference("registers_control", "src", attr))
        registered: dict[str, tuple[dict | None, str | None]] = {}
        for key, declarations in registrations.items():
            for ref in declarations:
                if len(declarations) == 1 and key.split(":", 1)[0] not in unresolved_prefixes:
                    target_path, reason = self.target_path(path, ref)
                    registered[key] = self.files.get(target_path), reason
                else:
                    registered[key] = None, "ambiguous_control_registration"
                record(ref, *registered[key])
        for name, location in facts.control_uses:
            if name in registered:
                record(Reference("uses_control", "tag", location, None), *registered[name])

        for ref in facts.references:
            if ref.kind == "handles_event":
                target, reason = self.event_handler(owner, ref)
            elif (ref.value is not None and not ref.value.startswith(("~", "/", "http:", "https:"))
                    and (expected != "page" or facts.has_base_tag)):
                # A client-relative URL may be rebased by the page using this template or its base tag.
                target, reason = None, "unknown_resource_base"
            else:
                target_path, reason = self.target_path(path, ref)
                target = self.files.get(target_path)
            record(ref, target, reason)
        references.sort(key=lambda item: (item["line"], item["byte_column"], item["kind"]))
        edges.sort(key=lambda item: (item["line"], item["byte_column"], item["relation"]))
        if references:
            source["markup_references"] = references
        return edges


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Resolve files and explicit event references after C# graph assembly."""
    resolver = _Resolver(graph, files)
    edges = []
    for file in files:
        if isinstance(file.facts.resolver_data, WebFormsFacts):
            edges.extend(resolver.file_edges(file.path, file.facts.resolver_data))
    return edges
