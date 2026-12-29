"""Read bounded Web Forms markup facts without an ASP.NET runtime."""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
import re

from tools.source_map.models import Diagnostic, FileFacts


_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_.:-]*")
_TAG_NAME = re.compile(rb"[A-Za-z][A-Za-z0-9_.:-]*")
_RAW_TAGS = {
    "script", "style", "textarea", "title", "template", "iframe", "xmp",
    "noembed", "noframes", "noscript", "plaintext",
}
_SPACE = b" \t\r\n\f"
_COMMON_EVENTS = {"oninit", "onload", "onprerender", "ondatabinding"}
_CONTROL_EVENTS = {
    "asp:button": {"onclick", "oncommand"},
    "asp:linkbutton": {"onclick", "oncommand"},
    "asp:imagebutton": {"onclick", "oncommand"},
    "asp:checkbox": {"oncheckedchanged"},
    "asp:radiobutton": {"oncheckedchanged"},
    "asp:textbox": {"ontextchanged"},
    "asp:dropdownlist": {"onselectedindexchanged"},
    "asp:listbox": {"onselectedindexchanged"},
    "asp:gridview": {"onrowcommand", "onrowdatabound", "onrowediting", "onrowdeleting"},
    "asp:datalist": {"onitemcommand", "onitemdatabound"},
    "asp:repeater": {"onitemcommand", "onitemdatabound"},
    "asp:listview": {"onitemcommand", "onitemdatabound"},
    "button": {"onserverclick"},
    "input": {"onserverclick"},
}
_EVENT_ARGS = {
    ("asp:button", "oncommand"): "CommandEventArgs",
    ("asp:linkbutton", "oncommand"): "CommandEventArgs",
    ("asp:imagebutton", "oncommand"): "CommandEventArgs",
    ("asp:imagebutton", "onclick"): "ImageClickEventArgs",
    ("asp:gridview", "onrowcommand"): "GridViewCommandEventArgs",
    ("asp:gridview", "onrowdatabound"): "GridViewRowEventArgs",
    ("asp:gridview", "onrowediting"): "GridViewEditEventArgs",
    ("asp:gridview", "onrowdeleting"): "GridViewDeleteEventArgs",
    ("asp:datalist", "onitemcommand"): "DataListCommandEventArgs",
    ("asp:datalist", "onitemdatabound"): "DataListItemEventArgs",
    ("asp:repeater", "onitemcommand"): "RepeaterCommandEventArgs",
    ("asp:repeater", "onitemdatabound"): "RepeaterItemEventArgs",
    ("asp:listview", "onitemcommand"): "ListViewCommandEventArgs",
    ("asp:listview", "onitemdatabound"): "ListViewItemEventArgs",
}


@dataclass(frozen=True)
class Attribute:
    location: tuple[int, int]
    value: str | None
    reason: str | None = None


@dataclass(frozen=True)
class Directive:
    name: str
    attributes: dict[str, Attribute]


@dataclass(frozen=True)
class Reference:
    kind: str
    attribute: str
    location: tuple[int, int]
    value: str | None
    reason: str | None = None
    server: bool = True
    event_args: str | None = None


@dataclass
class WebFormsFacts:
    directives: list[Directive] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    control_uses: list[tuple[str, tuple[int, int]]] = field(default_factory=list)
    malformed: bool = False
    has_base_tag: bool = False


def _server_end(source: bytes, start: int) -> int:
    """Return the index just after a server block, or -1 if unterminated."""
    marker = b"--%>" if source.startswith(b"<%--", start) else b"%>"
    end = source.find(marker, start + (4 if marker == b"--%>" else 2))
    return end + len(marker) if end != -1 else -1


def _opaque_end(source: bytes, start: int, *, allow_directive: bool = False) -> int | None:
    for opener, marker in ((b"<!--", b"-->"), (b"<![CDATA[", b"]]>")):
        if source.startswith(opener, start):
            end = source.find(marker, start + len(opener))
            return end + len(marker) if end != -1 else -1
    if source.startswith(b"<%", start) and not (allow_directive and source.startswith(b"<%@", start)):
        return _server_end(source, start)
    return None


