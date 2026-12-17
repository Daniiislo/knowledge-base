"""Explicit adapter registration and ordered per-language resolution."""

from collections.abc import Callable
from dataclasses import dataclass

from tree_sitter import Node

from .engine import Grammar
from .extractors import csharp, typescript
from .models import FileFacts, ResolvedFile
from .resolvers.csharp import resolve_files as resolve_csharp
from .resolvers.typescript import resolve_files as resolve_typescript


@dataclass(frozen=True)
class LanguageAdapter:
    language: str
    grammar: Grammar
    extract: Callable[[Node, bytes], FileFacts]
    resolve: Callable[[dict, list[ResolvedFile]], list[dict]] | None = None


ADAPTERS = {
    ".cs": LanguageAdapter("csharp", csharp.GRAMMAR, csharp.graph_facts_from_tree, resolve_csharp),
    ".ts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".mts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".cts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".tsx": LanguageAdapter("typescript", typescript.TSX_GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
}


def resolve_graph(graph: dict, files: list[ResolvedFile]) -> None:
    """Run each active language once after shared assembly has assigned graph IDs."""
    completed = set()
    for adapter in ADAPTERS.values():
        if adapter.language in completed or adapter.resolve is None:
            continue
        completed.add(adapter.language)
        language_files = [file for file in files if file.facts.language == adapter.language]
        if language_files:
            graph["edges"].extend(adapter.resolve(graph, language_files))
