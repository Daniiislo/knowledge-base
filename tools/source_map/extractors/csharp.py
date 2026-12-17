from dataclasses import dataclass, field
import re
from typing import NamedTuple

from tree_sitter import Node

from ..engine import Grammar, iter_declaration_names, parse_root
from ..models import CallSite, Diagnostic, FileFacts


GRAMMAR = Grammar("tree_sitter_c_sharp")

_TYPE_KINDS = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "struct_declaration": "struct",
    "record_declaration": "record",
    "enum_declaration": "enum",
    "delegate_declaration": "delegate",
}
_DECLARATION_KINDS = {
    **_TYPE_KINDS,
    "method_declaration": "method",
    "local_function_statement": "local_function",
    "constructor_declaration": "constructor",
    "property_declaration": "property",
    "event_declaration": "event",
    "enum_member_declaration": "enum_member",
    "variable_declarator": "variable",
}
_FIELD_KINDS = {"field_declaration": "field", "event_field_declaration": "event"}


def _parse(source: bytes) -> Node:
    return parse_root(source, GRAMMAR)


def extract_declarations(source: bytes) -> list[tuple[str, str, int]]:
    """Return supported C# declarations with one-based source lines."""
    return declarations_from_tree(_parse(source), source)


def declarations_from_tree(root: Node, source: bytes) -> list[tuple[str, str, int]]:
    return [
        (kind, name.text.decode("utf-8"), name.start_point.row + 1)
        for kind, name, _ in _declaration_entries(root)
    ]


def _declaration_entries(root: Node):
    for kind, name in iter_declaration_names(root, _DECLARATION_KINDS):
        declaration = name.parent
        if declaration is None:
            continue
        if kind == "local_function":
            ancestor = declaration.parent
            while ancestor is not None and ancestor.type not in {"lambda_expression", "anonymous_method_expression"}:
                ancestor = ancestor.parent
            if ancestor is not None:
                # An unmodeled lambda scope cannot supply sound captures/ownership.
                continue
        if kind == "variable":
            # A field can declare several names; locals use the same grammar node but a different parent.
            group = declaration.parent
            field = group.parent if group is not None else None
            if field is None or field.type not in _FIELD_KINDS:
                continue
            kind, declaration = _FIELD_KINDS[field.type], field
        yield kind, name, declaration


def _namespace_name(node: Node) -> str | None:
    if node.is_missing or node.has_error:
        return None
    if node.type == "identifier":
        return node.text.decode("utf-8")
    if node.type != "qualified_name":
        return None

    # Join AST name parts so spacing around dots does not change a namespace key.
    parts = [
        _namespace_name(child)
        for child in node.named_children
        if child.type != "comment"
    ]
    return ".".join(parts) if len(parts) == 2 and all(parts) else None


NamespaceDeclaration = tuple[str, int, list[tuple[str, int]]]
NamespaceMembership = tuple[str, int, list[int]]
MethodOwnership = tuple[int, int]


class ParameterType(NamedTuple):
    name: str
    declared_type: str
    line: int
    modifier: str = ""


class UsingScope(NamedTuple):
    has_unsupported_directive: bool
    has_global_using: bool


# Binding data keeps source positions so the resolver can choose the right variable.
Position = tuple[int, int]


class AwaitInitializer(NamedTuple):
    receiver: str
    method: str
    arity: int
    position: Position


class ScopedBinding(NamedTuple):
    name: str
    depth: int
    scope_start: Position
    scope_end: Position
    ready_at: Position
    kind: str
    declared_type: str | None
    await_initializer: AwaitInitializer | None


class TaskContract(NamedTuple):
    interface: str
    method: str
    arity: int
    result_type: str | None
    line: int


@dataclass
class BindingFacts:
    contracts: list[TaskContract] = field(default_factory=list)
    bindings: dict[int, list[ScopedBinding]] = field(default_factory=dict)
    partial_classes: set[int] = field(default_factory=set)


class TypeUse(NamedTuple):
    role: str
    name: str
    line: int
    byte_column: int
    can_resolve: bool


@dataclass
class DeclarationStructure:
    type_names: dict[int, str] = field(default_factory=dict)
    namespaces: dict[int, str] = field(default_factory=dict)
    type_uses: dict[int, list[TypeUse]] = field(default_factory=dict)
    partial_types: set[int] = field(default_factory=set)
    edges: list[tuple[int, int, str]] = field(default_factory=list)
    enclosing_types: dict[int, list[str]] = field(default_factory=dict)
    type_parameters: dict[int, set[str]] = field(default_factory=dict)
    generic_arities: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class CallableParameter:
    name: str
    declared_type: str
    modifier: str = ""
    optional: bool = False

