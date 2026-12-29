"""Conservative, read-only project-context draft for SDK-style C# projects.

Treat build files as bounded data. Never run MSBuild, targets, package tools,
analyzers or generators; unsupported metadata appears as a review warning.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from tools.source_map.pipeline.provenance import hash_support_inputs

from .package_references import (
    compile_assets, declared_dependency_specs, declared_framework_references, exact_version,
    nuget_package, nuget_package_versions, package_id, parse_semver, parse_version_range, version_satisfies,
)
from .project_context import ProjectContext, _ASSEMBLY, _approved_ref, _pairs


_XML_BYTES = 512 * 1024
_ASSET_BYTES = 12 * 1024 * 1024
_FRAME = re.compile(r"net([5-9]|[1-9][0-9])\.0$", re.ASCII)
# The same version with an optional platform, such as net10.0-android or net10.0-windows10.0.19041.0.
_PLATFORM_FRAME = re.compile(r"net([5-9]|[1-9][0-9])\.0(?:-[a-z]+[0-9.]*)?$", re.ASCII)
_LITERAL = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*$", re.ASCII)
_PACKAGE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.+-]+$", re.ASCII)
_FILE_ABOVE = re.compile(
    r"\$\(\[MSBuild\]::GetPathOfFileAbove\(\s*'([A-Za-z0-9_.-]+\.(?:props|targets))'\s*,\s*"
    r"'(\$\(MSBuildThisFileDirectory\)(?:\.\.[\\/])?)'\s*\)\)",
    re.I,
)
# Names, braces and strings of a .proto file. Comments match first, so that their text never counts.
_PROTO = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[\w.]+|[{}=;]""", re.S)
_MAX_METAPACKAGE_DEPTH = 8
# One web or test project of a public sample needs about 250 packages.
_MAX_METAPACKAGE_NODES = 512
_IMPLICIT = ("System", "System.Collections.Generic", "System.IO", "System.Linq",
             "System.Net.Http", "System.Threading", "System.Threading.Tasks")
_PACKAGES_AS_FRAMEWORK = {
    "microsoft.extensions.dependencyinjection.abstractions": "Microsoft.Extensions.DependencyInjection.Abstractions.dll",
    "microsoft.extensions.options": "Microsoft.Extensions.Options.dll",
    "microsoft.extensions.logging.abstractions": "Microsoft.Extensions.Logging.Abstractions.dll",
    "system.threading.ratelimiting": "System.Threading.RateLimiting.dll",
}
_TRACKED_METADATA = (".csproj", ".props", ".targets")
_SUPPORTED_SDKS = frozenset({
    "Microsoft.NET.Sdk",
    "Microsoft.NET.Sdk.Web",
    "Microsoft.NET.Sdk.Worker",
    "Microsoft.NET.Sdk.Razor",
})
_SUPPORTED_FRAMEWORKS = frozenset({"Microsoft.NETCore.App", "Microsoft.AspNetCore.App"})
_LINKED_LIMIT = 256
_REASONS = {
    "no_reviewed_download": "not in a local cache, and this plugin has no reviewed download for it",
    "download_declined": "not in a local cache, and downloads were declined",
    "version_not_exact": "project metadata does not give one exact version",
    "version_conflict": "linked projects name different versions",
    "no_compatible_asset": "it has no compile file for this framework",
    "catalog_mismatch": "the reviewed download does not list the compile files this framework needs",
    "version_not_stated": "another package needs it, but project metadata gives no exact version",
    "version_incompatible": "cached or reviewed versions do not satisfy the required dependency version range",
    "dependencies_unknown": "its own dependency metadata is not readable",
    "dependency_cycle": "package dependency metadata contains a cycle",
    "dependency_limit_exceeded": "package dependency traversal exceeded the safety limit",
}


@dataclass(frozen=True)
class _Package:
    """One PackageReference. A version of None means that metadata gives no exact value."""
    version: str | None
    tooling: bool
    compiles: bool
    flows: bool
    conflict: bool = False


@dataclass
class _Project:
    tfm: str
    details: dict
    # Direct project references; the value tells whether consumers of this project see them too.
    dependencies: dict[str, bool]
    # Final literal properties; conditions in the metadata of a package depend on them.
    props: dict[str, str]
    extras: set[str]
    frameworks: set[str]
    packages: dict[str, _Package]
    support_owned: set[str] = field(default_factory=set)
    support_extras: set[str] = field(default_factory=set)
    support_excluded: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Draft:
    projects: tuple[dict, ...]
    targets: tuple[tuple[str, str], ...]
    warnings: tuple[str, ...]
    digest: str
    # Reviewed downloads that would fill a gap, and gaps that nothing approved can fill.
    downloads: tuple[dict, ...] = ()
    unresolved: tuple[dict, ...] = ()
    support_hashes: dict[str, str] = field(default_factory=dict)
    support_proposals: tuple[dict, ...] = ()
    omitted_metadata: tuple[dict, ...] = ()

    def context(self):
        return ProjectContext(None, self.digest, self.projects, self.support_hashes or None)


def _read(path, limit):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("C# context metadata must be a regular local file")
    with path.open("rb") as source:
        raw = source.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("C# context metadata exceeds size limit")
    return raw


def _parse_project(raw):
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
    return root


def _condition(value, props):
    """Recognize only common literal conditions, not the MSBuild language."""
    value = value.strip()
    if not value:
        return True
    # Hide quoted text and everything inside parentheses, so that only an outer operator splits the condition.
    outer, depth, quoted = [], 0, False
    for char in value:
        quoted ^= char == "'"
        depth -= char == ")" and not quoted
        outer.append("_" if quoted or depth > 0 else char)
        depth += char == "(" and not quoted
    outer = "".join(outer)
    for word, settles in (("OR", True), ("AND", False)):
        marks = list(re.finditer(rf"\s+{word}\s+", outer, flags=re.I))
        if marks:
            ends = [0, *(place for mark in marks for place in mark.span()), len(value)]
            results = [_condition(value[start:end], props) for start, end in zip(ends[::2], ends[1::2])]
            return settles if settles in results else None if None in results else not settles
    if re.fullmatch(r"\(_*\)", outer):
        return _condition(value[1:-1], props)
    def sub(match):
        return props.get(match[1], match[0])
    frame = re.fullmatch(
        r"(!?)\$\(\[MSBuild\]::IsTargetFrameworkCompatible\(\s*'?\$\(TargetFramework\)'?\s*,\s*'([^']+)'\s*\)\)",
        value, flags=re.I)
    if frame:
        # A platform build, such as net10.0-android, can use everything that its plain version can.
        current = _PLATFORM_FRAME.fullmatch(props.get("TargetFramework", ""))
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
    system = re.fullmatch(r"(!?)\$\(\[MSBuild\]::IsOSPlatform\(\s*'([A-Za-z]+)'\s*\)\)", value, flags=re.I)
    if system:
        # Setup supports Windows only, so the context describes a build on Windows.
        return (system[2].casefold() == "windows") != bool(system[1])
    value = re.sub(r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)", sub, value)
    m = re.fullmatch(r"'([^']*)'\s*(==|!=)\s*'([^']*)'", value)
    if m and "$" not in value:
        return (m[1].casefold() == m[3].casefold()) == (m[2] == "==")
    return None


