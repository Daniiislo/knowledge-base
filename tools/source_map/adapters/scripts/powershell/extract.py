"""Bounded top-level declaration and dot-source navigation for PowerShell."""
from bisect import bisect_right
from dataclasses import dataclass
import re

from tools.source_map.models import Diagnostic, FileFacts

MAX_BYTES = 256 * 1024
_MAX_DEPTH = 48
_NEWLINE = re.compile(rb"\r\n|[\r\n]")
_LINE = b"\n"
_OPENERS = {b"(": b")", b"[": b"]", b"{": b"}"}
_CLOSERS = frozenset(_OPENERS.values())
_BREAKS = b" \t\r\n()[]{};,&|"
_UNSUPPORTED_UNICODE = re.compile(rb"\xe2\x80[\x98-\x9f\xa8\xa9]|\xc2\x85")
_FUNC_NAME = re.compile(rb"(?:(script|global|local|private):)?([A-Za-z_][A-Za-z0-9_-]{0,127})", re.I)
_ROOT = re.compile(rb"\$(?:PSScriptRoot|\{PSScriptRoot\})[\\/]", re.I)
_LHS_NAME = rb"(?:(?:script|global|local|private):)?[A-Za-z_][A-Za-z0-9_]*"
_LHS_VARIABLE = re.compile(rb"\$(?:\{" + _LHS_NAME + rb"\}|" + _LHS_NAME + rb")(?=$|[=+*/%?-])", re.I)
_ASSIGN = re.compile(rb"(?:\?\?|\+|-|\*|/|%)?=(?!=)")
_PATH = re.compile(rb"[A-Za-z0-9._\\/-]+\.ps1", re.I)
_PAREN_CONTROL = {b"if", b"elseif", b"for", b"foreach", b"while"}
_BLOCK_CONTROL = {b"else", b"try", b"finally", b"do"}
_PIPE_TAIL = {b"|", b"||", b"&&", b"&"}
_CONTINUATION = re.compile(rb"(?:[|&,+=*/]|-[eE][qQ]|-(?:ne|gt|lt|ge|le|and|or|xor|join|split))$", re.I)


@dataclass(frozen=True)
class Token:
    text: bytes
    offset: int


@dataclass(frozen=True)
class DotSource:
    target: str | None
    line: int
    byte_column: int
    reason: str | None = None


class Boundary(ValueError):
    def __init__(self, offset: int, reason: str):
        self.offset = offset
        self.reason = reason


def _line_end(source: bytes, start: int) -> int:
    end = _NEWLINE.search(source, start)
    return end.start() if end else len(source)


def _escape(source: bytes, pos: int) -> int:
    if pos + 1 >= len(source):
        raise Boundary(pos, "incomplete_powershell_escape")
    return pos + (3 if source.startswith(b"\r\n", pos + 1) else 2)


def _variable(source: bytes, start: int) -> int:
    pos = start + 2
    while pos < len(source):
        ch = source[pos]
        if ch == 125:
            return pos + 1
        pos = _escape(source, pos) if ch == 96 else pos + 1
    raise Boundary(start, "unclosed_powershell_variable")


def _quoted(source: bytes, start: int, depth: int) -> int:
    quote = source[start]
    pos = start + 1
    while pos < len(source):
        if _UNSUPPORTED_UNICODE.match(source, pos):
            raise Boundary(pos, "unsupported_powershell_quote")
        ch = source[pos]
        if ch == quote:
            if source[pos + 1:pos + 2] == source[start:start + 1]:
                pos += 2
                continue
            return pos + 1
        if quote == 34:
            if ch == 96:
                pos = _escape(source, pos)
                continue
            if source.startswith(b"$(", pos):
                pos = _opaque_group(source, pos + 1, depth + 1)
                continue
            if source.startswith(b"${", pos):
                pos = _variable(source, pos)
                continue
        pos += 1
    raise Boundary(start, "unclosed_powershell_string")


def _here_string(source: bytes, start: int, depth: int) -> int:
    header_end = _line_end(source, start + 2)
    if source[start + 2:header_end].strip(b" \t") or header_end == len(source):
        raise Boundary(start, "unsupported_powershell_here_string")
    body = _NEWLINE.match(source, header_end).end()
    pos = body
    closer = source[start + 1:start + 2] + b"@"
    expanding = closer.startswith(b'"')
    while pos < len(source):
        if pos == body or source[pos - 1] in b"\r\n":
            if source.startswith(closer, pos):
                return pos + 2
            if _UNSUPPORTED_UNICODE.match(source, pos):
                raise Boundary(pos, "unsupported_powershell_quote")
        if expanding and source[pos] == 96:
            pos = _escape(source, pos)
            continue
        if expanding and source.startswith(b"$(", pos):
            pos = _opaque_group(source, pos + 1, depth + 1)
            continue
        if expanding and source.startswith(b"${", pos):
            pos = _variable(source, pos)
            continue
        pos += 1
    raise Boundary(start, "unclosed_powershell_here_string")