@dataclass(frozen=True)
class CallableSignature:
    parameters: tuple[CallableParameter, ...]
    supported: bool
    generic: bool
    static: bool
    visibility: str

@dataclass(frozen=True)
class CallArgument:
    kind: str
    text: str
    declared_type: str | None = None
    named: bool = False
    modifier: str = ""

@dataclass(frozen=True)
class LocalFunctionScope:
    parent: int
    start: tuple[int, int]
    end: tuple[int, int]


@dataclass
class CsharpResolutionFacts:
    using_scope: UsingScope
    bindings: BindingFacts
    signatures: dict[int, CallableSignature]
    arguments: dict[tuple[int, int, int], list[CallArgument]]
    local_scopes: dict[int, LocalFunctionScope]
    configuration_callables: set[int]
    configuration_sensitive_file: bool
    value_type_indexes: set[int]


def _callable_signature(node: Node) -> CallableSignature:
    params = node.child_by_field_name("parameters")
    supported = params is not None and not node.has_error
    parameters = []
    if params is not None:
        for param in params.named_children:
            if param.type == "comment":
                continue
            if param.type != "parameter":
                supported = False  # e.g. params arrays have fields directly on the parameter list.
                continue
            name = param.child_by_field_name("name")
            typ = param.child_by_field_name("type")
            modifiers = [child.text.decode("utf-8") for child in param.named_children
                         if child.type == "modifier"]
            optional = any(child.type == "=" for child in param.children)
            if name is None or typ is None:
                supported = False
                continue
            parameters.append(CallableParameter(name.text.decode("utf-8"), typ.text.decode("utf-8"),
                                        " ".join(modifiers), optional))
            supported &= not modifiers and not optional
    modifiers = {child.text.decode("utf-8") for child in node.named_children if child.type == "modifier"}
    visibility = next((m for m in ("public", "private", "protected", "internal") if m in modifiers), "private")
    return CallableSignature(tuple(parameters), bool(supported),
                     any(child.type in {"type_parameter_list", "explicit_interface_specifier"}
                         for child in node.named_children),
                     "static" in modifiers, visibility)

def _call_argument(node: Node) -> CallArgument:
    name = node.child_by_field_name("name")
    value = next((child for child in reversed(node.named_children) if child != name
                  and child.type != "comment"), None)
    modifier = next((child.type for child in node.children if child.type in {"ref", "out", "in"}), "")
    if value is None:
        return CallArgument("unknown", "", named=name is not None, modifier=modifier)
    typ = value.child_by_field_name("type") if value.type in {"cast_expression", "object_creation_expression"} else None
    return CallArgument(value.type, value.text.decode("utf-8"),
                    typ.text.decode("utf-8") if typ is not None else None, name is not None, modifier)

def _call_callee(node: Node):
    function = node.child_by_field_name("function")
    if function is None:
        return None
    receiver = None
    name = function
    conditional = function.type == "conditional_access_expression"
    if function.type == "member_access_expression":
        receiver = function.child_by_field_name("expression")
        name = function.child_by_field_name("name")
    elif conditional:
        receiver = function.child_by_field_name("condition")
        binding = next((child for child in function.named_children
                        if child.type == "member_binding_expression"), None)
        name = binding.child_by_field_name("name") if binding is not None else None
    if name is None:
        return None
    generic = name.type == "generic_name"
    if generic:
        name = next((child for child in name.named_children if child.type == "identifier"), None)
    if name is None or name.type != "identifier":
        return None
    return (receiver.text.decode("utf-8") if receiver is not None else None,
            name.text.decode("utf-8"), conditional, generic)

def _callable_sites(callable_node: Node, index: int):
    body = callable_node.child_by_field_name("body")
    sites = []
    arguments = {}
    if body is None:
        return sites, arguments
    pending = [body]
    while pending:
        node = pending.pop()
        if node.type in {"local_function_statement", "lambda_expression", "anonymous_method_expression"}:
            continue
        if node.type in {"invocation_expression", "object_creation_expression"} and not node.has_error:
            kind = "invocation"
            if node.type == "object_creation_expression":
                typ = node.child_by_field_name("type")
                callee = (None, typ.text.decode("utf-8"), False, False) if typ is not None else None
                kind = "constructor"
            else:
                callee = _call_callee(node)
            arg_list = node.child_by_field_name("arguments")
            if callee is not None and arg_list is not None:
                receiver, name, conditional, generic = callee
                row, column = _position(node.start_point)
                args = [_call_argument(child) for child in arg_list.named_children if child.type == "argument"]
                sites.append(CallSite(index, receiver, name, row, column, len(args),
                                      "generic_invocation" if generic else kind, conditional))
                arguments[index, row, column] = args
        pending.extend(reversed(node.named_children))
    return sites, arguments


