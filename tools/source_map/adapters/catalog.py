"""Explicit adapter registration for all supported source formats."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tree_sitter import Node

from tools.source_map.adapters.tree_sitter import Grammar
from tools.source_map.adapters.dotnet.csharp import profile as csharp
from tools.source_map.adapters.golang import adapter as golang
from tools.source_map.adapters.javascript.compiler import adapter as jsx_compiler
from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.adapters.javascript import extract as typescript
from tools.source_map.adapters.dotnet.razor.blazor import extract as blazor
from tools.source_map.adapters.dotnet.razor.cshtml import extract as cshtml
from tools.source_map.adapters.dotnet.webforms import extract as webforms
from tools.source_map.adapters.dotnet.msbuild import extract as xml_structure
from tools.source_map.adapters.web.vue import extract as vue
from tools.source_map.adapters.web.vue.compiler import adapter as vue_compiler
from tools.source_map.adapters.web.css import extract as css
from tools.source_map.adapters.scripts.bash import extract as shell
from tools.source_map.adapters.scripts.powershell import extract as powershell
from tools.source_map.adapters.documents.markdown import extract as markdown
from tools.source_map.adapters.config.ci_yaml import extract as ci_yaml
from tools.source_map.adapters.config.package_json import extract as package_json
from tools.source_map.models import FileFacts, ResolvedFile
from tools.source_map.adapters.dotnet.razor.blazor.resolve import resolve_files as resolve_blazor
from tools.source_map.adapters.config.ci_yaml.resolve import resolve_files as resolve_ci_yaml
from tools.source_map.adapters.dotnet.razor.cshtml.resolve import resolve_files as resolve_cshtml
from tools.source_map.adapters.web.css.resolve import resolve_files as resolve_css
from tools.source_map.adapters.documents.markdown.resolve import resolve_files as resolve_markdown
from tools.source_map.adapters.config.package_json.resolve import resolve_files as resolve_package_json
from tools.source_map.adapters.scripts.powershell.resolve import resolve_files as resolve_powershell
from tools.source_map.adapters.scripts.bash.resolve import resolve_files as resolve_shell
from tools.source_map.adapters.javascript.resolve import resolve_files as resolve_typescript
from tools.source_map.adapters.web.vue.resolve import resolve_files as resolve_vue
from tools.source_map.adapters.dotnet.webforms.resolve import resolve_files as resolve_webforms
from tools.source_map.adapters.dotnet.msbuild.resolve import resolve_files as resolve_projects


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
    resolve_batch_facts: bool = False


_WEBFORMS = RawAdapter("webforms", webforms.read_file_facts, resolve_webforms, ("csharp",))

ADAPTERS = {
    ".ts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".mts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".cts": LanguageAdapter("typescript", typescript.GRAMMAR, typescript.graph_facts_from_tree, resolve_typescript),
    ".js": LanguageAdapter("javascript", typescript.TSX_GRAMMAR, typescript.javascript_facts_from_tree, resolve_typescript),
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
ADAPTERS[".vue"] = RawAdapter("vue", vue.read_file_facts, resolve_vue, resolve_batch_facts=True)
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



@dataclass(frozen=True)
class CompilerProfile:
    suffixes: frozenset[str]
    explicit: Callable[[dict[str, str]], BatchAdapter]
    default: Callable[[dict[str, str], Path | None], BatchAdapter] | None = None
    missing_error: str | None = None
    external_path_options: tuple[str, ...] = ()
    required_suffixes: frozenset[str] | None = None


PROFILES = {
    "vue-compiler": CompilerProfile(
        vue_compiler.SUFFIXES, vue_compiler.explicit_adapter,
        external_path_options=("node", "vue", "typescript"),
    ),
    "csharp-roslyn": CompilerProfile(
        csharp.SUFFIXES, csharp.explicit_adapter, csharp.default_adapter, csharp.MISSING_ADAPTER_ERROR,
    ),
    "jsx-tsx-compiler": CompilerProfile(
        jsx_compiler.SUFFIXES, jsx_compiler.explicit_adapter,
        missing_error="JSX/TSX files require the JS/TS compiler bundle or --adapter jsx-tsx-compiler",
        external_path_options=("node", "compiler"), required_suffixes=frozenset({".jsx", ".tsx"}),
    ),
    # Go stays opt-in: without this profile, Go files keep the unsupported_language result.
    "go-types": CompilerProfile(
        golang.SUFFIXES, golang.explicit_adapter, external_path_options=("helper", "goroot"),
    ),
}


def required_compiler_error(path: Path) -> str | None:
    suffix = path.suffix.lower()
    return next((profile.missing_error for profile in PROFILES.values()
                 if profile.missing_error and suffix in (profile.required_suffixes or profile.suffixes)), None)


def load_batch_profiles(name: str | None, pairs: list[str], *,
                        repo_root: Path | None = None) -> tuple[BatchAdapter, ...]:
    options: dict[str, str] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key or not value or key in options:
            raise ValueError("Adapter options must be unique key=value arguments")
        options[key] = value
    defaults = {key: entry.default for key, entry in PROFILES.items() if entry.default is not None}
    if name is None:
        if options and len(defaults) != 1:
            raise ValueError("Select an explicit compiler when supplying adapter options")
        return tuple(factory(options, repo_root) for factory in defaults.values())
    profile = PROFILES.get(name)
    if profile is None:
        raise ValueError(f"Unknown batch adapter profile; use one of: {', '.join(PROFILES)}")
    if repo_root is not None:
        root = repo_root.resolve()
        for key in profile.external_path_options:
            if key in options and Path(options[key]).resolve().is_relative_to(root):
                raise ValueError("Compiler runtime paths must be outside the inspected repository")
    return tuple(entry.explicit(options) if key == name else defaults[key]({}, repo_root)
                 for key, entry in PROFILES.items() if key == name or key in defaults)


def all_readers() -> tuple[LanguageAdapter | RawAdapter, ...]:
    """Return readers in registration order for deferred resolution."""
    return (*ADAPTERS.values(), *FILE_ADAPTERS.values(), *_WORKFLOW_ADAPTERS.values())
