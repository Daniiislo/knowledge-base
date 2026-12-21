"""Scan Vue SFC blocks, literal script imports, and bounded template tags."""

from collections import defaultdict
from dataclasses import dataclass, field
import re

from tree_sitter import Node

from tools.source_map.adapters.tree_sitter import parse_root
from tools.source_map.models import Diagnostic, FileFacts
from tools.source_map.adapters.javascript.extract import GRAMMAR as TS_GRAMMAR, TSX_GRAMMAR
from tools.source_map.adapters.javascript.extract import TypeScriptFacts, graph_facts_from_tree, javascript_facts_from_tree
from tools.source_map.adapters.dotnet.webforms.extract import _Reader as _PositionReader
from tools.source_map.adapters.dotnet.webforms.extract import _opaque_end


_NAME = re.compile(rb"[A-Za-z][A-Za-z0-9_.:-]*")
_ATTR = re.compile(rb"[^\s=<>/'\"]+")
_UNQUOTED = re.compile(rb"[^\s=<>\"'`]+")
_UNSAFE_KEYS = {"__proto__", "prototype", "constructor"}
_TAG_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_BINDING = re.compile(r"[$A-Za-z_][$A-Za-z_0-9]*")
_WHITE = b" \t\r\n\f"
_TEMPLATE_TOKEN = re.compile(rb"<|\{\{")
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
_RAW = frozenset("script style textarea title iframe xmp noembed noframes noscript plaintext".split())
_NATIVE = frozenset(("""
a abbr address article aside audio b bdi bdo blockquote body button canvas caption cite code
colgroup data datalist dd del details dfn dialog div dl dt em fieldset figcaption figure footer form
h1 h2 h3 h4 h5 h6 head header hgroup html i ins kbd label legend li main map mark menu meter nav ol
optgroup option output p picture pre progress q rp rt ruby s samp search section select small span strong
sub summary sup table tbody td th thead time tr u ul var video center font marquee nobr
svg animate animatemotion animatetransform circle clippath defs desc ellipse filter foreignobject g
image line lineargradient marker mask path pattern polygon polyline radialgradient rect stop switch
symbol text textpath transform tspan use view feblend fecolormatrix fecomponenttransfer fecomposite
feconvolvematrix fediffuselighting fedisplacementmap fedistantlight fedropshadow feflood fefunca fefuncb
fefuncg fefuncr fegaussianblur feimage femerge femergenode femorphology feoffset fepointlight
fespecularlighting fespotlight fetile feturbulence math annotation annotation-xml maction math
merror mfenced mfrac mi mmultiscripts mn mo mover mpadded mphantom mroot mrow ms mspace msqrt
mstyle msub msubsup msup mtable mtd mtext mtr munder munderover
template slot transition transition-group keep-alive teleport suspense
""").split()) | _VOID | _RAW


@dataclass(frozen=True)
class Block:
    kind: str
    location: tuple[int, int]
    status: str


@dataclass(frozen=True)
class ModuleImport:
    location: tuple[int, int]
    specifier: str | None
    default_binding: str | None
    type_only: bool


@dataclass(frozen=True)
class Registration:
    name: str
    binding: str | None
    location: tuple[int, int]


@dataclass(frozen=True)
class Tag:
    name: str
    location: tuple[int, int]
    conditional: bool
    reason: str | None = None


@dataclass
class VueFacts:
    blocks: list[Block] = field(default_factory=list)
    imports: list[ModuleImport] = field(default_factory=list)
    registrations: dict[str, list[Registration]] | None = None
    tags: list[Tag] = field(default_factory=list)
    malformed: bool = False
    compiler_version: int | None = None


@dataclass(frozen=True)
class _Element:
    name: str
    end: int
    attrs: dict[str, list[bytes | None]]
    closing: bool
    self_closing: bool


def _space(source: bytes, cursor: int) -> int:
    while cursor < len(source) and source[cursor] in _WHITE:
        cursor += 1
    return cursor


