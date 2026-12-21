"""Bounded lexical navigation for shell declarations; never evaluates commands."""

from bisect import bisect_right
from dataclasses import dataclass, replace
import re

from tools.source_map.models import Diagnostic, FileFacts

MAX_BYTES = 256 * 1024
_MAX_NESTING = 48
_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_]{0,127}")
_ASSIGNMENT = re.compile(rb"[A-Za-z_][A-Za-z0-9_]{0,127}\+?=")
_HEREDOC_LABEL = re.compile(rb"[A-Za-z0-9_.-]{1,128}")
_STATIC_SCRIPT = re.compile(rb"[A-Za-z0-9._/-]+\.(?:sh|bash)")
_LINES = re.compile(rb"\r\n|\n")
_POSIX = re.compile(rb"^#![ \t]*(?:(?:[^ \t\r\n]+/)?env[ \t]+(?:-S[ \t]+)?)?(?:[^ \t\r\n]+/)?(?:sh|dash)(?:[ \t\r\n]|$)")
_OPS = (b"<<<", b"<<-", b";;&", b"&&", b"||", b"<<", b">>", b";;", b";&",
        b"|&", b"&", b";", b"|", b"(", b")", b"<", b">")
_WORD_BREAK = b" \t\r\n;&|()<>"
_RESERVED = {b"if", b"then", b"else", b"elif", b"fi", b"case", b"esac", b"in",
             b"for", b"while", b"until", b"do", b"done", b"select", b"function", b"coproc", b"time"}
_UNSUPPORTED_PREFIX = {b"case", b"[[", b"coproc", b"time"}
_CASE_WORD = re.compile(rb"(?<![A-Za-z0-9_])case(?=[ \t\r\n])")


@dataclass(frozen=True)
class Token:
    text: bytes
    offset: int


@dataclass(frozen=True)
class SourceSite:
    target: str | None
    anchor: str | None
    line: int
    byte_column: int
    reason: str | None = None


@dataclass(frozen=True)
class Scope:
    end: bytes
    declaration: Token | None = None
    conditional: bool = False
    completed_before: int = 0
    phase: str | None = None


class LexicalBoundary(ValueError):
    def __init__(self, offset: int, reason: str):
        self.offset = offset
        self.reason = reason


def _escaped(source: bytes, pos: int) -> int:
    if pos + 1 >= len(source):
        raise LexicalBoundary(pos, "incomplete_shell_escape")
    return pos + (3 if source.startswith(b"\r\n", pos + 1) else 2)


def _literal_quote(source: bytes, start: int, depth: int, *, ansi: bool = False) -> int:
    quote = source[start]
    pos = start + 1
    if quote == 39 and not ansi:
        end = source.find(b"'", pos)
        if end < 0:
            raise LexicalBoundary(start, "unclosed_shell_string")
        return end + 1
    while pos < len(source):
        ch = source[pos]
        if ch == quote:
            return pos + 1
        if ch == 92:
            pos = _escaped(source, pos)
            continue
        if quote == 34:
            end = _embedded(source, pos, depth)
            if end is not None:
                pos = end
                continue
        pos += 1
    raise LexicalBoundary(start, "unclosed_shell_string")


def _embedded(source: bytes, start: int, depth: int, *, allow_process: bool = False) -> int | None:
    """Return the far edge of an expansion, never interpreting its contents."""
    if depth >= _MAX_NESTING:
        raise LexicalBoundary(start, "shell_nesting_limit")
    if source.startswith(b"${", start):
        return _balanced(source, start + 1, 123, 125, depth + 1)
    if source.startswith(b"$(", start) or (allow_process and source.startswith((b"<(", b">("), start)):
        return _balanced(source, start + 1, 40, 41, depth + 1)
    if source.startswith(b"$'", start) and allow_process:
        return _literal_quote(source, start + 1, depth, ansi=True)
    if source[start:start + 1] == b"\x60":
        pos = start + 1
        while pos < len(source):
            if source[pos] == 96:
                return pos + 1
            pos = _escaped(source, pos) if source[pos] == 92 else pos + 1
        raise LexicalBoundary(start, "unclosed_shell_substitution")
    return None


