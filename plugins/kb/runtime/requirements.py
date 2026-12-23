"""Discover only the runtimes required by the approved Git scope."""

from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import subprocess

from .packages import Package, installed_package


_CATALOG_LIMIT = 1024 * 1024
# A packager declares these only after the packaged helper acknowledged the matching protocol probe.
CSHARP_PROJECTS = "csharp_projects"
CSHARP_COMPILATION_SUPPORT = "csharp_compilation_support"
CSHARP_PRIVATE_DEPENDENCIES = "csharp_private_dependencies"
_CAPABILITIES = frozenset({CSHARP_PROJECTS, CSHARP_COMPILATION_SUPPORT, CSHARP_PRIVATE_DEPENDENCIES})
_NAMES = {
    "roslyn": "KB Roslyn helper and .NET 8 reference assemblies",
    "node": "Node.js",
    "typescript": "TypeScript compiler",
}
_HEX = re.compile(r"[0-9a-f]{64}")
_COMPONENT = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_SOURCE = re.compile(rf"(?:assets/|https://github\.com/Daniiislo/knowledge-base/releases/download/{_COMPONENT}/)"
                     rf"{_COMPONENT}\.zip", re.ASCII)


@dataclass(frozen=True)
class Requirement:
    profile: str
    packages: tuple[str, ...]


_RULES = (
    Requirement("csharp-roslyn", ("roslyn",)),
    Requirement("jsx-tsx-compiler", ("node", "typescript")),
)
_VUE = Requirement("vue-compiler", ("node", "typescript"))


@dataclass(frozen=True)
class Runtime:
    origin: str
    options: dict[str, str]


@dataclass(frozen=True)
class Selection:
    required: tuple[str, ...]
    available: dict[str, Runtime]
    missing: tuple[str, ...]
    profiles: tuple[tuple[str, dict[str, str]], ...]
    # Installed runtimes that were found but cannot do what this scope needs.
    incompatible: tuple[str, ...] = ()


def _absolute_local(path: Path) -> bool:
    return path.is_absolute() and not str(path).startswith(("//", "\\\\"))


def trusted_local(path: Path, repo: Path) -> bool:
    return (_absolute_local(path) and not path.is_relative_to(repo)
            and path.resolve() == path)


