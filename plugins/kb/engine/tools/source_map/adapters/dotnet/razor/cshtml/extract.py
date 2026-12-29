"""Bounded static Razor view facts, without executing Razor/C#."""

from dataclasses import dataclass, field
import re

from tools.source_map.models import Diagnostic, FileFacts
from tools.source_map.adapters.dotnet.webforms.extract import _Reader as _MarkupReader
from tools.source_map.adapters.dotnet.webforms.extract import _RAW_TAGS, _TAG_NAME, _opaque_end, _tag_end


_TOKEN = re.compile(rb"[@<]")
_WORD = re.compile(rb"[A-Za-z_][A-Za-z0-9_]*")
_DIRECTIVE = re.compile(rb"[A-Za-z_][A-Za-z0-9_]*")
_NEED_HEADER = {b"if", b"foreach", b"for", b"while", b"switch", b"lock", b"using", b"catch"}
_BLOCK_WORDS = {b"functions", b"code", b"try", b"do", b"finally", b"else", b"section"}
_IGNORED_DIRECTIVES = {
    b"namespace", b"inject", b"inherits", b"implements", b"attribute", b"addTagHelper",
    b"removeTagHelper", b"tagHelperPrefix",
}
_NAMESPACE = re.compile(rb"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")
_LAYOUT_ASSIGNMENT = re.compile(rb'\s*Layout\s*=\s*"([^"\\\r\n]+)"\s*;\s*\Z')
_LAYOUT_WORD = re.compile(rb"\bLayout\b")
_ROLLUP_CHARS = b" \t\r\n\f"


@dataclass(frozen=True)
class RazorReference:
    kind: str
    location: tuple[int, int]
    value: str | None
    reason: str | None = None


@dataclass
class RazorFacts:
    page_directives: int = 0
    # The text after each @page, which holds the address of the page.
    pages: list[RazorReference] = field(default_factory=list)
    models: list[RazorReference] = field(default_factory=list)
    imports: set[str] = field(default_factory=set)
    references: list[RazorReference] = field(default_factory=list)
    layout_is_dynamic: bool = False
    partial_tag_override: bool = False
    model_context_uncertain: bool = False
    malformed: bool = False


_LINE_BREAK = re.compile(rb"[\r\n]")
_INTERPOLATED = re.compile(rb'\$+@?"')
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_SCRIPT_FENCES = re.compile(rb"@\*|<!--|/\*|//|[\x22\x27\x60]|</", re.IGNORECASE)
_TEXT_FENCES = re.compile(rb"@\*|</", re.IGNORECASE)


def _razor_comment_end(source: bytes, start: int) -> int | None:
    if not source.startswith(b"@*", start):
        return None
    end = source.find(b"*@", start + 2)
    return end + 2 if end != -1 else -1


def _code_space(source: bytes, cursor: int) -> int | None:
    while True:
        cursor = _space(source, cursor)
        if source.startswith(b"/*", cursor):
            end = source.find(b"*/", cursor + 2)
            if end == -1:
                return None
            cursor = end + 2
        elif source.startswith(b"//", cursor):
            cursor = _line_end(source, cursor)
        elif (end := _razor_comment_end(source, cursor)) is not None:
            if end == -1:
                return None
            cursor = end
        else:
            return cursor


def _raw_region_end(source: bytes, cursor: int, name: str) -> int | None:
    closing = re.compile(rb"</" + name.encode("ascii") + rb"\s*>", re.IGNORECASE)
    pattern = _SCRIPT_FENCES if name in {"script", "style"} else _TEXT_FENCES
    while (token := pattern.search(source, cursor)) is not None:
        start = token.start()
        kind = token[0]
        if kind == b"</":
            if (hit := closing.match(source, start)) is not None:
                return hit.end()
        elif kind == b"@*":
            end = _razor_comment_end(source, start)
            if end == -1:
                return None
            cursor = end
            continue
        elif kind in {b"<!--", b"/*"}:
            marker = b"-->" if kind == b"<!--" else b"*/"
            end = source.find(marker, token.end())
            if end == -1:
                return None
            cursor = end + len(marker)
            continue
        elif kind == b"//":
            cursor = _line_end(source, token.end())
            continue
        elif kind in {b"'", b'"', b"`"}:
            # A Razor transition in quoted script text is not evidence of a markup edge.
            cursor = token.end()
            escaped = False
            while cursor < len(source):
                char = source[cursor]
                cursor += 1
                if char == kind[0] and not escaped:
                    break
                escaped = char == ord("\\") and not escaped
            continue
        cursor = token.end()
    return None


