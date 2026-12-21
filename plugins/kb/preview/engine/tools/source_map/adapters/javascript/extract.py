"""Collect TypeScript and JavaScript syntax facts without resolving project paths."""

from dataclasses import dataclass, field
import re

from tree_sitter import Node

from tools.source_map.adapters.tree_sitter import Grammar, parse_root
from tools.source_map.models import CallSite, Diagnostic, FileFacts


GRAMMAR = Grammar("tree_sitter_typescript", "language_typescript")
TSX_GRAMMAR = Grammar("tree_sitter_typescript", "language_tsx")

_DECLARATION_KINDS = {
    "class_declaration": "class",
    "abstract_class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "type_alias_declaration": "type_alias",
    "internal_module": "namespace",
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "function_signature": "function",
    "method_definition": "method",
    "method_signature": "method",
    "abstract_method_signature": "method",
    "public_field_definition": "field",
    "property_signature": "property",
    "enum_assignment": "enum_member",
}
_FUNCTION_VALUES = {"arrow_function", "function_expression", "generator_function"}
_FUNCTION_SCOPES = _FUNCTION_VALUES | {
    "function_declaration", "generator_function_declaration", "method_definition",
}
_BLOCK_SCOPES = {
    "statement_block", "for_statement", "for_in_statement", "catch_clause", "switch_body",
}
_SIMPLE_NAMES = {"identifier", "type_identifier", "property_identifier", "private_property_identifier"}
_TYPE_DECLARATIONS = {"interface", "type_alias"}
# A TypeScript grammar accepts some shapes that are invalid or have a different meaning in JS.
_JS_UNCERTAIN_NODES = {
    "abstract_class_declaration", "abstract_method_signature", "accessibility_modifier",
    "ambient_declaration", "as_expression", "enum_declaration", "function_signature",
    "import_alias", "import_require_clause", "interface_declaration", "internal_module",
    "method_signature", "non_null_expression", "optional_parameter", "satisfies_expression",
    "type_alias_declaration", "type_annotation",
    "type_arguments", "type_assertion", "type_parameters",
}


@dataclass(frozen=True)
class Binding:
    kind: str
    declaration: int | None = None
    source: str | None = None
    name: str | None = None
    starts_at: int = 0
    origin_scope: int = 0


@dataclass
class Scope:
    parent: int | None
    function_scope: int
    bindings: dict[str, list[Binding]] = field(default_factory=dict)


@dataclass(frozen=True)
class ModuleReference:
    source: str | None
    spelling: str
    line: int
    byte_column: int
    kind: str
    type_only: bool


@dataclass(frozen=True)
class CallContext:
    scope: int
    class_owner: int | None
    static: bool
    offset: int
    direct: bool


@dataclass(frozen=True)
class TypeRelationship:
    owner: int
    scope: int
    name: str
    relation: str
    line: int
    byte_column: int


@dataclass(frozen=True)
class Write:
    scope: int
    name: str | None
    receiver: str | None = None
    qualifiers: tuple[str, ...] = ()
    class_owner: int | None = None
    static: bool = False
    prototype: bool = False


@dataclass
class TypeScriptFacts:
    scopes: list[Scope] = field(default_factory=lambda: [Scope(None, 0)])
    modules: list[ModuleReference] = field(default_factory=list)
    exports: dict[str, list[Binding]] = field(default_factory=dict)
    stars: list[str | None] = field(default_factory=list)
    members: dict[tuple[int, bool, str], list[int]] = field(default_factory=dict)
    writes: list[Write] = field(default_factory=list)
    calls: list[CallContext] = field(default_factory=list)
    types: list[TypeRelationship] = field(default_factory=list)
    has_syntax_error: bool = False
    javascript_syntax_unverified: bool = False

    @property
    def runtime_uncertain(self) -> bool:
        return self.has_syntax_error or self.javascript_syntax_unverified


@dataclass(frozen=True)
class _Context:
    scope: int = 0
    owner: int | None = None
    class_owner: int | None = None
    static: bool = False
    ambient: bool = False


def _field(node: Node | None, name: str) -> Node | None:
    return node.child_by_field_name(name) if node is not None else None


def _child(node: Node, kind: str) -> Node | None:
    return next((child for child in node.named_children if child.type == kind), None)