_NamespaceGroup = tuple[str, int, list[Node]]


def _type_name_node(node: Node) -> Node | None:
    if node.type not in _TYPE_KINDS:
        return None
    name = node.child_by_field_name("name")
    return name if name is not None and not name.is_missing else None


def _file_scoped_namespace(root: Node) -> _NamespaceGroup | None:
    namespace = None
    classes = []
    for node in root.named_children:
        if node.type == "file_scoped_namespace_declaration":
            name_node = node.child_by_field_name("name")
            if namespace is not None or node.has_error or name_node is None:
                return None
            name = _namespace_name(name_node)
            if name is None:
                return None
            namespace = (name, node.start_point.row + 1)
        # A namespace declared with a semicolon applies to later file-level types.
        elif namespace is not None:
            name_node = _type_name_node(node)
            if name_node is not None:
                classes.append(name_node)

    if namespace is None:
        return None
    return (*namespace, classes)


def _namespace_locations(group: _NamespaceGroup) -> NamespaceDeclaration:
    name, line, classes = group
    return (name, line, [(node.text.decode("utf-8"), node.parent.start_point.row + 1)
                         for node in classes if node.parent.type == "class_declaration"])


def extract_file_scoped_namespace(source: bytes) -> NamespaceDeclaration | None:
    """Return the file-scoped namespace, its line, and its top-level classes."""
    group = _file_scoped_namespace(_parse(source))
    return _namespace_locations(group) if group is not None else None


def _namespace_groups(root: Node) -> list[_NamespaceGroup]:
    file_scope = _file_scoped_namespace(root)
    if file_scope is not None:
        return [file_scope]

    namespaces = []
    pending = [(node, "") for node in reversed(root.named_children)]
    while pending:
        node, prefix = pending.pop()
        if node.type != "namespace_declaration":
            continue
        name_node = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name_node is None or body is None:
            continue
        name = _namespace_name(name_node)
        if name is None:
            continue

        # Qualify nested namespaces, but keep nested types attached to their outer type.
        full_name = f"{prefix}.{name}" if prefix else name
        members = [
            type_name for child in body.named_children
            if (type_name := _type_name_node(child)) is not None
        ]
        namespaces.append((full_name, node.start_point.row + 1, members))
        pending.extend((child, full_name) for child in reversed(body.named_children)
                       if child.type == "namespace_declaration")

    return namespaces


def extract_namespaces(source: bytes) -> list[NamespaceDeclaration]:
    """Read file-scoped and top-level block namespace declarations."""
    return [_namespace_locations(group) for group in _namespace_groups(_parse(source))]


def extract_file(
    source: bytes,
) -> tuple[list[tuple[str, str, int]], list[tuple[str, int]]]:
    """Read declarations and plain, file-level namespace directives in one parse."""
    root = _parse(source)
    return declarations_from_tree(root, source), _namespace_imports(root)


def _plain_namespace_import(directive: Node) -> str | None:
    if directive.type != "using_directive" or directive.has_error:
        return None
    if any(child.type in {"global", "static", "="} for child in directive.children):
        return None
    targets = [child for child in directive.named_children if child.type != "comment"]
    return _namespace_name(targets[0]) if len(targets) == 1 else None


def _namespace_imports(root: Node) -> list[tuple[str, int]]:
    return [
        (name, directive.start_point.row + 1)
        for directive in root.named_children
        if (name := _plain_namespace_import(directive)) is not None
    ]


def _using_scope(root: Node) -> UsingScope:
    # An unmodeled directive can change the meaning of a short name, so do not guess.
    unsupported = global_using = False
    pending = list(root.named_children)
    while pending:
        node = pending.pop()
        if node.type == "using_directive":
            global_using |= any(child.type == "global" for child in node.children)
            unsupported |= node.parent != root or _plain_namespace_import(node) is None
        elif node.type == "extern_alias_directive":
            unsupported = True
        elif node.type == "namespace_declaration":
            body = node.child_by_field_name("body")
            if body is not None:
                pending.extend(body.named_children)
        elif node.type.startswith("preproc_"):
            pending.extend(node.named_children)
    return UsingScope(unsupported, global_using)