def _skip_expression(source: bytes, word: bytes, cursor: int, *, depth: int) -> int | None:
    if word == b"await" and (callee := _WORD.match(source, _space(source, cursor))) is not None:
        cursor = callee.end()
    while cursor < len(source):
        at = _space(source, cursor)
        if source.startswith(b"?[", at):
            at += 1
        if source[at:at + 1] in {b"(", b"["}:
            end = _balanced_end(source, at, depth=depth + 1)
            if end is None:
                return None
            cursor = end
            continue
        dot = source[cursor:cursor + 1] == b"."
        conditional = source.startswith(b"?.", cursor)
        if (dot or conditional) and (member := _WORD.match(source, cursor + (2 if conditional else 1))):
            cursor = member.end()
            continue
        if source[cursor:cursor + 1] == b"!":
            cursor += 1
            continue
        break
    return cursor


def _control_end(source: bytes, word: bytes, cursor: int, *, depth: int = 0, seen: list | None = None) -> int | None:
    if depth >= 64:
        return None
    while True:
        cursor = _code_space(source, cursor)
        if cursor is None:
            return None
        if word == b"section" and (name := _WORD.match(source, cursor)) is not None:
            cursor = _space(source, name.end())
        if word in _NEED_HEADER:
            if source[cursor:cursor + 1] == b"(":
                end = _balanced_end(source, cursor, depth=depth + 1)
                if end is None:
                    return None
                cursor = _code_space(source, end)
            elif word != b"catch":
                return None
        if cursor is None or source[cursor:cursor + 1] != b"{":
            return None
        end = _balanced_end(source, cursor, allow_markup=True, depth=depth + 1, seen=seen)
        if end is None:
            return None
        tail = _code_space(source, end)
        if tail is None:
            return None
        following = _WORD.match(source, tail)
        if word == b"do":
            if following is None or following[0] != b"while":
                return None
            header = _code_space(source, following.end())
            if header is None or source[header:header + 1] != b"(":
                return None
            limit = _balanced_end(source, header, depth=depth + 1)
            tail = _code_space(source, limit) if limit is not None else None
            return tail + 1 if tail is not None and source[tail:tail + 1] == b";" else None
        if following is None or following[0] not in {b"else", b"catch", b"finally"}:
            return end
        word, cursor = following[0], following.end()
        if word == b"else":
            tail = _code_space(source, cursor)
            more = _WORD.match(source, tail) if tail is not None else None
            if more is not None and more[0] == b"if":
                word, cursor = more[0], more.end()


def _razor_tag_end(source: bytes, cursor: int) -> int:
    """Find a tag boundary without treating quotes inside Razor code as HTML quotes."""
    quote = 0
    while cursor < len(source):
        char = source[cursor]
        if source.startswith(b"@@", cursor):
            cursor += 2
            continue
        if source.startswith((b"@(", b"@{"), cursor):
            end = _balanced_end(source, cursor + 1)
            if end is None:
                return -1
            cursor = end
            continue
        if (end := _razor_comment_end(source, cursor)) is not None:
            if end == -1:
                return -1
            cursor = end
            continue
        if char == ord("@") and (word := _WORD.match(source, cursor + 1)) is not None:
            end = _skip_expression(source, word[0], word.end(), depth=0)
            if end is None:
                return -1
            cursor = end
            continue
        if quote:
            if char == quote:
                quote = 0
        elif char in b"'\"":
            quote = char
        elif char == ord(">"):
            return cursor
        elif char == ord("<"):
            return -1
        cursor += 1
    return -1