def _balanced(source: bytes, start: int, opening: int, closing: int, depth: int) -> int:
    """Skip supported delimiters and avoid treating shell grammar inside as outer tokens."""
    pos = start + 1
    nest = 1
    while pos < len(source):
        ch = source[pos]
        if ch == 92:
            pos = _escaped(source, pos)
            continue
        if ch in (34, 39):
            pos = _literal_quote(source, pos, depth)
            continue
        end = _embedded(source, pos, depth, allow_process=True)
        if end is not None:
            pos = end
            continue
        if opening == 40:
            if ch == 35 and (pos == start + 1 or source[pos - 1] in _WORD_BREAK):
                end = source.find(b"\n", pos)
                if end < 0:
                    break
                pos = end + 1
                continue
            if source.startswith(b"<<", pos) or _CASE_WORD.match(source, pos):
                raise LexicalBoundary(pos, "unsupported_shell_substitution_body")
        if ch == opening:
            nest += 1
            if depth + nest >= _MAX_NESTING:
                raise LexicalBoundary(pos, "shell_nesting_limit")
        elif ch == closing:
            nest -= 1
            if not nest:
                return pos + 1
        pos += 1
    raise LexicalBoundary(start, "unclosed_shell_substitution")


def _word(source: bytes, start: int) -> int:
    pos = start
    while pos < len(source):
        ch = source[pos]
        if ch in (34, 39):
            pos = _literal_quote(source, pos, 0)
            continue
        if ch == 92:
            pos = _escaped(source, pos)
            continue
        end = _embedded(source, pos, 0, allow_process=True)
        if end is not None:
            pos = end
            continue
        if ch in _WORD_BREAK:
            break
        pos += 1
    return pos


def _heredoc_label(token: Token) -> tuple[bytes, bool]:
    text = token.text
    quoted = text[:1] in (b"\\", b"'", b'"')
    if text.startswith(b"\\"):
        text = text[1:]
    elif text[:1] in (b"'", b'"') and text[:1] == text[-1:]:
        text = text[1:-1]
    if not _HEREDOC_LABEL.fullmatch(text):
        raise LexicalBoundary(token.offset, "unsupported_heredoc_delimiter")
    return text, quoted


def _drain_heredocs(source: bytes, start: int, pending: list[tuple[bytes, bool, bool]]) -> int:
    pos = start
    for label, quoted, strip_tabs in pending:
        logical = bytearray()
        while pos < len(source):
            newline = source.find(b"\n", pos)
            end = len(source) if newline < 0 else newline
            row = source[pos:end].removesuffix(b"\r")
            pos = end + 1
            backslashes = len(row) - len(row.rstrip(b"\\"))
            if not quoted and newline >= 0 and backslashes % 2:
                logical.extend(row[:-1])
                continue
            logical.extend(row)
            # Bash joins unquoted continuations before removing the logical line's leading tabs.
            if (logical.lstrip(b"\t") if strip_tabs else logical) == label:
                break
            logical.clear()
        else:
            raise LexicalBoundary(start, "unclosed_shell_heredoc")
    return pos


def _tokens(source: bytes, start: int) -> tuple[list[Token], LexicalBoundary | None]:
    pos = start
    output: list[Token] = []
    heredocs: list[tuple[bytes, bool, bool]] = []
    label: Token | None = None
    try:
        while pos < len(source):
            ch = source[pos]
            if ch in b" \t" or source.startswith(b"\r\n", pos):
                pos += 1
                continue
            if source.startswith((b"\\\n", b"\\\r\n"), pos):
                pos = _escaped(source, pos)
                continue
            if ch == 35:
                newline = source.find(b"\n", pos)
                pos = len(source) if newline < 0 else newline
                continue
            if ch == 10:
                if label is not None:
                    raise LexicalBoundary(label.offset, "missing_heredoc_delimiter")
                output.append(Token(b"\n", pos))
                pos = _drain_heredocs(source, pos + 1, heredocs)
                heredocs.clear()
                continue
            if source.startswith(b"((", pos):
                end = _balanced(source, pos, 40, 41, 0)
                item = Token(source[pos:end], pos)
                pos = end
            else:
                end = _word(source, pos)
                if end > pos:
                    item = Token(source[pos:end], pos)
                else:
                    op = next((op for op in _OPS if source.startswith(op, pos)), None)
                    if op is None:
                        raise LexicalBoundary(pos, "unsupported_shell_separator")
                    end = pos + len(op)
                    item = Token(op, pos)
                pos = end
            if label is not None:
                heredocs.append((*_heredoc_label(item), label.text == b"<<-"))
                label = None
            elif item.text in (b"<<", b"<<-"):
                label = item
            output.append(item)
        if label is not None or heredocs:
            raise LexicalBoundary(len(source), "unclosed_shell_heredoc")
    except LexicalBoundary as failure:
        return output, failure
    return output, None