def _element(source: bytes, offset: int) -> _Element | None:
    closing = source.startswith(b"</", offset)
    match = _NAME.match(source, offset + (2 if closing else 1))
    if match is None:
        return None
    name = match.group().decode("ascii")
    attrs = defaultdict(list)
    cursor = match.end()
    while (cursor := _space(source, cursor)) < len(source):
        if source[cursor:cursor + 1] == b">":
            return _Element(name, cursor + 1, attrs, closing, False)
        if not closing and source.startswith(b"/>", cursor):
            return _Element(name, cursor + 2, attrs, closing, True)
        attr = _ATTR.match(source, cursor)
        if closing or attr is None:
            return None
        attr_name = attr.group().decode("utf-8").lower()
        cursor = _space(source, attr.end())
        value = None
        if source[cursor:cursor + 1] == b"=":
            cursor = _space(source, cursor + 1)
            if source[cursor:cursor + 1] in {b"'", b'"'}:
                end = source.find(source[cursor:cursor + 1], cursor + 1)
                if end == -1:
                    return None
                value = source[cursor + 1:end]
                cursor = end + 1
            elif (bare := _UNQUOTED.match(source, cursor)) is not None:
                value = bare.group()
                cursor = bare.end()
            else:
                return None
        attrs[attr_name].append(value)
    return None


def _raw_close(source: bytes, cursor: int, name: str) -> tuple[int, int] | None:
    # Vue 2 treats these SFC blocks as raw text, bounded by their matching closing tag.
    closer = re.compile(rb"</" + name.encode("ascii") + rb"\s*>", re.IGNORECASE)
    found = closer.search(source, cursor)
    return (found.start(), found.end()) if found is not None else None


def _interpolation_end(source: bytes, cursor: int) -> int | None:
    """Fence simple interpolation; opaque/ambiguous JS forms stop navigation safely."""
    stack = []
    opening = {ord("("): ord(")"), ord("["): ord("]"), ord("{"): ord("}")}
    while cursor < len(source):
        if not stack and source.startswith(b"}}", cursor):
            return cursor + 2
        char = source[cursor]
        if char in b"'\"":
            quote = char
            cursor += 1
            while cursor < len(source) and source[cursor] != quote:
                cursor += 2 if source[cursor] == ord("\\") else 1
            cursor += 1
            continue
        if char in b"`/":
            # Template literals, regular expressions and division need a JS expression parser.
            return None
        if char in opening:
            stack.append(opening[char])
        elif char in b")]}":
            if not stack or stack.pop() != char:
                return None
        cursor += 1
    return None


def _source_text(source: bytes, node: Node) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8")


def _quoted(source: bytes, node: Node | None) -> str | None:
    if node is not None and node.type == "string":
        children = node.named_children
        if len(children) == 1 and children[0].type == "string_fragment":
            return _source_text(source, children[0])
    return None


def _has_token(node: Node, token: str) -> bool:
    return any(child.type == token and not child.is_named for child in node.children)


def _key(source: bytes, node: Node | None) -> str | None:
    if node is not None and node.type in {"property_identifier", "shorthand_property_identifier"}:
        name = _source_text(source, node)
        return name if "\\" not in name else None
    return _quoted(source, node)


def _runtime_default_imports(lexical: TypeScriptFacts) -> set[str]:
    scope = lexical.scopes[0]
    allowed = {name for name, bindings in scope.bindings.items()
               if len(bindings) == 1 and bindings[0].kind == "import" and bindings[0].name == "default"}
    # A local shadow in a nested scope does not invalidate the file's imported name.
    for write in lexical.writes:
        if write.receiver is not None or write.name not in allowed:
            continue
        level = write.scope
        while level is not None and write.name not in lexical.scopes[level].bindings:
            level = lexical.scopes[level].parent
        if level == 0:
            allowed.remove(write.name)
    return allowed