def _fragment_end(source: bytes, opening: int, *, depth: int, seen: list | None = None) -> int | None:
    """Skip HTML inside an opaque code region without counting literal HTML braces.

    `seen` collects (name, position, name of the tag around it) for a caller that needs the skipped tags.
    """
    if depth >= 64:
        return None
    stack: list[str] = []
    cursor = opening
    while (token := _TOKEN.search(source, cursor)) is not None:
        pos = token.start()
        if (end := _opaque_end(source, pos)) is not None:
            if end == -1:
                return None
            cursor = end
            continue
        if (end := _razor_comment_end(source, pos)) is not None:
            if end == -1:
                return None
            cursor = end
            continue
        if token[0] == b"@":
            following = source[pos + 1:pos + 2]
            if following == b"@":
                cursor = pos + 2
            elif following == b":":
                cursor = _line_end(source, pos + 2)
            elif following in {b"(", b"{"}:
                cursor = _balanced_end(source, pos + 1, allow_markup=following == b"{", depth=depth + 1, seen=seen)
            elif (word := _WORD.match(source, pos + 1)) is not None:
                if word[0] in _NEED_HEADER or word[0] in _BLOCK_WORDS:
                    cursor = _control_end(source, word[0], word.end(), depth=depth + 1, seen=seen)
                else:
                    cursor = _skip_expression(source, word[0], word.end(), depth=depth + 1)
            else:
                cursor = pos + 1
            if cursor is None:
                return None
            continue
        if source.startswith((b"<!", b"<?"), pos):
            return None
        closing = source.startswith(b"</", pos)
        tag = _TAG_NAME.match(source, pos + (2 if closing else 1))
        if tag is None:
            cursor = pos + 1
            continue
        end = _razor_tag_end(source, tag.end())
        if end == -1:
            return None
        cursor = end + 1
        spelled = tag[0].decode("ascii")
        name = spelled.lower()
        if seen is not None and not closing:
            seen.append((spelled, pos, stack[-1] if stack else None))
        if closing:
            if not stack or stack.pop().lower() != name:
                return None
        elif name != "template" and name in _RAW_TAGS:
            cursor = _raw_region_end(source, cursor, name)
            if cursor is None:
                return None
        elif name == "template" or (name not in _VOID and not source[tag.end():end].rstrip().endswith(b"/")):
            stack.append(spelled)
        if not stack:
            return cursor
    return None


def _space(source: bytes, offset: int) -> int:
    while offset < len(source) and source[offset] in _ROLLUP_CHARS:
        offset += 1
    return offset


def _line_end(source: bytes, offset: int) -> int:
    match = _LINE_BREAK.search(source, offset)
    return match.start() if match is not None else len(source)


def _literal_end(source: bytes, start: int) -> int | None:
    """Skip regular, character, verbatim and noninterpolated raw C# literals."""
    verbatim = source.startswith(b'@"', start)
    opener = start + 1 if verbatim else start
    quote = source[opener]
    run = 0
    if quote == ord('"') and not verbatim:
        while opener + run < len(source) and source[opener + run] == quote:
            run += 1
    if run >= 3:
        end = source.find(b'"' * run, opener + run)
        return end + run if end != -1 else None
    cursor = opener + 1
    while cursor < len(source):
        char = source[cursor]
        if char == quote:
            if verbatim and source[cursor:cursor + 2] == b'""':
                cursor += 2
                continue
            return cursor + 1
        if char in b"\r\n" and not verbatim:
            return None
        cursor += 2 if char == ord("\\") and not verbatim else 1
    return None