def _tag_end(source: bytes, start: int, marker: bytes) -> int:
    """Find a terminator outside quoted values and embedded ASP blocks."""
    quote = 0
    while start < len(source):
        char = source[start]
        if marker != b"%>" and source.startswith(b"<%", start):
            start = _server_end(source, start)
            if start == -1:
                return -1
            continue
        if quote:
            if char == quote:
                quote = 0
        elif char in b"'\"":
            quote = char
        elif source.startswith(marker, start):
            return start
        elif char == ord("<"):
            return -1
        start += 1
    return -1


def _raw_end(source: bytes, cursor: int, name: str) -> int:
    closing = re.compile(rb"</" + name.encode("ascii") + rb"\s*>", re.IGNORECASE)
    match = closing.search(source, cursor)
    return match.end() if match is not None else -1


def _template_end(source: bytes, cursor: int) -> int:
    # Template is inert for this reader, but unlike script/style it can nest.
    depth = 1
    closing = re.compile(rb"</template\s*>", re.IGNORECASE)
    while (start := source.find(b"<", cursor)) != -1:
        if (end := _opaque_end(source, start)) is not None:
            if end == -1:
                return -1
            cursor = end
            continue
        if source.startswith((b"<!", b"<?"), start):
            return -1  # Unsupported declarations cannot establish the inert closing boundary.
        if (match := closing.match(source, start)) is not None:
            depth -= 1
            cursor = match.end()
            if not depth:
                return cursor
            continue
        tag = _TAG_NAME.match(source, start + 1)
        if tag is None:
            cursor = start + 1
            continue
        end = _tag_end(source, tag.end(), b">")
        if end == -1:
            return -1
        cursor = end + 1
        name = tag.group().decode("ascii").lower()
        if name == "template":
            depth += 1
        elif name in _RAW_TAGS:
            cursor = _raw_end(source, cursor, name)
            if cursor == -1:
                return -1
    return -1


def _skip_space(source: bytes, start: int, end: int) -> int:
    while start < end and source[start] in _SPACE:
        start += 1
    return start


