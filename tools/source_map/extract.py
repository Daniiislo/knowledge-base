from pathlib import Path

from .engine import parse_root
from .models import Diagnostic, FileFacts
from .registry import ADAPTERS


class UnsupportedSourceError(ValueError):
    """The file has no registered language reader."""


def _read_utf8_source(path: Path) -> bytes:
    source = path.read_bytes()
    # Validate before parsing so invalid bytes cannot produce clipped identifiers.
    source.decode("utf-8")
    return source


def _parse_file(path: Path):
    # Select the adapter before reading, then parse only once for either entry point.
    suffix = path.suffix.lower()
    adapter = ADAPTERS.get(suffix)
    if adapter is None:
        raise UnsupportedSourceError(f"Unsupported source extension: {suffix or '(none)'}")
    source = _read_utf8_source(path)
    return adapter, parse_root(source, adapter.grammar), source


def read_declarations(path: Path) -> list[tuple[str, str, int]]:
    """Read declarations using the selected adapter and the shared syntax tree."""
    adapter, root, source = _parse_file(path)
    return adapter.extract(root, source).declarations


def read_file_facts(path: Path) -> FileFacts:
    """Read declarations and supported relationships for graph assembly."""
    adapter, root, source = _parse_file(path)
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
