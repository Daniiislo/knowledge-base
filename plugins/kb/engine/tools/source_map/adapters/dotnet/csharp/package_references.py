"""Describe and verify compile-only NuGet references without running NuGet or MSBuild.

This module never uses the network and never writes a file. Setup downloads an approved
archive; this module decides which archive is needed and whether a cached copy can be used.
"""

import base64
import binascii
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile


REGISTRY = "https://api.nuget.org/v3-flatcontainer"
ARCHIVE = "package.nupkg"
_CATALOG_BYTES = 1024 * 1024
_ARCHIVE_BYTES = 64 * 1024 * 1024
_ASSET_BYTES = 64 * 1024 * 1024
_NUSPEC_BYTES = 512 * 1024
_ID = re.compile(r"[a-z0-9_](?:[a-z0-9_.-]{0,98}[a-z0-9_])?", re.ASCII)
_VERSION = re.compile(r"\[?(\d{1,9})\.(\d{1,9})(?:\.(\d{1,9}))?(?:\.(\d{1,9}))?"
                      r"(-[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)?\]?", re.ASCII)
_ASSET = re.compile(r"(?:ref|lib)/[a-z0-9.]{3,40}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}\.dll", re.ASCII)
_MODERN = re.compile(r"net([5-9]|[1-9]\d)\.0", re.ASCII)
_OLDER = re.compile(r"(netcoreapp|netstandard)(\d)\.(\d)", re.ASCII)


def package_id(value: str) -> str | None:
    """Return the registry's lowercase ID, or None for text that cannot be a package ID."""
    value = value.strip().lower()
    return value if _ID.fullmatch(value) and ".." not in value else None


def exact_version(value: str) -> str | None:
    """Normalize one literal version. A range, a wildcard or a property is not exact."""
    value = value.strip()
    match = _VERSION.fullmatch(value)
    if match is None or value.startswith("[") != value.endswith("]"):
        return None
    major, minor, patch, revision, label = match.groups()
    numbers = [major, minor, patch or "0", *([revision] if revision and int(revision) else [])]
    return ".".join(str(int(number)) for number in numbers) + (label or "").lower()


def parse_semver(value: str) -> tuple[tuple[int, int, int, int], bool, tuple[tuple[int, int | str], ...]] | None:
    """Parse one literal NuGet version for SemVer ordering (stable sorts after prerelease)."""
    text = value.strip()
    if not text or text.startswith("[") or text.endswith("]"):
        return None
    match = _VERSION.fullmatch(text)
    if match is None:
        return None
    major, minor, patch, revision, label = match.groups()
    numeric = (int(major), int(minor), int(patch or 0), int(revision or 0))
    if not label:
        return numeric, True, ()
    parts = tuple((0, int(part)) if part.isdigit() else (1, part.lower()) for part in label[1:].split("."))
    return numeric, False, parts


def parse_version_range(spec: str):
    """Parse a literal NuGet version range without wildcards or properties."""
    text = spec.strip()
    if not text or "*" in text or "$" in text:
        return None
    if text[0] not in "[(" and text[-1] not in "])":
        if "," in text:
            return None
        lower = parse_semver(text)
        return None if lower is None else (lower, True, None, False, not lower[1])
    if len(text) < 3 or text[0] not in "[(" or text[-1] not in "])":
        return None
    min_inc, max_inc = text[0] == "[", text[-1] == "]"
    body = text[1:-1]
    if "," not in body:
        if not (min_inc and max_inc):
            return None
        exact = parse_semver(body)
        return None if exact is None else (exact, True, exact, True, not exact[1])
    parts = body.split(",")
    if len(parts) != 2:
        return None
    left, right = parts[0].strip(), parts[1].strip()
    if not left and not right:
        return None
    lower = parse_semver(left) if left else None
    upper = parse_semver(right) if right else None
    if (left and lower is None) or (right and upper is None):
        return None
    if lower is not None and upper is not None:
        if lower > upper or (lower == upper and not (min_inc and max_inc)):
            return None
    allow_pre = any(bound is not None and not bound[1] for bound in (lower, upper))
    return lower, min_inc, upper, max_inc, allow_pre


