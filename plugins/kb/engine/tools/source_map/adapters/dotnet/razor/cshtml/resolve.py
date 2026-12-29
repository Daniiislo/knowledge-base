"""Resolve Razor view links inside an exact authorized project inventory."""

from collections import defaultdict
import json
import posixpath as paths
import re

from tools.source_map.adapters.dotnet.razor.cshtml.extract import RazorFacts, RazorReference, page_route
from tools.source_map.models import ResolvedFile


_TYPES = {"class", "record", "struct", "interface", "enum"}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_PATH_SEGMENT = re.compile(r"[\w. -]+")
_ASSET_SUFFIXES = {
    "stylesheet": {".css"}, "script": {".js", ".mjs", ".cjs"},
    "image": {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".avif"},
}


def _under(directory: str, path: str) -> bool:
    return not directory or path.startswith(directory + "/")


def _segments(value: str) -> bool:
    return bool(value) and all(_PATH_SEGMENT.fullmatch(part) for part in value.split("/"))


def _view_candidates(root: str, directory: str, name: str) -> tuple[str, ...]:
    relative = directory[len(root):].lstrip("/")
    parts = relative.split("/")
    scan = []
    if parts[0] == "Pages" or (len(parts) >= 3 and parts[0] == "Areas" and parts[2] == "Pages"):
        # Pages search ancestor folders; MVC is restricted to its view area/controller context.
        ancestor = directory
        while ancestor != root:
            scan.append(ancestor)
            ancestor = paths.dirname(ancestor)
        scan.extend((root, paths.join(root, "Shared")))
        if parts[0] == "Areas":
            scan.append(paths.join(root, "Areas", parts[1], "Pages", "Shared"))
    elif parts[0] == "Views":
        scan.append(directory)
    elif len(parts) >= 3 and parts[0] == "Areas" and parts[2] == "Views":
        scan.extend((directory, paths.join(root, "Areas", parts[1], "Views", "Shared")))
    else:
        return ()
    scan.extend((paths.join(root, "Pages", "Shared"), paths.join(root, "Views", "Shared")))
    return tuple(dict.fromkeys(paths.join(folder, name + ".cshtml") for folder in scan))


