"""Load explicitly reviewed Roslyn context without evaluating MSBuild."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re

from tools.source_map.pipeline.provenance import hash_support_inputs

from .roslyn import _context_values, _relative


_MAX_BYTES = 2 * 1024 * 1024
_ASSEMBLY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", re.ASCII)
_HEX64 = re.compile(r"[0-9a-f]{64}", re.ASCII)
_FIELDS = {
    "name", "paths", "dependencies", "private_dependencies", "references", "defines",
    "global_usings", "friends", "linked_paths", "support_paths", "linked_support_paths",
}


@dataclass(frozen=True)
class ProjectContext:
    path: Path | None
    digest: str
    projects: tuple[dict, ...]
    support_hashes: dict[str, str] | None = None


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


def _checked_ref(raw: str, repo: Path, roots: tuple[Path, ...], references) -> str:
    # The KB cache is not a trusted folder: each file must belong to a reviewed, unchanged package.
    path = Path(raw)
    if references is not None and _local(path) and path.is_relative_to(references.root):
        if path.is_relative_to(repo) or not references.approved(path):
            raise ValueError("A KB-managed C# reference does not match a reviewed package")
        return str(path)
    return _approved_ref(raw, repo, roots)


def load_project_context(path: Path, repo: Path, references=None, *,
                         allowed_support_paths=None) -> ProjectContext:
    """Validate manifest structure first, authorize support paths against Git inventory, then hash support files.

    `references` is the verified KB-managed reference cache, if the caller has one.
    `allowed_support_paths` is the explicitly authorized Git-tracked C# support inventory (empty by default).
    """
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
    if (not isinstance(data, dict) or data.keys() - {"support_hashes"} != {"schema", "projects"}
            or type(data["schema"]) is not int or data["schema"] != 1
            or not isinstance(data["projects"], list) or not 1 <= len(data["projects"]) <= 128):
        raise ValueError("Expected a schema-1 C# project context manifest")
    roots = [Path.home() / ".nuget/packages"]
    if program := os.environ.get("ProgramFiles"):
        roots.append(Path(program) / "dotnet/packs")
    roots = tuple(root for root in roots if _local(root) and root.resolve() == root and not root.is_relative_to(repo))

    # Phase 1: structural & case-folded ownership validation with ZERO repository source reads.
    seen_names = set()
    seen_paths = set()
    seen_support_folded = set()
    all_support: set[str] = set()
    for row in data["projects"]:
        if not isinstance(row, dict) or not row.keys() <= _FIELDS:
            raise ValueError("Invalid C# context project")
        name = row.get("name")
        if not isinstance(name, str) or not _ASSEMBLY.fullmatch(name) or name.casefold() in seen_names:
            raise ValueError("Invalid or duplicate C# assembly name")
        seen_names.add(name.casefold())
        paths = _strings(row, "paths", 8192, required=True)
        if any(not _relative(src) or src.casefold() in seen_paths for src in paths):
            raise ValueError("Invalid or duplicate C# source ownership")
        seen_paths.update(src.casefold() for src in paths)
        if len({src.casefold() for src in paths}) != len(paths):
            raise ValueError("Duplicate C# source ownership")
        support = _strings(row, "support_paths", 8192)
        if support is not None:
            if any(not _relative(src) or src.casefold() in seen_support_folded for src in support):
                raise ValueError("Invalid or duplicate C# compilation-support ownership")
            seen_support_folded.update(src.casefold() for src in support)
            if len({src.casefold() for src in support}) != len(support):
                raise ValueError("Duplicate C# compilation-support ownership")
            all_support.update(support)
        if not paths and not support and not row.get("linked_paths") and not row.get("linked_support_paths"):
            raise ValueError("Invalid C# context project")
        dep_folded: set[str] = set()
        for key in ("dependencies", "private_dependencies", "friends"):
            values = _strings(row, key, 128, required=key == "dependencies")
            if values is not None and (any(not _ASSEMBLY.fullmatch(v) for v in values)
                                       or len({v.casefold() for v in values}) != len(values)):
                raise ValueError("Invalid C# assembly relationship")
            if key in ("dependencies", "private_dependencies") and values is not None:
                if any(v.casefold() in dep_folded for v in values):
                    raise ValueError("Invalid C# assembly relationship")
                dep_folded.update(v.casefold() for v in values)
        for key in ("defines", "global_usings"):
            values = _strings(row, key, 256)
            _context_values(tuple(values) if values is not None else None, dotted=key == "global_usings")
        refs = _strings(row, "references", 1024)
        if refs is not None:
            row["references"] = [_checked_ref(ref, repo, roots, references) for ref in refs]
    owned = {src for row in data["projects"] for src in row["paths"]}
    owned_folded = {src.casefold() for src in owned}
    if any(src.casefold() in owned_folded for src in all_support):
        raise ValueError("Compilation-support C# paths must be disjoint from emitted paths")
    for row in data["projects"]:
        linked = _strings(row, "linked_paths", 8192)
        if linked is not None and any(src not in owned or src in row["paths"] for src in linked):
            raise ValueError("Linked C# sources must be approved inputs owned by another project")
        linked_sup = _strings(row, "linked_support_paths", 8192)
        if linked_sup is not None and any(src not in all_support or src in row.get("support_paths", ())
                                          for src in linked_sup):
            raise ValueError("Linked C# compilation-support sources must be approved support inputs owned by another project")

    declared_hashes = data.get("support_hashes")
    if declared_hashes is not None:
        if (not isinstance(declared_hashes, dict) or declared_hashes.keys() != all_support
                or any(not isinstance(v, str) or not _HEX64.fullmatch(v) for v in declared_hashes.values())):
            raise ValueError("Invalid C# compilation-support hashes")

    # Phase 2: authorize manifest support paths as a validated subset of the approved Git-tracked
    # support inventory BEFORE opening or hashing any file (empty approval rejects any support uniformly).
    approved_support = set() if allowed_support_paths is None else set(allowed_support_paths)
    if not all_support <= approved_support:
        raise ValueError("C# context support ownership does not match the approved compilation-support scope")

    # Phase 3: read and hash only authorized support files, and bind their bytes into ProjectContext.digest.
    manifest_digest = hashlib.sha256(raw).hexdigest()
    support_hashes = None
    if all_support:
        actual_hashes = hash_support_inputs(repo.resolve(), sorted(all_support))
        if declared_hashes is not None and actual_hashes != declared_hashes:
            raise ValueError("Compilation-support files changed relative to the reviewed manifest hash")
        support_hashes = actual_hashes
        digest_payload = json.dumps(
            {"manifest_sha256": manifest_digest, "support_hashes": dict(sorted(actual_hashes.items()))},
            sort_keys=True, separators=(",", ":"),
        ).encode("ascii")
        digest = hashlib.sha256(digest_payload).hexdigest()
    else:
        digest = manifest_digest
    return ProjectContext(path, digest, tuple(data["projects"]), support_hashes)
