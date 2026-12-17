from pathlib import Path

from .engine import parse_root
from .models import Diagnostic, FileFacts
from .registry import ADAPTERS, RawAdapter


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


def read_file_facts(path: Path) -> FileFacts:
    """Read declarations and supported relationships for graph assembly."""
    # Select the adapter before reading, so unsupported assets and markers stay unopened.
    suffix = path.suffix.lower()
    adapter = ADAPTERS.get(suffix)
    if adapter is None:
        raise UnsupportedSourceError(f"Unsupported source extension: {suffix or '(none)'}")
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