def cache_path(requested: Path | None, repo: Path, plugin: Path) -> Path:
    cache = Path.home() / ".config" / "knowledge-base" / "runtime-cache" if requested is None else requested
    failure = "The runtime cache must be a trusted absolute local directory outside the repository and plugin"
    if not _absolute_local(cache) or ".." in cache.parts:
        raise ValueError(failure)
    # Windows can spell a regular path with an 8.3 alias. Refuse redirects but
    # canonicalize such equivalent local names before the approval fingerprint.
    for part in (cache, *cache.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(failure)
    cache = cache.resolve()
    if (not _absolute_local(cache) or cache.is_relative_to(repo) or cache.is_relative_to(plugin)
            or plugin.is_relative_to(cache) or repo.is_relative_to(cache)
            or cache.exists() and not cache.is_dir()):
        raise ValueError(failure)
    return cache


def _inside(path: Path, root: Path, *, directory: bool = False) -> bool:
    # Reject reparse points rather than letting a trusted location redirect to project files.
    return path.is_relative_to(root) and path.resolve() == path and (path.is_dir() if directory else path.is_file())


def system_program_files() -> Path:
    # Select only the host's fixed Program Files directory, not the target's PATH.
    from ctypes import create_unicode_buffer, windll

    value = create_unicode_buffer(260)
    # CSIDL_PROGRAM_FILES (64-bit Python on this supported host).
    if windll.shell32.SHGetFolderPathW(None, 0x26, None, 0, value) != 0:
        raise ValueError("Could not identify the trusted Windows Program Files directory")
    return Path(value.value).resolve(strict=True)


def _strict_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate runtime catalog field")
        result[key] = value
    return result


def load_catalog(plugin: Path) -> dict[str, Package]:
    path = plugin / "runtime/catalog.json"
    if not os.path.lexists(path):
        return {}
    if not _inside(path, plugin):
        raise ValueError("Runtime catalog must be a regular installed plugin file")
    try:
        with path.open("rb") as handle:
            raw = handle.read(_CATALOG_LIMIT + 1)
        if len(raw) > _CATALOG_LIMIT:
            raise ValueError("Runtime catalog too large")
        document = json.loads(raw, object_pairs_hook=_strict_json)
        if (not isinstance(document, dict) or document.keys() != {"schema", "packages"}
                or type(document["schema"]) is not int or document["schema"] != 1
                or not isinstance(document["packages"], list) or len(document["packages"]) > len(_NAMES)):
            raise ValueError("Unsupported runtime catalog schema")
        catalog = {}
        for row in document["packages"]:
            caps = row.get("capabilities", [])
            if (not isinstance(row, dict) or row.keys() - {"capabilities"}
                    != {"id", "version", "source", "sha256", "size", "files"}
                    or not isinstance(caps, list) or len(set(caps)) != len(caps)
                    or any(not isinstance(item, str) or item not in _CAPABILITIES for item in caps)):
                raise ValueError("Runtime package fields are invalid")
            identifier, version, source, checksum, size, files = (
                row[key] for key in ("id", "version", "source", "sha256", "size", "files")
            )
            if (not isinstance(identifier, str) or identifier not in _NAMES or identifier in catalog
                    or not isinstance(version, str) or re.fullmatch(_COMPONENT, version, re.ASCII) is None
                    or len(version) > 64 or ".." in version
                    or not isinstance(source, str) or len(source) > 384 or _SOURCE.fullmatch(source) is None
                    or not isinstance(checksum, str) or _HEX.fullmatch(checksum) is None
                    or type(size) is not int or not 0 < size <= 128 * 1024 * 1024
                    or not isinstance(files, dict) or not 0 < len(files) <= 4096
                    or not all(isinstance(digest, str) and _HEX.fullmatch(digest) for digest in files.values())):
                raise ValueError("Runtime package manifest is invalid")
            catalog[identifier] = Package(identifier, version, source, checksum, size, files,
                                          tuple(row.get("capabilities", ())))
        return catalog
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError("The installed runtime catalog is invalid") from exc


def offerable(plugin: Path, package: Package, *, csharp_projects: bool = False,
              csharp_support: bool = False, csharp_private_deps: bool = False) -> bool:
    # Do not offer a download that is already known not to support this scope.
    if csharp_projects and package.id == "roslyn" and CSHARP_PROJECTS not in package.capabilities:
        return False
    if csharp_support and package.id == "roslyn" and CSHARP_COMPILATION_SUPPORT not in package.capabilities:
        return False
    if csharp_private_deps and package.id == "roslyn" and CSHARP_PRIVATE_DEPENDENCIES not in package.capabilities:
        return False
    # A local offline package can be checked without networking or touching the cache.
    return not package.source.startswith("assets/") or _inside(plugin / "runtime" / package.source, plugin / "runtime")


def public_package(package: Package) -> dict:
    return {"id": package.id, "name": _NAMES[package.id], "version": package.version,
            "size": package.size, "source": package.source, "sha256": package.sha256}


def _roslyn_options(directory: Path) -> dict[str, str] | None:
    helper = directory / "RoslynHelper.exe"
    refs = directory / "refs/net8.0"
    if _inside(helper, directory) and _inside(refs, directory, directory=True):
        return {"helper": str(helper), "references": str(refs)}
    return None


def _configured_roslyn(repo: Path, profile) -> dict[str, str] | None:
    # Reuse the compiler profile's strict config reader, but never consult a project config.
    from tools.source_map.adapters.dotnet.csharp import profile as roslyn

    config = roslyn._user_config_path()
    if not trusted_local(config, repo) or not config.is_file():
        return None
    try:
        options = roslyn._read_config(config)
        if not all(trusted_local(Path(value), repo) for value in options.values()):
            return None
        profile.explicit(options)
        return options
    except (OSError, ValueError):
        return None


def _node_options(file: Path, root: Path) -> dict[str, str] | None:
    if not _inside(file, root):
        return None
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    try:
        proc = subprocess.run(
            [str(file), "-p", "process.arch + ':' + process.versions.node"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=root, env=env, timeout=5, check=True,
        )
        result = re.fullmatch(rb"x64:([0-9]{1,3})\.[0-9]+\.[0-9]+\s*", proc.stdout)
    except (OSError, subprocess.SubprocessError):
        return None
    return {"node": str(file)} if result is not None and int(result[1]) >= 20 else None


def _typescript_options(path: Path, root: Path) -> dict[str, str] | None:
    return {"compiler": str(path)} if _inside(path, root) else None


# Bundle paths and probes are explicit per capability; unknown tools cannot inherit another tool's layout.
_BUNDLE_PROBES = {
    "roslyn": ("roslyn", lambda root: _roslyn_options(root), lambda root: _roslyn_options(root)),
    "node": ("jsx-compiler", lambda root: _node_options(root / "node.exe", root),
             lambda root: _node_options(root / "node.exe", root)),
    "typescript": ("jsx-compiler", lambda root: _typescript_options(root / "typescript/lib/typescript.js", root),
                   lambda root: _typescript_options(root / "lib/typescript.js", root)),
}


def _discover(identifier: str, plugin: Path, repo: Path, cache: Path, catalog: Mapping[str, Package],
              profiles, program: Path, usable) -> Runtime | None:
    """Return the first installed runtime for which `usable` holds."""
    folder, inspect_preview, inspect_cache = _BUNDLE_PROBES[identifier]
    if (options := inspect_preview(plugin / "preview" / folder)) and usable(options):
        return Runtime("bundled", options)
    if identifier == "roslyn":
        if (options := _configured_roslyn(repo, profiles["csharp-roslyn"])) and usable(options):
            return Runtime("configured", options)
    if identifier == "node":
        system_node = program / "nodejs/node.exe"
        if trusted_local(system_node, repo) and (options := _node_options(system_node, program)):
            return Runtime("system", options)
    package = catalog.get(identifier)
    deployed = None if package is None else installed_package(cache, package)
    if deployed is not None and (options := inspect_cache(deployed)) and usable(options):
        return Runtime("cache", options)
    return None


def select_runtimes(paths: list[str], plugin: Path, repo: Path, cache: Path, catalog: Mapping[str, Package],
                    profiles, program: Path, vue_major: str | None, csharp_projects: bool = False,
                    csharp_support: bool = False, csharp_private_deps: bool = False) -> Selection:
    suffixes = {Path(path).suffix.lower() for path in paths}
    rules = [rule for rule in _RULES if suffixes.intersection(profiles[rule.profile].suffixes)]
    # Vue remains a separately prebundled preview. Do not auto-select a compiler major.
    vue_entries = {
        "2": plugin / "preview/vue-2/node_modules/vue-template-compiler/index.js",
        "3": plugin / "preview/vue-3/node_modules/@vue/compiler-sfc/dist/compiler-sfc.cjs.js",
    }
    if ".vue" in suffixes:
        if vue_major is None and any(_inside(entry, plugin) for entry in vue_entries.values()):
            raise ValueError("Select the project's Vue major explicitly with --vue-major 2 or 3")
        if vue_major is not None:
            if not _inside(vue_entries[vue_major], plugin):
                raise ValueError(f"Install the separate Knowledge Base Vue {vue_major} preview for this scope")
            rules.append(_VUE)

    required = tuple(dict.fromkeys(identifier for rule in rules for identifier in rule.packages))
    available, incompatible = {}, set()

    def usable(options: dict[str, str]) -> bool:
        # Find an outdated helper now, before anyone approves a plan that it cannot carry out.
        if (not csharp_projects and not csharp_support and not csharp_private_deps) or "helper" not in options:
            return True
        from tools.source_map.adapters.dotnet.csharp.roslyn import (
            accepts_compilation_support, accepts_private_dependencies, accepts_project_context,
        )

        if (accepts_project_context(options)
                and (not csharp_support or accepts_compilation_support(options))
                and (not csharp_private_deps or accepts_private_dependencies(options))):
            return True
        incompatible.add("roslyn")
        return False

    for name in required:
        runtime = _discover(name, plugin, repo, cache, catalog, profiles, program, usable)
        if runtime is not None:
            available[name] = runtime
    missing = tuple(name for name in required if name not in available)
    if missing:
        return Selection(required, available, missing, (), tuple(sorted(incompatible)))

    configured = []
    for rule in rules:
        options = {key: value for name in rule.packages for key, value in available[name].options.items()}
        if rule == _VUE:
            options["typescript"] = options.pop("compiler")
            options.update(vue=str(vue_entries[vue_major]), version=vue_major)
        configured.append((rule.profile, options))
    return Selection(required, available, missing, tuple(configured))
