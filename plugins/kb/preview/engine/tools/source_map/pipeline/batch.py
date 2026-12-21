"""Read approved batch sources and validate returned language-neutral facts."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from tools.source_map.models import BatchFileFacts, CallTarget, Diagnostic, FileFacts, ModuleReference


@dataclass(frozen=True)
class BatchAdapter:
    language: str
    suffixes: frozenset[str]
    extract: Callable[[Mapping[str, bytes]], dict[str, BatchFileFacts]]
    max_source_bytes: int = 2 * 1024 * 1024
    max_batch_bytes: int = 32 * 1024 * 1024
    output_languages: frozenset[str] | None = None


def _index(value: int, count: int) -> bool:
    return type(value) is int and 0 <= value < count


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
        local_indexes += [index for owner, member, _ in facts.relationships for index in (owner, member)]
        local_indexes += [index for _, _, indexes in facts.namespace_memberships for index in indexes]
        if any(not _index(index, count) for index in local_indexes):
            raise ValueError("Batch adapter returned an invalid local declaration index")
        for target, reason in zip(record.targets, record.reasons, strict=True):
            if target is None:
                if not isinstance(reason, str) or not reason or not reason.isascii() or not reason.replace("_", "").isalnum():
                    raise ValueError("Batch adapter returned an invalid unresolved reason")
                continue
            if reason is not None or not isinstance(target, CallTarget):
                raise ValueError("Batch adapter returned an invalid resolved outcome")
            if target.target_evidence not in {None, "declaration_only"}:
                raise ValueError("Batch adapter returned invalid target evidence")
            if target.path not in records:
                raise ValueError("Batch adapter returned a target outside its approved inputs")
            if not _index(target.declaration_index, len(records[target.path].facts.declarations)):
                raise ValueError("Batch adapter returned an invalid target declaration index")


def prepare_batches(root: Path, paths: list[str], adapters: tuple[BatchAdapter, ...]) -> dict[str, BatchFileFacts | str]:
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
    for adapter, inputs in zip(adapters, sources, strict=True):
        if not inputs:
            continue
        records = adapter.extract(MappingProxyType(inputs))
        if not isinstance(records, dict) or records.keys() != inputs.keys():
            raise ValueError("Batch adapter must return exactly the approved input paths")
        _validate(adapter, records)
        results.update(records)
    return results
