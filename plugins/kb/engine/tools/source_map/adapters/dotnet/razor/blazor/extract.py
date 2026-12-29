"""Extract literal Blazor component tags and namespace directives."""

from dataclasses import dataclass, field
import re

from tools.source_map.adapters.tree_sitter import Grammar, parse_root
from tools.source_map.models import Diagnostic, FileFacts
from tools.source_map.adapters.dotnet.razor.cshtml.extract import _Reader as _RazorReader
from tools.source_map.adapters.dotnet.razor.cshtml.extract import _RAW_TAGS, _TAG_NAME, _VOID
from tools.source_map.adapters.dotnet.razor.cshtml.extract import _code_space, _line_end, page_route


IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NAMESPACE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_DIRECTIVE = re.compile(rb"@(namespace|using)\b")
_CODE = re.compile(rb"@code\b")
_CODE_PARSE_CAP = 256 * 1024
_CLASS_PREFIX = b"class __Razor "
# Used only to find embedded markup boundaries, never to analyze .cs files.
_CSHARP_GRAMMAR = Grammar("tree_sitter_c_sharp")


def _code_block_end(source: bytes, cursor: int) -> int | None:
    """Fence one Blazor code block using the approved C# lexical grammar."""
    start = _code_space(source, cursor)
    if start is None or source[start:start + 1] != b"{":
        return None
    # Only the first synthetic class matters; later Razor markup isn't C# evidence.
    tree = parse_root(_CLASS_PREFIX + source[start:start + _CODE_PARSE_CAP], _CSHARP_GRAMMAR)
    members = tree.named_children
    if not members or members[0].type != "class_declaration" or members[0].start_byte != 0:
        return None
    body = members[0].child_by_field_name("body")
    if (body is None or body.type != "declaration_list" or body.start_byte != len(_CLASS_PREFIX)
            or members[0].has_error or not body.children):
        return None
    closer = body.children[-1]
    if closer.type != "}" or closer.is_missing or closer.end_byte != body.end_byte:
        return None
    return start + body.end_byte - len(_CLASS_PREFIX)


def component_tag(name: str) -> bool:
    return NAMESPACE.fullmatch(name) is not None and name.rsplit(".", 1)[-1][0].isupper()


@dataclass(frozen=True)
class Directive:
    kind: str
    location: tuple[int, int]
    name: str | None
    reason: str | None = None


@dataclass(frozen=True)
class Tag:
    name: str
    location: tuple[int, int]
    reason: str | None = None


@dataclass
class ComponentFacts:
    directives: list[Directive] = field(default_factory=list)
    tags: list[Tag] = field(default_factory=list)
    malformed: bool = False
    has_markup: bool = False


class _Reader(_RazorReader):
    def __init__(self, source: bytes):
        super().__init__(source)
        self.components = ComponentFacts()
        self.parents: list[str] = []
        self.parent_unknown = False
        self.embedded = []

    @staticmethod
    def is_raw_tag(name: str) -> bool:
        return not component_tag(name) and name.lower() in _RAW_TAGS

    def add_tag(self, name: str, pos: int, parent: str | None) -> None:
        self.components.has_markup = True
        if component_tag(name):
            if self.parent_unknown:
                reason = "markup_parent_not_verified"
            elif "." not in name and parent is not None and component_tag(parent):
                reason = "possible_named_child_content"
            else:
                reason = None
            self.components.tags.append(Tag(name, self.markup.position(pos), reason))

    def observe_tag(self, name: str, pos: int, attrs_start: int, attrs_end: int) -> None:
        self.add_tag(name, pos, self.parents[-1] if self.parents else None)
        is_component = component_tag(name)
        html_void = not is_component and name.lower() in _VOID
        if (not html_void and not self.is_raw_tag(name)
                and not self.source[attrs_start:attrs_end].rstrip().endswith(b"/")):
            self.parents.append(name)

    def read_tag(self, pos: int) -> int | None:
        if self.source.startswith(b"</", pos):
            match = _TAG_NAME.match(self.source, pos + 2)
            if match is None:
                return None
            name = match[0].decode("ascii")
            end = _TAG_END.match(self.source, match.end())
            if end is None:
                return None
            if not self.parents or self.parents.pop() != name:
                # With broken nesting, a later bare child could be template content.
                self.parent_unknown = True
            return end.end()
        return super().read_tag(pos)

    def read_transition(self, pos: int) -> int | None:
        if (code := _CODE.match(self.source, pos)) is not None:
            return _code_block_end(self.source, code.end())
        if (directive := _DIRECTIVE.match(self.source, pos)) is not None:
            line, _ = self.markup.position(pos)
            begin = self.markup.line_starts[line - 1]
            if not self.source[begin:pos].removeprefix(b"\xef\xbb\xbf").strip():
                finish = _line_end(self.source, directive.end())
                value = self.source[directive.end():finish].strip().decode("utf-8")
                kind = directive[1].decode("ascii")
                # Directive imports may use an optional C# semicolon.
                if kind == "using" and value.startswith("("):
                    return self.read_block(pos)
                if kind == "using":
                    value = value.removesuffix(";").rstrip()
                reason = None
                if self.components.has_markup:
                    reason = "directive_context_not_verified"
                elif kind == "using" and NAMESPACE.fullmatch(value.removeprefix("static ").lstrip()) and value.startswith("static "):
                    # It imports the members of a type, so it cannot bring a component into scope.
                    reason = "static_using"
                elif NAMESPACE.fullmatch(value) is None:
                    reason = "non_literal_namespace"
                self.components.directives.append(Directive(
                    kind, self.markup.position(pos), value if reason is None else None, reason,
                ))
                return finish
        return self.read_block(pos)

    def read_block(self, pos: int) -> int | None:
        end = super().read_transition(pos)
        # The code decides whether these components are shown, not which ones the names mean.
        for name, place, parent in self.embedded:
            self.add_tag(name, place, parent or (self.parents[-1] if self.parents else None))
        self.embedded.clear()
        return end

    def read(self) -> FileFacts:
        facts = super().read()
        self.components.malformed = self.data.malformed
        result = FileFacts("blazor", [], diagnostics=facts.diagnostics, resolver_data=self.components)
        # A component can have several addresses. Each one leads to this file.
        for page in self.data.pages:
            written = re.fullmatch(r'"(/[^"]*)"', page.value)
            if written is None or (route := page_route(written[1])) is None:
                result.diagnostics.append(Diagnostic("dynamic_route", *page.location))
                continue
            result.metadata[len(result.declarations)] = {**route[1], "byte_column": page.location[1]}
            result.declarations.append(("route", route[0], page.location[0]))
        return result


_TAG_END = re.compile(rb"\s*>")


def read_file_facts(source: bytes) -> FileFacts:
    """Read static component markup through the shared Razor boundary scanner."""
    return _Reader(source).read()