def version_satisfies(version: str, spec: str) -> bool:
    """Return True iff `version` strictly satisfies NuGet range `spec`."""
    parsed = parse_semver(version)
    bounds = parse_version_range(spec)
    if parsed is None or bounds is None:
        return False
    lower, min_inc, upper, max_inc, allow_pre = bounds
    if not parsed[1] and not allow_pre:
        return False
    if lower is not None and (parsed < lower if min_inc else parsed <= lower):
        return False
    if upper is not None and (parsed > upper if max_inc else parsed >= upper):
        return False
    return True


def _rank(folder: str, tfm: str) -> tuple[int, int, int] | None:
    """Order the frameworks that a modern .NET project can consume; the largest is the nearest."""
    folder = folder.lower().lstrip(".")
    if match := _MODERN.fullmatch(folder):
        major = int(match[1])
        return (2, major, 0) if major <= int(_MODERN.fullmatch(tfm)[1]) else None
    if match := _OLDER.fullmatch(folder):
        return (match[1] == "netcoreapp", int(match[2]), int(match[3]))
    return None


def compile_assets(names, tfm: str) -> tuple[str, ...] | None:
    """Pick the compile assemblies NuGet would use. None means that no asset fits this framework."""
    found = False
    for kind in ("ref", "lib"):
        groups: dict[str, list[str]] = {}
        for name in names:
            parts = name.split("/")
            if len(parts) == 3 and parts[0].lower() == kind:
                groups.setdefault(parts[1], []).append(name)
                found = found or name.lower().endswith(".dll")
        ranked = [(rank, folder) for folder in groups if (rank := _rank(folder, tfm)) is not None]
        if ranked:
            # An empty group contains only `_._` and means that nothing has to be referenced.
            return tuple(sorted(name for name in groups[max(ranked)[1]] if name.lower().endswith(".dll")))
    return None if found else ()


def _nuspec_root(nuspec: bytes) -> ET.Element:
    text = nuspec.decode("utf-8-sig") if len(nuspec) <= _NUSPEC_BYTES else None
    if text is None or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("Unsupported package metadata")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("Unsupported package metadata") from exc
    for element in root.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]
    return root


def _group_items(parent: ET.Element | None, item_tag: str, tfm: str) -> list[ET.Element]:
    if parent is None:
        return []
    rows = parent.findall(item_tag)
    if groups := parent.findall("group"):
        # A group without a framework applies only when no named group fits.
        ranked = [(_rank(target, tfm) if (target := group.get("targetFramework")) else (-1, 0, 0), index)
                  for index, group in enumerate(groups)]
        usable = [entry for entry in ranked if entry[0] is not None]
        rows = groups[max(usable)[1]].findall(item_tag) if usable else []
    return rows


def declared_dependency_specs(nuspec: bytes, tfm: str) -> tuple[tuple[str, str], ...]:
    """Read compile-time package dependencies and their raw NuGet version specs for one framework."""
    root = _nuspec_root(nuspec)
    rows = _group_items(root.find("metadata/dependencies"), "dependency", tfm)
    specs: dict[str, str] = {}
    for row in rows:
        excluded = {part.strip().lower() for part in row.get("exclude", "").split(",")}
        included = {part.strip().lower() for part in row.get("include", "all").split(",")}
        if excluded & {"all", "compile"} or not included & {"all", "compile"}:
            continue
        name = package_id(row.get("id", ""))
        if name is None:
            raise ValueError("Unsupported package metadata")
        version = (row.get("version") or "").strip()
        if name in specs and specs[name] != version:
            raise ValueError("Conflicting duplicate dependency in package metadata")
        specs[name] = version
    return tuple(sorted(specs.items()))


def declared_dependencies(nuspec: bytes, tfm: str) -> tuple[str, ...]:
    """Read which packages this package needs at compile time for one framework."""
    return tuple(name for name, _ in declared_dependency_specs(nuspec, tfm))


def declared_framework_references(nuspec: bytes, tfm: str) -> tuple[str, ...]:
    """Read which shared frameworks this package declares for one target framework."""
    root = _nuspec_root(nuspec)
    rows = _group_items(root.find("metadata/frameworkReferences"), "frameworkReference", tfm)
    names = set()
    for row in rows:
        name = (row.get("name") or "").strip()
        if not name:
            raise ValueError("Unsupported package metadata")
        names.add(name)
    return tuple(sorted(names))


