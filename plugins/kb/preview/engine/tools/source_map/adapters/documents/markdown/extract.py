"""Read bounded document-heading and inline-link evidence from Markdown."""
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from tools.source_map.models import Diagnostic, FileFacts

MAX_BYTES = 256 * 1024
_MAX_NESTING = 48
_LINE_END = re.compile(rb"\r\n|[\r\n]")
_FENCE = re.compile(rb" {0,3}(\x60{3,}|~{3,})(.*)")
_FENCE_CLOSE = re.compile(rb" {0,3}(\x60{3,}|~{3,})[ \t]*")
_HEADING = re.compile(rb" {0,3}(#{1,6})(?=[ \t]|$)")
_CLOSING = re.compile(rb"[ \t]+#+[ \t]*$")
_TITLE = re.compile(rb"[A-Za-z0-9][A-Za-z0-9_-]*(?: +[A-Za-z0-9][A-Za-z0-9_-]*)*")
_NESTED = re.compile(rb" {0,3}(?:>|(?:[-+*]|[0-9]{1,9}[.)])(?:[ \t]|$))")
_NESTED_HEADING = re.compile(rb"(?:^|[ \t>])#{1,6}(?=[ \t]|$)")
_SETEXT = re.compile(rb" {0,3}(?:=+|-+)[ \t]*")
_THEMATIC = re.compile(rb" {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})")
_REF_DEFINITION = re.compile(rb" {0,3}\[[^\]\r\n]{1,256}\]:")
_RAW_TAG = re.compile(rb"<(script|pre|style|textarea)(?=[ \t>/]|$)", re.I)
_HTML = re.compile(rb"</?[A-Za-z][A-Za-z0-9-]*(?=[ \t>/]|$)|<![A-Z]")
_INLINE_HTML = re.compile(rb"</?[A-Za-z]|<!|<\?")
_CODE_RUN = re.compile(rb"\x60+")
_LABEL = re.compile(rb"\[[^\[\]<>\\\x60\r\n]{1,256}\]\(")
_PATH = re.compile(rb"[A-Za-z0-9._/-]{1,1024}")
_FRAGMENT = re.compile(rb"[a-z0-9][a-z0-9_-]{0,127}")


@dataclass(frozen=True)
class DocumentLink:
    path: str | None
    fragment: str | None
    line: int
    byte_column: int
    reason: str | None = None


@dataclass(frozen=True)
class DocumentFacts:
    anchors_verified: bool
    headings: tuple[str, ...]
    links: tuple[DocumentLink, ...]


def _delimited(data: bytes, start: int, opening: int, closing: int, *,
               code_ends: dict[int, int] | None = None) -> int | None:
    """Find a complete bounded boundary so unsupported targets/alt text stay opaque."""
    depth = 1
    pos = start + 1
    quote = None
    if opening == 40:
        head = pos
        while head < len(data) and data[head] in b" \t\r\n":
            head += 1
        if data[head:head + 1] == b"<":
            # Angle destinations can contain raw parentheses and brackets.
            end = head + 1
            while end < len(data):
                if data[end] == 62:
                    pos = end + 1
                    break
                if data[end] in b"<\r\n":
                    return None
                end += 2 if data[end] == 92 else 1
            else:
                return None
    while pos < len(data):
        ch = data[pos]
        if ch == 92:
            pos += 2
            continue
        if code_ends is not None and ch == 96:
            if pos not in code_ends:
                return None
            pos = code_ends[pos]
            continue
        if code_ends is not None and ch == 60 and _INLINE_HTML.match(data, pos):
            return None
        if quote is not None:
            if ch == quote:
                quote = None
        elif opening == 40 and ch in (34, 39) and data[pos - 1] in b" \t\r\n":
            quote = ch
        elif ch == opening:
            depth += 1
            if depth > _MAX_NESTING:
                return None
        elif ch == closing:
            depth -= 1
            if not depth:
                return pos
        pos += 1
    return None