def _function_head(tokens: list[Token], start: int, posix: bool) -> tuple[Token, int] | None:
    index = start
    named = tokens[index].text == b"function" and not posix
    index += int(named)
    if (index >= len(tokens) or not _NAME.fullmatch(tokens[index].text) or
            tokens[index].text in _RESERVED):
        return None
    name = tokens[index]
    index += 1
    if index + 1 < len(tokens) and tokens[index].text == b"(" and tokens[index + 1].text == b")":
        index += 2
    elif not named:
        return None
    while index < len(tokens) and tokens[index].text == b"\n":
        index += 1
    if index >= len(tokens) or tokens[index].text != b"{":
        return None
    return name, index


def _declarations(tokens: list[Token], posix: bool) -> tuple[list[tuple[Token, bool]], LexicalBoundary | None]:
    """Track command-start positions and emit only declarations whose brace body closes."""
    declarations: list[tuple[Token, bool]] = []
    scopes: list[Scope] = []
    command = True
    first_body = False
    index = 0

    def stop(token: Token, reason: str):
        # Incomplete containing scopes cannot establish their nested declarations.
        limit = scopes[0].completed_before if scopes else len(declarations)
        return declarations[:limit], LexicalBoundary(token.offset, reason)

    while index < len(tokens):
        tok = tokens[index]
        text = tok.text
        if command and text in _UNSUPPORTED_PREFIX:
            return stop(tok, "unsupported_shell_compound")
        if command and text == b"!":
            # Negating an ordinary command doesn't create a declaration position.
            following = tokens[index + 1].text if index + 1 < len(tokens) else b""
            simple = (_NAME.fullmatch(following) or following == b"[" or _ASSIGNMENT.match(following))
            if not simple or following in _RESERVED or _function_head(tokens, index + 1, posix):
                return stop(tok, "unsupported_shell_compound")
            command, first_body, index = False, False, index + 1
            continue
        if command and (head := _function_head(tokens, index, posix)):
            if scopes and scopes[-1].phase == "for_header":
                return stop(tok, "unsupported_shell_scope")
            name, brace = head
            scopes.append(Scope(b"}", name, bool(scopes), len(declarations)))
            if len(scopes) > _MAX_NESTING:
                return stop(tok, "shell_nesting_limit")
            command, first_body, index = True, True, brace + 1
            continue
        if text == b"\n":
            command = True
        elif text in (b";", b"&&", b"||", b"|", b"|&", b"&"):
            if first_body:
                return stop(tok, "unsupported_empty_shell_body")
            command, first_body = True, False
        elif text == b"(" and not command:
            return stop(tok, "unsupported_shell_group")
        elif command and text in (b"if", b"while", b"until", b"for", b"select", b"{", b"("):
            closer = {b"if": b"fi", b"while": b"done", b"until": b"done", b"for": b"done",
                      b"select": b"done", b"{": b"}", b"(": b")"}[text]
            phase = ("for_header" if text in (b"for", b"select") else
                     "condition" if closer in (b"done", b"fi") else None)
            scopes.append(Scope(closer, completed_before=len(declarations), phase=phase))
            if len(scopes) > _MAX_NESTING:
                return stop(tok, "shell_nesting_limit")
            command, first_body = text not in (b"for", b"select"), False
        elif command and text in (b"then", b"elif", b"else", b"do"):
            transitions = {
                b"then": (b"fi", ("condition",), "body"),
                b"elif": (b"fi", ("body",), "condition"),
                b"else": (b"fi", ("body",), "else_body"),
                b"do": (b"done", ("condition", "for_header"), "body"),
            }
            closer, allowed, phase = transitions[text]
            if not scopes or scopes[-1].end != closer or scopes[-1].phase not in allowed:
                return stop(tok, "unsupported_shell_scope")
            scopes[-1] = replace(scopes[-1], phase=phase)
            command, first_body = True, False
        elif (command and text in (b"}", b"fi", b"done")) or text == b")":
            if not scopes or scopes[-1].end != text:
                return stop(tok, "unsupported_shell_scope")
            if text in (b"fi", b"done") and scopes[-1].phase not in ("body", "else_body"):
                return stop(tok, "unsupported_shell_scope")
            scope = scopes.pop()
            if scope.declaration is not None and not first_body:
                declarations.append((scope.declaration, scope.conditional))
            command, first_body = False, False
        else:
            command, first_body = False, False
        index += 1
    return stop(tokens[-1], "unclosed_shell_scope") if scopes else (declarations, None)


