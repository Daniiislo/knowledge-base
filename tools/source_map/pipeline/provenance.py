"""Record which bytes, scope, compiler context, and tool version produced a graph."""

import hashlib
from pathlib import Path

from tools.source_map.adapters.catalog import select_adapter
from tools.source_map.identity import json_digest, package_digest
from tools.source_map.pipeline.batch import BatchAdapter, _regular_inside
from tools.source_map.pipeline.revision import checked_out, matches_blob


_PACKAGE = Path(__file__).resolve().parents[1]
_SUPPORT_MAX_FILES = 4096
_SUPPORT_MAX_BYTES = 2 * 1024 * 1024
_SUPPORT_MAX_TOTAL_BYTES = 16 * 1024 * 1024


def hash_support_inputs(root: Path, paths: list[str] | tuple[str, ...], *,
                        max_files: int = _SUPPORT_MAX_FILES,
                        max_source_bytes: int = _SUPPORT_MAX_BYTES,
                        max_total_bytes: int = _SUPPORT_MAX_TOTAL_BYTES) -> dict[str, str]:
    """Hash approved compilation-support files, failing closed on bounds, links, hardlinks, or escapes."""
    if len(paths) > max_files:
        raise ValueError("Compilation-support file count exceeds the limit")
    folded: set[str] = set()
    for relative in paths:
        key = relative.casefold()
        if key in folded:
            raise ValueError("Duplicate compilation-support path under case-insensitive spelling")
        folded.add(key)
    hashes: dict[str, str] = {}
    total_bytes = 0
    for relative in sorted(paths):
        resolved = _regular_inside(root, relative)
        remaining = max_total_bytes - total_bytes
        if remaining < 0:
            raise ValueError("Compilation-support inputs exceed the total byte limit")
        limit = min(max_source_bytes, remaining)
        with resolved.open("rb") as handle:
            data = handle.read(limit + 1)
        if len(data) > max_source_bytes:
            raise ValueError("Compilation-support source exceeds the file size limit")
        if total_bytes + len(data) > max_total_bytes:
            raise ValueError("Compilation-support inputs exceed the total byte limit")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Compilation-support source must be valid UTF-8") from exc
        total_bytes += len(data)
        hashes[relative] = hashlib.sha256(data).hexdigest()
    return hashes


def hash_inputs(root: Path, paths: list[str], batch_suffixes: set[str]) -> dict[str, str | None]:
    """Hash readable inputs. Unsupported, missing, and redirected files stay unopened."""
    hashes: dict[str, str | None] = {}
    for relative in paths:
        path = root / relative
        hashes[relative] = None
        if path.suffix.lower() not in batch_suffixes and select_adapter(path, relative) is None:
            continue
        try:
            resolved = path.resolve(strict=True)
            if resolved == path and resolved.is_file():
                with resolved.open("rb") as handle:
                    hashes[relative] = hashlib.file_digest(handle, "sha256").hexdigest()
        except FileNotFoundError:
            continue
    return hashes


def describe(root: Path, *, allow: tuple[str, ...], exclude: tuple[str, ...], sources: dict[str, str | None],
             adapters: tuple[BatchAdapter, ...],
             support_allow: tuple[str, ...] = (),
             support_hashes: dict[str, str] | None = None) -> dict:
    """Build a clock-free record, so an unchanged input produces identical bytes."""
    revision, blobs = checked_out(root)
    dirty = None if blobs is None else {}
    if blobs is not None:
        for relative, expected in sources.items():
            if expected is None:
                continue
            data = (root / relative).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("Source files changed during the scan; run it again")
            if relative not in blobs or not matches_blob(data, blobs[relative]):
                dirty[relative] = expected
    # Report only the compilers that own at least one file in this scope.
    active = [adapter for adapter in adapters
              if any(value is not None and Path(name).suffix.lower() in adapter.suffixes
                     for name, value in sources.items())]
    context = [{"language": adapter.language, "identity": adapter.identity() if adapter.identity else None}
               for adapter in active]
    # Version 2: `dirty` is null when the comparison was impossible; an empty object now always means clean.
    record = {"schema": 2, "code_revision": revision, "dirty": dirty, "sources": sources,
              "scope": {"allow": sorted(allow), "exclude": sorted(exclude)},
              "context": {"adapters": context, "digest": json_digest(context)},
              "tool": {"name": "source_map", "digest": package_digest(_PACKAGE)}}
    if support_allow or support_hashes:
        # Never expose support file paths in the emitted graph; bind scope and content via digests only.
        hashes = support_hashes or {}
        record["compilation_support"] = {
            "file_count": len(hashes),
            "scope_digest": json_digest(sorted(support_allow)),
            "content_digest": json_digest(hashes),
        }
    return record