@dataclass(frozen=True)
class Pin:
    """A reviewed archive: its identity, its registry hash, and the only files KB may use from it."""
    id: str
    version: str
    sha512: str
    size: int
    assets: tuple[str, ...]
    metapackage: bool = False

    @property
    def filename(self) -> str:
        return f"{self.id}.{self.version}.nupkg"

    @property
    def url(self) -> str:
        # Built from validated parts, so a catalog cannot name another host.
        return f"{REGISTRY}/{self.id}/{self.version}/{self.filename}"

    @property
    def folder(self) -> str:
        return f"{self.id}/{self.version}-{base64.b64decode(self.sha512).hex()[:32]}"


@dataclass(frozen=True)
class Located:
    """Usable local compile files, every asset name of the package, and its dependency metadata."""
    files: dict[str, Path]
    names: tuple[str, ...]
    nuspec: bytes | None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate reference catalog field")
        result[key] = value
    return result


def _pin(row) -> Pin:
    if not isinstance(row, dict) or row.keys() - {"metapackage"} != {"id", "version", "sha512", "size", "assets"}:
        raise ValueError("Reference catalog fields are invalid")
    name, version, checksum, size, assets = (row[key] for key in ("id", "version", "sha512", "size", "assets"))
    meta = row.get("metapackage", False)
    if type(meta) is not bool:
        raise ValueError("Reference catalog entry is invalid")
    valid_assets = (isinstance(assets, list) and len(assets) == 0) if meta else (
        isinstance(assets, list) and 0 < len(assets) <= 64
    )
    if (not isinstance(name, str) or package_id(name) != name or not isinstance(version, str)
            or exact_version(version) != version or type(size) is not int or not 0 < size <= _ARCHIVE_BYTES
            or not isinstance(checksum, str) or not valid_assets
            or any(not isinstance(item, str) or not _ASSET.fullmatch(item) or ".." in item for item in assets)
            or len({item.casefold() for item in assets}) != len(assets)):
        raise ValueError("Reference catalog entry is invalid")
    try:
        if len(base64.b64decode(checksum, validate=True)) != 64:
            raise ValueError("Reference catalog hash is invalid")
    except binascii.Error as exc:
        raise ValueError("Reference catalog hash is invalid") from exc
    return Pin(name, version, checksum, size, tuple(sorted(assets)), meta)


def load_pins(path: Path) -> dict[tuple[str, str], Pin]:
    """Load the plugin's reviewed reference catalog. A plugin without one offers no download."""
    if not path.exists():
        return {}
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("The reference catalog must be a regular installed plugin file")
    with path.open("rb") as handle:
        raw = handle.read(_CATALOG_BYTES + 1)
    try:
        if len(raw) > _CATALOG_BYTES:
            raise ValueError("Reference catalog too large")
        document = json.loads(raw, object_pairs_hook=_unique)
        if (not isinstance(document, dict) or document.keys() != {"schema", "packages"}
                or type(document["schema"]) is not int or document["schema"] != 1
                or not isinstance(document["packages"], list) or len(document["packages"]) > 1024):
            raise ValueError("Unsupported reference catalog schema")
        pins = [_pin(row) for row in document["packages"]]
        result = {(pin.id, pin.version): pin for pin in pins}
        if len(result) != len(pins):
            raise ValueError("Duplicate reference catalog entry")
        return result
    except (ValueError, RecursionError) as exc:
        raise ValueError("The installed reference catalog is invalid") from exc


def _asset_names(names) -> tuple[str, ...]:
    return tuple(sorted(name for name in names if name.lower().startswith(("ref/", "lib/"))))


