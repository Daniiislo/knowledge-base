"""Explicit adapter registration and ordered per-language resolution."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tree_sitter import Node

from .engine import Grammar
from .extractors import blazor, ci_yaml, csharp, cshtml, css, markdown, package_json, powershell, shell, typescript, vue, webforms, xml_structure
from .models import FileFacts, ResolvedFile
from .resolvers.blazor import resolve_files as resolve_blazor
from .resolvers.ci_yaml import resolve_files as resolve_ci_yaml
from .resolvers.csharp import resolve_files as resolve_csharp
from .resolvers.cshtml import resolve_files as resolve_cshtml
from .resolvers.css import resolve_files as resolve_css
from .resolvers.markdown import resolve_files as resolve_markdown
from .resolvers.package_json import resolve_files as resolve_package_json
from .resolvers.powershell import resolve_files as resolve_powershell
from .resolvers.shell import resolve_files as resolve_shell
from .resolvers.typescript import resolve_files as resolve_typescript
from .resolvers.vue import resolve_files as resolve_vue
from .resolvers.webforms import resolve_files as resolve_webforms
from .resolvers.xml_structure import resolve_files as resolve_projects


@dataclass(frozen=True)
class LanguageAdapter:
    language: str
    grammar: Grammar
    extract: Callable[[Node, bytes], FileFacts]
    resolve: Callable[[dict, list[ResolvedFile]], list[dict]] | None = None


@dataclass(frozen=True)
class RawAdapter:
    language: str
    extract: Callable[[bytes], FileFacts]
    resolve: Callable[[dict, list[ResolvedFile]], list[dict]] | None = None
    context_languages: tuple[str, ...] = ()
    max_bytes: int | None = None
    resolve_with_root: Callable[[dict, list[ResolvedFile], Path], list[dict]] | None = None


_WEBFORMS = RawAdapter("webforms", webforms.read_file_facts, resolve_webforms, ("csharp",))

ADAPTERS = {
    ".cs": LanguageAdapter("csharp", csharp.GRAMMAR, csharp.graph_facts_from_tree, resolve_csharp),
    ".ts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".mts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".cts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".tsx": LanguageAdapter("typescript", typescript.TSX_GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".js": LanguageAdapter("javascript", typescript.TSX_GRAMMAR, typescript.javascript_facts_from_tree, resolve_typescript),
    ".jsx": LanguageAdapter("javascript", typescript.TSX_GRAMMAR, typescript.javascript_facts_from_tree, resolve_typescript),
    ".mjs": LanguageAdapter("javascript", typescript.TSX_GRAMMAR, typescript.javascript_facts_from_tree, resolve_typescript),
    ".cjs": LanguageAdapter("javascript", typescript.TSX_GRAMMAR, typescript.commonjs_facts_from_tree, resolve_typescript),
}


ADAPTERS.update(dict.fromkeys((".aspx", ".ascx", ".master"), _WEBFORMS))
ADAPTERS[".cshtml"] = RawAdapter("razor_view", cshtml.read_file_facts, resolve_cshtml, ("csharp",))


ADAPTERS[".razor"] = RawAdapter("blazor", blazor.read_file_facts, resolve_with_root=resolve_blazor)
ADAPTERS[".css"] = RawAdapter("css", css.read_file_facts, resolve_css, max_bytes=css.MAX_BYTES)
_SHELL = RawAdapter("bash", shell.read_file_facts, resolve_shell, max_bytes=shell.MAX_BYTES)
ADAPTERS.update(dict.fromkeys((".sh", ".bash"), _SHELL))
ADAPTERS[".ps1"] = RawAdapter("powershell", powershell.read_file_facts, resolve_powershell,
                              max_bytes=powershell.MAX_BYTES)
ADAPTERS[".md"] = RawAdapter("markdown", markdown.read_file_facts, resolve_markdown,
                             max_bytes=markdown.MAX_BYTES)
ADAPTERS[".vue"] = RawAdapter("vue", vue.read_file_facts, resolve_vue)
ADAPTERS[".csproj"] = RawAdapter("msbuild_project", xml_structure.read_project, resolve_projects,
                                 max_bytes=xml_structure.MAX_BYTES)
_WEB_CONFIG = RawAdapter("web_config", xml_structure.read_web_config, max_bytes=xml_structure.MAX_BYTES)


FILE_ADAPTERS = {
    "Web.config": _WEB_CONFIG,
    "web.config": _WEB_CONFIG,
    "package.json": RawAdapter("package_json", package_json.read_file_facts, resolve_package_json,
                               max_bytes=package_json.MAX_BYTES),
}


_WORKFLOW_ADAPTERS = {
    "github": RawAdapter("github_actions_yaml", ci_yaml.read_github, resolve_ci_yaml, max_bytes=ci_yaml.MAX_BYTES),
    "gitlab": RawAdapter("gitlab_ci_yaml", ci_yaml.read_gitlab, resolve_ci_yaml, max_bytes=ci_yaml.MAX_BYTES),
}


def select_adapter(path: Path, relative: str | None = None) -> LanguageAdapter | RawAdapter | None:
    # Only the exact repository-relative CI profiles select readers for YAML.
    if relative == ".gitlab-ci.yml":
        return _WORKFLOW_ADAPTERS["gitlab"]
    if relative is not None:
        parts = relative.split("/")
        if len(parts) == 3 and parts[:2] == [".github", "workflows"] and path.suffix in (".yml", ".yaml"):
            return _WORKFLOW_ADAPTERS["github"]
    return FILE_ADAPTERS.get(path.name) or ADAPTERS.get(path.suffix.lower())


def resolve_graph(graph: dict, files: list[ResolvedFile], root: Path) -> None:
    """Run each active language once after shared assembly has assigned graph IDs."""
    # JavaScript and TypeScript share an ordered resolution pass for mixed modules.
    families = {}
    adapters = (*ADAPTERS.values(), *FILE_ADAPTERS.values(), *_WORKFLOW_ADAPTERS.values())
    for adapter in adapters:
        if adapter.resolve is not None:
            languages, context = families.setdefault(adapter.resolve, (set(), set()))
            languages.add(adapter.language)
            if isinstance(adapter, RawAdapter):
                context.update(adapter.context_languages)
    active = {file.facts.language for file in files}
    for resolve, (languages, context) in families.items():
        if active.intersection(languages):
            language_files = [file for file in files if file.facts.language in languages or file.facts.language in context]
            graph["edges"].extend(resolve(graph, language_files))

    # Some read-only resolvers need metadata from approved project marker files.
    contextual = {adapter.language: adapter.resolve_with_root for adapter in adapters
                  if isinstance(adapter, RawAdapter) and adapter.resolve_with_root is not None}
    for language, resolve in contextual.items():
        if language in active:
            language_files = [file for file in files if file.facts.language == language]
            graph["edges"].extend(resolve(graph, language_files, root))