def _declaring_class(method: Node) -> Node | None:
    # A direct member is inside the class body, so do not look up owners by name.
    body = method.parent
    if body is None or body.type != "declaration_list":
        return None
    owner = body.parent
    if owner is None:
        return None
    return _type_name_node(owner) if owner.type == "class_declaration" else None


def _method_parameters(method: Node) -> list[ParameterType]:
    parameters = method.child_by_field_name("parameters")
    if parameters is None:
        return []

    result = []
    # Read the declared type as written; this step does not bind aliases or types.
    for parameter in parameters.named_children:
        if parameter.type != "parameter" or parameter.has_error:
            continue
        name = parameter.child_by_field_name("name")
        type_node = parameter.child_by_field_name("type")
        if name is None or name.is_missing or type_node is None or type_node.is_missing:
            continue
        result.append(ParameterType(
            name.text.decode("utf-8"), type_node.text.decode("utf-8"), name.start_point.row + 1,
            " ".join(child.text.decode("utf-8") for child in parameter.named_children if child.type == "modifier"),
        ))
    # Params arrays use fields on the list itself in this grammar, not a parameter node.
    direct_name = parameters.child_by_field_name("name")
    direct_type = parameters.child_by_field_name("type")
    if direct_name is not None and direct_type is not None:
        result.append(ParameterType(direct_name.text.decode("utf-8"),
                                    direct_type.text.decode("utf-8"), direct_name.start_point.row + 1, "params"))
    return result


# Read return signatures and variable scopes before graph assembly.
def _collect_task_contracts(root: Node) -> list[TaskContract]:
    contracts = []
    scope = ""
    # Read only top-level interfaces in a file-scoped or top-level block namespace.
    def read_interface(node: Node, namespace: str) -> None:
        name = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if node.type != "interface_declaration" or not namespace or name is None or body is None:
            return
        interface = f"{namespace}.{name.text.decode('utf-8')}"
        for member in body.named_children:
            if member.type != "method_declaration":
                continue
            method = member.child_by_field_name("name")
            parameters = member.child_by_field_name("parameters")
            returns = member.child_by_field_name("returns")
            if method is None or parameters is None:
                continue
            result = None
            params = [p for p in parameters.named_children if p.type != "comment"]
            if returns is not None and not member.has_error and all(p.type == "parameter" for p in params):
                # Retain unsupported returns as candidates so overloads cannot disappear from lookup.
                match = re.fullmatch(
                    r"(?:global::)?(?:System\.Threading\.Tasks\.)?Task\s*<\s*([^<>]+?)\s*>",
                    returns.text.decode("utf-8"),
                )
                if match:
                    result = match.group(1)
                    # Generic returns require substitution; keep the contract but not a guessed type.
                    if result.split(".", 1)[0] in _type_parameters_in_scope(member):
                        result = None
            contracts.append(TaskContract(
                interface, method.text.decode("utf-8"), len(params), result, method.start_point.row + 1
            ))

    for node in root.named_children:
        if node.type in {"file_scoped_namespace_declaration", "namespace_declaration"}:
            name = node.child_by_field_name("name")
            if name is None:
                continue
            namespace = "".join(name.text.decode("utf-8").split())
            if node.type == "file_scoped_namespace_declaration":
                scope = namespace
            else:
                body = node.child_by_field_name("body")
                if body is not None:
                    for child in body.named_children:
                        read_interface(child, namespace)
        elif node.type == "interface_declaration":
            read_interface(node, scope)
    return contracts


def _position(point) -> Position:
    return point[0] + 1, point[1] + 1


def _await_initializer(variable: Node) -> AwaitInitializer | None:
    # Only a plain await of receiver.Method(...) supplies return-type evidence here.
    await_node = next((n for n in variable.named_children if n.type == "await_expression"), None)
    if await_node is None:
        return None
    call = next((n for n in await_node.named_children if n.type == "invocation_expression"), None)
    if call is None:
        return None
    function = call.child_by_field_name("function")
    arguments = call.child_by_field_name("arguments")
    if function is None or function.type != "member_access_expression" or arguments is None:
        return None
    receiver = function.child_by_field_name("expression")
    member = function.child_by_field_name("name")
    if receiver is None or receiver.type != "identifier" or member is None or member.type != "identifier":
        return None
    return AwaitInitializer(
        receiver.text.decode("utf-8"), member.text.decode("utf-8"),
        sum(node.type == "argument" for node in arguments.named_children),
        _position(call.start_point),
    )


