"""Resolve Blazor components from approved markup and minimal project metadata."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import posixpath
import re
from xml.etree import ElementTree

from tools.source_map.adapters.dotnet.razor.blazor.extract import ComponentFacts, Directive, IDENTIFIER, NAMESPACE, Tag, component_tag
from tools.source_map.models import ResolvedFile


_LIMIT = 256 * 1024
_SDKS = {"Microsoft.NET.Sdk.Web", "Microsoft.NET.Sdk.BlazorWebAssembly", "Microsoft.NET.Sdk.Razor"}
_XML_AMBIGUITY = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_UNMODELED = {
    name.casefold() for name in (
        "Import", "ImportGroup", "DirectoryBuildPropsPath", "DirectoryBuildTargetsPath",
        "RootNamespace", "RazorComponent", "RazorGenerate", "RazorConfiguration",
        "EnableDefaultItems", "EnableDefaultRazorComponentItems", "DefaultItemExcludes",
        "DefaultExcludesInProjectFolder", "MSBuildProjectName", "Target",
    )
}


@dataclass(frozen=True)
class Identity:
    namespace: str
    qualified_name: str
    evidence: str


def _ancestors(directory: str):
    while True:
        yield directory
        if not directory:
            break
        directory = posixpath.dirname(directory)


def _extend_namespace(namespace: str, directory: str, owner: str) -> str | None:
    suffix = directory[len(owner):].lstrip("/")
    if not suffix:
        return namespace
    parts = suffix.split("/")
    if all(IDENTIFIER.fullmatch(part) for part in parts):
        return ".".join((namespace, *parts))
    return None


def _read_project(repo: Path, marker: str) -> ElementTree.Element | None:
    # The caller provides an existing approved marker, never a discovered or imported path.
    candidate = repo / marker
    try:
        if candidate.resolve(strict=True) != candidate or not candidate.is_file():
            return None
        with candidate.open("rb") as handle:
            raw = handle.read(_LIMIT + 1)
        if len(raw) > _LIMIT or b"\0" in raw:
            return None
        text = raw.decode("utf-8-sig")
        return None if _XML_AMBIGUITY.search(text) else ElementTree.fromstring(text)
    except (OSError, UnicodeDecodeError, ElementTree.ParseError):
        return None


def _can_change_names(entry: ElementTree.Element) -> bool:
    # MSBuild property/item names are case-insensitive; XML structural names are not.
    tag = entry.tag.rsplit("}", 1)[-1].casefold()
    return tag in _UNMODELED or tag == "content" and "Remove" in entry.attrib


def _read_namespace(repo: Path, marker: str) -> tuple[str | None, str | None]:
    root = _read_project(repo, marker)
    if (root is None or root.tag != "Project" or root.attrib.get("Sdk") not in _SDKS
            or set(root.attrib) - {"Sdk", "ToolsVersion", "DefaultTargets", "InitialTargets"}):
        return None, None

    # Only an unconditional literal RootNamespace can replace the SDK naming convention.
    accepted = {entry for group in root.findall("PropertyGroup") if not set(group.attrib) - {"Label"}
                for entry in group if entry.tag.casefold() == "rootnamespace" and not entry.attrib and not len(entry)}
    namespaces = []
    for entry in root.iter():
        if entry in accepted:
            namespaces.append((entry.text or "").strip())
        elif _can_change_names(entry):
            return None, None
    if len(namespaces) == 1 and NAMESPACE.fullmatch(namespaces[0]):
        return namespaces[0], "project_root_namespace"
    if namespaces:
        return None, None
    stem = posixpath.splitext(posixpath.basename(marker))[0]
    return (stem, "project_name_convention") if NAMESPACE.fullmatch(stem) else (None, None)


def _directive_records(facts: ComponentFacts) -> list[dict]:
    records = []
    for reference in facts.directives:
        line, column = reference.location
        record = {"kind": reference.kind, "line": line, "byte_column": column}
        if reference.name is not None and not facts.malformed:
            record["namespace"] = reference.name
        else:
            record["reason"] = "markup_not_verified" if facts.malformed else reference.reason
        records.append(record)
    return records


class _Resolver:
    def __init__(self, graph: dict, files: list[ResolvedFile], repo: Path):
        self.repo = repo
        self.file_nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
        self.facts = {file.path: file.facts.resolver_data for file in files
                      if isinstance(file.facts.resolver_data, ComponentFacts)}
        self.projects: dict[str, list[str]] = defaultdict(list)
        for name in self.file_nodes:
            if name.lower().endswith(".csproj"):
                self.projects[posixpath.dirname(name)].append(name)
        self.project_namespaces: dict[str, tuple[str | None, str | None]] = {}
        paths = {node["id"]: name for name, node in self.file_nodes.items()}
        links: dict[str, set[str]] = defaultdict(set)
        for edge in graph["edges"]:
            # A link with a condition may be absent from the build, so it does not bring components into reach.
            if edge["relation"] == "project_reference" and not edge.get("conditional"):
                links[paths[edge["source"]]].add(paths[edge["target"]])
        # MSBuild passes references on, so a component can come from a project that is linked through another one.
        self.reachable: dict[str, set[str]] = {}
        for folder, markers in self.projects.items():
            found, todo = set(), list(markers)
            while todo:
                for linked in links[todo.pop()] - found:
                    found.add(linked)
                    todo.append(linked)
            self.reachable[folder] = {posixpath.dirname(name) for name in found} - {folder}
        self.scope_cache: dict[str, tuple[str | None, str | None]] = {}
        self.identities: dict[str, Identity] = {}
        self.by_name: dict[tuple[str, str], list[str]] = defaultdict(list)

    def scope(self, path: str) -> tuple[str | None, str | None]:
        origin = posixpath.dirname(path)
        if origin not in self.scope_cache:
            result = None, "unknown_application_root"
            for folder in _ancestors(origin):
                markers = self.projects.get(folder, [])
                if markers:
                    result = (folder, None) if len(markers) == 1 else (None, "ambiguous_application_root")
                    break
            self.scope_cache[origin] = result
        return self.scope_cache[origin]

    def project_namespace(self, root: str) -> tuple[str | None, str | None]:
        if root not in self.project_namespaces:
            # A shared build file can change default namespaces. Read what it sets, but never evaluate it.
            names = {posixpath.join(folder, name).casefold()
                     for folder in _ancestors(root)
                     for name in ("Directory.Build.props", "Directory.Build.targets")}
            shared = [_read_project(self.repo, name) for name in self.file_nodes if name.casefold() in names]
            overridden = any(file is None or any(map(_can_change_names, file.iter())) for file in shared)
            self.project_namespaces[root] = ((None, None) if overridden
                                             else _read_namespace(self.repo, self.projects[root][0]))
        return self.project_namespaces[root]

    def import_files(self, path: str, root: str):
        for folder in _ancestors(posixpath.dirname(path)):
            imports = posixpath.join(folder, "_Imports.razor")
            if imports in self.file_nodes and imports != path:
                yield folder, self.facts.get(imports)
            if folder == root:
                return

    @staticmethod
    def valid_imports(facts: ComponentFacts | None) -> bool:
        return facts is not None and not facts.malformed and not facts.has_markup

    def identity(self, path: str, root: str, facts: ComponentFacts) -> tuple[Identity | None, str | None]:
        component = posixpath.splitext(posixpath.basename(path))[0]
        if not component_tag(component) or "." in component:
            return None, "not_a_component_file"
        if facts.malformed:
            return None, "markup_not_verified"
        entries = [node for node in facts.directives if node.kind == "namespace"]
        namespace, evidence = None, None
        if entries:
            if len(entries) != 1 or entries[0].name is None:
                return None, "component_namespace_not_verified"
            namespace, evidence = entries[0].name, "explicit_namespace"
        else:
            directory = posixpath.dirname(path)
            for folder, imports in self.import_files(path, root):
                if not self.valid_imports(imports):
                    return None, "component_scope_not_verified"
                entries = [node for node in imports.directives if node.kind == "namespace"]
                if entries:
                    if len(entries) != 1 or entries[0].name is None:
                        return None, "component_namespace_not_verified"
                    namespace, evidence = _extend_namespace(entries[0].name, directory, folder), "imports_namespace"
                    break
            else:
                base, evidence = self.project_namespace(root)
                if base is not None:
                    namespace = _extend_namespace(base, directory, root)
        if namespace is None:
            return None, "component_namespace_not_verified"
        return Identity(namespace, namespace + "." + component, evidence), None

    def visible(self, path: str, root: str, facts: ComponentFacts) -> set[str] | None:
        imports = []
        for _, ancestor in self.import_files(path, root):
            if not self.valid_imports(ancestor):
                return None
            imports.extend(self.using_directives(ancestor))
        imports.extend(self.using_directives(facts))
        if any(item.name is None and item.reason != "static_using" for item in imports):
            return None
        stable = {item.name for item in imports if item.name is not None}
        identity = self.identities.get(path)
        if identity is not None:
            stable.add(identity.namespace)
        return stable

    @staticmethod
    def using_directives(facts: ComponentFacts) -> list[Directive]:
        return [item for item in facts.directives if item.kind == "using"]

    def resolve_tag(self, root: str | None, scope_reason: str | None, facts: ComponentFacts,
                    namespaces: set[str] | None, tag: Tag) -> tuple[str | None, str | None]:
        if facts.malformed:
            return None, "markup_not_verified"
        if tag.reason is not None:
            return None, tag.reason
        if root is None:
            return None, scope_reason
        if namespaces is None:
            return None, "component_scope_not_verified"
        full_names = {tag.name} if "." in tag.name else {prefix + "." + tag.name for prefix in namespaces}
        candidates = {path for name in full_names for project in (root, *self.reachable.get(root, ()))
                      for path in self.by_name.get((project, name), [])}
        return ((next(iter(candidates)), None) if len(candidates) == 1
                else (None, "ambiguous_component" if candidates else "component_not_in_scope"))

    def resolve(self) -> list[dict]:
        # Index all verified identities before binding any component tag.
        for path, facts in self.facts.items():
            source = self.file_nodes[path]
            if facts.directives:
                source["component_directives"] = _directive_records(facts)
            if posixpath.basename(path) == "_Imports.razor":
                continue
            root, reason = self.scope(path)
            identity = None
            if root is not None:
                identity, reason = self.identity(path, root, facts)
            if identity is not None:
                self.identities[path] = identity
                self.by_name[root, identity.qualified_name].append(path)
                source["component_identity"] = {
                    "qualified_name": identity.qualified_name, "namespace_evidence": identity.evidence,
                }
            else:
                source["component_identity"] = {"reason": reason}

        edges = []
        for path, facts in self.facts.items():
            if posixpath.basename(path) == "_Imports.razor":
                continue
            root, reason = self.scope(path)
            namespaces = self.visible(path, root, facts) if root is not None else None
            references = []
            for tag in facts.tags:
                target, unresolved = self.resolve_tag(root, reason, facts, namespaces, tag)
                line, column = tag.location
                detail = {"kind": "component_tag", "name": tag.name, "line": line, "byte_column": column}
                if target is None:
                    detail.update(resolution="unresolved", reason=unresolved)
                else:
                    target_id = self.file_nodes[target]["id"]
                    detail.update(resolution="resolved", target=target_id)
                    edges.append({
                        "source": self.file_nodes[path]["id"], "target": target_id, "path": path,
                        "relation": "uses_component", "line": line, "byte_column": column,
                        "confidence": "INFERRED",
                    })
                references.append(detail)
            if references:
                self.file_nodes[path]["component_references"] = references
        return edges


def resolve_files(graph: dict, files: list[ResolvedFile], repo: Path) -> list[dict]:
    """Resolve component links without expanding beyond the approved scan inventory."""
    return _Resolver(graph, files, repo).resolve()