def _literal_destination(raw: bytes, at: int, location) -> DocumentLink:
    text = raw.strip(b" \t")
    at += len(raw) - len(raw.lstrip(b" \t"))
    path, hash_, fragment = text.partition(b"#")
    line, column = location(at)
    good_path = bool(_PATH.fullmatch(path) and all(path.split(b"/"))) if path else bool(hash_)
    good_fragment = not hash_ or _FRAGMENT.fullmatch(fragment)
    if not good_path or not good_fragment:
        return DocumentLink(None, None, line, column, "unsupported_link_target")
    return DocumentLink(path.decode("ascii"), fragment.decode("ascii") if hash_ else None, line, column)


def _inline(data: bytes, offset: int, location) -> tuple[list[DocumentLink], bool]:
    # Precompute equal-length closing code runs so long paragraphs stay linear.
    last_by_length = {}
    closer_for = {}
    runs = {m.start(): m.end() for m in _CODE_RUN.finditer(data)}
    for start, end in reversed(list(runs.items())):
        length = end - start
        if length in last_by_length:
            closer_for[start] = last_by_length[length]
        last_by_length[length] = end
    pos = 0
    links = []
    while pos < len(data):
        ch = data[pos]
        if ch == 92:
            pos += 2
            continue
        if ch == 96:
            if pos not in closer_for:
                break
            pos = closer_for[pos]
            continue
        if ch == 60 and _INLINE_HTML.match(data, pos):
            # Inline HTML is not interpreted. It can carry anchors we cannot validate.
            return links, True
        image = data.startswith(b"![", pos)
        if ch == 91 or image:
            begin = pos + int(image)
            end = _delimited(data, begin, 91, 93, code_ends=closer_for)
            if end is None:
                return links, True
            label = _LABEL.match(data, begin)
            pos = end + 1
            reference = data[pos:pos + 1] == b"["
            if reference:
                # A contiguous second label may be a reference, not a new inline link.
                end = _delimited(data, pos, 91, 93, code_ends=closer_for)
                if end is None:
                    return links, True
                pos = end + 1
            if data[pos:pos + 1] == b"(":
                start = pos + 1
                end = _delimited(data, pos, 40, 41)
                if end is None:
                    break
                if not image and not reference and label is not None and label.end() == start:
                    links.append(_literal_destination(data[start:end], offset + start, location))
                pos = end + 1
            continue
        pos += 1
    return links, False


def _display_heading(title: bytes) -> str | None:
    """Preserve plain Unicode text without pretending its renderer slug is known."""
    if not title or len(title) > 128:
        return None
    plain = title.decode("utf-8")
    if all(unicodedata.category(word[0])[0] in "LN"
           and all(ch in "_-" or unicodedata.category(ch)[0] in "LNM" for ch in word)
           for word in plain.split(" ") if word):
        return plain
    return None


def _html_block(text: bytes) -> re.Pattern[bytes] | None | bool:
    """Return the block's explicit closer, True for blank-line close, or None."""
    candidate = text.lstrip(b" ")
    for opening, ending in ((b"<!--", b"-->"), (b"<?", b"?>"), (b"<![CDATA[", b"]]>")):
        if candidate.startswith(opening):
            return re.compile(re.escape(ending))
    if _RAW_TAG.match(candidate):
        return re.compile(rb"</(?:script|pre|style|textarea)>", re.I)
    if re.match(rb"<![A-Za-z]", candidate):
        return re.compile(b">")
    return True if _HTML.match(candidate) else None