def _foreach_binding_names(left: Node):
    """Read declared names without mistaking explicit deconstruction types for bindings."""
    pending = [left]
    while pending:
        node = pending.pop()
        if node.type == "identifier":
            yield node
        elif node.type == "declaration_expression":
            name = node.child_by_field_name("name")
            if name is not None:
                pending.append(name)
        elif node.type in {"tuple_pattern", "tuple_expression", "argument"}:
            pending.extend(reversed(node.named_children))


def _collect_callable_bindings(callable_node: Node) -> list[ScopedBinding]:
    body = callable_node.child_by_field_name("body")
    if body is None:
        return []
    body_start, body_end = _position(body.start_point), _position(body.end_point)
    bindings = []
    type_parameters = _type_parameters_in_scope(callable_node)

    # Parameters are visible throughout the body. A primary constructor is an outer scope.
    owner = callable_node.parent.parent if callable_node.parent is not None else None
    constructor = (
        next((child for child in owner.named_children if child.type == "parameter_list"), None)
        if owner is not None and owner.type == "class_declaration" else None
    )
    for params, depth, kind in (
        (constructor, -1, "primary_parameter"),
        (callable_node.child_by_field_name("parameters"), 0, "parameter"),
    ):
        if params is None:
            continue
        for parameter in params.named_children:
            if parameter.type != "parameter" or parameter.has_error:
                continue
            name = parameter.child_by_field_name("name")
            typ = parameter.child_by_field_name("type")
            if name is not None:
                bindings.append(ScopedBinding(
                    name.text.decode("utf-8"), depth, body_start, body_end, body_start,
                    kind, (typ.text.decode("utf-8") if typ is not None
                           and typ.text.decode("utf-8").split(".")[0] not in type_parameters
                           else None), None,
                ))

    # Keep separate bounds for sibling blocks; do not enter a nested callable.
    pending = [(child, body, 0) for child in reversed(body.named_children)]
    while pending:
        node, scope, depth = pending.pop()
        if node.type in {"anonymous_method_expression", "lambda_expression", "local_function_statement"}:
            continue
        if node.type == "block":
            scope, depth = node, depth + 1
        if node.type in {"declaration_pattern", "var_pattern", "declaration_expression", "catch_declaration"}:
            name = node.child_by_field_name("name")
            binding_scope = scope
            # Typed foreach deconstruction is already registered with loop-body bounds.
            ancestor = node.parent
            foreach_name = False
            while ancestor is not None and ancestor != scope:
                if ancestor.type == "foreach_statement":
                    left = ancestor.child_by_field_name("left")
                    foreach_name = (left is not None and left.start_byte <= node.start_byte
                                    and node.end_byte <= left.end_byte)
                    break
                ancestor = ancestor.parent
            if node.type == "catch_declaration" and node.parent is not None:
                binding_scope = node.parent.child_by_field_name("body") or scope
            if name is not None and name.type == "identifier" and not foreach_name:
                bindings.append(ScopedBinding(
                    name.text.decode("utf-8"), depth, _position(binding_scope.start_point),
                    _position(binding_scope.end_point), _position(node.end_point),
                    "unknown", None, None,
                ))
        if node.type == "variable_declarator":
            # for/using/fixed declarations are not local_declaration_statement nodes.
            # Their names still block method/field fallback even when types are unsupported.
            binding_scope = node.parent
            while binding_scope is not None and binding_scope != scope and binding_scope.type not in {
                "for_statement", "using_statement", "fixed_statement",
            }:
                binding_scope = binding_scope.parent
            binding_scope = binding_scope or scope
            name = node.child_by_field_name("name")
            if name is not None and name.type == "identifier":
                bindings.append(ScopedBinding(
                    name.text.decode("utf-8"), depth + 1, _position(binding_scope.start_point),
                    _position(binding_scope.end_point), _position(node.end_point),
                    "unknown", None, None,
                ))
        if node.type == "foreach_statement":
            # Even an unknown element type must shadow fields within the loop body.
            left = node.child_by_field_name("left")
            loop_body = node.child_by_field_name("body")
            if left is not None and loop_body is not None:
                for name in _foreach_binding_names(left):
                    bindings.append(ScopedBinding(
                        name.text.decode("utf-8"), depth + 1, _position(loop_body.start_point),
                        _position(loop_body.end_point), _position(loop_body.start_point),
                        "foreach", None, None,
                    ))
        if node.type != "local_declaration_statement" or node.parent != scope:
            pending.extend((child, scope, depth) for child in reversed(node.named_children))
            continue

        declaration = next((n for n in node.named_children if n.type == "variable_declaration"), None)
        if declaration is None:
            continue
        declaration_type = declaration.child_by_field_name("type")
        for variable in declaration.named_children:
            if variable.type != "variable_declarator":
                continue
            name = variable.child_by_field_name("name")
            if name is None or name.is_missing:
                pattern = next((child for child in variable.named_children if child.type == "tuple_pattern"), None)
                if pattern is not None:
                    for binding_name in _foreach_binding_names(pattern):
                        bindings.append(ScopedBinding(
                            binding_name.text.decode("utf-8"), depth, _position(scope.start_point),
                            _position(scope.end_point), _position(variable.end_point),
                            "unknown", None, None,
                        ))
                continue
            # Record unknown locals too, so a visible local cannot accidentally resolve as a parameter.
            initializer = (
                _await_initializer(variable)
                if declaration_type is not None and declaration_type.type == "implicit_type"
                and not node.has_error else None
            )
            bindings.append(ScopedBinding(
                name.text.decode("utf-8"), depth, _position(scope.start_point),
                _position(scope.end_point), _position(variable.end_point),
                "local",
                (declaration_type.text.decode("utf-8")
                 if declaration_type is not None and declaration_type.type != "implicit_type"
                 and not declaration_type.has_error
                 and declaration_type.text.decode("utf-8").split(".")[0] not in type_parameters
                 else None),
                initializer,
            ))

    return bindings