def _prop_condition(tag, condition, props):
    """Evaluate a property condition, including the MSBuild self-default guard `'$(Prop)' == ''`."""
    text = condition.strip()
    if re.fullmatch(rf"'\$\({re.escape(tag)}\)'\s*==\s*''", text):
        return props.get(tag, "") == ""
    return _condition(text, props)


def _relative_target(base, value, props):
    """Expand only runner-owned literals and keep the result inside the checkout."""
    path = value.replace("\\", "/")
    token = "$(MSBuildThisFileDirectory)"
    if path.casefold().startswith(token.casefold()):
        path = path[len(token):]
    path = re.sub(r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)",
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


def _resolve_import_target(base: Path, value: str, props: dict, tracked: set[str]) -> tuple[str | None, str | None]:
    """Resolve a literal import path or bounded GetPathOfFileAbove chain inside tracked metadata."""
    stripped = value.strip()
    if match := _FILE_ABOVE.fullmatch(stripped):
        filename, start_expr = match[1], match[2]
        if ".." in start_expr:
            if base == Path("."):
                return None, "omitted_parent_import"
            candidates = (base.parent, *base.parent.parents)
        else:
            candidates = (base, *base.parents)
        for ancestor in candidates:
            candidate = (ancestor / filename).as_posix()
            if candidate in tracked:
                return candidate, None
        return None, "omitted_parent_import"
    target = _relative_target(base, stripped, props)
    if target is None:
        return None, "unevaluated_import"
    if target not in tracked or not target.lower().endswith(_TRACKED_METADATA):
        return None, "omitted_import"
    return target, None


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


def _metadata(item, name):
    return (item.get(name) or item.findtext(name) or "").strip()


def _parts(value):
    return {part.strip().lower() for part in value.split(";") if part.strip()}


def _expand(value, props):
    return re.sub(r"\$\(([A-Za-z][A-Za-z0-9_]*)\)", lambda match: props.get(match[1], match[0]), value)


def _assets(repo, project, tfm, nuget, known, warn, cache_files):
    """Read existing NuGet compile metadata. Package DLLs stay data-only.

    Return the resolved packages and those whose files are gone, or None without usable metadata.
    """
    file = (repo / project).parent / "obj/project.assets.json"
    if not file.exists():
        return None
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
        return None
    result, absent, frameworks = {}, {}, set()
    for key, dep in targets.items():
        if not isinstance(dep, dict) or dep.get("type") != "package":
            continue
        root = libraries.get(key, {})
        path = root.get("path", "") if isinstance(root, dict) else ""
        if not isinstance(path, str) or not _PACKAGE.fullmatch(path) or ".." in path:
            warn("ignored invalid cached package metadata")
            continue
        if (fw_refs := dep.get("frameworkReferences")) is not None:
            if isinstance(fw_refs, list) and all(isinstance(fw, str) and fw.strip() for fw in fw_refs):
                frameworks.update(fw.strip() for fw in fw_refs)
            else:
                warn("ignored invalid cached frameworkReferences metadata")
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
                name, version = path.split("/")
                absent[name.casefold()] = version
                continue
            known.setdefault(ref.name.casefold(), val)
        result[path.split("/")[0].casefold()] = path
    return result, absent, frameworks