def _word(source: bytes, start: int, depth: int) -> int:
    pos = start
    while pos < len(source):
        if _UNSUPPORTED_UNICODE.match(source, pos):
            raise Boundary(pos, "unsupported_powershell_quote")
        if source.startswith(b"<#", pos):
            break
        ch = source[pos]
        if ch in _BREAKS:
            break
        if ch in (34, 39):
            pos = _quoted(source, pos, depth)
        elif ch == 96:
            pos = _escape(source, pos)
        elif source.startswith(b"$(", pos):
            pos = _opaque_group(source, pos + 1, depth + 1)
        elif source.startswith(b"${", pos):
            pos = _variable(source, pos)
        else:
            pos += 1
    return pos


def _item(source: bytes, pos: int, depth: int) -> tuple[Token | None, int]:
    """Advance one token or one opaque trivia region without interpreting code."""
    char = source[pos]
    if char in b" \t":
        return None, pos + 1
    if newline := _NEWLINE.match(source, pos):
        return Token(_LINE, pos), newline.end()
    if source.startswith((b"\x60\n", b"\x60\r"), pos):
        return None, _escape(source, pos)
    if char == 35:
        return None, _line_end(source, pos)
    if source.startswith(b"<#", pos):
        end = source.find(b"#>", pos + 2)
        if end < 0:
            raise Boundary(pos, "unclosed_powershell_comment")
        return None, end + 2
    if source.startswith((b'@"', b"@'"), pos):
        end = _here_string(source, pos, depth)
        return Token(source[pos:end], pos), end
    if source.startswith(b"--%", pos) and (pos + 3 == len(source) or source[pos + 3] in _BREAKS):
        return Token(b"--%", pos), _line_end(source, pos)
    if source.startswith((b"&&", b"||"), pos):
        return Token(source[pos:pos + 2], pos), pos + 2
    if char in _BREAKS:
        return Token(source[pos:pos + 1], pos), pos + 1
    end = _word(source, pos, depth)
    if end == pos:
        raise Boundary(pos, "unsupported_powershell_token")
    return Token(source[pos:end], pos), end


def _opaque_group(source: bytes, start: int, depth: int) -> int:
    """Hide all tokens inside an interpolated script expression."""
    expected = [_OPENERS[source[start:start + 1]]]
    pos = start + 1
    while pos < len(source):
        if depth + len(expected) >= _MAX_DEPTH:
            raise Boundary(pos, "powershell_nesting_limit")
        token, pos = _item(source, pos, depth + len(expected))
        if token is None:
            continue
        item = token.text
        if item in _OPENERS:
            expected.append(_OPENERS[item])
        elif item in _CLOSERS:
            if expected.pop() != item:
                raise Boundary(token.offset, "unsupported_powershell_scope")
            if not expected:
                return pos
    raise Boundary(start, "unclosed_powershell_subexpression")


def _lex(source: bytes) -> tuple[list[Token], Boundary | None]:
    pos = 3 if source.startswith(b"\xef\xbb\xbf") else 0
    tokens: list[Token] = []
    try:
        while pos < len(source):
            token, pos = _item(source, pos, 0)
            if token is not None:
                tokens.append(token)
    except Boundary as error:
        # Drop the incomplete current command, but keep already delimited input.
        last = max((i for i, token in enumerate(tokens) if token.text in (_LINE, b";")), default=-1)
        return tokens[:last + 1], error
    return tokens, None


def _scopes(tokens: list[Token]) -> tuple[dict[int, int], int, Boundary | None]:
    stack: list[tuple[bytes, int]] = []
    close: dict[int, int] = {}
    for index, token in enumerate(tokens):
        if token.text in _OPENERS:
            if len(stack) >= _MAX_DEPTH:
                first = stack[0][1]
                return close, first, Boundary(token.offset, "powershell_nesting_limit")
            stack.append((_OPENERS[token.text], index))
        elif token.text in _CLOSERS:
            if not stack or stack[-1][0] != token.text:
                first = stack[0][1] if stack else index
                return close, first, Boundary(token.offset, "unsupported_powershell_scope")
            _, start = stack.pop()
            close[start] = index
    if stack:
        first = stack[0][1]
        return close, first, Boundary(tokens[first].offset, "unclosed_powershell_scope")
    return close, len(tokens), None


def _next_line_token(tokens: list[Token], index: int, limit: int) -> int:
    while index < limit and tokens[index].text == _LINE:
        index += 1
    return index


