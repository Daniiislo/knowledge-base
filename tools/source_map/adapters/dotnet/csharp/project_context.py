"""Load explicitly reviewed Roslyn context without evaluating MSBuild."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re

from .roslyn import _context_values, _relative


_MAX_BYTES = 2 * 1024 * 1024
_ASSEMBLY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", re.ASCII)
_FIELDS = {"name", "paths", "dependencies", "references", "defines", "global_usings", "friends", "linked_paths"}


@dataclass(frozen=True)
class ProjectContext:
    path: Path | None
    digest: str
    projects: tuple[dict, ...]


def _pairs(items):
    data = {}
    for key, value in items:
        if key in data:
            raise ValueError("Duplicate C# context field")
        data[key] = value
    return data


def _strings(row, key, limit, *, required=False):
    value = row.get(key, None)
    if value is None and key not in row and not required:
        return None
    if (not isinstance(value, list) or len(value) > limit or
            any(not isinstance(item, str) or not item for item in value) or
            len(set(value)) != len(value)):
        raise ValueError(f"Invalid C# context list: {key}")
    return value


def _local(path: Path) -> bool:
    return path.is_absolute() and not str(path).startswith(("\\\\", "//"))


def _approved_ref(raw: str, repo: Path, roots: tuple[Path, ...]) -> str:
    path = Path(raw)
    if (not _local(path) or path.suffix.lower() != ".dll" or path.is_relative_to(repo)
            or not any(path.is_relative_to(root) for root in roots)
            or path.resolve(strict=True) != path or not path.is_file()):
        raise ValueError("C# context references must be regular DLLs from local framework packs or the user NuGet cache")
    return str(path)


def load_project_context(path: Path, repo: Path) -> ProjectContext:
    """Only the caller-selected manifest and existing metadata are allowed."""
    if (not _local(path) or path.resolve(strict=True) != path or path.is_relative_to(repo)
            or not path.is_file()):
        raise ValueError("C# context must be a regular, absolute local file outside the target repository")
    with path.open("rb") as handle:
        raw = handle.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("C# context manifest exceeds the size limit")
    try:
        data = json.loads(raw, object_pairs_hook=_pairs)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("Invalid C# context JSON") from exc
    if (not isinstance(data, dict) or data.keys() != {"schema", "projects"}
            or type(data["schema"]) is not int or data["schema"] != 1
            or not isinstance(data["projects"], list) or not 1 <= len(data["projects"]) <= 128):
        raise ValueError("Expected a schema-1 C# project context manifest")
    roots = [Path.home() / ".nuget/packages"]
    if program := os.environ.get("ProgramFiles"):
        roots.append(Path(program) / "dotnet/packs")
    roots = tuple(root for root in roots if _local(root) and root.resolve() == root and not root.is_relative_to(repo))

    seen_names = set()
    seen_paths = set()
    for row in data["projects"]:
        if not isinstance(row, dict) or not row.keys() <= _FIELDS:
            raise ValueError("Invalid C# context project")
        name = row.get("name")
        if not isinstance(name, str) or not _ASSEMBLY.fullmatch(name) or name.casefold() in seen_names:
            raise ValueError("Invalid or duplicate C# assembly name")
        seen_names.add(name.casefold())
        paths = _strings(row, "paths", 8192, required=True)
        if any(not _relative(path) or path.casefold() in seen_paths for path in paths):
            raise ValueError("Invalid or duplicate C# source ownership")
        seen_paths.update(path.casefold() for path in paths)
        if len({path.casefold() for path in paths}) != len(paths):
            raise ValueError("Duplicate C# source ownership")
        for key in ("dependencies", "friends"):
            values = _strings(row, key, 128, required=key == "dependencies")
            if values is not None and (any(not _ASSEMBLY.fullmatch(v) for v in values)
                                       or len({v.casefold() for v in values}) != len(values)):
                raise ValueError("Invalid C# assembly relationship")
        for key in ("defines", "global_usings"):
            values = _strings(row, key, 256)
            _context_values(tuple(values) if values is not None else None, dotted=key == "global_usings")
        refs = _strings(row, "references", 512)
        if refs is not None:
            row["references"] = [_approved_ref(ref, repo, roots) for ref in refs]
    owned = {src for row in data["projects"] for src in row["paths"]}
    for row in data["projects"]:
        linked = _strings(row, "linked_paths", 8192)
        if linked is not None and any(src not in owned or src in row["paths"] for src in linked):
            raise ValueError("Linked C# sources must be approved inputs owned by another project")
    return ProjectContext(path, hashlib.sha256(raw).hexdigest(), tuple(data["projects"]))
