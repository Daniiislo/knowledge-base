"""Read approved batch sources and validate returned language-neutral facts."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
import re
import stat
from types import MappingProxyType

from tools.source_map.models import (
    BatchFileFacts, CallTarget, DeclarationRelation, Diagnostic, FileFacts, ModuleReference,
)


_METHODS = frozenset({None, "DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"})
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True)
class BatchAdapter:
    language: str
    suffixes: frozenset[str]
    extract: Callable[[Mapping[str, bytes]], dict[str, BatchFileFacts]]
    max_source_bytes: int = 2 * 1024 * 1024
    max_batch_bytes: int = 32 * 1024 * 1024
    output_languages: frozenset[str] | None = None
    # Stable compiler and context identity for provenance; None is recorded as unknown.
    identity: Callable[[], str] | None = None
    # Optional compilation-support-aware extractor; None fails closed if support files are supplied.
    extract_with_support: Callable[[Mapping[str, bytes], Mapping[str, bytes]], dict[str, BatchFileFacts]] | None = None


def _regular_inside(root: Path, relative: str) -> Path:
    """Reject missing paths, symlinks, junctions, hardlinks, and escapes outside the repository root."""
    if not relative or any(ch in relative for ch in ("\\", ":", "\0")):
        raise ValueError("Compilation-support path must be a regular local file inside the repository")
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Compilation-support path must be a regular local file inside the repository")
    current = root
    for part in parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError as exc:
            raise ValueError("Compilation-support path is missing") from exc
        if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0) & _REPARSE):
            raise ValueError("Compilation-support path must be a regular local file inside the repository")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Compilation-support path must be a regular local file without hardlinks")
    resolved = current.resolve(strict=True)
    if resolved != current or not resolved.is_file() or not resolved.is_relative_to(root):
        raise ValueError("Compilation-support path must be a regular local file inside the repository")
    return resolved


def _index(value: int, count: int) -> bool:
    return type(value) is int and 0 <= value < count


def _validate_target(target: CallTarget, records: dict[str, BatchFileFacts]) -> None:
    if target.path not in records:
        raise ValueError("Batch adapter returned a target outside its approved inputs")
    if not _index(target.declaration_index, len(records[target.path].facts.declarations)):
        raise ValueError("Batch adapter returned an invalid target declaration index")


def _validate(adapter: BatchAdapter, records: dict[str, BatchFileFacts]) -> None:
    for record in records.values():
        allowed = adapter.output_languages or {adapter.language}
        if not isinstance(record, BatchFileFacts) or record.facts.language not in allowed:
            raise ValueError("Batch adapter returned invalid file facts")
    for record in records.values():
        facts = record.facts
        count = len(facts.declarations)
        if len(record.targets) != len(facts.call_sites) or len(record.reasons) != len(facts.call_sites):
            raise ValueError("Batch adapter must return one outcome per observed call")
        for ref in record.module_references:
            if not isinstance(ref, ModuleReference) or (ref.target_path is not None and ref.target_path not in records):
                raise ValueError("Batch adapter returned a module reference outside its approved inputs")
        local_indexes = [site.caller_index for site in facts.call_sites if site.caller_index is not None]
        local_indexes += [call.caller_index for call in facts.http_calls or () if call.caller_index is not None]
        local_indexes += [index for owner, member, _ in facts.relationships for index in (owner, member)]
        local_indexes += [index for _, _, indexes in facts.namespace_memberships for index in indexes]
        if any(not _index(index, count) for index in local_indexes):
            raise ValueError("Batch adapter returned an invalid local declaration index")
        for call in facts.http_calls or ():
            known = isinstance(call.base, str) and len(call.base) <= 200 and isinstance(call.address, str) \
                and re.fullmatch(r"/[^?#]{0,1999}", call.address)
            if (call.method not in _METHODS or type(call.conditional) is not bool or type(call.line) is not int
                    or type(call.byte_column) is not int or min(call.line, call.byte_column) < 1
                    or not known and (call.base, call.address) != (None, None)):
                raise ValueError("Batch adapter returned an invalid HTTP request")
        for target, reason in zip(record.targets, record.reasons, strict=True):
            if target is None:
                if not isinstance(reason, str) or not reason or not reason.isascii() or not reason.replace("_", "").isalnum():
                    raise ValueError("Batch adapter returned an invalid unresolved reason")
                continue
            if reason is not None or not isinstance(target, CallTarget):
                raise ValueError("Batch adapter returned an invalid resolved outcome")
            if target.target_evidence not in {None, "declaration_only"}:
                raise ValueError("Batch adapter returned invalid target evidence")
            _validate_target(target, records)
        for entry in record.relations:
            if (not isinstance(entry, DeclarationRelation) or type(entry.line) is not int or entry.line < 1
                    or not isinstance(entry.relation, str) or not entry.relation.isidentifier()
                    or any(not isinstance(end, CallTarget) for end in (entry.source, entry.target))):
                raise ValueError("Batch adapter returned an invalid declaration relation")
            _validate_target(entry.source, records)
            _validate_target(entry.target, records)


def prepare_batches(root: Path, paths: list[str], adapters: tuple[BatchAdapter, ...], *,
                    support_paths: list[str] | tuple[str, ...] = ()) -> dict[str, BatchFileFacts | str]:
    """Read only selected tracked paths; no adapter receives a repository root."""
    if not adapters:
        return {}
    by_suffix = {}
    for adapter_index, adapter in enumerate(adapters):
        for suffix in adapter.suffixes:
            if suffix in by_suffix:
                raise ValueError("Only one batch adapter may claim a source extension")
            by_suffix[suffix] = adapter_index
    sources: list[dict[str, bytes]] = [{} for _ in adapters]
    support_sources: list[dict[str, bytes]] = [{} for _ in adapters]
    sizes = [0] * len(adapters)
    results: dict[str, BatchFileFacts | str] = {}
    # Normal assembly handles missing/symlink diagnostics in the inventory order.
    for relative in paths:
        path = root / relative
        selected = by_suffix.get(path.suffix.lower())
        if selected is None:
            continue
        adapter = adapters[selected]
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError:
            continue
        if resolved != path or not resolved.is_file():
            continue
        with resolved.open("rb") as handle:
            source = handle.read(adapter.max_source_bytes + 1)
        if len(source) > adapter.max_source_bytes:
            results[relative] = BatchFileFacts(FileFacts(adapter.language, [], diagnostics=[
                Diagnostic("source_too_large", 1, 1),
            ]))
            continue
        try:
            source.decode("utf-8")
        except UnicodeDecodeError:
            results[relative] = "invalid_source_encoding"
            continue
        sizes[selected] += len(source)
        if sizes[selected] > adapter.max_batch_bytes:
            raise ValueError(f"Approved {adapter.language} input exceeds the batch size limit")
        sources[selected][relative] = source

    # Support files are strictly compile-only and fail closed on case collisions, links, escapes, or size limits.
    emitted_folded = {p.casefold() for p in paths}
    seen_support_folded: set[str] = set()
    for relative in support_paths:
        folded = relative.casefold()
        if folded in emitted_folded:
            raise ValueError("Compilation-support path collides with an emitted source path")
        if folded in seen_support_folded:
            raise ValueError("Duplicate compilation-support path under case-insensitive spelling")
        seen_support_folded.add(folded)
        selected = by_suffix.get(Path(relative).suffix.lower())
        if selected is None:
            continue
        adapter = adapters[selected]
        resolved = _regular_inside(root, relative)
        with resolved.open("rb") as handle:
            source = handle.read(adapter.max_source_bytes + 1)
        if len(source) > adapter.max_source_bytes:
            raise ValueError(f"Compilation-support {adapter.language} source exceeds the file size limit")
        try:
            source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Compilation-support {adapter.language} source must be valid UTF-8") from exc
        sizes[selected] += len(source)
        if sizes[selected] > adapter.max_batch_bytes:
            raise ValueError(f"Approved {adapter.language} input exceeds the batch size limit")
        support_sources[selected][relative] = source

    for adapter, inputs, supports in zip(adapters, sources, support_sources, strict=True):
        if not inputs:
            continue
        if supports:
            if adapter.extract_with_support is None:
                raise ValueError(f"{adapter.language} adapter does not accept compilation-support inputs")
            records = adapter.extract_with_support(MappingProxyType(inputs), MappingProxyType(supports))
        else:
            records = adapter.extract(MappingProxyType(inputs))
        if not isinstance(records, dict) or records.keys() != inputs.keys():
            raise ValueError("Batch adapter must return exactly the approved input paths")
        _validate(adapter, records)
        results.update(records)
    return results