def _type_parameters_in_scope(declaration: Node) -> set[str]:
    names = set()
    node = declaration
    while node is not None:
        for child in node.named_children:
            if child.type == "type_parameter_list":
                for parameter in child.named_children:
                    name = parameter.child_by_field_name("name")
                    if name is not None:
                        names.add(name.text.decode("utf-8"))
        node = node.parent
        if node is not None and node.type in {"compilation_unit", "namespace_declaration"}:
            break
    return names


def _declared_type_uses(declaration: Node) -> list[TypeUse]:
    uses = []
    type_parameters = _type_parameters_in_scope(declaration)

    def add(node: Node | None, role: str) -> None:
        if node is None or node.is_missing or node.has_error:
            return
        value = node.text.decode("utf-8")
        row, column = _position(node.start_point)
        # Keep raw annotations even when the resolver cannot safely bind them.
        uses.append(TypeUse(role, value, row, column, value not in type_parameters))

    if declaration.type != "enum_declaration":
        bases = next((n for n in declaration.named_children if n.type == "base_list"), None)
        if bases is not None:
            for base in bases.named_children:
                if base.type not in {"argument_list", "comment"}:
                    add(base, "base")

    add(declaration.child_by_field_name("returns"), "return_type")
    declared = declaration.child_by_field_name("type")
    if declaration.type in _FIELD_KINDS:
        variables = next((n for n in declaration.named_children if n.type == "variable_declaration"), None)
        declared = variables.child_by_field_name("type") if variables is not None else None
    add(declared, "return_type" if declaration.type == "delegate_declaration" else "declared_type")

    params = declaration.child_by_field_name("parameters")
    if params is None and declaration.type in _TYPE_KINDS:
        params = next((n for n in declaration.named_children if n.type == "parameter_list"), None)
    if params is not None:
        for parameter in params.named_children:
            if parameter.type == "parameter":
                add(parameter.child_by_field_name("type"), "parameter_type")
    return uses


def _owner_name(declaration: Node) -> Node | None:
    # Ownership comes from tree nesting, never from a matching name or line.
    body = declaration.parent
    if body is None or body.type not in {"declaration_list", "enum_member_declaration_list"}:
        return None
    return _type_name_node(body.parent) if body.parent is not None else None


def extract_graph_facts(source: bytes) -> FileFacts:
    """Read graph facts from source bytes."""
    return graph_facts_from_tree(_parse(source), source)


def _public_instance_readable(declaration: Node) -> bool:
    # Only model reads whose visibility is explicit; leave static and interface-specific access alone.
    if declaration.type not in {"field_declaration", "property_declaration"} or declaration.has_error:
        return False
    modifiers = {child.text for child in declaration.named_children if child.type == "modifier"}
    if b"public" not in modifiers or modifiers.intersection({b"static", b"const", b"abstract"}):
        return False
    if declaration.type == "field_declaration":
        return True
    if any(child.type == "explicit_interface_specifier" for child in declaration.named_children):
        return False
    if any(child.type == "arrow_expression_clause" for child in declaration.named_children):
        return True
    accessors = declaration.child_by_field_name("accessors")
    if accessors is None:
        return False
    return any(
        accessor.type == "accessor_declaration"
        and any(child.type == "get" for child in accessor.children)
        and not any(child.type == "modifier" for child in accessor.named_children)
        for accessor in accessors.named_children
    )


