"""Read positioned literal imports from the leading stylesheet prefix."""
from bisect import bisect_right
from dataclasses import dataclass
import re

from tools.source_map.models import Diagnostic, FileFacts

MAX_BYTES = 256 * 1024
_MAX_SUFFIX_BYTES = 2048
_SPACE = b" \t\r\n\f"
_UTF8 = re.compile(rb'@charset "[Uu][Tt][Ff]-8";')
_AT_NAME = re.compile(rb"@[A-Za-z-]+")
_LAYER_IDENT = rb"(?:--[A-Za-z0-9_-]*|-?[A-Za-z_][A-Za-z0-9_-]*)"
_LAYER_NAME = _LAYER_IDENT + rb"(?:\." + _LAYER_IDENT + rb")*"
_LAYER_RESERVED = {b"initial", b"inherit", b"unset", b"revert", b"revert-layer"}
_LAYER_DECLARATION = re.compile(_LAYER_NAME + rb"(?: *, *" + _LAYER_NAME + rb")*")
_IMPORT_LAYER = re.compile(rb"layer(?:\( *(?P<name>" + _LAYER_NAME + rb")? *\))?(?= |$)", re.IGNORECASE)
_SIMPLE_FEATURE = rb"[A-Za-z-][A-Za-z0-9-]* ?: ?[-A-Za-z0-9.%]+(?: +[-A-Za-z0-9.%]+)*"
_FEATURE_GROUP = rb"\( *" + _SIMPLE_FEATURE + rb" *\)"
_SUPPORTS = re.compile(rb"supports\( *(?:" + _SIMPLE_FEATURE + rb"|" + _FEATURE_GROUP + rb") *\)(?= |$)", re.IGNORECASE)
_MEDIA_TYPE = rb"(?:(?:only|not) +)?(?:all|screen|print|speech)"
_MEDIA_QUERY = rb"(?:" + _MEDIA_TYPE + rb"|" + _FEATURE_GROUP + rb")(?: +and +" + _FEATURE_GROUP + rb")*"
_MEDIA = re.compile(_MEDIA_QUERY + rb"(?: *, *" + _MEDIA_QUERY + rb")*", re.IGNORECASE)
_PATH = re.compile(rb"(?:[A-Za-z0-9._/-]+/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*\.css", re.IGNORECASE)
_WHITESPACE_RUN = re.compile(rb"[ \t\r\n\f]+")
_LINE_END = re.compile(rb"\r\n|[\r\n\f]")
_COMMENT = re.compile(rb"/\*[^*]*\*+(?:[^/*][^*]*\*+)*/")


@dataclass(frozen=True)
class CssImport:
    target: str | None
    line: int
    byte_column: int
    conditional: bool
    reason: str | None = None


def _whitespace(source: bytes, start: int) -> int:
    while start < len(source) and source[start] in _SPACE:
        start += 1
    return start


def _trivia(source: bytes, start: int) -> int | None:
    while True:
        start = _whitespace(source, start)
        if not source.startswith(b"/*", start):
            return start
        end = source.find(b"*/", start + 2)
        if end < 0:
            return None
        start = end + 2


def _after_escape(source: bytes, start: int) -> int:
    # CRLF is one escaped newline. Hex continuation never contains a CSS delimiter.
    return start + (3 if source.startswith(b"\r\n", start + 1) else 2)


def _after_string(source: bytes, start: int) -> int | None:
    quote = source[start]
    pos = start + 1
    while pos < len(source):
        ch = source[pos]
        if ch == quote:
            return pos + 1
        if ch == 92:
            pos = _after_escape(source, pos)
            continue
        if ch in b"\r\n\f":
            return None
        pos += 1
    return None


def _statement_end(source: bytes, start: int) -> int | None:
    """Fence a complete leading statement; a block or next rule cannot belong to it."""
    nest: list[int] = []
    pos = start
    while pos < len(source):
        if source.startswith(b"/*", pos):
            end = source.find(b"*/", pos + 2)
            if end < 0:
                return None
            pos = end + 2
            continue
        ch = source[pos]
        if ch in (34, 39):
            end = _after_string(source, pos)
            if end is None:
                return None
            pos = end
            continue
        if ch == 92:
            pos = _after_escape(source, pos)
            continue
        if ch in (40, 91):
            nest.append(41 if ch == 40 else 93)
        elif ch in (41, 93):
            if not nest or nest.pop() != ch:
                return None
        elif ch in (123, 125) or (not nest and ch == 64):
            return None
        elif ch == 59 and not nest:
            return pos
        pos += 1
    return None


