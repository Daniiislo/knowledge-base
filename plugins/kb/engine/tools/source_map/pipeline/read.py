from pathlib import Path

from tools.source_map.adapters.tree_sitter import parse_root
from tools.source_map.models import Diagnostic, FileFacts
from tools.source_map.adapters.catalog import RawAdapter, select_adapter


class UnsupportedSourceError(ValueError):
    """The file has no registered language reader."""


def _read_utf8_source(path: Path) -> bytes:
    source = path.read_bytes()
    # Validate before parsing so invalid bytes cannot produce clipped identifiers.
    source.decode("utf-8")
    return source


def read_declarations(path: Path) -> list[tuple[str, str, int]]:
    """Read declarations using the selected format reader."""
    return read_file_facts(path).declarations


def read_file_facts(path: Path, *, relative: str | None = None) -> FileFacts:
    """Read declarations and supported relationships for graph assembly."""
    # Select the adapter before reading, so unsupported assets and markers stay unopened.
    suffix = path.suffix.lower()
    adapter = select_adapter(path, relative)
    if adapter is None:
        raise UnsupportedSourceError(f"Unsupported source extension: {suffix or '(none)'}")
    if isinstance(adapter, RawAdapter) and adapter.max_bytes is not None:
        with path.open("rb") as handle:
            source = handle.read(adapter.max_bytes + 1)
        if len(source) > adapter.max_bytes:
            return FileFacts(adapter.language, [], diagnostics=[Diagnostic("source_too_large", 1, 1)])
        source.decode("utf-8")
    else:
        source = _read_utf8_source(path)
    if isinstance(adapter, RawAdapter):
        return adapter.extract(source)
    root = parse_root(source, adapter.grammar)
    facts = adapter.extract(root, source)
    if root.has_error:
        # Walk only recovery branches; report the outermost error rather than its artifacts.
        pending = [root]
        while pending:
            node = pending.pop()
            if node.is_error or node.is_missing:
                facts.diagnostics.append(
                    Diagnostic("syntax_error", node.start_point.row + 1, node.start_point.column + 1)
                )
            elif node.has_error:
                pending.extend(reversed(node.children))
    facts.diagnostics.sort(key=lambda entry: (entry.line, entry.byte_column, entry.reason))
    return facts
