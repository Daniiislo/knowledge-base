from dataclasses import dataclass
from importlib import import_module
from threading import local

from tree_sitter import Language, Node, Parser


@dataclass(frozen=True)
class Grammar:
    module: str
    factory: str = "language"


_parser_state = local()


def parse_root(source: bytes, grammar: Grammar) -> Node:
    """Parse with the selected grammar and return the syntax tree's root node."""
    parsers = getattr(_parser_state, "parsers", None)
    if parsers is None:
        parsers = _parser_state.parsers = {}

    # Reuse parsers within one thread; do not share a mutable parser across threads.
    parser = parsers.get(grammar)
    if parser is None:
        grammar_factory = getattr(import_module(grammar.module), grammar.factory)
        parser = parsers[grammar] = Parser(Language(grammar_factory()))

    return parser.parse(source).root_node


def iter_declaration_names(root: Node, kinds: dict[str, str]):
    """Yield the normalized kind and exact name node in source order."""
    pending = [root]
    while pending:
        node = pending.pop()
        kind = kinds.get(node.type)
        if kind is not None:
            name = node.child_by_field_name("name")
            if name is not None and not name.is_missing:
                yield kind, name
        # The stack pops the last item first; reverse children to visit them in source order.
        pending.extend(reversed(node.named_children))


def collect_declarations(
    root: Node, source: bytes, kinds: dict[str, str]
) -> list[tuple[str, str, int]]:
    """Walk named nodes in source order and normalize declaration records."""
    return [
        (kind, source[name.start_byte:name.end_byte].decode("utf-8"), name.start_point.row + 1)
        for kind, name in iter_declaration_names(root, kinds)
    ]