class _Resolver:
    def __init__(self, graph: dict, files: list[ResolvedFile]):
        self.graph = graph
        self.files = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
        self.markup = {file.path: file.facts.resolver_data for file in files
                       if isinstance(file.facts.resolver_data, RazorFacts)}
        self.project_counts: dict[str, int] = defaultdict(int)
        self.roots: dict[str, tuple[str | None, str | None]] = {}
        for path in self.files:
            if path.lower().endswith(".csproj"):
                self.project_counts[paths.dirname(path)] += 1

        # Only bind verified C# declaration identities from the same app, never global names.
        node_by_id = {node["id"]: node for node in graph["nodes"]}
        self.types_by_name: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.types_by_file: dict[str, list[dict]] = defaultdict(list)
        for file in files:
            facts = file.facts.csharp_markup
            if facts is None or not facts.eligible:
                continue
            scope, _ = self.scope(file.path)
            if scope is None:
                continue
            for symbol_id in file.symbol_ids:
                node = node_by_id[symbol_id]
                if (node["kind"] in _TYPES and node.get("qualified_name")
                        and not node.get("configuration_dependent") and not node.get("generic_arity")):
                    self.types_by_name[scope, node["qualified_name"]].append(node)
                    self.types_by_file[file.path].append(node)

    def scope(self, source: str) -> tuple[str | None, str | None]:
        origin = directory = paths.dirname(source)
        if origin in self.roots:
            return self.roots[origin]
        while directory and directory not in self.project_counts:
            directory = paths.dirname(directory)
        count = self.project_counts.get(directory, 0)
        result = ((directory, None) if count == 1 else (None, "ambiguous_application_root" if count
                                                       else "unknown_application_root"))
        self.roots[origin] = result
        return result

    def model(self, source: str, root: str, facts: RazorFacts, ref: RazorReference) -> tuple[dict | None, str | None]:
        if len(facts.models) != 1 or facts.page_directives > 1:
            return None, "ambiguous_model"
        if facts.model_context_uncertain:
            return None, "model_context_not_verified"
        value = ref.value or ""
        value = value.removeprefix("global::")
        if _NAME.fullmatch(value) is None:
            return None, "non_literal_reference"
        if "." in value:
            candidates = self.types_by_name[root, value]
        else:
            imports, folder = set(facts.imports), paths.dirname(source)
            # Every _ViewImports.cshtml from this folder up to the project adds its namespaces.
            while _under(root, folder + "/"):
                shared = self.markup.get(paths.join(folder, "_ViewImports.cshtml"))
                if shared is not None and shared.malformed:
                    return None, "model_context_not_verified"
                # An alias or another namespace rule there can change what a short name means, so it adds nothing.
                if shared is not None and not shared.model_context_uncertain:
                    imports |= shared.imports
                if not folder or folder == root:
                    break
                folder = paths.dirname(folder)
            candidates = [type_node for namespace in sorted(imports)
                          for type_node in self.types_by_name[root, namespace + "." + value]]
            if facts.page_directives == 1:
                # Conventional PageModel corroboration is path- and declaration-exact.
                candidates.extend(node for node in self.types_by_file[source + ".cs"] if node["name"] == value)
        unique = {candidate["id"]: candidate for candidate in candidates}
        return ((next(iter(unique.values())), None) if len(unique) == 1
                else (None, "ambiguous_model" if unique else "model_not_verified"))

    def exact_target(self, root: str, candidate: str, kind: str) -> tuple[dict | None, str | None]:
        if candidate not in self.files:
            return None, "target_not_in_scan"
        if self.scope(candidate)[0] != root:
            return None, "outside_application_root"
        if kind in {"view_partial", "view_layout"}:
            target = self.markup.get(candidate)
            if target is None or target.page_directives:
                return None, "target_not_a_view"
        return self.files[candidate], None

    def asset(self, root: str, kind: str, value: str) -> tuple[dict | None, str | None]:
        if not value.startswith("~/") or not _segments(value[2:]):
            return None, "unknown_resource_base"
        wwwroot = paths.join(root, "wwwroot")
        candidate = paths.normpath(paths.join(wwwroot, value[2:]))
        if not _under(wwwroot, candidate):
            return None, "outside_application_root"
        if paths.splitext(candidate)[1] not in _ASSET_SUFFIXES[kind]:
            return None, "unsupported_target_extension"
        return self.exact_target(root, candidate, kind)

    def view_link(self, source: str, root: str, value: str, kind: str) -> tuple[dict | None, str | None]:
        app_relative = value.startswith(("~/", "/"))
        expression = value[2:] if value.startswith("~/") else value[1:] if app_relative else value
        if not _segments(expression):
            return None, "non_literal_reference"
        directory = paths.dirname(source)
        suffix = paths.splitext(expression)[1]
        if suffix == ".cshtml":
            target = paths.normpath(paths.join(root if app_relative else directory, expression))
            if target in {"..", "."} or target.startswith(("../", "/")) or not _under(root, target):
                return None, "outside_application_root"
            return self.exact_target(root, target, kind)
        if suffix or app_relative or "/" in expression or kind != "view_partial":
            return None, "non_literal_reference"

        # Do not choose a winner when the bounded convention yields competing sources.
        options = _view_candidates(root, directory, expression)
        candidates = [candidate for candidate in options
                      if candidate in self.files and self.scope(candidate)[0] == root]
        if len(candidates) == 1:
            return self.exact_target(root, candidates[0], kind)
        return None, "ambiguous_view_target" if candidates else "target_not_in_scan"

    def resolve_reference(self, path: str, facts: RazorFacts, ref: RazorReference,
                          *, layout_count: int) -> tuple[dict | None, str | None]:
        if facts.malformed:
            return None, "markup_not_verified"
        if ref.reason or ref.value is None:
            return None, ref.reason or "non_literal_reference"
        root, reason = self.scope(path)
        if root is None:
            return None, reason
        if ref.kind == "view_model":
            return self.model(path, root, facts, ref)
        if ref.kind == "view_layout" and (facts.layout_is_dynamic or layout_count != 1):
            return None, "layout_not_verified"
        if ref.kind == "view_partial" and facts.partial_tag_override:
            return None, "tag_helper_not_verified"
        if ref.kind in _ASSET_SUFFIXES:
            return self.asset(root, ref.kind, ref.value)
        return self.view_link(path, root, ref.value, ref.kind)

    def resolve(self) -> list[dict]:
        edges = []
        for path, facts in self.markup.items():
            # The address of a page is its place below the folder Pages, followed by the text of its directive.
            place = re.fullmatch(r"(?:(?:.*?/)?Areas/([^/]+)/|(?:.*?/)?)Pages/(.+)\.cshtml", path)
            for page in facts.pages if place else ():
                line, column = page.location
                written = re.fullmatch(r'(?:"([^"]*)")?', page.value)
                folder = "/".join(filter(None, place.groups()))
                # An address at the start of the text replaces the place of the file. Index can be left out.
                starts = [""] if written and re.match("~?/", written[1] or "") else [folder.removesuffix("Index"), folder] \
                    if folder.rsplit("/", 1)[-1] == "Index" else [folder]
                routes = [page_route(f"{start}/{(written[1] or '').removeprefix('~')}") if written else None for start in starts]
                if None in routes:
                    self.graph["diagnostics"].append({"path": path, "reason": "dynamic_route", "line": line, "byte_column": column})
                    continue
                for name, details in routes:
                    node = {**details, "id": json.dumps(["declaration", path, "route", name, 1], separators=(",", ":")), "kind": "route",
                            "name": name, "path": path, "line": line, "byte_column": column, "language": "razor_view"}
                    self.graph["nodes"].append(node)
                    edges.append({"source": self.files[path]["id"], "target": node["id"], "relation": "contains", "path": path, "line": line})
            references = sorted((*facts.models, *facts.references), key=lambda ref: (ref.location, ref.kind))
            locations = []
            layout_count = sum(ref.kind == "view_layout" for ref in references)
            for ref in references:
                target, reason = self.resolve_reference(path, facts, ref, layout_count=layout_count)
                line, column = ref.location
                detail = {"kind": ref.kind, "line": line, "byte_column": column}
                if target is not None:
                    detail.update(resolution="resolved", target=target["id"])
                    edges.append({"source": self.files[path]["id"], "target": target["id"], "path": path,
                                  "relation": ref.kind, "line": line, "byte_column": column,
                                  "confidence": "INFERRED"})
                else:
                    detail.update(resolution="unresolved", reason=reason)
                locations.append(detail)
            if locations:
                self.files[path]["markup_references"] = locations
        return edges


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Resolve Razor declaration references after C# source nodes exist."""
    return _Resolver(graph, files).resolve()