class _Planner:
    def __init__(self, repo, sources, tracked, packs, nuget, bundled_net8, references, *, support_sources=(), protos=()):
        self.protos = set(protos)
        self.repo = repo
        self.sources = set(sources)
        self.support_sources = set(support_sources)
        self.tracked = set(tracked)
        self.packs = packs
        self.nuget = nuget
        self.bundled_net8 = bundled_net8
        self.references = references
        self.downloads = {}
        self.unresolved = defaultdict(set)
        self.metadata = {}
        self.warnings = set()
        self.omitted_metadata = set()
        self.parsed = {}
        self.pack_cache = {}

    def xml(self, relative):
        if relative not in self.parsed:
            raw = _read(self.repo / relative, _XML_BYTES)
            self.metadata[relative] = hashlib.sha256(raw).hexdigest()
            self.parsed[relative] = _parse_project(raw)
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

    def nearest_framework(self, target_text, web):
        """Return the project's newest framework and the closest one with local references.

        A newer framework is preferred, because it keeps the APIs of the older one.
        """
        declared = [(int(match[1]), value.strip()) for text in target_text for value in text.split(";")
                    if (match := _PLATFORM_FRAME.fullmatch(value.strip()))]
        if not declared:
            return None, None
        # Keep the full TFM for conditions; only reference-pack lookup uses the base framework.
        wanted, selected = max(declared, key=lambda entry: entry[0])
        for major in (*range(wanted, 100), *range(wanted - 1, 4, -1)):
            tfm = f"net{major}.0"
            core = self.pack("Microsoft.NETCore.App", tfm) or (tfm == "net8.0" and self.bundled_net8)
            if core and (not web or self.pack("Microsoft.AspNetCore.App", tfm)):
                return selected, tfm
        return selected, None

    def collect(self, relative, props, items, warn, visiting, *, owner_project=None):
        if relative in visiting or len(visiting) >= 16:
            raise ValueError("C# build metadata imports are cyclic or too deep")
        if relative not in self.tracked or not relative.lower().endswith(_TRACKED_METADATA):
            warn("unresolved build metadata import")
            self.omitted_metadata.add((owner_project or relative, "build_import", "omitted_import"))
            return
        root = self.xml(relative)
        branch = (*visiting, relative)
        useful_props = {"AssemblyName", "DefineConstants", "ImplicitUsings", "EnableDefaultCompileItems",
                        "EnableDefaultItems", "ProjectType", "IncludePollyUsings", "LegacySupport",
                        "InjectSharedSources", "ManagePackageVersionsCentrally"}
        useful_items = {"ProjectReference", "PackageReference", "Compile", "Using", "FrameworkReference",
                        "InternalsVisibleTo", "InternalsVisibleToProject", "AssemblyAttribute", "Reference", "Analyzer",
                        "PackageVersion", "Protobuf"}
        for child in root:
            state = _condition(child.get("Condition", ""), props)
            # Targets run later in MSBuild. Surface their possible compiler inputs
            # without executing them or treating generated items as literal inputs.
            if child.tag == "Target" and state is not False and any(
                    item.tag in useful_props | useful_items for item in child.iter()):
                warn("target-scoped compiler metadata was not evaluated")
                self.omitted_metadata.add((owner_project or relative, "build_target", "unevaluated_target_items"))
            if state is not True:
                if state is None and (child.tag in {"Import", "ImportGroup", "Choose"} or
                        any(item.tag in useful_props | useful_items for item in child)):
                    warn("conditional build metadata was not evaluated")
                if state is None:
                    self.uncertain(relative, child, props, items)
                continue
            if child.tag == "PropertyGroup":
                for prop in child:
                    if prop.tag not in useful_props:
                        if prop.tag.endswith("Version"):
                            self.version_property(prop, props)
                        continue
                    active = _prop_condition(prop.tag, prop.get("Condition", ""), props)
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
                    if active is not False:
                        items.append((relative, item, active is True))
            elif child.tag == "Import":
                target, omission = _resolve_import_target(
                    Path(relative).parent, child.get("Project", ""), props, self.tracked,
                )
                if target:
                    self.collect(target, props, items, warn, branch, owner_project=owner_project)
                else:
                    warn("unresolved build metadata import")
                    self.omitted_metadata.add((owner_project or relative, "build_import", omission or "omitted_import"))
            elif child.tag in {"Choose", "ImportGroup"}:
                warn("complex build metadata was not evaluated")

    @staticmethod
    def version_property(prop, props):
        """Keep a literal version property. Forget it when a condition makes its value uncertain."""
        active = _prop_condition(prop.tag, prop.get("Condition", ""), props)
        if active is False:
            return
        value = _expand((prop.text or "").strip(), props)
        if active and value and "$" not in value:
            props[prop.tag] = value
        else:
            props.pop(prop.tag, None)

    @staticmethod
    def uncertain(relative, group, props, items):
        """A group that may apply makes the versions it sets unknown, so no version is guessed."""
        for child in group:
            if group.tag == "PropertyGroup" and child.tag.endswith("Version"):
                props.pop(child.tag, None)
            elif group.tag == "ItemGroup" and child.tag in {"PackageReference", "PackageVersion"}:
                items.append((relative, child, False))

    def packages(self, project, props, items, warn):
        """Read direct packages and their exact versions, with or without central version management."""
        central, managed = {}, props.get("ManagePackageVersionsCentrally", "").lower() == "true"
        result = {}
        for _, item, certain in items:
            if item.tag not in {"PackageReference", "PackageVersion"}:
                continue
            raw = item.get("Include") or item.get("Update") or item.get("Remove") or ""
            name = package_id(raw)
            if name is None:
                warn("package name is not literal")
                continue
            target = central if item.tag == "PackageVersion" else result
            if item.get("Remove"):
                if certain:
                    target.pop(name, None)
                elif name in target:
                    target[name] = None if target is central else replace(target[name], version=None)
                continue
            stated = _expand(_metadata(item, "Version"), props)
            if item.tag == "PackageVersion":
                central[name] = stated if certain else None
                continue
            if not certain:
                # The condition is unknown, so neither the package nor its version is established.
                if name in result:
                    result[name] = replace(result[name], version=None)
                continue
            stated = _expand(_metadata(item, "VersionOverride"), props) or stated
            if item.get("Update"):
                if name in result and stated:
                    result[name] = replace(result[name], version=stated)
                continue
            private, excluded = _parts(_metadata(item, "PrivateAssets")), _parts(_metadata(item, "ExcludeAssets"))
            included = _parts(_metadata(item, "IncludeAssets")) or {"all"}
            result[name] = _Package(stated, "all" in private,
                                    not excluded & {"all", "compile"} and bool(included & {"all", "compile"}),
                                    not private & {"all", "compile"})
        for name, package in result.items():
            version = package.version
            if managed and version == "":
                version = central.get(name)
            result[name] = replace(package, version=exact_version(version) if version else None)
        return result

    def resolve_frameworks(self, project):
        """Evaluate bounded literal props and tracked imports to find TargetFramework(s)."""
        props = {"Configuration": "Release", "Platform": "AnyCPU",
                 "BuildingInsideVisualStudio": "", "BuildingByReSharper": ""}

        def walk(relative, visiting):
            if relative in visiting or len(visiting) >= 16:
                raise ValueError("C# build metadata imports are cyclic or too deep")
            if relative not in self.tracked or not relative.lower().endswith(_TRACKED_METADATA):
                return
            root = self.xml(relative)
            branch = (*visiting, relative)
            for child in root:
                state = _condition(child.get("Condition", ""), props)
                if state is False:
                    continue
                if state is None:
                    if child.tag == "PropertyGroup":
                        for prop in child:
                            if prop.tag.endswith(("TargetFramework", "TargetFrameworks")):
                                props.pop(prop.tag, None)
                    continue
                if child.tag == "PropertyGroup":
                    for prop in child:
                        if not prop.tag.endswith(("TargetFramework", "TargetFrameworks")):
                            continue
                        active = _prop_condition(prop.tag, prop.get("Condition", ""), props)
                        if active is False:
                            continue
                        value = _expand((prop.text or "").strip(), props)
                        if active is True and "$" not in value:
                            props[prop.tag] = value
                        else:
                            props.pop(prop.tag, None)
                elif child.tag == "Import":
                    target, _ = _resolve_import_target(
                        Path(relative).parent, child.get("Project", ""), props, self.tracked,
                    )
                    if target:
                        walk(target, branch)

        for current in (self.nearby(project, "Directory.Build.props"), project):
            if current:
                walk(current, ())
        chosen = props.get("TargetFramework") or props.get("TargetFrameworks") or ""
        return [chosen] if chosen else []

    def project(self, project, owned, support_owned=None):
        original = self.xml(project)
        support_owned = set() if support_owned is None else set(support_owned)
        initial_support = set(support_owned)
        def warn(msg): self.warnings.add(f"{project}: {msg}")
        sdk = original.get("Sdk", "").strip()
        if not sdk:
            raise ValueError(f"Unsupported C# project SDK in {project}; provide reviewed context")
        if sdk not in _SUPPORTED_SDKS:
            # One test or tool project must not stop setup for the whole repository.
            warn(f"SDK {sdk} was not evaluated; read as a plain .NET project without its own packages and usings")
        if sdk == "Microsoft.NET.Sdk.Razor":
            # Razor SDK extends Microsoft.NET.Sdk without implicit ASP.NET Core FrameworkReference;
            # Razor code generation (.cshtml/.razor -> .g.cs) is never executed.
            warn("Razor SDK generators are not run; only C# sources are analyzed")

        target_text = self.resolve_frameworks(project)
        modern = sorted({val.strip() for text in target_text for val in text.split(";") if _FRAME.fullmatch(val.strip())},
                        key=lambda x: int(_FRAME.fullmatch(x)[1]), reverse=True)
        tfm = next((f for f in modern if self.pack("Microsoft.NETCore.App", f)
                    or (f == "net8.0" and self.bundled_net8)), None)
        declared = tfm
        if tfm is None:
            # Keep the project's own framework for conditions and defines; only the references are borrowed.
            declared, tfm = self.nearest_framework(target_text, sdk == "Microsoft.NET.Sdk.Web")
            if tfm is None:
                raise ValueError(f"No supported local .NET target framework for {project}; provide reviewed context")
            if not modern:
                warn(f"platform-specific project: proposed {tfm} without the platform references")
            if declared != tfm:
                warn(f"{declared} references are not installed; proposed {tfm} references, "
                     f"so APIs that differ between them stay unresolved")
        if any(len([x for x in text.split(";") if x.strip()]) > 1 for text in target_text):
            warn(f"multi-target project: proposed {tfm} only")
        size = int(_PLATFORM_FRAME.fullmatch(declared)[1])
        defines = ["TRACE", "NET", "NETCOREAPP", f"NET{size}_0",
                   *(f"NET{n}_0_OR_GREATER" for n in range(5, size + 1)),
                   *("NETCOREAPP" + version + "_OR_GREATER" for version in
                     ("1_0", "1_1", "2_0", "2_1", "2_2", "3_0", "3_1"))]
        props = {"TargetFramework": declared, "TargetFrameworkIdentifier": ".NETCoreApp", "Configuration": "Release",
                 "Platform": "AnyCPU", "Language": "C#", "AssemblyName": Path(project).stem, "DefineConstants": "",
                 "BuildingInsideVisualStudio": "", "BuildingByReSharper": "",
                 "UsingMicrosoftNETSdk": "true",
                 "UsingMicrosoftNETSdkWeb": "true" if sdk == "Microsoft.NET.Sdk.Web" else "",
                 "UsingMicrosoftNETSdkRazor": "true" if sdk in {"Microsoft.NET.Sdk.Razor", "Microsoft.NET.Sdk.Web"} else "",
                 "ProjectType": "", "LegacySupport": "", "IncludePollyUsings": "", "InjectSharedSources": ""}
        items = []
        # NuGet imports the central version file before the project body.
        for current in (self.nearby(project, "Directory.Build.props"), self.nearby(project, "Directory.Packages.props"),
                        project, self.nearby(project, "Directory.Build.targets")):
            if current:
                self.collect(current, props, items, warn, (), owner_project=project)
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
        dependencies, extras, removed, friends = {}, set(), set(), set()
        support_extras, support_removed = set(), set()
        generated, remote = set(), {}
        frameworks = {"Microsoft.NETCore.App"}
        if sdk == "Microsoft.NET.Sdk.Web":
            frameworks.add("Microsoft.AspNetCore.App")
        for file, item, certain in items:
            if not certain:
                continue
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
                            dependencies[target] = not _parts(_metadata(item, "PrivateAssets")) & {"all", "compile"}
                    else:
                        warn("project reference outside available tracked metadata")
                        self.omitted_metadata.add((project, "project_reference", "outside_tracked_metadata"))
                elif target in self.sources:
                    (removed if item.get("Remove") else extras).add(target)
                elif target in self.support_sources:
                    (support_removed if item.get("Remove") else support_extras).add(target)
                else:
                    warn("compile item outside the approved source scope")
            elif label == "Protobuf":
                # The gRPC tool writes these types during a build. Their names are enough to keep the compiler from
                # choosing another type with the same name. With CompileOutputs off, the code is in the repository.
                if (_metadata(item, "CompileOutputs") or "").lower() == "false":
                    continue
                target = _relative_target(Path(file).parent, include, props)
                if target not in self.protos:
                    warn("generated types of a .proto file outside the approved scope are not known")
                    continue
                raw = _read(self.repo / target, _XML_BYTES)
                self.metadata[target] = hashlib.sha256(raw).hexdigest()
                words = [word for word in _PROTO.findall(raw.decode("utf-8-sig", "replace"))
                         if not word.startswith(("//", "/*"))]
                services = (_metadata(item, "GrpcServices") or "Both").casefold()
                space, package, names, scopes, methods = "", "", set(), [], {}
                for place, word in enumerate(words):
                    following = words[place + 1:place + 3]
                    if word == "package" and not scopes and following[1:] == [";"]:
                        package = following[0]
                        # Without its own option, the C# namespace is the package in the C# spelling.
                        space = space or ".".join("".join(part[:1].upper() + part[1:] for part in name.split("_"))
                                                  for name in package.split("."))
                    elif word == "csharp_namespace" and following[:1] == ["="] and len(following) == 2:
                        space = following[1].strip("\"'")
                    elif word == "{":
                        before = words[max(0, place - 2):place]
                        named = len(before) == 2 and before[0] in {"message", "enum", "service"}
                        parents = [name for name in scopes if name]
                        if named:
                            # The tool puts nested types into a class called Types.
                            names.update({f"{parents[-1]}.Types"} if parents else ())
                            names.add(name := f"{parents[-1]}.Types.{before[1]}" if parents else before[1])
                            names.update(f"{name}.{before[1]}{suffix}" for role, suffix in (("server", "Base"), ("client", "Client"))
                                         if before[0] == "service" and services in {"both", role})
                            if before[0] == "service":
                                methods[name] = []
                        scopes.append(name if named else None)
                    elif word == "}" and scopes:
                        scopes.pop()
                    elif word == "rpc" and scopes and scopes[-1] in methods and following and _LITERAL.fullmatch(following[0]):
                        methods[scopes[-1]].append(following[0])
                generated.update(name for name in (f"{space}.{name}".lstrip(".") for name in names)
                                 if _LITERAL.fullmatch(name))
                # A client calls a method of a service at /package.Service/Method.
                for service, called in methods.items():
                    if _LITERAL.fullmatch(full := f"{space}.{service}".lstrip(".")):
                        remote[full] = {"name": full, "path": f"{package}.{service}".lstrip("."), "methods": sorted(set(called))}
            elif label == "Using":
                if not item.get("Alias") and not item.get("Static") and _LITERAL.fullmatch(include):
                    usings.add(include)
                elif item.get("Remove") and _LITERAL.fullmatch(item.get("Remove")):
                    usings.discard(item.get("Remove"))
                else:
                    warn("alias/static or non-literal using requires reviewed context")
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
            support_owned.clear()
        if removed & owned:
            owned.difference_update(removed)
        extras.difference_update(removed)
        if support_removed & support_owned:
            support_owned.difference_update(support_removed)
        support_extras.difference_update(support_removed)
        support_excluded = initial_support - (support_owned | support_extras)
        libraries = {}
        for framework in sorted(frameworks):
            refs = self.pack(framework, tfm)
            if not refs and framework == "Microsoft.NETCore.App" and tfm == "net8.0":
                refs = self.bundled_net8
            if not refs:
                raise ValueError(f"Framework reference pack not installed for {project}: {framework} {tfm}")
            libraries.update({Path(f).name.casefold(): f for f in refs})
        details = {"name": props["AssemblyName"], "paths": sorted(owned), "dependencies": [],
                   "references": sorted(libraries.values()), "defines": sorted(set(defines)),
                   "global_usings": sorted(usings), "friends": sorted(friends), "linked_paths": []}
        if generated:
            details["generated_types"] = sorted(generated)
        if remote:
            details["grpc_services"] = [remote[name] for name in sorted(remote)]
        if not _ASSEMBLY.fullmatch(details["name"]):
            raise ValueError("Unsupported assembly name in C# project context")
        return _Project(tfm, details, dependencies, props, extras, frameworks, self.packages(project, props, items, warn),
                        support_owned, support_extras, support_excluded)

    def unresolve(self, project, name, version, reason):
        self.unresolved[name, version or "", reason].add(project)
        self.warnings.add(f"{project}: package {' '.join(filter(None, (name, version)))} not loaded: {_REASONS[reason]}")

    def add_framework_pack(self, project, tfm, framework, libraries, framework_keys=None):
        """Load an installed shared framework pack declared by a verified local package."""
        if framework == "Microsoft.NETCore.App":
            return
        if framework not in _SUPPORTED_FRAMEWORKS:
            self.warnings.add(f"{project}: FrameworkReference was not loaded or executed")
            return
        pack = self.pack(framework, tfm)
        if not pack:
            self.warnings.add(f"{project}: package framework pack unavailable: {framework}")
            return
        for ref in pack:
            key = Path(ref).name.casefold()
            libraries.setdefault(key, ref)
            if framework_keys is not None:
                framework_keys.add(key)

    def _cached_versions(self, dep_id):
        """Return all locally cached verified versions of `dep_id` (user NuGet cache + hash-verified KB cache)."""
        versions = set(nuget_package_versions(self.nuget, dep_id))
        if self.references is not None:
            for ver in self.references.versions(dep_id):
                if self.references.locate(dep_id, ver) is not None:
                    versions.add(ver)
        return versions

    def _traverse_metapackage(self, project, tfm, dep_specs, libraries, wanted, assets, state):
        """Follow verified compile dependencies from metapackages or ordinary package references.

        Tracks every incoming version constraint per package so diamond conflicts never silently pick one branch.
        """
        depth = state["depth"]
        for dep_id, spec in dep_specs:
            if depth >= _MAX_METAPACKAGE_DEPTH or state["count"] >= _MAX_METAPACKAGE_NODES:
                self.unresolve(project, dep_id, "", "dependency_limit_exceeded")
                return
            if dep_id in state["visiting"]:
                self.unresolve(project, dep_id, "", "dependency_cycle")
                continue
            if dep_id in state["conflicted"] or dep_id in assets:
                continue
            # Only assemblies explicitly supplied by installed framework packs satisfy framework deps.
            if f"{dep_id}.dll" in state["framework_keys"]:
                continue
            if dep_id in wanted:
                direct_ver = wanted[dep_id].version
                if direct_ver and spec and not version_satisfies(direct_ver, spec):
                    # NuGet lets the version that a project states itself win, and only warns.
                    self.warnings.add(f"{project}: {dep_id} {direct_ver} is used as the project states, although "
                                      f"another package asks for {spec}")
                continue
            if not spec or parse_version_range(spec) is None:
                self.unresolve(project, dep_id, "", "version_not_stated")
                continue
            constraints = state["constraints"].setdefault(dep_id, [])
            constraints.append(spec)
            if dep_id in state["resolved"]:
                # Diamond branch: verify the already-selected version satisfies the newly arrived constraint.
                if version_satisfies(state["resolved"][dep_id], spec):
                    continue
                for key in state["attached_keys"].pop(dep_id, ()):
                    libraries.pop(key, None)
                state["resolved"].pop(dep_id, None)
                cached_versions = self._cached_versions(dep_id)
                compatible_all = sorted(
                    (ver for ver in cached_versions if all(version_satisfies(ver, req) for req in constraints)),
                    key=parse_semver,
                )
                if not compatible_all:
                    state["conflicted"].add(dep_id)
                    self.unresolve(project, dep_id, "", "version_conflict")
                    continue
                chosen_ver = compatible_all[0]
                state["count"] += 1
                state["visiting"].add(dep_id)
                state["resolved"][dep_id] = chosen_ver
                child_state = {**state, "depth": depth + 1}
                self.load_package(project, tfm, dep_id, chosen_ver, libraries,
                                  wanted=wanted, assets=assets, _state=child_state, _from_meta=True)
                state["count"] = child_state["count"]
                state["visiting"].discard(dep_id)
                continue
            cached_versions = self._cached_versions(dep_id)
            compatible_cached = sorted(
                (ver for ver in cached_versions if all(version_satisfies(ver, req) for req in constraints)),
                key=parse_semver,
            )
            if compatible_cached:
                chosen_ver = compatible_cached[0]
                state["count"] += 1
                state["visiting"].add(dep_id)
                state["resolved"][dep_id] = chosen_ver
                child_state = {**state, "depth": depth + 1}
                self.load_package(project, tfm, dep_id, chosen_ver, libraries,
                                  wanted=wanted, assets=assets, _state=child_state, _from_meta=True)
                state["count"] = child_state["count"]
                state["visiting"].discard(dep_id)
                continue
            pin_versions = self.references.versions(dep_id) if self.references is not None else ()
            compatible_pins = sorted(
                (ver for ver in pin_versions if all(version_satisfies(ver, req) for req in constraints)),
                key=parse_semver,
            )
            if compatible_pins:
                self.load_package(project, tfm, dep_id, compatible_pins[0], libraries,
                                  wanted=wanted, assets=assets, _state=state, _from_meta=True)
                continue
            if cached_versions or pin_versions:
                reason = "version_conflict" if len(constraints) > 1 else "version_incompatible"
                self.unresolve(project, dep_id, "", reason)
            else:
                stated = exact_version(spec) or ""
                self.unresolve(project, dep_id, stated, "no_reviewed_download")

    def load_package(self, project, tfm, name, version, libraries, *,
                     wanted=None, assets=None, _state=None, _from_meta=False):
        """Add one exact package from a local cache, or record the reviewed download that would supply it."""
        located = nuget_package(self.nuget, name, version)
        if located is None and self.references is not None:
            located = self.references.locate(name, version)
        if located is None:
            pin = self.references.pins.get((name, version)) if self.references is not None else None
            if pin is None:
                self.unresolve(project, name, version, "no_reviewed_download")
            elif not pin.metapackage and not (pin_assets := compile_assets(pin.assets, tfm)):
                self.unresolve(project, name, version, "catalog_mismatch")
            elif not self.references.offer:
                self.unresolve(project, name, version, "download_declined")
            else:
                row = self.downloads.setdefault(pin, {"projects": set(), "frameworks": set(), "assets": set()})
                row["projects"].add(project)
                row["frameworks"].add(tfm)
                if not pin.metapackage:
                    row["assets"].update(pin_assets)
            return ()
        chosen = compile_assets(located.names, tfm)
        if chosen is None:
            self.unresolve(project, name, version, "no_compatible_asset")
            return ()
        if not located.files.keys() >= set(chosen):
            self.unresolve(project, name, version, "catalog_mismatch")
            return ()
        added_keys = []
        for item in chosen:
            file = located.files[item]
            if file.resolve() != file or file.is_relative_to(self.repo):
                raise ValueError("Package references must be regular files outside the repository")
            key = file.name.casefold()
            if key not in libraries:
                libraries[key] = str(file)
                added_keys.append(key)
        if _state is not None and _from_meta and added_keys:
            _state["attached_keys"].setdefault(name, []).extend(added_keys)
        try:
            if located.nuspec is None:
                raise ValueError("missing metadata")
            fw_keys = _state["framework_keys"] if _state is not None else None
            for framework in declared_framework_references(located.nuspec, tfm):
                self.add_framework_pack(project, tfm, framework, libraries, framework_keys=fw_keys)
            dep_specs = declared_dependency_specs(located.nuspec, tfm)
        except ValueError:
            self.unresolve(project, name, version, "dependencies_unknown")
            return ()
        if dep_specs:
            # An ordinary PackageReference can need other compile assemblies just as a
            # metapackage does. Preserve the declared version constraints for both routes
            # instead of reducing direct leaf dependencies to versionless missing names.
            if _state is not None:
                state = _state
                added_root = name not in state["visiting"]
                state["visiting"].add(name)
                try:
                    self._traverse_metapackage(project, tfm, dep_specs, libraries, wanted or {}, assets or {}, state)
                finally:
                    if added_root:
                        state["visiting"].discard(name)
            else:
                state = {
                    "visiting": {name}, "resolved": {}, "constraints": {},
                    "attached_keys": {}, "conflicted": set(), "framework_keys": set(),
                    "count": 0, "depth": 0,
                }
                self._traverse_metapackage(project, tfm, dep_specs, libraries, wanted or {}, assets or {}, state)
            return ()
        return tuple(dep_id for dep_id, _ in dep_specs)

    def load_packages(self, project, node, flowed, libraries):
        """Resolve one project's packages. Return the dependencies its own metadata does not settle."""
        def warn(msg): self.warnings.add(f"{project}: {msg}")
        # Track framework-pack DLL keys explicitly so metapackage traversal never mistakes a sibling
        # package's DLL for a framework assembly; keep this state strictly per-project.
        framework_keys = set(libraries.keys())
        meta_state = {
            "visiting": set(), "resolved": {}, "constraints": {},
            "attached_keys": {}, "conflicted": set(), "framework_keys": framework_keys,
            "count": 0, "depth": 0,
        }
        restored = _assets(self.repo, project, node.tfm, self.nuget, libraries, warn, self.metadata)
        assets, absent, asset_frameworks = restored if restored is not None else ({}, {}, set())
        for framework in sorted(asset_frameworks):
            self.add_framework_pack(project, node.tfm, framework, libraries, framework_keys=framework_keys)
        for name, version in sorted(absent.items()):
            if exact := exact_version(version):
                self.load_package(project, node.tfm, name, exact, libraries, _state=meta_state, _from_meta=False)
            else:
                self.unresolve(project, name, version, "version_not_exact")
        # Restore metadata already contains the whole closure, so linked packages are not added twice.
        wanted = {**({} if restored is not None else flowed), **node.packages}
        # A package can add global usings to a project that names it. They are literal metadata, so nothing is run.
        usings = set(node.details["global_usings"])
        for name, package in sorted(node.packages.items()):
            for file in (self.nuget / name / (package.version or "-") / "build" / f"{name}.{kind}"
                         for kind in ("props", "targets")):
                # NuGet keeps the spelling of the package author, such as Kit.props for the package kit.
                match = next((item for item in sorted(file.parent.glob("*")) if item.name.casefold() == file.name), None)
                if match is None or package.tooling:
                    continue
                try:
                    groups = _parse_project(_read(match, _XML_BYTES)).findall("ItemGroup")
                except (OSError, ValueError):
                    warn(f"global usings of package {name} were not read")
                    continue
                usings.update(item.get("Include") for group in groups for item in group.findall("Using")
                              if _LITERAL.fullmatch(item.get("Include", "")) and not item.get("Alias")
                              and not item.get("Static") and _condition(group.get("Condition", ""), node.props) is True
                              and _condition(item.get("Condition", ""), node.props) is True)
        node.details["global_usings"] = sorted(usings)
        needed = {}
        for name, package in sorted(wanted.items()):
            if name in assets:
                cached = assets[name].split("/", 1)[-1]
                if package.version and package.version != exact_version(cached):
                    warn(f"restored package version differs from project metadata: {name}")
                continue
            if name.startswith(("microsoft.sourcelink.", "microsoft.netframework.referenceassemblies")):
                continue
            if package.tooling:
                warn(f"private tooling package not loaded: {name}")
                continue
            if not package.compiles:
                continue
            exact = package.version and (nuget_package(self.nuget, name, package.version) or (
                self.references is not None and self.references.locate(name, package.version)))
            if name in _PACKAGES_AS_FRAMEWORK and not exact:
                dll = _PACKAGES_AS_FRAMEWORK[name]
                # A framework substitution must also provide compile-time dependencies
                # of the substituted assembly (for example Options -> DI.Abstractions).
                compatible = self.pack("Microsoft.AspNetCore.App", node.tfm)
                if any(Path(f).name.casefold() == dll.casefold() for f in compatible):
                    for reference in compatible:
                        key = Path(reference).name.casefold()
                        libraries.setdefault(key, reference)
                        framework_keys.add(key)
                    warn(f"using framework metadata instead of the exact {name} package version")
                    continue
            if package.version is None:
                self.unresolve(project, name, None, "version_conflict" if package.conflict else "version_not_exact")
                continue
            for dependency in self.load_package(project, node.tfm, name, package.version, libraries,
                                                wanted=wanted, assets=assets, _state=meta_state, _from_meta=False):
                needed.setdefault(dependency, name)
        return {name: owner for name, owner in needed.items() if name not in wanted and name not in assets}

    def linked_projects(self, result):
        """Read metadata of tracked projects outside the source scope, because references flow through them."""
        linked, todo = {}, sorted({dep for node in result.values() for dep in node.dependencies} - result.keys())
        while todo:
            project = todo.pop(0)
            if project in linked or project in result:
                continue
            if len(linked) >= _LINKED_LIMIT:
                self.warnings.add("too many linked projects; references from the remaining ones were not followed")
                break
            try:
                node = self.project(project, set())
            except ValueError as exc:
                self.warnings.add(f"{project}: linked project metadata is not usable: {exc}")
                self.omitted_metadata.add((project, "linked_project", "unusable_metadata"))
                node = None
            linked[project] = node
            todo.extend(sorted(node.dependencies if node else ()))
        return linked