def _balanced_end(source: bytes, opening: int, *, allow_markup: bool = False, depth: int = 0,
                  seen: list | None = None) -> int | None:
    """Balance a limited code region, fencing nested strings/comments and known markup."""
    if depth >= 64:
        return None
    closers = {ord("("): ord(")"), ord("["): ord("]"), ord("{"): ord("}")}
    stack = [closers[source[opening]]]
    cursor = opening + 1
    while cursor < len(source):
        if (end := _opaque_end(source, cursor)) is not None:
            if end == -1:
                return None
            cursor = end
            continue
        if (end := _razor_comment_end(source, cursor)) is not None:
            if end == -1:
                return None
            cursor = end
            continue
        if source.startswith(b"//", cursor):
            cursor = _line_end(source, cursor)
            continue
        if source.startswith(b"/*", cursor):
            end = source.find(b"*/", cursor + 2)
            if end == -1:
                return None
            cursor = end + 2
            continue
        char = source[cursor]
        # Interpolation is deliberately not an accepted boundary until a Razor parser is available.
        if source.startswith(b'@$"', cursor) or _INTERPOLATED.match(source, cursor):
            return None
        if char in b"'\"" or source.startswith(b'@"', cursor):
            end = _literal_end(source, cursor)
            if end is None:
                return None
            cursor = end
            continue
        if allow_markup and source.startswith(b"@:", cursor):
            cursor = _line_end(source, cursor + 2)
            continue
        if allow_markup and source.startswith((b"<!", b"<?"), cursor):
            return None
        if allow_markup and char == ord("<") and _TAG_NAME.match(source, cursor + 1):
            end = _fragment_end(source, cursor, depth=depth + 1, seen=seen)
            if end is None:
                return None
            cursor = end
            continue
        if char in closers:
            stack.append(closers[char])
        elif char in b")]}":
            if char != stack.pop():
                return None
            if not stack:
                return cursor + 1
        cursor += 1
    return None


class _Reader:
    def __init__(self, source: bytes):
        self.source = source
        self.markup = _MarkupReader(self.source)
        self.data = RazorFacts()
        # Tags inside code blocks. A view leaves them out, because a condition decides whether they apply.
        self.embedded: list | None = None
        self.diagnostics: list[Diagnostic] = []

    def mark_bad(self, offset: int) -> None:
        self.data.malformed = True
        self.diagnostics.append(Diagnostic("unsupported_or_unterminated_razor", *self.markup.position(offset)))

    def reference(self, kind: str, position: tuple[int, int], value: str | None,
                  reason: str | None = None) -> RazorReference:
        if value is not None and "@" in value:
            value = None
        return RazorReference(kind, position, value, reason)

    def read_tag(self, pos: int) -> int | None:
        if (end := _opaque_end(self.source, pos)) is not None:
            return end if end != -1 else None
        if self.source.startswith((b"<!", b"<?"), pos):
            end = _tag_end(self.source, pos + 2, b">")
            return end + 1 if end != -1 and b"[" not in self.source[pos + 2:end] else None
        match = _TAG_NAME.match(self.source, pos + 1)
        if match is None:
            return pos + 1
        name = match.group().decode("ascii")
        end = self.end_of_tag(match.end())
        if end == -1:
            return None
        self.observe_tag(name, pos, match.end(), end)
        tag = name.lower()
        if self.is_raw_tag(name):
            return (_fragment_end(self.source, pos, depth=0) if tag == "template"
                    else _raw_region_end(self.source, end + 1, tag))
        return end + 1

    @staticmethod
    def is_raw_tag(name: str) -> bool:
        return name.lower() in _RAW_TAGS

    def end_of_tag(self, cursor: int) -> int:
        return _razor_tag_end(self.source, cursor)

    def observe_tag(self, name: str, pos: int, attrs_start: int, attrs_end: int) -> None:
        tag = name.lower()
        attrs = self.markup.attributes(attrs_start, attrs_end)
        if attrs is not None:
            kind, name = {"partial": ("view_partial", "name"), "script": ("script", "src"),
                          "img": ("image", "src"), "link": ("stylesheet", "href")}.get(tag, (None, None))
            rel = attrs.get("rel")
            if tag == "link" and (rel is None or "stylesheet" not in (rel.value or "").lower().split()):
                kind = None
            if kind is not None and (attribute := attrs.get(name)) is not None:
                self.data.references.append(self.reference(kind, attribute.location, attribute.value, attribute.reason))


    def read_code(self, start: int, *, layout: bool = False) -> int | None:
        end = _balanced_end(self.source, start, allow_markup=self.source[start] == ord("{"), seen=self.embedded)
        if end is None:
            return None
        body = self.source[start + 1:end - 1]
        match = _LAYOUT_ASSIGNMENT.fullmatch(body) if layout else None
        if match is not None:
            first = start + 1 + len(body) - len(body.lstrip())
            self.data.references.append(self.reference(
                "view_layout", self.markup.position(first), match[1].decode("utf-8"),
            ))
        elif _LAYOUT_WORD.search(body):
            self.data.layout_is_dynamic = True
        return end

    def read_transition(self, pos: int) -> int | None:
        next_char = self.source[pos + 1:pos + 2]
        if next_char == b"*":
            end = _razor_comment_end(self.source, pos)
            return end if end != -1 else None
        if next_char == b"@":
            return pos + 2
        if next_char == b":":
            return _line_end(self.source, pos + 2)
        if next_char in {b"{", b"("}:
            return self.read_code(pos + 1, layout=next_char == b"{")
        match = _DIRECTIVE.match(self.source, pos + 1)
        if match is None:
            return pos + 1
        word, cursor = match[0], match.end()
        line, _ = self.markup.position(pos)
        begin = self.markup.line_starts[line - 1]
        is_line_directive = not self.source[begin:pos].removeprefix(b"\xef\xbb\xbf").strip()
        if is_line_directive and word in {b"page", b"model", b"using"} | _IGNORED_DIRECTIVES:
            end = _line_end(self.source, cursor)
            value = self.source[cursor:end].strip()
            if word == b"page":
                self.data.page_directives += 1
                self.data.pages.append(RazorReference("page", self.markup.position(pos), value.decode("utf-8")))
            elif word == b"model":
                self.data.models.append(self.reference("view_model", self.markup.position(pos), value.decode("utf-8")))
            elif word == b"using" and _NAMESPACE.fullmatch(value) is not None:
                self.data.imports.add(value.decode("ascii"))
            elif word in {b"removeTagHelper", b"tagHelperPrefix"}:
                self.data.partial_tag_override = True
            elif word == b"using" and value.startswith(b"("):
                end = _control_end(self.source, word, cursor, seen=self.embedded)
                if end is not None and _LAYOUT_WORD.search(self.source, cursor, end):
                    self.data.layout_is_dynamic = True
                return end
            elif word in {b"using", b"namespace", b"inherits"}:
                self.data.model_context_uncertain = True
            return end
        if word in _NEED_HEADER or word in _BLOCK_WORDS:
            end = _control_end(self.source, word, cursor, seen=self.embedded)
            if end is not None and _LAYOUT_WORD.search(self.source, cursor, end):
                self.data.layout_is_dynamic = True
            return end

        # Skip unknown implicit calls so string arguments cannot look like HTML tags.
        return _skip_expression(self.source, word, cursor, depth=0)

    def read(self) -> FileFacts:
        cursor = 0
        while (token := _TOKEN.search(self.source, cursor)) is not None:
            position = token.start()
            cursor = self.read_tag(position) if token[0] == b"<" else self.read_transition(position)
            if cursor is None:
                self.mark_bad(position)
                break
        return FileFacts("razor_view", [], diagnostics=self.diagnostics, resolver_data=self.data)