class _Reader:
    def __init__(self, source: bytes):
        self.source = source
        self.line_starts = [0, *(m.end() for m in re.finditer(rb"\r\n|[\r\n]", source))]
        self.data = WebFormsFacts()
        self.diagnostics: list[Diagnostic] = []

    def position(self, offset: int) -> tuple[int, int]:
        line = bisect_right(self.line_starts, offset)
        return line, offset - self.line_starts[line - 1] + 1

    def _quoted(self, start: int, end: int) -> tuple[str | None, int]:
        quote = self.source[start]
        start += 1
        cursor = start
        while cursor < end:
            if self.source.startswith(b"<%", cursor):
                cursor = _server_end(self.source, cursor)
                if cursor == -1:
                    return None, end
                continue
            if self.source[cursor] == quote:
                raw = self.source[start:cursor]
                # Treat entity/embedded/literal markup as opaque rather than decoding it.
                value = raw.decode("utf-8") if not any(x in raw for x in b"<>&\r\n") else None
                return value, cursor + 1
            cursor += 1
        return None, end

    def attributes(self, start: int, end: int) -> dict[str, Attribute] | None:
        grouped: dict[str, list[Attribute]] = defaultdict(list)
        while (start := _skip_space(self.source, start, end)) < end:
            if start == end - 1 and self.source[start] == ord("/"):
                break
            # Embedded markup can inject attributes dynamically; trust no siblings in this tag.
            match = _NAME.match(self.source, start, end)
            if match is None:
                return None
            name = match.group().decode("ascii").lower()
            cursor = _skip_space(self.source, match.end(), end)
            value = None
            if cursor < end and self.source[cursor] == ord("="):
                cursor = _skip_space(self.source, cursor + 1, end)
                if cursor < end and self.source[cursor] in b"'\"":
                    value, cursor = self._quoted(cursor, end)
                else:
                    # Unquoted/boolean values do not establish supported static evidence.
                    while cursor < end and self.source[cursor] not in _SPACE:
                        cursor += 1
            grouped[name].append(Attribute(self.position(start), value))
            start = cursor
        return {name: entries[0] if len(entries) == 1
                else Attribute(entries[0].location, None, "ambiguous_attribute")
                for name, entries in grouped.items()}

    def mark(self, kind: str, attr: str, entry: Attribute, *, server: bool = True,
             event_args: str | None = None) -> None:
        self.data.references.append(Reference(
            kind, attr, entry.location, entry.value, entry.reason, server, event_args,
        ))

    def read_tag(self, name: str, offset: int, attributes: dict[str, Attribute]) -> None:
        runat = attributes.get("runat")
        if runat is not None and (runat.value or "").lower() != "server":
            return  # An ambiguous or unsupported execution context isn't a client resource.
        server = runat is not None
        if name == "script" and (src := attributes.get("src")) is not None and not server:
            self.mark("script", "src", src, server=False)
        if name == "link" and (rel := attributes.get("rel")) is not None:
            if "stylesheet" in (rel.value or "").lower().split() and (href := attributes.get("href")) is not None:
                self.mark("stylesheet", "href", href, server=server)
        if name == "base" and "href" in attributes:
            self.data.has_base_tag = True
        if server and ":" in name and not name.startswith("asp:"):
            self.data.control_uses.append((name, self.position(offset)))
        if server:
            allowed = _CONTROL_EVENTS.get(name, set())
            input_type = attributes.get("type")
            input_kind = (input_type.value or "").lower() if input_type is not None else ""
            if name == "input" and input_kind not in {"button", "submit", "reset", "image"}:
                return
            if name.startswith("asp:"):
                allowed = allowed | _COMMON_EVENTS
            for attr, entry in attributes.items():
                if attr in allowed:
                    event_args = _EVENT_ARGS.get((name, attr), "EventArgs")
                    if name == "input" and input_kind == "image":
                        event_args = "ImageClickEventArgs"
                    self.mark("handles_event", attr, entry, event_args=event_args)

    def malformed(self, offset: int, reason: str) -> None:
        self.data.malformed = True
        self.diagnostics.append(Diagnostic(reason, *self.position(offset)))

    def read(self) -> FileFacts:
        cursor = 0
        while (start := self.source.find(b"<", cursor)) != -1:
            if (end := _opaque_end(self.source, start, allow_directive=True)) is not None:
                if end == -1:
                    self.malformed(start, "unterminated_markup")
                    break
                cursor = end
                continue
            if self.source.startswith((b"<!", b"<?"), start):
                # Stop rather than tokenize apparent tags hidden in a DTD/internal subset.
                end = _tag_end(self.source, start + 2, b">")
                if end == -1 or b"[" in self.source[start + 2:end]:
                    self.malformed(start, "unsupported_markup_declaration")
                    break
                cursor = end + 1
                continue
            directive = self.source.startswith(b"<%@", start)
            opening = _skip_space(self.source, start + 3, len(self.source)) if directive else start + 1
            tagged = _TAG_NAME.match(self.source, opening)
            if tagged is None:
                cursor = start + 1
                continue
            name = tagged.group().decode("ascii").lower()
            marker = b"%>" if directive else b">"
            end = _tag_end(self.source, tagged.end(), marker)
            if end == -1:
                self.malformed(start, "unterminated_markup")
                break
            cursor = end + len(marker)
            if directive and name in {"page", "control", "master", "register"}:
                attributes = self.attributes(tagged.end(), end)
                if attributes is None:
                    self.malformed(start, "unsupported_markup_attributes")
                else:
                    self.data.directives.append(Directive(name, attributes))
            elif not directive:
                attributes = self.attributes(tagged.end(), end)
                if attributes is not None:
                    self.read_tag(name, start, attributes)
                # Do not scan tag-like strings inside raw-text bodies.
                if name in _RAW_TAGS:
                    cursor = (_template_end(self.source, cursor) if name == "template"
                              else _raw_end(self.source, cursor, name))
                    if cursor == -1:
                        self.malformed(start, "unterminated_markup")
                        break
        return FileFacts("webforms", [], diagnostics=self.diagnostics, resolver_data=self.data)


def read_file_facts(source: bytes) -> FileFacts:
    """Collect only eligible declarative navigation facts."""
    return _Reader(source).read()