def _reachable(start, nodes):
    """Yield every project whose references flow to `start`, following only references that are not private."""
    todo, seen = list(nodes[start].dependencies), {start}
    while todo:
        project = todo.pop(0)
        if project in seen:
            continue
        seen.add(project)
        yield project
        if (node := nodes.get(project)) is not None:
            todo.extend(dep for dep, flows in node.dependencies.items() if flows)


def _flowed_packages(reached):
    """Combine the packages of linked projects. Different versions stay unresolved instead of picking one."""
    result = {}
    for node in reached:
        for name, package in node.packages.items():
            if package.flows and package.compiles and not package.tooling:
                known = result.setdefault(name, package)
                if known.version != package.version:
                    result[name] = replace(known, version=None, conflict=True)
    return result


def project_owners(sources, tracked):
    """Map each tracked project to the approved C# files below it."""
    by_directory = defaultdict(list)
    for project in tracked:
        if project.lower().endswith(".csproj"):
            by_directory[Path(project).parent].append(project)
    owners = defaultdict(set)
    for path in sorted(sources):
        for parent in Path(path).parents:
            candidates = by_directory.get(parent)
            if candidates and len(candidates) != 1:
                raise ValueError("Ambiguous C# project ownership; provide reviewed context")
            if candidates:
                owners[candidates[0]].add(path)
                break
    return owners