def _coverage_limits(root: Node) -> tuple[list[Diagnostic], set[int], bool]:
    diagnostics = []
    affected_scopes = set()
    file_scope = False
    pending = [(root, None, False)]
    while pending:
        node, callable_start, in_anonymous = pending.pop()
        if node.type in {"method_declaration", "constructor_declaration", "local_function_statement"}:
            if callable_start is None:
                callable_start = node.start_byte
        if node.type.startswith("preproc_if"):
            # No build defines are configured. Branches can change bindings outside their own span.
            diagnostics.append(Diagnostic("unknown_build_configuration", *_position(node.start_point)))
            if callable_start is None:
                file_scope = True
            else:
                affected_scopes.add(callable_start)
        elif node.type in {"lambda_expression", "anonymous_method_expression"} and not in_anonymous:
            diagnostics.append(Diagnostic("unsupported_anonymous_callable", *_position(node.start_point)))
            in_anonymous = True
        elif node.type in {"property_declaration", "indexer_declaration", "event_declaration"}:
            # Auto-properties have no skipped body; explicit accessors and initializers do.
            accessors = node.child_by_field_name("accessors")
            has_body = node.child_by_field_name("value") is not None or (
                accessors is not None
                and any(accessor.child_by_field_name("body") is not None
                        for accessor in accessors.named_children)
            )
            if has_body:
                diagnostics.append(Diagnostic("unsupported_property_body", *_position(node.start_point)))
        pending.extend((child, callable_start, in_anonymous) for child in reversed(node.named_children))
    return diagnostics, affected_scopes, file_scope


def _inside_conditional_directive(node: Node) -> bool:
    while node.parent is not None:
        node = node.parent
        if node.type.startswith("preproc_if"):
            return True
    return False