def _token(node: Node, kind: str) -> bool:
    return any(child.type == kind and not child.is_named for child in node.children)


def _position(node: Node) -> tuple[int, int]:
    return node.start_point.row + 1, node.start_point.column + 1


def _bound_names(pattern: Node | None):
    # Only declaration positions bind a name; object keys and defaults do not.
    pending = [pattern] if pattern is not None else []
    while pending:
        node = pending.pop()
        if node.type in {"identifier", "shorthand_property_identifier_pattern"}:
            if not node.is_missing:
                yield node
        elif node.type in {"assignment_pattern", "object_assignment_pattern"}:
            left = _field(node, "left")
            if left is not None:
                pending.append(left)
        elif node.type == "pair_pattern":
            value = _field(node, "value")
            if value is not None:
                pending.append(value)
        elif node.type in {"array_pattern", "object_pattern", "rest_pattern"}:
            pending.extend(reversed(node.named_children))


def _type_asserted_arrow(value: Node | None) -> Node | None:
    """Recognize a const arrow wrapped in a type assertion, not a value cast."""
    if value is None or value.type != "as_expression" or value.has_error:
        return None
    components = [child for child in value.named_children if child.type != "comment"]
    if len(components) != 2 or components[1].type != "type_identifier":
        return None
    operand = components[0]
    if operand.type != "parenthesized_expression":
        return None
    enclosed = [child for child in operand.named_children if child.type != "comment"]
    return enclosed[0] if len(enclosed) == 1 and enclosed[0].type == "arrow_function" else None


def _valid_call_signature_layout(source: bytes, object_type: Node) -> bool:
    """Prove a narrow Tree-sitter ambiguity without accepting malformed TypeScript."""
    prefix = b"type _ = "
    fragment = bytearray(prefix + source[object_type.start_byte:object_type.end_byte])
    separators: set[int] = set()
    for member in object_type.named_children:
        if not member.has_error:
            continue
        if member.type != "call_signature":
            return False
        # Recover only new-line generic overloads that the grammar swallowed
        # into the preceding call signature. Preserve all source coordinates.
        offset = len(prefix) + member.start_byte - object_type.start_byte
        end = len(prefix) + member.end_byte - object_type.start_byte
        matches = tuple(re.finditer(rb"\r?\n[ \t]+(?=<)", fragment[offset:end]))
        if not matches:
            return False
        for match in matches:
            separator = offset + match.end() - 1
            separators.add(separator)
            fragment[separator] = ord(";")

    if not separators:
        return False
    root = parse_root(bytes(fragment), GRAMMAR)
    if root.has_error or len(root.named_children) != 1:
        return False
    body = _field(root.named_children[0], "value")
    if body is None or body.type != "object_type":
        return False
    # A clean parse alone is insufficient: every change must separate two
    # direct call signatures, not repair an arbitrary nested type expression.
    tokens = [child for child in body.children if child.type != "comment"]
    proven = {token.start_byte for previous, token, following in zip(tokens, tokens[1:], tokens[2:])
              if token.type == ";" and previous.type == following.type == "call_signature"}
    return separators <= proven


def _is_type_alias_object(node: Node) -> bool:
    # Restrict recovery to type aliases, including their intersections and
    # nested property types. Never whitelist a path through a value expression.
    parent = node.parent
    while parent is not None and parent.type in {
        "intersection_type", "type_annotation", "property_signature", "object_type",
    }:
        node, parent = parent, parent.parent
    return (parent is not None and parent.type == "type_alias_declaration"
            and _field(parent, "value") == node)


def _recovered_call_signature_objects(root: Node, source: bytes) -> set[Node]:
    """Return proven type-only recovery islands, or none if any error is uncertain."""
    recovered = set()
    pending = [root]
    while pending:
        node = pending.pop()
        if node.is_error or node.is_missing:
            return set()
        if (node.type == "object_type" and _is_type_alias_object(node)
                and _valid_call_signature_layout(source, node)):
            recovered.add(node)
            continue
        pending.extend(child for child in node.children if child.has_error)
    return recovered


