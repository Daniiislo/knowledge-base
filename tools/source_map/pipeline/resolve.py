"""Run deferred format resolvers against assembled graph evidence."""

from pathlib import Path

from tools.source_map.adapters.catalog import all_readers, RawAdapter
from tools.source_map.models import ResolvedFile


def resolve_graph(graph: dict, files: list[ResolvedFile], root: Path, *,
                  context_files: list[ResolvedFile] | None = None) -> None:
    """Run each active language once after shared assembly has assigned graph IDs."""
    # JavaScript and TypeScript share an ordered resolution pass for mixed modules.
    families = {}
    adapters = all_readers()
    for adapter in adapters:
        if adapter.resolve is not None:
            languages, context = families.setdefault(adapter.resolve, (set(), set()))
            languages.add(adapter.language)
            if isinstance(adapter, RawAdapter):
                context.update(adapter.context_languages)
    active = {file.facts.language for file in files}
    # Facts emitted by an authoritative batch are context-only for other adapters.
    extra = context_files or []
    for resolve, (languages, context) in families.items():
        if active.intersection(languages):
            language_files = [file for file in files if file.facts.language in languages or file.facts.language in context]
            if extra and context:
                contextual_files = (file for file in extra if file.facts.language in context
                                    and file.facts.language not in languages)
                language_files = sorted((*language_files, *contextual_files), key=lambda file: file.path)
            graph["edges"].extend(resolve(graph, language_files))

    # Some read-only resolvers need metadata from approved project marker files.
    contextual = {adapter.language: adapter.resolve_with_root for adapter in adapters
                  if isinstance(adapter, RawAdapter) and adapter.resolve_with_root is not None}
    for language, resolve in contextual.items():
        if language in active:
            language_files = [file for file in files if file.facts.language == language]
            graph["edges"].extend(resolve(graph, language_files, root))