_PARAMETER = re.compile(r"\{(\*{0,2})([A-Za-z_]\w*)((?::[^{}/?=]+)*)(?:=[^{}/?]*)?(\??)\}")
_ACCEPTS = {"int": "integer", "long": "integer", "guid": "guid", "bool": "boolean", "alpha": "letters"}


def page_route(template: str) -> tuple[str, dict] | None:
    """Write the template of a page as a route, in the form that the C# reader uses for a server."""
    accepts = {}

    def parameter(match: re.Match) -> str:
        rest, name, rules, optional = match.groups()
        if rules:
            accepts[name] = _ACCEPTS.get(rules[1:], "other")
        return f"\0{'*' if rest else ''}{name}{'?' if not rest and (optional or '=' in match[0]) else ''}\1"

    address = "/" + "/".join(filter(None, _PARAMETER.sub(parameter, template).split("/")))
    if re.search(r"[{}?#\s\x02-\x1f]", re.sub("\0[^\1]*\1", "", address)):
        return None
    # A page answers every method, and its code chooses the handler.
    name = "ANY " + address.replace("\0", "{").replace("\1", "}")
    return name, {"qualified_name": name, "ignore_case": True, **({"accepts": accepts} if accepts else {})}


def read_file_facts(source: bytes) -> FileFacts:
    """Read Razor syntax without evaluating views or executing embedded code."""
    return _Reader(source).read()