class _Extractor:
    def __init__(self, source: bytes, root: Node, language: str = "typescript", *, commonjs: bool = False):
        self.source = source
        self.commonjs = commonjs
        recovered = (_recovered_call_signature_objects(root, source)
                     if language == "typescript" and root.has_error else set())
        self.recovered_type_objects = recovered
        self.data = TypeScriptFacts(has_syntax_error=root.has_error and not recovered)
        self.facts = FileFacts(language, [], resolver_data=self.data)
        self.assigned_values: dict[Node, int] = {}
        self.names: dict[int, str] = {}

    def text(self, node: Node) -> str:
        return self.source[node.start_byte:node.end_byte].decode("utf-8")

    def snippet(self, node: Node) -> str:
        end = min(node.end_byte, node.start_byte + 160)
        return self.source[node.start_byte:end].decode("utf-8", errors="replace")

    def string(self, node: Node | None) -> str | None:
        # Escapes require JS decoding, not Python or JSON escape semantics.
        if node is not None and node.type == "string" and not node.has_error:
            children = node.named_children
            if len(children) == 1 and children[0].type == "string_fragment":
                return self.text(children[0])
        return None

    def simple_name(self, node: Node | None) -> str | None:
        if node is None or node.type not in _SIMPLE_NAMES | {"shorthand_property_identifier_pattern"} or node.is_missing:
            return None
        name = self.text(node)
        if "\\" not in name:
            return name

        def decode(match: re.Match) -> str:
            codepoint = int(match.group(1) or match.group(2), 16)
            return chr(codepoint) if codepoint <= 0x10FFFF and not 0xD800 <= codepoint <= 0xDFFF else "\\"

        name = re.sub(r"\\u(?:\{([\da-fA-F]{1,6})\}|([\da-fA-F]{4}))", decode, name)
        return name if "\\" not in name else None

    def scope(self, parent: int, *, function: bool = False) -> int:
        scopes = self.data.scopes
        index = len(scopes)
        scopes.append(Scope(parent, index if function else scopes[parent].function_scope))
        return index

    def bind(self, scope: int, name: str, binding: Binding) -> None:
        self.data.scopes[scope].bindings.setdefault(name, []).append(binding)

    def export(self, name: str, binding: Binding) -> None:
        self.data.exports.setdefault(name, []).append(binding)

    def declare(self, kind: str, name: str, at: Node, owner: int | None,
                *, static: bool = False, ambient: bool = False) -> int:
        index = len(self.facts.declarations)
        line, column = _position(at)
        qualified = name if owner is None else f"{self.names[owner]}.{name}"
        self.names[index] = qualified
        self.facts.declarations.append((kind, name, line))
        self.facts.metadata[index] = {
            "qualified_name": qualified,
            "byte_column": column,
            **({"static": True} if static else {}),
            **({"ambient": True} if ambient else {}),
        }
        if owner is not None:
            relation = {"method": "method", "constructor": "method", "field": "field",
                        "property": "property"}.get(kind, "contains")
            self.facts.relationships.append((owner, index, relation))
        return index

    @staticmethod
    def _module_top(node: Node) -> bool:
        parent = node.parent
        return parent is not None and parent.type == "program"

    def import_statement(self, node: Node, scope: int) -> None:
        clause = _child(node, "import_clause")
        require = _child(node, "import_require_clause")
        source_node = _field(node, "source") or _field(require, "source")
        source = self.string(source_node)
        type_only = _token(node, "type")
        if source_node is not None:
            self.data.modules.append(ModuleReference(
                source, source or self.snippet(source_node), *_position(node),
                "import_equals" if require else "import", type_only,
            ))
        if require is not None:
            ident = _child(require, "identifier")
            if ident is not None:
                self.bind(scope, self.simple_name(ident) or self.text(ident), Binding("unknown"))
        if clause is None:
            return
        for entry in clause.named_children:
            if entry.type == "identifier":
                self.bind(scope, self.simple_name(entry) or self.text(entry), Binding(
                    "type_only" if type_only else "import", source=source, name="default",
                ))
            elif entry.type == "namespace_import":
                ident = _child(entry, "identifier")
                if ident is not None:
                    self.bind(scope, self.simple_name(ident) or self.text(ident), Binding(
                        "type_only" if type_only else "module", source=source,
                    ))
            elif entry.type == "named_imports":
                for spec in entry.named_children:
                    name = _field(spec, "name")
                    local = _field(spec, "alias") or name
                    if name is not None and local is not None and not local.is_missing:
                        imported_name = self.simple_name(name) or self.string(name)
                        kind = "type_only" if type_only or _token(spec, "type") else "import"
                        self.bind(scope, self.simple_name(local) or self.text(local), Binding(kind, source=source, name=imported_name))

    def export_statement(self, node: Node, context: _Context) -> None:
        source_node = _field(node, "source")
        source = self.string(source_node)
        type_only = _token(node, "type") or node.has_error
        if source_node is not None:
            self.data.modules.append(ModuleReference(
                source, source or self.snippet(source_node), *_position(node), "reexport", type_only,
            ))
        if not self._module_top(node):
            return
        specifiers = _child(node, "export_clause")
        namespace = _child(node, "namespace_export")
        value = _field(node, "value")
        if specifiers is not None:
            for spec in specifiers.named_children:
                name = _field(spec, "name")
                public = _field(spec, "alias") or name
                if name is None or public is None:
                    continue
                original = self.simple_name(name) or self.string(name)
                exported = self.simple_name(public) or self.string(public)
                if exported is not None:
                    kind = ("type_only" if type_only or _token(spec, "type")
                            else "import" if source_node is not None else "local")
                    self.export(exported, Binding(kind, source=source, name=original))
        elif namespace is not None:
            ident = _child(namespace, "identifier")
            if ident is not None:
                self.export(self.simple_name(ident) or self.text(ident), Binding(
                    "type_only" if type_only else "module", source=source,
                ))
        elif source_node is not None and _token(node, "*") and not type_only:
            self.data.stars.append(source)
        elif value is not None and _token(node, "default"):
            name = self.simple_name(value)
            if name is not None:
                self.export("default", Binding("local", name=name))
            elif value.type in _FUNCTION_VALUES or value.type == "class":
                kind = "class" if value.type == "class" else "function"
                symbol = self.declare(kind, "default", value, context.owner)
                self.assigned_values[value] = symbol
                self.export("default", Binding("symbol", declaration=symbol))
            else:
                self.export("default", Binding("unknown"))

    def publish_declaration(self, node: Node, name: str, binding: Binding) -> None:
        parent = node.parent
        if parent is not None and parent.type == "lexical_declaration":
            parent = parent.parent
        if parent is not None and parent.type == "variable_declaration":
            parent = parent.parent
        if parent is not None and parent.type == "ambient_declaration":
            parent = parent.parent
        if parent is not None and parent.type == "export_statement" and self._module_top(parent):
            self.export("default" if _token(parent, "default") else name, binding)

    def variable(self, node: Node, context: _Context) -> int | None:
        pattern, value = _field(node, "name"), _field(node, "value")
        simple = self.simple_name(pattern)
        parent = node.parent
        is_var = parent is not None and parent.type == "variable_declaration"
        immutable = parent is not None and _token(parent, "const")
        if immutable and self.facts.language == "typescript":
            value = _type_asserted_arrow(value) or value
        scope = self.data.scopes[context.scope].function_scope if is_var else context.scope
        offset = 0 if is_var else node.end_byte
        owner = context.owner
        for name_node in _bound_names(pattern):
            name = self.simple_name(name_node) or self.text(name_node)
            assigned = value is not None and simple is not None
            function = assigned and value.type in _FUNCTION_VALUES
            class_value = assigned and value.type == "class"
            kind = "function" if function else "class" if class_value else "variable"
            symbol = self.declare(kind, name, name_node, context.owner, ambient=context.ambient)
            binding = Binding("unknown", starts_at=offset)
            if immutable and not context.ambient and (function or class_value):
                binding = Binding("symbol", declaration=symbol, starts_at=offset)
            elif immutable and not context.ambient and assigned and value.type == "new_expression":
                constructor = self.simple_name(_field(value, "constructor"))
                if constructor is not None:
                    binding = Binding("instance", name=constructor, starts_at=offset, origin_scope=context.scope)
            self.bind(scope, name, binding)
            self.publish_declaration(node, name, Binding("local", name=name))
            if function or class_value:
                self.assigned_values[value] = symbol
            if simple is not None:
                owner = symbol
        return owner

    def parameters(self, node: Node, scope: int) -> None:
        params = _field(node, "parameters")
        direct = _field(node, "parameter")
        patterns = ([direct] if direct is not None else
                    [_field(p, "pattern") or _field(p, "name") or p for p in params.named_children]
                    if params is not None else [])
        for pattern in patterns:
            for name in _bound_names(pattern):
                self.bind(scope, self.simple_name(name) or self.text(name), Binding("unknown"))

    def class_types(self, node: Node, owner: int, scope: int) -> None:
        heritage = _child(node, "class_heritage")
        for relation in ([] if heritage is None else heritage.named_children):
            kind = {"extends_clause": "inherits", "implements_clause": "implements"}.get(relation.type)
            if kind is not None:
                self.type_links(relation, owner, scope, kind)
        heritage = _child(node, "extends_type_clause")
        if heritage is not None:
            self.type_links(heritage, owner, scope, "inherits")

    def type_links(self, clause: Node, owner: int, scope: int, relation: str) -> None:
        for item in clause.named_children:
            name = self.simple_name(_field(item, "name") if item.type == "generic_type" else item)
            if name is not None:
                self.data.types.append(TypeRelationship(owner, scope, name, relation, *_position(item)))

    def declaration(self, node: Node, context: _Context) -> _Context:
        kind = _DECLARATION_KINDS.get(node.type)
        symbol = self.assigned_values.get(node)
        if kind is None:
            if node.type == "class":
                local_name = _field(node, "name")
                name = self.simple_name(local_name)
                if symbol is None:
                    symbol = self.declare("class", name or "<anonymous>", local_name or node,
                                          context.owner, ambient=context.ambient)
                self.class_types(node, symbol, context.scope)
                scope = self.scope(context.scope)
                if name is not None:
                    self.bind(scope, name, Binding("symbol", declaration=symbol))
                return _Context(scope, symbol, symbol, False, context.ambient)
            return _Context(context.scope, symbol if symbol is not None else context.owner,
                            context.class_owner, context.static, context.ambient)
        name_node = _field(node, "name")
        name = self.simple_name(name_node) or self.string(name_node)
        if name is None and node.type == "internal_module" and name_node is not None:
            name = self.text(name_node)
        if name is None or name_node is None:
            return context
        member = kind in {"method", "field", "property", "enum_member"}
        static = member and _token(node, "static")
        if kind == "method" and name == "constructor" and not static and node.type == "method_definition":
            kind = "constructor"
        elif kind == "method" and (_token(node, "get") or _token(node, "set")):
            kind = "property"
        symbol = self.declare(kind, name, name_node, context.owner,
                              static=static, ambient=context.ambient)
        if node.type in {"method_signature", "abstract_method_signature", "function_signature"}:
            self.facts.metadata[symbol]["signature_only"] = True
        binding: Binding | None = None
        if kind in _TYPE_DECLARATIONS:
            binding = Binding("type", declaration=symbol)
        elif not member and kind != "constructor" and node.type != "function_signature":
            # Bodyless overload signatures are observed but never runtime call targets.
            binding = Binding("unknown" if context.ambient else "symbol", declaration=symbol,
                              starts_at=node.end_byte if kind == "class" else 0)
        if binding is not None:
            self.bind(context.scope, name, binding)
            self.publish_declaration(node, name, Binding("local", name=name))
        class_owner = context.class_owner
        if kind == "class":
            class_owner = symbol
            self.class_types(node, symbol, context.scope)
        elif kind == "interface":
            self.class_types(node, symbol, context.scope)
        elif class_owner is not None and context.owner == class_owner and (member or kind == "constructor"):
            self.data.members.setdefault((class_owner, static, name), []).append(symbol)
        return _Context(context.scope, symbol, class_owner, static if member else context.static, context.ambient)

    def call(self, node: Node, context: _Context) -> None:
        constructor = node.type == "new_expression"
        expression = _field(node, "constructor" if constructor else "function")
        if expression is None or expression.is_missing:
            return
        # Record dynamic targets as observations while allowing only direct names to bind.
        receiver = None
        name = self.simple_name(expression)
        direct = name is not None
        if expression.type == "member_expression":
            obj, prop = _field(expression, "object"), _field(expression, "property")
            if obj is not None and prop is not None:
                receiver = self.simple_name(obj) or self.snippet(obj)
                name = self.simple_name(prop)
                direct = name is not None and obj.type in {"identifier", "this", "super"}
        elif expression.type == "subscript_expression":
            obj, index = _field(expression, "object"), _field(expression, "index")
            receiver = (self.simple_name(obj) or self.snippet(obj)) if obj is not None else None
            name = f"[{self.snippet(index)}]" if index is not None else None
        if name is None:
            name = self.snippet(expression)
        if not name:
            return
        args = _field(node, "arguments")
        line, column = _position(node)
        optional = _token(node, "?.")
        tail = expression
        while tail is not None and tail.type in {"member_expression", "subscript_expression"}:
            optional |= _field(tail, "optional_chain") is not None
            tail = _field(tail, "object")
        self.facts.call_sites.append(CallSite(
            context.owner, receiver, name, line, column,
            sum(a.type != "comment" for a in args.named_children) if args is not None else 0,
            "constructor" if constructor else "invocation", optional,
        ))
        self.data.calls.append(CallContext(
            context.scope, context.class_owner, context.static, node.start_byte, direct,
        ))

    def note_write(self, target: Node | None, context: _Context) -> None:
        if target is None:
            return
        if target.type in {"member_expression", "subscript_expression"}:
            receiver = _field(target, "object")
            name_node = _field(target, "property") or _field(target, "index")
            name = self.simple_name(name_node) if target.type == "member_expression" else self.string(name_node)
            # Track named namespace paths and prototype writes without guessing dynamic aliases.
            qualifiers = []
            while receiver is not None and receiver.type in {"member_expression", "subscript_expression"}:
                qualifier = (self.simple_name(_field(receiver, "property")) if receiver.type == "member_expression"
                             else self.string(_field(receiver, "index")))
                if qualifier is None:
                    return
                qualifiers.append(qualifier)
                receiver = _field(receiver, "object")
            prototype = bool(qualifiers and qualifiers[0] == "prototype")
            if prototype:
                qualifiers.pop(0)
            obj = self.simple_name(receiver)
            if receiver is not None and receiver.type == "this":
                obj = "this"
            if obj is not None:
                self.data.writes.append(Write(
                    context.scope, name, obj, tuple(reversed(qualifiers)), context.class_owner,
                    context.static, prototype,
                ))
            return
        for node in _bound_names(target):
            name = self.simple_name(node)
            if name is not None:
                self.data.writes.append(Write(context.scope, name))

    def walk(self, root: Node) -> FileFacts:
        # An explicit stack protects against deeply nested but valid source files.
        pending = [(root, _Context())]
        while pending:
            node, context = pending.pop()
            if node in self.recovered_type_objects:
                # Keep the alias declaration, but do not consume recovered
                # type contents as evidence about executable source.
                continue
            kind = node.type
            if self.facts.language == "javascript" and self.javascript_uncertain(node):
                self.data.javascript_syntax_unverified = True
                self.facts.diagnostics.append(Diagnostic(
                    "unsupported_or_ambiguous_javascript_syntax", *_position(node),
                ))
                # Drop ambiguous or dynamic subtrees before they can contribute misleading facts.
                continue
            if kind == "ambient_declaration":
                context = _Context(context.scope, context.owner, context.class_owner, context.static, True)
            if kind in _BLOCK_SCOPES:
                context = _Context(self.scope(context.scope), context.owner, context.class_owner,
                                   context.static, context.ambient)
            if kind == "import_statement":
                self.import_statement(node, context.scope)
            elif kind == "export_statement":
                self.export_statement(node, context)
            elif kind == "variable_declarator":
                owner = self.variable(node, context)
                context = _Context(context.scope, owner, context.class_owner, context.static, context.ambient)
            elif kind in _DECLARATION_KINDS or kind == "class" or node in self.assigned_values:
                context = self.declaration(node, context)
            if kind == "class_static_block":
                context = _Context(context.scope, context.owner, context.class_owner, True, context.ambient)
            if kind in _FUNCTION_SCOPES:
                if kind in _FUNCTION_VALUES and node not in self.assigned_values:
                    name_node = _field(node, "name")
                    label = self.simple_name(name_node) or "<anonymous>"
                    parent = context.owner
                    owner = self.declare("function", label, name_node or node, parent, ambient=context.ambient)
                    context = _Context(context.scope, owner, context.class_owner, context.static, context.ambient)
                scope = self.scope(context.scope, function=True)
                self.parameters(node, scope)
                if kind in {"function_expression", "generator_function"}:
                    name = self.simple_name(_field(node, "name"))
                    if name is not None:
                        symbol = context.owner
                        self.bind(scope, name, Binding(
                            "symbol" if symbol is not None else "unknown", declaration=symbol,
                        ))
                # Only arrow functions preserve the surrounding method's `this`.
                preserve = (kind == "arrow_function" or
                            (kind == "method_definition" and node.parent is not None
                             and node.parent.type == "class_body"))
                context = _Context(scope, context.owner, context.class_owner if preserve else None,
                                   context.static if preserve else False, context.ambient)
                # Defaults can read parameters and outer names, but not body-local vars.
                body = _field(node, "body")
                if body is not None:
                    body_context = _Context(self.scope(scope, function=True), context.owner,
                                            context.class_owner, context.static, context.ambient)
                    pending.extend((child, body_context if child == body else context)
                                   for child in reversed(node.named_children))
                    continue
            elif kind == "catch_clause" or kind == "for_in_statement":
                field = "parameter" if kind == "catch_clause" else "left"
                if kind == "catch_clause" or _field(node, "kind") is not None:
                    scope = (self.data.scopes[context.scope].function_scope
                             if kind == "for_in_statement" and _token(node, "var") else context.scope)
                    for name in _bound_names(_field(node, field)):
                        self.bind(scope, self.simple_name(name) or self.text(name), Binding("unknown"))
                elif kind == "for_in_statement":
                    self.note_write(_field(node, "left"), context)
            elif kind in {"assignment_expression", "augmented_assignment_expression", "update_expression"}:
                self.note_write(_field(node, "left") or _field(node, "argument"), context)
            elif kind in {"call_expression", "new_expression"}:
                self.call(node, context)
            elif kind == "property_identifier" and node.parent is not None and node.parent.type == "enum_body":
                self.declare("enum_member", self.text(node), node, context.owner, ambient=context.ambient)
            pending.extend((child, context) for child in reversed(node.named_children))
        return self.facts

    def javascript_uncertain(self, node: Node) -> bool:
        # Sloppy scripts can introduce hidden lexical bindings through with or direct eval.
        if node.type == "with_statement" or node.type in _JS_UNCERTAIN_NODES:
            return True
        if node.type == "call_expression":
            callee = _field(node, "function")
            while callee is not None and callee.type == "parenthesized_expression":
                parts = [part for part in callee.named_children if part.type != "comment"]
                callee = parts[0] if len(parts) == 1 else None
            if callee is not None and callee.type in _JS_UNCERTAIN_NODES:
                return True
            if self.simple_name(callee) == "eval":
                return True
        if node.type in {"call_expression", "new_expression", "instantiation_expression"}:
            return _child(node, "type_arguments") is not None
        if node.type == "import_statement":
            # The graph has no loader policy for arbitrary import attributes.
            return (self.commonjs or _token(node, "type") or
                    _child(node, "import_require_clause") is not None or
                    _child(node, "import_attribute") is not None)
        if node.type == "export_statement":
            return (self.commonjs or _token(node, "type") or _token(node, "=") or
                    _child(node, "import_attribute") is not None)
        if node.type in {"import_specifier", "export_specifier"}:
            return _token(node, "type")
        return False


def extract_declarations(source: bytes) -> list[tuple[str, str, int]]:
    """Return normalized declarations from a standalone TypeScript snippet."""
    return declarations_from_tree(parse_root(source, GRAMMAR), source)


def declarations_from_tree(root: Node, source: bytes) -> list[tuple[str, str, int]]:
    return graph_facts_from_tree(root, source).declarations


def graph_facts_from_tree(root: Node, source: bytes) -> FileFacts:
    return _Extractor(source, root).walk(root)


def javascript_facts_from_tree(root: Node, source: bytes) -> FileFacts:
    """Use the shared JSX-aware reader for bounded JavaScript syntax."""
    return _Extractor(source, root, "javascript").walk(root)


def commonjs_facts_from_tree(root: Node, source: bytes) -> FileFacts:
    """Read local CommonJS calls without treating ESM syntax as valid in .cjs."""
    return _Extractor(source, root, "javascript", commonjs=True).walk(root)