def graph_facts_from_tree(root: Node, source: bytes) -> FileFacts:
    """Collect graph facts from the existing tree; indexes refer to declarations."""
    declarations = []
    declaration_columns = {}
    readable_members = set()
    conditional_declarations = set()
    value_type_indexes = set()
    configuration_callables = set()
    diagnostics, affected_scopes, file_scope = _coverage_limits(root)
    # Use the byte offset to tell apart names that repeat on the same line.
    type_indexes = {}
    structure = DeclarationStructure()
    groups = _namespace_groups(root)
    namespace_by_position = {
        member.start_byte: namespace
        for namespace, _, members in groups for member in members
    }
    methods = []
    call_sites = []
    method_parameters = {}
    callable_indexes = {}
    signatures = {}
    arguments = {}
    local_scopes = {}
    binding_facts = BindingFacts(contracts=_collect_task_contracts(root))
    for kind, name, declaration in _declaration_entries(root):
        index = len(declarations)
        declaration_columns[index] = name.start_point.column + 1
        owner = _owner_name(declaration)
        owner_index = type_indexes.get(owner.start_byte) if owner is not None else None
        parent_callable = declaration.parent
        while parent_callable is not None and parent_callable.type not in {
            "method_declaration", "constructor_declaration", "local_function_statement",
        }:
            parent_callable = parent_callable.parent
        parent_index = (callable_indexes.get(parent_callable.start_byte)
                        if parent_callable is not None else None)
        if kind == "local_function":
            owner_index = parent_index
        label = name.text.decode("utf-8")
        if _public_instance_readable(declaration):
            readable_members.add(index)
        if _inside_conditional_directive(declaration):
            conditional_declarations.add(index)
        if owner_index is not None:
            structure.enclosing_types[index] = (
                [structure.type_names[owner_index], *structure.enclosing_types.get(owner_index, [])]
                if owner_index in structure.type_names else structure.enclosing_types.get(owner_index, [])
            )
        structure.type_parameters[index] = _type_parameters_in_scope(declaration)
        namespace = (
            structure.namespaces.get(owner_index) if owner_index is not None
            else namespace_by_position.get(name.start_byte, "" if declaration.parent == root else None)
        )
        if namespace is not None:
            structure.namespaces[index] = namespace
        uses = _declared_type_uses(declaration)
        if uses:
            structure.type_uses[index] = uses
        if declaration.type in _TYPE_KINDS:
            # The record grammar uses one node kind for both class and struct records.
            if kind == "struct" or (kind == "record" and any(child.type == "struct" for child in declaration.children)):
                value_type_indexes.add(index)
            parameters = next((child for child in declaration.named_children
                               if child.type == "type_parameter_list"), None)
            if parameters is not None:
                structure.generic_arities[index] = sum(
                    child.type == "type_parameter" for child in parameters.named_children
                )
            type_indexes[name.start_byte] = index
            if owner_index is not None:
                prefix = structure.type_names.get(owner_index)
            else:
                prefix = namespace_by_position.get(name.start_byte)
                if prefix is None and declaration.parent == root:
                    prefix = ""
            if prefix is not None:
                structure.type_names[index] = f"{prefix}.{label}" if prefix else label
            if any(child.type == "modifier" and child.text == b"partial"
                   for child in declaration.named_children):
                structure.partial_types.add(index)
                if kind == "class":
                    binding_facts.partial_classes.add(index)
        if owner_index is not None:
            if declaration.type in _TYPE_KINDS:
                structure.edges.append((owner_index, index, "contains"))
            elif kind == "enum_member":
                structure.edges.append((owner_index, index, "case_of"))
            elif kind != "method" or declarations[owner_index][0] != "class":
                structure.edges.append((owner_index, index, "defines"))

        if kind in {"method", "constructor", "local_function"}:
            if declaration.start_byte in affected_scopes or parent_index in configuration_callables:
                configuration_callables.add(index)
            callable_indexes[declaration.start_byte] = index
            generic_params = next((child for child in declaration.named_children
                                   if child.type == "type_parameter_list"), None)
            if generic_params is not None:
                structure.generic_arities[index] = sum(
                    child.type == "type_parameter" for child in generic_params.named_children
                )
            signatures[index] = _callable_signature(declaration)
            sites, site_arguments = _callable_sites(declaration, index)
            call_sites.extend(sites)
            arguments.update(site_arguments)
            bindings = _collect_callable_bindings(declaration)
            if kind == "local_function" and parent_index is not None:
                scope = declaration.parent
                local_scopes[index] = LocalFunctionScope(parent_index, _position(scope.start_point),
                                                 _position(scope.end_point))
                # Captures keep their original bounds/readiness; inner bindings outrank them.
                captures = binding_facts.bindings.get(parent_index, [])
                offset = max((binding.depth for binding in captures), default=0) + 1
                bindings = [*captures, *(binding._replace(depth=binding.depth + offset) for binding in bindings)]
            if bindings:
                binding_facts.bindings[index] = bindings
            # Use the declaration index so same-named overloads keep separate parameters.
            parameters = _method_parameters(declaration)
            if parameters:
                method_parameters[index] = parameters
            owner = _declaring_class(declaration)
            if kind == "method" and owner is not None and owner.start_byte in type_indexes:
                methods.append((type_indexes[owner.start_byte], index))
        declarations.append((kind, label, name.start_point.row + 1))

    # Convert syntax positions to declaration indexes for the graph builder.
    namespaces = [
        (name, line, [type_indexes[node.start_byte] for node in members
                      if node.start_byte in type_indexes])
        for name, line, members in groups
    ]
    # Normalize public graph metadata here; shared assembly knows no C# binding types.
    metadata = {}
    for index in range(len(declarations)):
        symbol = metadata[index] = {}
        symbol["byte_column"] = declaration_columns[index]
        if index in readable_members:
            symbol["public_instance_readable"] = True
        if index in conditional_declarations:
            symbol["configuration_dependent"] = True
        if index in method_parameters:
            symbol["parameters"] = [
                {"name": parameter.name, "declared_type": parameter.declared_type, "line": parameter.line,
                 **({"modifier": parameter.modifier} if parameter.modifier else {})}
                for parameter in method_parameters[index]
            ]
        if index in structure.type_names:
            symbol["qualified_name"] = structure.type_names[index]
        if index in structure.partial_types:
            symbol["is_partial"] = True
        if index in structure.namespaces:
            symbol["namespace"] = structure.namespaces[index]
        if index in structure.type_uses:
            symbol["type_uses"] = [use._asdict() for use in structure.type_uses[index]]
        if structure.enclosing_types.get(index):
            symbol["enclosing_types"] = structure.enclosing_types[index]
        if structure.type_parameters.get(index):
            symbol["type_parameters"] = sorted(structure.type_parameters[index])
        if structure.generic_arities.get(index):
            symbol["generic_arity"] = structure.generic_arities[index]
    return FileFacts(
        language="csharp", declarations=declarations, metadata=metadata,
        relationships=[(owner, member, "method") for owner, member in methods] + structure.edges,
        namespace_imports=_namespace_imports(root), namespace_memberships=namespaces,
        call_sites=call_sites,
        diagnostics=diagnostics,
        resolver_data=CsharpResolutionFacts(_using_scope(root), binding_facts, signatures,
                                           arguments, local_scopes, configuration_callables, file_scope,
                                           value_type_indexes),
    )