class _Reader:
    def __init__(self, source: bytes):
        self.source = source
        self.positions = _PositionReader(source)
        self.data = VueFacts()
        self.diagnostics: list[Diagnostic] = []

    def diagnostic(self, reason: str, offset: int) -> None:
        self.diagnostics.append(Diagnostic(reason, *self.positions.position(offset)))

    def tags(self, template: _Element, *, observe: bool) -> tuple[int, int] | None:
        # The stack preserves suppression/conditional state across nested native markup.
        stack = [(template.name.lower(), not observe, False)]
        cursor = template.end
        while (match := _TEMPLATE_TOKEN.search(self.source, cursor)) is not None:
            pos = match.start()
            if match.group() == b"{{":
                end = _interpolation_end(self.source, match.end())
                if end is None:
                    return None
                cursor = end
                continue
            if (end := _opaque_end(self.source, pos)) is not None:
                if end == -1:
                    return None
                cursor = end
                continue
            item = _element(self.source, pos)
            if item is None:
                if self.source[pos:pos + 2] in {b"</", b"<!", b"<?"} or _NAME.match(self.source, pos + 1):
                    return None
                cursor = pos + 1
                continue
            cursor = item.end
            name = item.name.lower()
            parent, suppressed, conditional = stack[-1]
            if item.closing:
                if name != parent:
                    return None
                stack.pop()
                if not stack:
                    return pos, cursor
                continue
            # Vue 2 removes modifiers before interpreting built-in directive names.
            keys = {key.split(".", 1)[0] for key in item.attrs}
            conditional |= bool(keys & {"v-if", "v-else", "v-else-if", "v-for"})
            suppressed |= bool(keys & {"v-pre", "v-html", "v-text", "slot", "slot-scope", "scope"})
            suppressed |= name == "slot" or any(key.startswith(("#", "v-slot")) for key in keys)
            dynamic = (name == "component" or bool(keys & {"is", ":is", "v-bind:is", "v-bind"})
                       or any(key.startswith((":[", "v-bind:[")) for key in keys))
            if not suppressed and (dynamic or name not in _NATIVE) and _TAG_KEY.fullmatch(item.name):
                reason = "dynamic_component_selector" if dynamic else None
                self.data.tags.append(Tag(item.name, self.positions.position(pos), conditional, reason))
            if item.self_closing or name in _VOID:
                continue
            if name in _RAW:
                scope = _raw_close(self.source, cursor, name)
                if scope is None:
                    return None
                cursor = scope[1]
            else:
                stack.append((name, suppressed, conditional))
        return None

    def import_statement(self, source: bytes, node: Node, origin: int,
                         runtime_imports: set[str]) -> None:
        literal = node.child_by_field_name("source")
        clause = next((child for child in node.named_children if child.type == "import_clause"), None)
        type_only = _has_token(node, "type")
        default = None
        if clause is not None and not type_only:
            direct = [child for child in clause.named_children if child.type == "identifier"]
            if len(direct) == 1:
                default = _source_text(source, direct[0])
            elif not direct:
                named = next((child for child in clause.named_children if child.type == "named_imports"), None)
                if named is not None:
                    matches = [child.child_by_field_name("alias") for child in named.named_children
                               if child.type == "import_specifier" and not _has_token(child, "type")
                               and (name := child.child_by_field_name("name")) is not None
                               and _source_text(source, name) == "default"]
                    if len(matches) == 1 and matches[0] is not None:
                        default = _source_text(source, matches[0])
        valid = not any(child.type in {"import_attribute", "import_require_clause"} for child in node.named_children)
        if default not in runtime_imports:
            default = None
        if literal is not None:
            self.data.imports.append(ModuleImport(
                self.positions.position(origin + node.start_byte),
                _quoted(source, literal) if valid else None, default if valid else None, type_only,
            ))

    def registry(self, source: bytes, root: Node, origin: int) -> None:
        default = [node.child_by_field_name("value") for node in root.named_children
                   if node.type == "export_statement" and _has_token(node, "default")]
        if len(default) != 1 or default[0] is None or default[0].type != "object":
            return
        registries = []
        for entry in default[0].named_children:
            if entry.type == "comment":
                continue
            if entry.type == "shorthand_property_identifier":
                key = _key(source, entry)
                if key is None or key == "components" or key in _UNSAFE_KEYS:
                    return
                continue
            if entry.type not in {"pair", "method_definition"}:
                return  # Spread or unknown key can replace the entire components option.
            key_node = entry.child_by_field_name("key") or entry.child_by_field_name("name")
            key = _key(source, key_node)
            if key is None or key in _UNSAFE_KEYS:
                return
            if key == "components":
                registries.append(entry.child_by_field_name("value"))
        if not registries:
            self.data.registrations = {}
            return
        if len(registries) != 1 or registries[0] is None or registries[0].type != "object":
            return

        values: dict[str, list[Registration]] = defaultdict(list)
        for field in registries[0].named_children:
            if field.type == "comment":
                continue
            if field.type == "shorthand_property_identifier":
                key, binding = _key(source, field), _key(source, field)
                location = field.start_byte
            elif field.type == "pair":
                key_node = field.child_by_field_name("key")
                key = _key(source, key_node)
                rhs = field.child_by_field_name("value")
                binding = _source_text(source, rhs) if rhs is not None and rhs.type == "identifier" else None
                location = key_node.start_byte if key_node is not None else field.start_byte
            else:
                return  # Spread, computed, or method registration is outside the contract.
            if key is None or key in _UNSAFE_KEYS or not _TAG_KEY.fullmatch(key):
                return
            if binding is not None and not _BINDING.fullmatch(binding):
                binding = None
            values[key].append(Registration(key, binding, self.positions.position(origin + location)))
        self.data.registrations = dict(values)

    def script(self, source_start: int, source_end: int, language: bytes) -> None:
        body = self.source[source_start:source_end]
        root = parse_root(body, TS_GRAMMAR if language == b"ts" else TSX_GRAMMAR)
        if root.has_error:
            self.diagnostic("unsupported_vue_script_syntax", source_start)
            return
        extracted = (graph_facts_from_tree(root, body) if language == b"ts"
                     else javascript_facts_from_tree(root, body))
        lexical = extracted.resolver_data
        assert isinstance(lexical, TypeScriptFacts)
        if lexical.javascript_syntax_unverified:
            self.diagnostic("unsupported_vue_script_syntax", source_start)
            return
        runtime_imports = _runtime_default_imports(lexical)
        for node in root.named_children:
            if node.type == "import_statement":
                self.import_statement(body, node, source_start, runtime_imports)
        self.registry(body, root, source_start)

    def read(self) -> FileFacts:
        cursor = 3 if self.source.startswith(b"\xef\xbb\xbf") else 0
        scripts = []
        templates = 0
        while (cursor := _space(self.source, cursor)) < len(self.source):
            pos = cursor
            if (end := _opaque_end(self.source, pos)) is not None and end != -1:
                cursor = end
                continue
            if self.source[pos:pos + 1] != b"<" or (block := _element(self.source, pos)) is None or block.closing:
                self.diagnostic("unsupported_vue_sfc_boundary", pos)
                self.data.malformed = True
                break
            name = block.name.lower()
            status = "observed"
            lang_attr = block.attrs.get("lang", [b"js" if name == "script" else b"html"])
            language = lang_attr[0] if len(lang_attr) == 1 else None
            if name == "template":
                templates += 1
                status = "observed" if language == b"html" and "src" not in block.attrs else "unsupported_template"
                if block.self_closing:
                    span = block.end, block.end
                elif status == "observed":
                    span = self.tags(block, observe=True)
                else:
                    span = _raw_close(self.source, block.end, name)
            else:
                span = ((block.end, block.end) if block.self_closing
                        else _raw_close(self.source, block.end, name))
                if name == "script":
                    if "setup" in block.attrs or "src" in block.attrs or language not in {b"js", b"ts"}:
                        status = "unsupported_script"
                    scripts.append((block.end, span[0] if span is not None else block.end, language, status))
            self.data.blocks.append(Block(name, self.positions.position(pos), status))
            if span is None:
                self.diagnostic("unsupported_vue_sfc_boundary", pos)
                self.data.malformed = True
                break
            cursor = span[1]
        if len(scripts) == 1 and scripts[0][3] == "observed" and not self.data.malformed:
            start, stop, language, _ = scripts[0]
            self.script(start, stop, language)
        if templates > 1:
            self.diagnostic("ambiguous_vue_template", 0)
            self.data.tags.clear()
        if len(scripts) > 1:
            self.diagnostic("ambiguous_vue_script", 0)
        return FileFacts("vue", [], diagnostics=self.diagnostics, resolver_data=self.data)


def read_file_facts(source: bytes) -> FileFacts:
    """Use byte-level SFC boundaries and approved scripting grammars without executing source."""
    return _Reader(source).read()