def _propose_support(result, linked, tracked, tracked_sources, used_sources):
    """Propose tracked supporting project folders using Git index paths only (never reads unapproved files)."""
    if not tracked_sources:
        return ()
    by_directory = defaultdict(list)
    for project in tracked:
        if project.lower().endswith(".csproj"):
            by_directory[Path(project).parent].append(project)
    relevant = set(result.keys()) | set(linked.keys())
    missing_by_project: dict[str, int] = defaultdict(int)
    for path in tracked_sources:
        if path in used_sources or not path.lower().endswith(".cs"):
            continue
        for parent in Path(path).parents:
            candidates = by_directory.get(parent)
            if candidates:
                if len(candidates) == 1 and candidates[0] in relevant:
                    missing_by_project[candidates[0]] += 1
                break
    proposals = []
    for project in sorted(missing_by_project):
        folder = Path(project).parent.as_posix()
        proposals.append({
            "project": project,
            "path": folder if folder != "." else project,
            "missing_file_count": missing_by_project[project],
            "reason": "same_project_sources" if project in result else "referenced_project_sources",
        })
    return tuple(proposals)


def _reachable_flow(start, nodes):
    """Return (public_reached, private_only_reached) distinguishing flowing vs PrivateAssets project refs."""
    public_seen: set[str] = set()
    private_seen: set[str] = set()
    public_todo = [dep for dep, flows in nodes[start].dependencies.items() if flows]
    while public_todo:
        project = public_todo.pop(0)
        if project == start or project in public_seen:
            continue
        public_seen.add(project)
        if (node := nodes.get(project)) is not None:
            public_todo.extend(dep for dep, flows in node.dependencies.items() if flows)
    private_todo = [dep for dep, flows in nodes[start].dependencies.items() if not flows]
    while private_todo:
        project = private_todo.pop(0)
        if project == start or project in public_seen or project in private_seen:
            continue
        private_seen.add(project)
        if (node := nodes.get(project)) is not None:
            private_todo.extend(dep for dep, flows in node.dependencies.items() if flows)
    return public_seen, private_seen