def _leading_sources(tokens: list[Token], position, posix: bool) -> list[SourceSite]:
    """Only initial complete source commands get script-relative navigation."""
    references = []
    index = 0
    while index < len(tokens):
        if tokens[index].text == b"\n":
            index += 1
            continue
        command = tokens[index]
        if command.text not in ((b".",) if posix else (b".", b"source")):
            break
        if index + 1 >= len(tokens) or tokens[index + 1].text == b"\n":
            break
        arg = tokens[index + 1]
        last = index + 2
        if last < len(tokens) and tokens[last].text == b";":
            last += 1
        if last < len(tokens) and tokens[last].text != b"\n":
            break
        value, at = arg.text, arg.offset
        if value.startswith(b'"') and value.endswith(b'"'):
            value, at = value[1:-1], at + 1
        anchor = None
        path = None
        for prefix, kind in ((b"${0%/*}/", "entry_script"), (b"${BASH_SOURCE[0]%/*}/", "bash_source")):
            if value.startswith(prefix) and (kind != "bash_source" or not posix):
                anchor = kind
                path = value[len(prefix):]
                at += len(prefix)
                break
        if path is not None and _STATIC_SCRIPT.fullmatch(path) and b"//" not in path and not path.startswith(b"/"):
            references.append(SourceSite(path.decode("ascii"), anchor, *position(at)))
        else:
            references.append(SourceSite(None, anchor, *position(at), "unsupported_source_path"))
        index = last + 1
    return references


def read_file_facts(source: bytes) -> FileFacts:
    start = 3 if source.startswith(b"\xef\xbb\xbf") else 0
    posix = _POSIX.match(source[start:]) is not None
    lines = [0, *(m.end() for m in _LINES.finditer(source))]

    def position(offset: int) -> tuple[int, int]:
        line = bisect_right(lines, offset)
        return line, offset - lines[line - 1] + 1

    tokens, lex_failure = _tokens(source, start)
    # An unfinished physical command cannot turn partial words into evidence.
    if lex_failure is not None:
        last_line = max((i for i, t in enumerate(tokens) if t.text == b"\n"), default=-1)
        tokens = tokens[:last_line + 1]
    declarations, scope_failure = _declarations(tokens, posix)
    facts = FileFacts("bash", [])
    for token, conditional in sorted(declarations, key=lambda evidence: evidence[0].offset):
        line, byte_column = position(token.offset)
        facts.metadata[len(facts.declarations)] = {"byte_column": byte_column, "conditional": conditional}
        facts.declarations.append(("shell_function", token.text.decode("ascii"), line))
    facts.resolver_data = _leading_sources(tokens, position, posix)
    if failure := lex_failure or scope_failure:
        facts.diagnostics.append(Diagnostic(failure.reason, *position(failure.offset)))
    return facts
