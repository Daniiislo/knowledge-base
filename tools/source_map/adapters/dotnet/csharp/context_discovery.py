"""Conservative, read-only project-context draft for SDK-style C# projects.

Treat build files as bounded data. Never run MSBuild, targets, package tools,
analyzers or generators; unsupported metadata appears as a review warning.
"""

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .project_context import ProjectContext, _ASSEMBLY, _approved_ref, _pairs


_XML_BYTES = 512 * 1024
_ASSET_BYTES = 12 * 1024 * 1024
_FRAME = re.compile(r"net([5-9]|[1-9][0-9])\.0$", re.ASCII)
_LITERAL = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*$", re.ASCII)
_PACKAGE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.+-]+$", re.ASCII)
_IMPLICIT = ("System", "System.Collections.Generic", "System.IO", "System.Linq",
             "System.Net.Http", "System.Threading", "System.Threading.Tasks")
_PACKAGES_AS_FRAMEWORK = {
    "microsoft.extensions.dependencyinjection.abstractions": "Microsoft.Extensions.DependencyInjection.Abstractions.dll",
    "microsoft.extensions.options": "Microsoft.Extensions.Options.dll",
    "microsoft.extensions.logging.abstractions": "Microsoft.Extensions.Logging.Abstractions.dll",
    "system.threading.ratelimiting": "System.Threading.RateLimiting.dll",
}
_TRACKED_METADATA = (".csproj", ".props", ".targets")


@dataclass(frozen=True)
class Draft:
    projects: tuple[dict, ...]
    targets: tuple[tuple[str, str], ...]
    warnings: tuple[str, ...]
    digest: str

    def context(self):
        return ProjectContext(None, self.digest, self.projects)


def _read(path, limit):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("C# context metadata must be a regular local file")
    with path.open("rb") as source:
        raw = source.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("C# context metadata exceeds size limit")
    return raw


def _condition(value, props):
    """Recognize only common literal conditions, not the MSBuild language."""
    value = value.strip()
    if not value:
        return True
    if " AND " in value.upper():
        results = [_condition(c, props) for c in re.split(r"\s+AND\s+", value, flags=re.I)]
        return False if False in results else None if None in results else True
    def sub(match):
        return props.get(match[1], match[0])
    frame = re.fullmatch(
        r"(!?)\$\(\[MSBuild\]::IsTargetFrameworkCompatible\(\s*'?\$\(TargetFramework\)'?\s*,\s*'([^']+)'\s*\)\)",
        value, flags=re.I)
    if frame:
        current = _FRAME.fullmatch(props.get("TargetFramework", ""))
        minimum = _FRAME.fullmatch(frame[2])
        if current is None:
            return None
        if minimum:
            answer = int(current[1]) >= int(minimum[1])
        elif frame[2] in {"netstandard2.0", "netstandard2.1", "netcoreapp3.1"}:
            answer = True
        else:
            return None
        return not answer if frame[1] else answer
    value = re.sub(r"\$\(([A-Za-z][A-Za-z0-9]*)\)", sub, value)
    m = re.fullmatch(r"'([^']*)'\s*(==|!=)\s*'([^']*)'", value)
    if m and "$" not in value:
        return (m[1].casefold() == m[3].casefold()) == (m[2] == "==")
    return None


def _relative_target(base, value, props):
    """Expand only runner-owned literals and keep the result inside the checkout."""
    path = value.replace("\\", "/")
    token = "$(MSBuildThisFileDirectory)"
    if path.casefold().startswith(token.casefold()):
        path = path[len(token):]
    path = re.sub(r"\$\(([A-Za-z][A-Za-z0-9]*)\)",
                  lambda m: props.get(m[1], m[0]), path)
    if any(ch in path for ch in "$*?;:%|\0") or Path(path).is_absolute() or path.startswith("/"):
        return None
    # Canonical lexical joining rejects traversal before resolving any filesystem link.
    parts = list(base.parts)
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def _pack(packs, kind, tfm):
    if packs is None:
        return ()
    parent = packs / (kind + ".Ref")
    if not parent.is_dir() or parent.resolve() != parent:
        return ()
    major = int(_FRAME.fullmatch(tfm)[1])
    found = []
    for version in parent.iterdir():
        if not re.fullmatch(r"\d+\.\d+\.\d+", version.name) or version.resolve() != version:
            continue
        key = tuple(map(int, version.name.split(".")))
        folder = version / "ref" / tfm
        if key[0] == major and folder.is_dir() and folder.resolve() == folder:
            found.append((key, folder))
    if not found:
        return ()
    _, folder = max(found)
    return tuple(sorted(str(p) for p in folder.glob("*.dll") if p.is_file() and p.resolve() == p))


