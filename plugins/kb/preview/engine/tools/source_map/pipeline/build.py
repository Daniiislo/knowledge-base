"""Build flow: Git inventory, adapter extraction, graph assembly, and resolution."""

from collections.abc import Iterator
from pathlib import Path

from tools.source_map.adapters.catalog import load_batch_profiles, required_compiler_error
from tools.source_map.models import BatchFileFacts
from tools.source_map.pipeline.assemble import SourceInput, assemble_graph
from tools.source_map.pipeline.batch import BatchAdapter, prepare_batches
from tools.source_map.pipeline.inventory import list_source_paths
from tools.source_map.pipeline.read import UnsupportedSourceError, read_file_facts
from tools.source_map.pipeline.resolve import resolve_graph


def _read_inputs(root: Path, paths: list[str],
                 batch: dict[str, BatchFileFacts | str],
                 selected_suffixes: set[str]) -> Iterator[SourceInput]:
    # Keep missing and redirected files out of the graph while recording the reason.
    for relative in paths:
        path = root / relative
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError:
            yield SourceInput(relative, path.name, "missing", has_file_node=False)
            continue
        if resolved != path or not resolved.is_file():
            yield SourceInput(relative, path.name, "not_regular_path", has_file_node=False)
            continue

        record = batch.get(relative)
        if record is None:
            # A file can become regular after batch collection. Never fall back to another reader.
            if path.suffix.lower() in selected_suffixes:
                yield SourceInput(relative, path.name, "compiler_input_unavailable")
                continue
            error = required_compiler_error(path)
            if error is not None:
                raise ValueError(error)
            try:
                record = read_file_facts(resolved, relative=relative)
            except UnsupportedSourceError:
                record = "unsupported_language"
            except UnicodeDecodeError:
                record = "invalid_source_encoding"
        yield SourceInput(relative, path.name, record)


def build_graph(
    repo_root: Path, *, allow: tuple[str, ...], exclude: tuple[str, ...] = (),
    batch_adapters: tuple[BatchAdapter, ...] | None = None,
) -> dict:
    """Build a source graph from approved working-tree files."""
    root = repo_root.resolve()
    paths = list_source_paths(root, allow=allow, exclude=exclude)
    if batch_adapters is None:
        batch_adapters = load_batch_profiles(None, [], repo_root=root)
    batch = prepare_batches(root, paths, batch_adapters)
    selected_suffixes = {suffix for adapter in batch_adapters for suffix in adapter.suffixes}
    graph, files, compiler_facts = assemble_graph(_read_inputs(root, paths, batch, selected_suffixes))

    # Only resolve after every approved file has contributed its declarations.
    resolve_graph(graph, files, root, context_files=compiler_facts)
    return graph