def archive_members(body: bytes, pin: Pin) -> tuple[dict[str, bytes], tuple[str, ...], bytes]:
    """Return the pinned compile files, all asset names, and the metadata of an archive that matches the pin."""
    if len(body) != pin.size or hashlib.sha512(body).digest() != base64.b64decode(pin.sha512):
        raise ValueError("Package archive does not match its approved size and hash")
    try:
        with ZipFile(BytesIO(body)) as archive:
            entries = {}
            for entry in archive.infolist():
                if entry.filename.casefold() in entries:
                    raise ValueError("Package archive has ambiguous member names")
                entries[entry.filename.casefold()] = entry
            manifests = [name for name in entries if name.endswith(".nuspec") and "/" not in name]
            if len(manifests) != 1:
                raise ValueError("Package archive has no single metadata file")
            contents = {}
            for name, limit in ((manifests[0], _NUSPEC_BYTES), *((name, _ASSET_BYTES) for name in pin.assets)):
                entry = entries.get(name.casefold())
                if entry is None or entry.file_size > limit or entry.flag_bits & 1:
                    raise ValueError("Package archive does not contain the approved compile files")
                with archive.open(entry) as member:
                    data = member.read(limit + 1)
                if len(data) != entry.file_size:
                    raise ValueError("Package member size is inconsistent")
                contents[name] = data
            names = _asset_names(entry.filename for entry in entries.values())
    except (BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError) as exc:
        raise ValueError("Package archive cannot be read") from exc
    nuspec = contents.pop(manifests[0])
    return contents, names, nuspec


def nuget_package_versions(nuget: Path, name: str) -> tuple[str, ...]:
    """List verified local version folders for one package in the user's NuGet cache."""
    folder = nuget / name
    if not folder.is_dir() or folder.resolve() != folder:
        return ()
    found = []
    for child in folder.iterdir():
        if child.is_dir() and child.resolve() == child and exact_version(child.name) is not None:
            found.append(child.name)
    return tuple(sorted(found))


def nuget_package(nuget: Path, name: str, version: str) -> Located | None:
    """Look up one exact version in the user's NuGet cache, which an earlier restore of their own filled."""
    folder = nuget / name / version
    if not folder.is_dir() or folder.resolve() != folder:
        return None
    files = {path.relative_to(folder).as_posix(): path for kind in ("ref", "lib")
             for path in sorted((folder / kind).glob("*/*"))}
    manifest = folder / f"{name}.nuspec"
    nuspec = None
    if manifest.is_file() and manifest.resolve() == manifest and manifest.stat().st_size <= _NUSPEC_BYTES:
        nuspec = manifest.read_bytes()
    return Located({key: path for key, path in files.items() if key.lower().endswith(".dll")}, tuple(files), nuspec)


class ReferenceCache:
    """KB-managed compile references that are trusted only while they match a reviewed pin.

    The cache keeps the approved archive next to its extracted files. Each use hashes the archive and
    compares the files with it, so no editable receipt has to be trusted.
    """

    def __init__(self, root: Path, pins: dict[tuple[str, str], Pin], *, offer: bool = True):
        self.root = root / "references"
        self.pins = pins
        self.offer = offer
        self._checked: dict[Pin, Located | None] = {}

    def destination(self, pin: Pin) -> Path:
        return self.root / pin.folder

    def versions(self, name: str) -> tuple[str, ...]:
        """List all reviewed pin versions for one package ID."""
        return tuple(sorted(version for pin_id, version in self.pins if pin_id == name))

    def locate(self, name: str, version: str) -> Located | None:
        pin = self.pins.get((name, version))
        if pin is None:
            return None
        if pin not in self._checked:
            self._checked[pin] = self._verify(pin)
        return self._checked[pin]

    def _verify(self, pin: Pin) -> Located | None:
        folder = self.destination(pin)
        try:
            if folder.resolve(strict=True) != folder:
                return None
            wanted = {ARCHIVE, *pin.assets}
            found = {path.relative_to(folder).as_posix(): path for path in folder.rglob("*") if not path.is_dir()}
            # A hard link or a redirected folder could change a file after this check.
            if found.keys() != wanted or any(path.resolve() != path or path.lstat().st_nlink != 1
                                             or not stat.S_ISREG(path.lstat().st_mode) for path in found.values()):
                return None
            if found[ARCHIVE].stat().st_size != pin.size:
                return None
            members, names, nuspec = archive_members(found[ARCHIVE].read_bytes(), pin)
            if any(found[name].stat().st_size != len(members[name]) or found[name].read_bytes() != members[name]
                   for name in pin.assets):
                return None
            return Located({name: found[name] for name in pin.assets}, names, nuspec)
        except (OSError, ValueError):
            return None

    def approved(self, path: Path) -> bool:
        """Accept a reference path only when it is a verified file of one reviewed package."""
        return any(located is not None and path in located.files.values()
                   for located in (self.locate(*key) for key in self.pins))