def _target(prelude: bytes, pos: int) -> tuple[bytes, int, int] | None:
    """Return raw path text, source-relative path offset, and suffix offset."""
    url = prelude[pos:pos + 4].lower() == b"url("
    if url:
        pos = _whitespace(prelude, pos + 4)
    first = prelude[pos:pos + 1]
    if first in (b'"', b"'"):
        end = _after_string(prelude, pos)
        if end is None:
            return None
        text, at = prelude[pos + 1:end - 1], pos + 1
    elif url:
        end = pos
        while end < len(prelude) and prelude[end] not in _SPACE + b")":
            end += 1
        text, at = prelude[pos:end], pos
    else:
        return None
    if url:
        end = _whitespace(prelude, end)
        if prelude[end:end + 1] != b")":
            return None
        end += 1
    return text, at, end


def _normalized_space(text: bytes) -> bytes:
    return _WHITESPACE_RUN.sub(b" ", _COMMENT.sub(b" ", text)).strip(b" ")


def _allowed_layers(names: bytes) -> bool:
    return all(segment.lower() not in _LAYER_RESERVED
               for name in names.split(b",") for segment in name.strip(b" ").split(b"."))


def _conditional(suffix: bytes) -> bool | None:
    # This is only a syntax allowlist, not an evaluation of layer, media or supports.
    if len(suffix) > _MAX_SUFFIX_BYTES:
        return None
    suffix = _normalized_space(suffix)
    if layer := _IMPORT_LAYER.match(suffix):
        if layer["name"] is not None and not _allowed_layers(layer["name"]):
            return None
        suffix = suffix[layer.end():].lstrip(b" ")
    supports = _SUPPORTS.match(suffix)
    if supports:
        suffix = suffix[supports.end():].lstrip(b" ")
    if suffix and not _MEDIA.fullmatch(suffix):
        return None
    return bool(suffix or supports)


def _safe_target(text: bytes) -> str | None:
    if len(text) > 2048 or not _PATH.fullmatch(text):
        return None
    parts = text.split(b"/")
    if any(not part for part in parts):
        return None
    return text.decode("ascii")


def read_file_facts(source: bytes) -> FileFacts:
    line_starts = [0, *(match.end() for match in _LINE_END.finditer(source))]
    references: list[CssImport] = []
    diagnostics: list[Diagnostic] = []

    def location(offset: int) -> tuple[int, int]:
        line = bisect_right(line_starts, offset)
        return line, offset - line_starts[line - 1] + 1

    pos = 3 if source.startswith(b"\xef\xbb\xbf") else 0
    if charset := _UTF8.match(source, pos):
        pos = charset.end()
    seen_import = False
    while pos < len(source):
        start = _trivia(source, pos)
        if start is None:
            diagnostics.append(Diagnostic("unterminated_css_comment", *location(pos)))
            break
        directive = _AT_NAME.match(source, start)
        if directive is None:
            break
        name = directive[0].lower()
        after_name = directive.end()
        # A name followed by a CSS identifier continuation is not the recognized at-keyword.
        if after_name < len(source) and (source[after_name] in b"_\\0123456789" or source[after_name] >= 128):
            break
        if name == b"@layer" and not seen_import:
            end = _statement_end(source, after_name)
            if end is None or end - after_name > _MAX_SUFFIX_BYTES:
                break
            layers = _normalized_space(source[after_name:end])
            if not _LAYER_DECLARATION.fullmatch(layers) or not _allowed_layers(layers):
                break
            pos = end + 1
            continue
        if name != b"@import":
            break
        seen_import = True
        end = _statement_end(source, after_name)
        if end is None:
            diagnostics.append(Diagnostic("unsupported_css_import_boundary", *location(start)))
            break
        prelude = source[after_name:end]
        argument_start = _trivia(prelude, 0)
        argument = _target(prelude, argument_start) if argument_start is not None else None
        if argument is None:
            references.append(CssImport(None, *location(start), False, "unsupported_import_target"))
        else:
            text, at, suffix = argument
            target = _safe_target(text)
            conditional = _conditional(prelude[suffix:])
            reason = ("unsupported_import_target" if target is None else
                      "unsupported_import_suffix" if conditional is None else None)
            references.append(CssImport(target if reason is None else None,
                                        *location(after_name + at), bool(conditional), reason))
        pos = end + 1
    return FileFacts("css", [], resolver_data=references, diagnostics=diagnostics)
