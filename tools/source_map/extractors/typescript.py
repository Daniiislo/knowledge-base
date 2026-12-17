from tree_sitter import Node

from ..engine import Grammar, collect_declarations, parse_root
from ..models import FileFacts


GRAMMAR = Grammar("tree_sitter_typescript", "language_typescript")


def extract_declarations(source: bytes) -> list[tuple[str, str, int]]:
    """Return class and method names from TypeScript source."""
    return declarations_from_tree(parse_root(source, GRAMMAR), source)


def declarations_from_tree(root: Node, source: bytes) -> list[tuple[str, str, int]]:
    # Normalize TypeScript grammar names to the same graph kinds used for C#.
    declaration_kinds = {
        "class_declaration": "class",
        "method_definition": "method",
    }
    return collect_declarations(root, source, declaration_kinds)


def graph_facts_from_tree(root: Node, source: bytes) -> FileFacts:
    """This adapter supplies declarations only; relationships remain unsupported."""
    return FileFacts(language="typescript", declarations=declarations_from_tree(root, source))