def read_file_facts(source: bytes) -> FileFacts:
    """Walk top-level blocks, then inspect only supported paragraph/heading inlines."""
    line_starts = [0, *(m.end() for m in _LINE_END.finditer(source))]
    facts = FileFacts("markdown", [])
    links: list[DocumentLink] = []
    headings: list[str] = []
    anchors_safe = True
    paragraph: int | None = None
    fence: tuple[int, int] | None = None
    html: re.Pattern[bytes] | bool | None = None
    nested = False
    nested_blank = False
    definition = False
    front_matter = False
    bom = 3 if source.startswith(b"\xef\xbb\xbf") else 0

    def location(offset: int) -> tuple[int, int]:
        line = bisect_right(line_starts, offset)
        return line, offset - line_starts[line - 1] + 1

    def flush(end: int) -> None:
        nonlocal paragraph, anchors_safe
        if paragraph is not None:
            found, opaque_html = _inline(source[paragraph:end], paragraph, location)
            links.extend(found)
            anchors_safe &= not opaque_html
            paragraph = None

    for line, physical in enumerate(line_starts, 1):
        end = line_starts[line] if line < len(line_starts) else len(source)
        start = physical + (bom if line == 1 else 0)
        row = source[start:end].rstrip(b"\r\n")
        if line == 1 and row == b"---":
            front_matter = True
            continue
        if front_matter:
            if row in (b"---", b"..."):
                front_matter = False
            continue
        if fence is not None:
            close = _FENCE_CLOSE.fullmatch(row)
            if close and close[1][0] == fence[0] and len(close[1]) >= fence[1]:
                fence = None
            continue
        blank = not row.strip(b" \t")
        if html is not None:
            if (html is True and blank) or (html is not True and html.search(row)):
                html = None
            continue
        if blank:
            flush(physical)
            definition = False
            nested_blank = nested
            continue
        if nested:
            if nested_blank and row[:1] not in (b" ", b"\t") and not _NESTED.match(row):
                nested = nested_blank = False
            else:
                anchors_safe &= not bool(_NESTED_HEADING.search(row) or _SETEXT.fullmatch(row.lstrip(b" >\t")))
                continue
        if _NESTED.match(row):
            flush(physical)
            anchors_safe &= not bool(_NESTED_HEADING.search(row))
            nested = True
            continue
        if row.startswith((b"    ", b"\t")) or row.lstrip(b" ").startswith(b"\t"):
            flush(physical)
            continue
        if (opening := _FENCE.fullmatch(row)) and (opening[1][0] != 96 or 96 not in opening[2]):
            flush(physical)
            fence = opening[1][0], len(opening[1])
            continue
        if block := _html_block(row):
            flush(physical)
            anchors_safe = False
            html = None if block is not True and block.search(row) else block
            continue
        if terminal := _HEADING.match(row):
            flush(physical)
            raw = _CLOSING.sub(b"", row[terminal.end():])
            title = raw.strip(b" \t")
            title_start = start + terminal.end() + len(raw) - len(raw.lstrip(b" \t"))
            if (display := _display_heading(title)) is not None:
                metadata = {"level": len(terminal[1]), "byte_column": location(title_start)[1]}
                if _TITLE.fullmatch(title):
                    slug = title.lower().replace(b" ", b"-").decode("ascii")
                    headings.append(slug)
                    metadata["anchor"] = slug
                else:
                    anchors_safe = False
                facts.metadata[len(facts.declarations)] = metadata
                facts.declarations.append(("markdown_heading", display, line))
            else:
                anchors_safe = False
                found, _ = _inline(title, title_start, location)
                links.extend(found)
            definition = False
            continue
        if _SETEXT.fullmatch(row) and paragraph is not None:
            anchors_safe = False
            paragraph = None
            continue
        if _THEMATIC.fullmatch(row):
            flush(physical)
            definition = False
            continue
        if _REF_DEFINITION.match(row):
            flush(physical)
            definition = True
            continue
        if not definition and paragraph is None:
            paragraph = start

    flush(len(source))
    if front_matter:
        facts.diagnostics.append(Diagnostic("unclosed_markdown_front_matter", 1, bom + 1))
    anchors_safe &= all(count == 1 for count in Counter(headings).values())
    if not anchors_safe:
        for metadata in facts.metadata.values():
            metadata.pop("anchor", None)
    facts.resolver_data = DocumentFacts(anchors_safe, tuple(headings), tuple(links))
    return facts