def _assets(repo, project, tfm, nuget, known, warn, cache_files):
    """Read existing NuGet compile metadata. Package DLLs stay data-only."""
    file = (repo / project).parent / "obj/project.assets.json"
    if not file.exists():
        return {}
    raw = _read(file, _ASSET_BYTES)
    cache_files[file.relative_to(repo).as_posix()] = hashlib.sha256(raw).hexdigest()
    try:
        data = json.loads(raw, object_pairs_hook=_pairs)
        reported = Path(data["project"]["restore"]["projectPath"])
        targets = data["targets"][tfm]
        libraries = data["libraries"]
        if reported != repo / project or not isinstance(targets, dict) or not isinstance(libraries, dict):
            raise ValueError("restore identity")
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        warn("restore metadata not usable for the selected framework")
        return {}
    result = {}
    for key, dep in targets.items():
        if not isinstance(dep, dict) or dep.get("type") != "package":
            continue
        root = libraries.get(key, {})
        path = root.get("path", "") if isinstance(root, dict) else ""
        if not isinstance(path, str) or not _PACKAGE.fullmatch(path) or ".." in path:
            warn("ignored invalid cached package metadata")
            continue
        rows = dep.get("compile", {})
        if not isinstance(rows, dict):
            warn("ignored invalid cached compile entries")
            continue
        for item in rows:
            if not item.lower().endswith(".dll"):
                continue
            if (not item.startswith(("lib/", "ref/")) or
                    not all(re.fullmatch(r"[A-Za-z0-9_.+-]+", p) and p not in {".", ".."}
                            for p in item.split("/"))):
                warn("ignored invalid cached compile path")
                continue
            ref = nuget / path / item
            try:
                val = _approved_ref(str(ref), repo, (nuget,))
            except (OSError, ValueError):
                warn("some restored package references are unavailable in the approved cache")
                continue
            known.setdefault(ref.name.casefold(), val)
        result[path.split("/")[0].casefold()] = path
    return result