def discover_project_context(repo, sources, tracked, packs, nuget, bundled_net8=(), references=None, *,
                             support_sources=(), tracked_sources=(), protos=()):
    """Return a reviewable draft or None for loose C# with no tracked project."""
    source = set(sources)
    source_folded = {p.casefold() for p in source}
    support_set = {p for p in support_sources if p.casefold() not in source_folded}
    owners = project_owners(source, tracked)
    if not owners:
        return None
    support_owners = project_owners(support_set, tracked) if support_set else {}
    all_project_keys = sorted(set(owners) | set(support_owners))
    if len(all_project_keys) > 128:
        raise ValueError("Too many projects for a single C# context draft")
    parser = _Planner(repo, source, tracked, packs, nuget, bundled_net8, references,
                      support_sources=support_set, protos=protos)
    result = {
        project: parser.project(project, set(owners.get(project, set())), set(support_owners.get(project, set())))
        for project in all_project_keys
    }
    # Drop support-only projects whose default compile items were all excluded by project metadata.
    excluded_support: set[str] = set()
    for project in list(result):
        node = result[project]
        excluded_support.update(node.support_excluded)
        if not node.details["paths"] and not node.extras and not node.support_owned and not node.support_extras:
            del result[project]
    known = {f: project for project, node in result.items() for f in node.details["paths"]}
    if not len(known) == sum(len(node.details["paths"]) for node in result.values()):
        raise ValueError("Ambiguous source ownership")
    # Assign unique primary ownership for support files; shared <Compile Include> becomes linked_support_paths.
    support_primary: dict[str, str] = {}
    for project, node in result.items():
        for item in sorted(node.support_owned):
            if item in support_primary:
                raise ValueError("Ambiguous compilation-support ownership")
            support_primary[item] = project
    for project, node in result.items():
        linked_sup = []
        for item in sorted(node.support_extras):
            if item not in support_primary:
                support_primary[item] = project
                node.support_owned.add(item)
            elif support_primary[item] != project:
                linked_sup.append(item)
        if node.support_owned:
            node.details["support_paths"] = sorted(node.support_owned)
        if linked_sup:
            node.details["linked_support_paths"] = sorted(linked_sup)
    support_assigned = set(support_primary.keys())
    excluded_support.difference_update(support_assigned)
    if support_assigned | excluded_support != support_set:
        raise ValueError("Some approved compilation-support C# files have no verified project owner; narrow --support-allow or provide reviewed context")
    if support_set and not support_assigned:
        parser.warnings.add("approved compilation-support paths contain no compiled C# items under project metadata")
    support_hashes = hash_support_inputs(repo.resolve(), sorted(support_assigned)) if support_assigned else {}

    linked = parser.linked_projects(result)
    nodes = {**linked, **result}
    for project, node in result.items():
        details = node.details
        for item in sorted(node.extras):
            if item not in known:
                known[item] = project
                details["paths"].append(item)
            elif known[item] != project:
                details["linked_paths"].append(item)
        for dep in sorted(node.dependencies):
            if dep not in result:
                parser.warnings.add(f"{project}: referenced project outside the approved source scope")
        public_reached, private_reached = _reachable_flow(project, nodes)
        reached = list(_reachable(project, nodes))
        # Direct flowing dependencies and links bridged through non-private out-of-scope middle projects flow.
        details["dependencies"] = sorted(
            result[dep].details["name"] for dep in public_reached if dep in result
            and (node.dependencies.get(dep) is True
                 or any(dep in nodes[middle].dependencies and nodes[middle].dependencies[dep]
                        for middle in public_reached if middle not in result and nodes[middle] is not None))
        )
        # Direct PrivateAssets project references stay visible to this project only and do not flow to consumers.
        private_deps = sorted(
            result[dep].details["name"] for dep in private_reached if dep in result
            and (node.dependencies.get(dep) is False
                 or any(dep in nodes[middle].dependencies and nodes[middle].dependencies[dep]
                        for middle in private_reached if middle not in result and nodes[middle] is not None))
        )
        if private_deps:
            details["private_dependencies"] = private_deps
        reached_nodes = [(dep, nodes[dep]) for dep in reached if nodes[dep] is not None]
        refs = {Path(ref).name.casefold(): ref for ref in details["references"]}
        needed = parser.load_packages(project, node, _flowed_packages([other for _, other in reached_nodes]), refs)
        # Framework references flow through project references. Keep the consumer's
        # framework version, and never import a dependency project's analyzer inputs.
        for _, other in reached_nodes:
            if other.tfm != node.tfm:
                parser.warnings.add(f"{project}: project-reference framework differs: {other.tfm}")
            for framework in other.frameworks - {"Microsoft.NETCore.App"}:
                pack = parser.pack(framework, node.tfm)
                if not pack:
                    parser.warnings.add(f"{project}: transitive framework pack unavailable: {framework}")
                for ref in pack:
                    refs.setdefault(Path(ref).name.casefold(), ref)
        for name in sorted(needed):
            if f"{name}.dll" not in refs:
                parser.unresolve(project, name, None, "version_not_stated")
        details["references"] = sorted(refs.values())
        details["paths"].sort()
    if known.keys() != source:
        raise ValueError("Some approved C# files have no verified project owner; narrow the scope or provide reviewed context")
    names = {node.details["name"].casefold() for node in result.values()}
    if len(names) != len(result):
        raise ValueError("Duplicate C# assembly names; provide reviewed context")
    values = tuple(node.details for node in result.values())
    targets = tuple((project, node.tfm) for project, node in result.items())
    warnings = tuple(sorted(parser.warnings))
    downloads = tuple({"id": pin.id, "version": pin.version, "size": pin.size, "sha512": pin.sha512, "source": pin.url,
                       "destination": str(references.destination(pin)),
                       **{key: sorted(row[key]) for key in ("projects", "frameworks", "assets")}}
                      for pin, row in sorted(parser.downloads.items(), key=lambda entry: entry[0].folder))
    unresolved = tuple({"id": name, "version": version, "reason": reason, "projects": sorted(projects)}
                       for (name, version, reason), projects in sorted(parser.unresolved.items()))
    omitted_metadata = tuple(
        {"project": proj, "kind": kind, "reason": reason}
        for proj, kind, reason in sorted(parser.omitted_metadata)
    )
    support_proposals = _propose_support(result, linked, tracked, tracked_sources, source | support_set)
    fingerprint = json.dumps(
        [values, targets, warnings, parser.metadata, downloads, unresolved,
         support_hashes, support_proposals, omitted_metadata],
        sort_keys=True, ensure_ascii=True,
    )
    return Draft(values, targets, warnings, hashlib.sha256(fingerprint.encode("ascii")).hexdigest(),
                 downloads, unresolved, support_hashes, support_proposals, omitted_metadata)