def _declaration(tokens: list[Token], start: int, limit: int,
                 close: dict[int, int]) -> tuple[Token, re.Match[bytes], int] | None:
    name = _next_line_token(tokens, start + 1, limit)
    if name >= limit or (match := _FUNC_NAME.fullmatch(tokens[name].text)) is None:
        return None
    body = _next_line_token(tokens, name + 1, limit)
    if body in close and tokens[body].text == b"(":
        body = _next_line_token(tokens, close[body] + 1, limit)
    if body >= limit or tokens[body].text != b"{" or body not in close:
        return None
    end = close[body]
    if end + 1 < len(tokens) and tokens[end + 1].text not in (_LINE, b";"):
        return None
    return tokens[name], match, end


def _source_site(arg: Token, position, root_written: bool) -> DotSource:
    value, offset = arg.text, arg.offset
    if value.startswith(b'"') and value.endswith(b'"'):
        value, offset = value[1:-1], offset + 1
    anchor = _ROOT.match(value)
    if anchor is None:
        return DotSource(None, *position(offset), "unsupported_dot_source_path")
    start = anchor.end()
    text = value[start:]
    offset += start
    if root_written:
        return DotSource(None, *position(offset), "script_root_assignment")
    if len(text) > 2048 or not _PATH.fullmatch(text):
        return DotSource(None, *position(offset), "unsupported_dot_source_path")
    text = text.replace(b"\\", b"/")
    if any(not part for part in text.split(b"/")):
        return DotSource(None, *position(offset), "unsupported_dot_source_path")
    return DotSource(text.decode("ascii"), *position(offset))



def _root_assignment(tokens: list[Token], index: int, limit: int) -> bool:
    root_written = False
    while index < limit:
        text = tokens[index].text
        if (variable := _LHS_VARIABLE.match(text)) is None:
            return False
        name = variable[0][1:].strip(b"{}").split(b":")[-1].lower()
        root_written |= name == b"psscriptroot"
        tail = text[variable.end():]
        if tail:
            return root_written and _ASSIGN.match(tail) is not None
        index += 1
        if index >= limit:
            return False
        following = tokens[index].text
        if following == b",":
            index += 1
            continue
        return root_written and _ASSIGN.match(following) is not None
    return False


def _mandatory_body(tokens: list[Token], index: int, limit: int, close: dict[int, int]) -> bool:
    kind = tokens[index].text.lower()
    opener = _next_line_token(tokens, index + 1, limit)
    if kind in _PAREN_CONTROL:
        if opener not in close or tokens[opener].text != b"(":
            return False
        opener = _next_line_token(tokens, close[opener] + 1, limit)
    return opener in close and tokens[opener].text == b"{"


def _standalone_dot(tokens: list[Token], after_arg: int, limit: int) -> bool:
    if after_arg == len(tokens):
        return True
    next_token = tokens[after_arg].text
    if next_token == b";":
        return True
    if next_token != _LINE:
        return False
    next_line = _next_line_token(tokens, after_arg + 1, limit)
    return next_line == limit or tokens[next_line].text not in _PIPE_TAIL


def read_file_facts(source: bytes) -> FileFacts:
    tokens, lex_error = _lex(source)
    close, limit, scope_error = _scopes(tokens)
    lines = [0, *(m.end() for m in _NEWLINE.finditer(source))]
    facts = FileFacts("powershell", [])
    references: list[DotSource] = []

    def position(offset: int) -> tuple[int, int]:
        line = bisect_right(lines, offset)
        return line, offset - lines[line - 1] + 1

    index = 0
    command = True
    previous = b""
    root_written = False
    control_error = None
    while index < limit:
        token = tokens[index]
        text = token.text
        if text == _LINE:
            command = _CONTINUATION.search(previous) is None
            if command:
                previous = b""
        elif text == b";":
            command, previous = True, b""
        elif ((command or previous == b"}") and text.lower() in _PAREN_CONTROL | _BLOCK_CONTROL
              and not _mandatory_body(tokens, index, limit, close)):
            control_error = Boundary(token.offset, "unsupported_powershell_control_body")
            break
        elif command and text.lower() == b"function" and (decl := _declaration(tokens, index, limit, close)):
            name, match, index = decl
            line, column = position(name.offset + match.start(2))
            metadata = {"byte_column": column}
            if match[1] is not None:
                metadata["scope"] = match[1].decode("ascii").lower()
            facts.metadata[len(facts.declarations)] = metadata
            facts.declarations.append(("powershell_function", match[2].decode("ascii"), line))
            command, previous = False, b"}"
        elif index in close:
            index = close[index]
            command, previous = False, tokens[index].text
        else:
            if command and _root_assignment(tokens, index, limit):
                root_written = True
            if command and text == b"." and index + 1 < limit:
                arg = tokens[index + 1]
                standalone = _standalone_dot(tokens, index + 2, limit)
                if standalone and arg.text != _LINE and position(arg.offset)[0] == position(token.offset)[0]:
                    references.append(_source_site(arg, position, root_written))
            command, previous = False, text
        index += 1
    facts.resolver_data = references
    if error := control_error or lex_error or scope_error:
        facts.diagnostics.append(Diagnostic(error.reason, *position(error.offset)))
    return facts