class _Planner:
    def __init__(self, repo, sources, tracked, packs, nuget, bundled_net8):
        self.repo = repo
        self.sources = set(sources)
        self.tracked = set(tracked)
        self.packs = packs
        self.nuget = nuget
        self.bundled_net8 = bundled_net8
        self.metadata = {}
        self.warnings = set()
        self.parsed = {}
        self.pack_cache = {}

    def xml(self, relative):
        if relative not in self.parsed:
            raw = _read(self.repo / relative, _XML_BYTES)
            self.metadata[relative] = hashlib.sha256(raw).hexdigest()
            try:
                data = raw.decode("utf-8-sig")
                if "<!DOCTYPE" in data.upper() or "<!ENTITY" in data.upper() or "\0" in data:
                    raise ValueError("DTD is not allowed")
                root = ET.fromstring(data)
            except (UnicodeError, ET.ParseError, ValueError) as exc:
                raise ValueError("Unsupported C# project XML input") from exc
            for element in root.iter():
                element.tag = element.tag.rsplit("}", 1)[-1]
            if root.tag != "Project":
                raise ValueError("Expected C# Project metadata")
            self.parsed[relative] = root
        return self.parsed[relative]

    def nearby(self, path, name):
        folder = Path(path).parent
        for ancestor in (folder, *folder.parents):
            possible = (ancestor / name).as_posix()
            if possible in self.tracked:
                return possible
        return None

    def pack(self, kind, tfm):
        key = kind, tfm
        if key not in self.pack_cache:
            self.pack_cache[key] = _pack(self.packs, kind, tfm)
        return self.pack_cache[key]

    def collect(self, relative, props, items, warn, visiting):
        if relative in visiting or len(visiting) >= 16:
            raise ValueError("C# build metadata imports are cyclic or too deep")
        if relative not in self.tracked or not relative.lower().endswith(_TRACKED_METADATA):
            warn("unresolved build metadata import")
            return
        root = self.xml(relative)
        branch = (*visiting, relative)
        useful_props = {"AssemblyName", "DefineConstants", "ImplicitUsings", "EnableDefaultCompileItems",
                        "EnableDefaultItems", "ProjectType", "IncludePollyUsings", "LegacySupport",
                        "InjectSharedSources"}
        useful_items = {"ProjectReference", "PackageReference", "Compile", "Using", "FrameworkReference",
                        "InternalsVisibleTo", "InternalsVisibleToProject", "AssemblyAttribute", "Reference", "Analyzer"}
        for child in root:
            state = _condition(child.get("Condition", ""), props)
            if state is not True:
                if state is None and (child.tag in {"Import", "ImportGroup", "Choose"} or
                        any(item.tag in useful_props | useful_items for item in child)):
                    warn("conditional build metadata was not evaluated")
                continue
            if child.tag == "PropertyGroup":
                for prop in child:
                    if prop.tag not in useful_props:
                        continue
                    active = _condition(prop.get("Condition", ""), props)
                    if active is None:
                        warn("conditional build property was not evaluated")
                    if active is True:
                        value = (prop.text or "").strip()
                        if prop.tag == "DefineConstants":
                            value = value.replace("$(DefineConstants)", props.get("DefineConstants", ""))
                        if "$" not in value:
                            props[prop.tag] = value
                        else:
                            warn("unevaluated build property")
            elif child.tag == "ItemGroup":
                for item in child:
                    if item.tag not in useful_items:
                        continue
                    active = _condition(item.get("Condition", ""), props)
                    if active is None:
                        warn("conditional project item was not evaluated")
                    if active is True:
                        items.append((relative, item))
            elif child.tag == "Import":
                target = _relative_target(Path(relative).parent, child.get("Project", ""), props)
                if target:
                    self.collect(target, props, items, warn, branch)
                else:
                    warn("unresolved build metadata import")
            elif child.tag in {"Choose", "ImportGroup"}:
                warn("complex build metadata was not evaluated")

    def project(self, project, owned):
        original = self.xml(project)
        def warn(msg): self.warnings.add(f"{project}: {msg}")
        sdk = original.get("Sdk", "")
        if sdk not in {"Microsoft.NET.Sdk", "Microsoft.NET.Sdk.Web", "Microsoft.NET.Sdk.Worker"}:
            raise ValueError(f"Unsupported C# project SDK in {project}; provide reviewed context")
        def literal_frameworks(root):
            return [(item.text or "").strip() for group in root.findall("PropertyGroup")
                    if not group.get("Condition") for item in group
                    if item.tag in {"TargetFramework", "TargetFrameworks"} and not item.get("Condition")]

        target_text = literal_frameworks(original)
        if not target_text and (parent := self.nearby(project, "Directory.Build.props")):
            target_text = literal_frameworks(self.xml(parent))
        modern = sorted({val.strip() for text in target_text for val in text.split(";") if _FRAME.fullmatch(val.strip())},
                        key=lambda x: int(_FRAME.fullmatch(x)[1]), reverse=True)
        tfm = next((f for f in modern if self.pack("Microsoft.NETCore.App", f)
                    or (f == "net8.0" and self.bundled_net8)), None)
        if tfm is None:
            raise ValueError(f"No supported local .NET target framework for {project}; provide reviewed context")
        if any(len([x for x in text.split(";") if x.strip()]) > 1 for text in target_text):
            warn(f"multi-target project: proposed {tfm} only")
        size = int(_FRAME.fullmatch(tfm)[1])
        defines = ["TRACE", "NET", "NETCOREAPP", f"NET{size}_0",
                   *(f"NET{n}_0_OR_GREATER" for n in range(5, size + 1)),
                   *("NETCOREAPP" + version + "_OR_GREATER" for version in
                     ("1_0", "1_1", "2_0", "2_1", "2_2", "3_0", "3_1"))]
        props = {"TargetFramework": tfm, "TargetFrameworkIdentifier": ".NETCoreApp", "Configuration": "Release",
                 "Platform": "AnyCPU", "AssemblyName": Path(project).stem, "DefineConstants": "",
                 "ProjectType": "", "LegacySupport": "", "IncludePollyUsings": "", "InjectSharedSources": ""}
        items = []
        for current in (self.nearby(project, "Directory.Build.props"), project,
                        self.nearby(project, "Directory.Build.targets")):
            if current:
                self.collect(current, props, items, warn, ())
        implicit = props.get("ImplicitUsings", "").lower() in {"true", "enable"}
        usings = set(_IMPLICIT if implicit else ())
        if implicit and sdk == "Microsoft.NET.Sdk.Web":
            usings.update(("System.Net.Http.Json", "Microsoft.AspNetCore.Builder", "Microsoft.AspNetCore.Hosting",
                           "Microsoft.AspNetCore.Http", "Microsoft.AspNetCore.Routing", "Microsoft.Extensions.Configuration",
                           "Microsoft.Extensions.DependencyInjection", "Microsoft.Extensions.Hosting", "Microsoft.Extensions.Logging"))
        if implicit and sdk == "Microsoft.NET.Sdk.Worker":
            usings.update(("Microsoft.Extensions.Configuration", "Microsoft.Extensions.DependencyInjection",
                           "Microsoft.Extensions.Hosting", "Microsoft.Extensions.Logging"))
        custom = [x.strip() for x in props["DefineConstants"].split(";") if x.strip()]
        if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", flag) for flag in custom):
            warn("ignored non-literal compiler defines")
        defines.extend(flag for flag in custom if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", flag))
        dependencies, extras, removed, friends, packages = set(), set(), set(), set(), {}
        frameworks = {"Microsoft.NETCore.App"}
        if sdk == "Microsoft.NET.Sdk.Web":
            frameworks.add("Microsoft.AspNetCore.App")
        for file, item in items:
            label = item.tag
            include = item.get("Include", "")
            if label in {"ProjectReference", "Compile"}:
                if label == "Compile" and item.get("Update"):
                    continue
                target = _relative_target(Path(file).parent, include or item.get("Remove", ""), props)
                if target is None:
                    warn(f"unsupported {label} path expression")
                elif label == "ProjectReference":
                    if target in self.tracked and target.lower().endswith(".csproj"):
                        if item.get("ReferenceOutputAssembly", item.findtext("ReferenceOutputAssembly", "true")).lower() != "false":
                            dependencies.add(target)
                    else:
                        warn("project reference outside available tracked metadata")
                elif target in self.sources:
                    (removed if item.get("Remove") else extras).add(target)
                else:
                    warn("compile item outside the approved source scope")
            elif label == "Using":
                if not item.get("Alias") and not item.get("Static") and _LITERAL.fullmatch(include):
                    usings.add(include)
                elif item.get("Remove") and _LITERAL.fullmatch(item.get("Remove")):
                    usings.discard(item.get("Remove"))
                else:
                    warn("alias/static or non-literal using requires reviewed context")
            elif label == "PackageReference" and include:
                packages[include.casefold()] = (item.get("Version") or item.findtext("Version") or "",
                                                 (item.get("PrivateAssets") or "").lower())
            elif label in {"InternalsVisibleTo", "InternalsVisibleToProject"} and _ASSEMBLY.fullmatch(include):
                friends.add(include)
            elif label == "AssemblyAttribute" and include == "System.Runtime.CompilerServices.InternalsVisibleTo":
                if _ASSEMBLY.fullmatch(item.findtext("_Parameter1", "")):
                    friends.add(item.findtext("_Parameter1"))
                else:
                    warn("friend assembly could not be represented")
            elif label == "FrameworkReference" and include in {"Microsoft.NETCore.App", "Microsoft.AspNetCore.App"}:
                frameworks.add(include)
            elif label in {"Reference", "FrameworkReference", "Analyzer"}:
                warn(f"{label} was not loaded or executed")
        if props.get("EnableDefaultCompileItems", "").lower() == "false" or props.get("EnableDefaultItems", "").lower() == "false":
            owned.clear()
        if removed & owned:
            owned.difference_update(removed)
        extras.difference_update(removed)
        libraries = {}
        frameworks_needed = frameworks | ({"Microsoft.AspNetCore.App"} if packages.keys() & _PACKAGES_AS_FRAMEWORK.keys() else set())
        for framework in sorted(frameworks_needed):
            refs = self.pack(framework, tfm)
            if not refs and framework == "Microsoft.NETCore.App" and tfm == "net8.0":
                refs = self.bundled_net8
            if not refs and framework in frameworks:
                raise ValueError(f"Framework reference pack not installed for {project}: {framework} {tfm}")
            if framework in frameworks:
                libraries.update({Path(f).name.casefold(): f for f in refs})
        assets = _assets(self.repo, project, tfm, self.nuget, libraries, warn, self.metadata)
        for name, (version, private) in sorted(packages.items()):
            if name in assets:
                cached = assets[name].split("/", 1)[-1]
                if re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", version) and version.casefold() != cached.casefold():
                    warn(f"restored package version differs from project metadata: {name}")
                continue
            if name in _PACKAGES_AS_FRAMEWORK:
                dll = _PACKAGES_AS_FRAMEWORK[name]
                # A framework substitution must also provide compile-time dependencies
                # of the substituted assembly (for example Options -> DI.Abstractions).
                compatible = self.pack("Microsoft.AspNetCore.App", tfm)
                if any(Path(f).name.casefold() == dll.casefold() for f in compatible):
                    for reference in compatible:
                        libraries.setdefault(Path(reference).name.casefold(), reference)
                    warn(f"using framework metadata instead of the exact {name} package version")
                    continue
            if name.startswith(("microsoft.sourcelink.", "microsoft.netframework.referenceassemblies")):
                continue
            if private == "all":
                warn(f"private tooling package not loaded: {name}")
            else:
                warn(f"exact package metadata unavailable: {name}")
        details = {"name": props["AssemblyName"], "paths": sorted(owned), "dependencies": [],
                   "references": sorted(libraries.values()), "defines": sorted(set(defines)),
                   "global_usings": sorted(usings), "friends": sorted(friends), "linked_paths": []}
        if not _ASSEMBLY.fullmatch(details["name"]):
            raise ValueError("Unsupported assembly name in C# project context")
        return tfm, details, dependencies, extras, frameworks


def discover_project_context(repo, sources, tracked, packs, nuget, bundled_net8=()):
    """Return a reviewable draft or None for loose C# with no tracked project."""
    source = set(sources)
    projects = {p for p in tracked if p.lower().endswith(".csproj")}
    by_directory = defaultdict(list)
    for project in projects:
        by_directory[Path(project).parent].append(project)
    owners = defaultdict(set)
    for path in sorted(source):
        for parent in Path(path).parents:
            candidates = by_directory.get(parent)
            if candidates and len(candidates) != 1:
                raise ValueError("Ambiguous C# project ownership; provide reviewed context")
            if candidates:
                owners[candidates[0]].add(path)
                break
    if not owners:
        return None
    if len(owners) > 128:
        raise ValueError("Too many projects for a single C# context draft")
    parser = _Planner(repo, source, tracked, packs, nuget, bundled_net8)
    result = {project: parser.project(project, found) for project, found in sorted(owners.items())}
    known = {f: pr for pr, (_, details, _, _, _) in result.items() for f in details["paths"]}
    if not len(known) == sum(len(d["paths"]) for _, d, _, _, _ in result.values()):
        raise ValueError("Ambiguous source ownership")
    for project, (tfm, details, deps, extras, _) in result.items():
        for item in sorted(extras):
            if item not in known:
                known[item] = project
                details["paths"].append(item)
            elif known[item] != project:
                details["linked_paths"].append(item)
        for dep in sorted(deps):
            if dep in result:
                details["dependencies"].append(result[dep][1]["name"])
            else:
                parser.warnings.add(f"{project}: referenced project outside the approved source scope")
        # Framework references flow through project references. Keep the consumer's
        # framework version, and never import a dependency project's analyzer inputs.
        refs = {Path(ref).name.casefold(): ref for ref in details["references"]}
        todo = list(deps)
        visited = {project}
        while todo:
            dep = todo.pop()
            if dep in visited or dep not in result:
                continue
            visited.add(dep)
            target, _, transitive, _, frameworks = result[dep]
            todo.extend(transitive)
            if target != tfm:
                parser.warnings.add(f"{project}: project-reference framework differs: {target}")
            for framework in frameworks - {"Microsoft.NETCore.App"}:
                pack = parser.pack(framework, tfm)
                if not pack:
                    parser.warnings.add(f"{project}: transitive framework pack unavailable: {framework}")
                for ref in pack:
                    refs.setdefault(Path(ref).name.casefold(), ref)
        details["references"] = sorted(refs.values())
        details["paths"].sort()
    if known.keys() != source:
        raise ValueError("Some approved C# files have no verified project owner; narrow the scope or provide reviewed context")
    names = {row["name"].casefold() for _, row, _, _, _ in result.values()}
    if len(names) != len(result):
        raise ValueError("Duplicate C# assembly names; provide reviewed context")
    values = tuple(row for _, row, _, _, _ in result.values())
    targets = tuple((p, f) for p, (f, _, _, _, _) in result.items())
    warnings = tuple(sorted(parser.warnings))
    fingerprint = json.dumps([values, targets, warnings, parser.metadata], sort_keys=True, ensure_ascii=True)
    return Draft(values, targets, warnings, hashlib.sha256(fingerprint.encode("ascii")).hexdigest())
