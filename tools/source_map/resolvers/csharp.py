import re
from collections import defaultdict

from ..extractors.csharp import CallArgument, CallableSignature, CsharpResolutionFacts
from ..models import ResolvedFile


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Interpret only C# payloads; shared assembly owns neither bindings nor using policy."""
    signatures = {}
    arguments = {}
    local_scopes = {}
    lookup_paths = set()
    global_using = False
    contracts = []
    bindings = {}
    partial_classes = set()
    configuration_callers = set()
    configuration_paths = set()
    value_type_ids = set()
    for file in files:
        facts = file.facts.resolver_data
        if not isinstance(facts, CsharpResolutionFacts):
            raise TypeError("C# resolution requires CsharpResolutionFacts")
        signatures.update((file.symbol_ids[index], sig) for index, sig in facts.signatures.items())
        arguments.update(((file.symbol_ids[index], row, column), args)
                         for (index, row, column), args in facts.arguments.items())
        local_scopes.update((file.symbol_ids[index], (file.symbol_ids[scope.parent], scope.start, scope.end))
                            for index, scope in facts.local_scopes.items())
        if not facts.using_scope.has_unsupported_directive:
            lookup_paths.add(file.path)
        global_using |= facts.using_scope.has_global_using
        if facts.configuration_sensitive_file:
            configuration_paths.add(file.path)
        else:
            contracts.extend((file.path, contract) for contract in facts.bindings.contracts)
        configuration_callers.update(file.symbol_ids[index] for index in facts.configuration_callables)
        value_type_ids.update(file.symbol_ids[index] for index in facts.value_type_indexes)
        bindings.update((file.symbol_ids[index], values)
                        for index, values in facts.bindings.bindings.items())
        partial_classes.update(file.symbol_ids[index] for index in facts.bindings.partial_classes)
    if global_using:
        lookup_paths.clear()

    # A language pass cannot bind a reference to another language's same-named symbol.
    language_nodes = [node for node in graph["nodes"] if node.get("language") == "csharp"]
    ids = {node["id"] for node in language_nodes}
    language_graph = {"nodes": language_nodes,
                      "edges": [e for e in graph["edges"] if e["source"] in ids and e["target"] in ids],
                      "call_sites": [s for s in graph["call_sites"] if s["caller"] in ids]}
    edges = resolve_type_edges(language_graph, lookup_paths, configuration_paths)
    language_graph["edges"].extend(edges)
    names = CsharpNameResolver(language_graph, lookup_paths)
    types = defaultdict(set)
    for node in language_nodes:
        if node["kind"] in {"class", "struct", "record"} and "qualified_name" in node:
            types[node["qualified_name"]].add(node["id"])
    contract_index = defaultdict(list)
    for path, contract in contracts:
        contract_index[contract.interface].append((path, contract))
    nodes = {node["id"]: node for node in language_nodes}

    def awaited(site, binding, visible_bindings):
        owners, evidence = _awaited_target_types(
            site, binding.await_initializer, visible_bindings, contract_index,
            types, set(), names, nodes[site["caller"]],
        )
        if len(owners) > 1 and not set(owners) <= partial_classes:
            return (), None
        return owners, evidence

    return edges + CallResolver(language_graph, names, signatures, arguments, local_scopes,
                                bindings, _binding_at, awaited, configuration_callers,
                                configuration_paths, value_type_ids).resolve()


def _enclosing_namespaces(namespace: str):
    while namespace:
        yield namespace
        namespace = namespace.rpartition(".")[0]


class CsharpNameResolver:
    """Bind written type paths in lexical scope; unknown prefixes never fall through."""

    def __init__(self, graph, short_lookup_paths):
        # Bare type spellings cannot bind a generic declaration with omitted type arguments.
        self.known = {n["qualified_name"] for n in graph["nodes"]
                      if "qualified_name" in n and not n.get("generic_arity")}
        self.namespaces = set()
        self.imports = defaultdict(set)
        self.short_lookup_paths = short_lookup_paths
        nodes = {node["id"]: node for node in graph["nodes"]}
        for node in nodes.values():
            if node["kind"] == "namespace":
                self.namespaces.update(_enclosing_namespaces(node["name"]))
        for edge in graph["edges"]:
            if edge["relation"] == "imports":
                self.imports[edge["path"]].add(nodes[edge["target"]]["name"])

    def visible(self, declared_type, path, source):
        name = declared_type.removeprefix("global::")
        if not all(part.isidentifier() for part in name.split(".")):
            return set()
        if declared_type.startswith("global::"):
            return {name} if name in self.known else set()
        # Unmodeled using directives may alias even a dotted prefix.
        if path not in self.short_lookup_paths:
            return set()
        head = name.split(".", 1)[0]
        if head in source.get("type_parameters", ()):
            return set()
        for scope in source.get("enclosing_types", ()):
            if f"{scope}.{head}" in self.known:
                candidate = f"{scope}.{name}"
                return {candidate} if candidate in self.known else set()
        # A relative qualified path binds its first segment before following the tail.
        # A nearer namespace claiming that prefix blocks an unrelated global match.
        for scope in (*_enclosing_namespaces(source.get("namespace", "")), ""):
            prefix = f"{scope}." if scope else ""
            if prefix + head in self.known or prefix + head in self.namespaces:
                candidate = prefix + name
                return {candidate} if candidate in self.known else set()
        return {candidate for namespace in self.imports[path]
                if (candidate := f"{namespace}.{name}") in self.known}


def resolve_type_edges(graph: dict, short_lookup_paths: set[str], configuration_paths: set[str]) -> list[dict]:
    """Resolve only a uniquely visible declared type; keep other annotations as evidence."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    resolver = CsharpNameResolver(graph, short_lookup_paths)
    types = defaultdict(list)
    for node in nodes.values():
        if "qualified_name" in node:
            types[node["qualified_name"]].append(node)
    result = []
    for source in nodes.values():
        # Structural branch facts are visible, but their inferred bindings are not authoritative.
        if source.get("path") in configuration_paths:
            continue
        for use in source.get("type_uses", ()):
            if not use["can_resolve"] or "namespace" not in source:
                continue
            keys = resolver.visible(use["name"], source["path"], source)
            if len(keys) != 1:
                continue
            declarations = types[next(iter(keys))]
            if len(declarations) != 1:
                continue
            target = declarations[0]
            if target.get("path") in configuration_paths:
                continue
            relation = "references"
            if use["role"] == "base":
                # Use the resolved declaration kind, not the spelling of the base name.
                if target["kind"] == "interface":
                    relation = "inherits" if source["kind"] == "interface" else "implements"
                elif source["kind"] in {"class", "record"} and target["kind"] in {"class", "record"}:
                    relation = "inherits"
                else:
                    continue
                if target["id"] == source["id"]:
                    continue
            result.append({
                "source": source["id"], "target": target["id"], "relation": relation,
                "path": source["path"], "line": use["line"], "byte_column": use["byte_column"],
                "type_role": use["role"], "confidence": "INFERRED",
            })
    return result


def _binding_at(bindings, name, position):
    # Choose exactly one declaration in the innermost visible scope; never fall back past a shadow.
    visible = [b for b in bindings if b.name == name and b.scope_start <= position < b.scope_end]
    if not visible:
        return None
    depth = max(b.depth for b in visible)
    nearest = [b for b in visible if b.depth == depth]
    return nearest[0] if len(nearest) == 1 and nearest[0].ready_at <= position else None


def _awaited_target_types(
    site, initializer, bindings, contracts, classes, unscoped_names, resolver, caller,
):
    # The receiver in the initializer uses the same binding rules as the outer call.
    receiver = _binding_at(bindings, initializer.receiver, initializer.position)
    if receiver is None or receiver.declared_type is None or receiver.declared_type in unscoped_names:
        return (), None

    # Look up the interface and return type in the scopes where each name was written.
    interfaces = resolver.visible(receiver.declared_type, site["path"], caller)
    if len(interfaces) != 1:
        return (), None
    interface = next(iter(interfaces))
    if interface in classes:
        return (), None
    candidates = [
        (path, contract) for path, contract in contracts.get(interface, ())
        if contract.method == initializer.method
    ]
    if len(candidates) != 1:
        return (), None
    path, contract = candidates[0]
    if (contract.arity != initializer.arity or contract.result_type is None
            or contract.result_type in unscoped_names):
        return (), None
    names = resolver.visible(contract.result_type, path, {
        "namespace": contract.interface.rpartition(".")[0],
        "enclosing_types": [contract.interface],
    })
    if len(names) != 1:
        return (), None
    class_name = next(iter(names))
    if class_name in contracts:
        return (), None
    return classes.get(class_name, ()), {"path": path, "line": contract.line}


ALIASES = dict(zip(
    ("Boolean", "Byte", "SByte", "Int16", "UInt16", "Int32", "UInt32", "Int64", "UInt64",
     "Char", "Single", "Double", "Decimal", "String", "Object"),
    ("bool", "byte", "sbyte", "short", "ushort", "int", "uint", "long", "ulong",
     "char", "float", "double", "decimal", "string", "object"),
))
BUILTINS = set(ALIASES.values())
NUMERIC = {
    "sbyte": {"short", "int", "long", "float", "double", "decimal"},
    "byte": {"short", "ushort", "int", "uint", "long", "ulong", "float", "double", "decimal"},
    "short": {"int", "long", "float", "double", "decimal"},
    "ushort": {"int", "uint", "long", "ulong", "float", "double", "decimal"},
    "int": {"long", "float", "double", "decimal"},
    "uint": {"long", "ulong", "float", "double", "decimal"},
    "long": {"float", "double", "decimal"}, "ulong": {"float", "double", "decimal"},
    "char": {"ushort", "int", "uint", "long", "ulong", "float", "double", "decimal"},
    "float": {"double"},
}


def _normalize_builtin_type(name):
    name = name.removeprefix("global::")
    return ALIASES.get(name[7:]) if name.startswith("System.") else (name if name in BUILTINS else None)


def _infer_literal_type(argument: CallArgument):
    if argument.kind in {"string_literal", "verbatim_string_literal", "raw_string_literal", "interpolated_string_expression"}:
        return "string"
    if argument.kind == "character_literal":
        return "char"
    if argument.kind == "boolean_literal":
        return "bool"
    if argument.kind == "real_literal":
        return {"f": "float", "m": "decimal"}.get(argument.text[-1:].lower(), "double")
    if argument.kind == "integer_literal":
        text = argument.text.replace("_", "")
        suffix = re.search(r"[uUlL]+$", text)
        suffix_text = suffix[0].lower() if suffix else ""
        if suffix:
            text = text[:suffix.start()]
        try:
            value = int(text, 16 if text.lower().startswith("0x") else 2 if text.lower().startswith("0b") else 10)
            allowed = {"": {"int", "uint", "long", "ulong"}, "u": {"uint", "ulong"},
                       "l": {"long", "ulong"}, "ul": {"ulong"}, "lu": {"ulong"}}.get(suffix_text, set())
            return next((name for name, limit in (("int", 2**31), ("uint", 2**32),
                                                  ("long", 2**63), ("ulong", 2**64))
                         if name in allowed and value < limit), None)
        except ValueError:
            return None
    return None


def _classify_implicit_conversion(source, target):
    if source == target or target == "object" or target in NUMERIC.get(source, ()):
        return True
    if source in BUILTINS and target in BUILTINS:
        return False
    # Inheritance, user-defined conversions and unknown external types require another policy.
    return None


def _select_overload(candidates, signatures: dict[str, CallableSignature], arguments, argument_types, canonical):
    if any(argument.named or argument.modifier for argument in arguments):
        return None, "unsupported_arguments"
    applicable = []
    uncertain = False
    unknown_signature = False
    for identifier in candidates:
        sig = signatures[identifier]
        if not sig.supported:
            uncertain = True
            unknown_signature = True
            continue
        if len(sig.parameters) != len(arguments):
            continue
        if sig.generic:
            uncertain = True
            unknown_signature = True
            continue
        parameters = [canonical(parameter.declared_type, identifier) for parameter in sig.parameters]
        if any(value is None for value in argument_types) or any(value is None for value in parameters):
            uncertain = True
            unknown_signature = True
            continue
        outcomes = [_classify_implicit_conversion(source, target) for source, target in zip(argument_types, parameters)]
        if False in outcomes:
            # Constant narrowing can make an otherwise incompatible numeric overload applicable.
            if any(arg.kind == "integer_literal" and source in {"int", "long"}
                   and target in {"sbyte", "byte", "short", "ushort", "uint", "ulong"}
                   for arg, source, target in zip(arguments, argument_types, parameters)):
                uncertain = True
            continue
        if None in outcomes:
            uncertain = True
            continue
        applicable.append((identifier, parameters))
    if uncertain:
        # Identity conversion beats other conversions, but never an unmodeled signature.
        exact = [identifier for identifier, params in applicable if params == argument_types]
        if not unknown_signature and len(exact) == 1:
            return exact[0], None
        return None, "unsupported_or_unknown_overload"
    if not applicable:
        return None, "no_applicable_target"
    if len(applicable) == 1:
        return applicable[0][0], None

    def better(left, right):
        comparisons = []
        for actual, lhs, rhs in zip(argument_types, left, right):
            if lhs == rhs:
                comparisons.append(0)
            elif lhs == actual:
                comparisons.append(1)
            elif rhs == actual:
                comparisons.append(-1)
            else:
                forward, backward = _classify_implicit_conversion(lhs, rhs), _classify_implicit_conversion(rhs, lhs)
                comparisons.append(1 if forward is True and backward is False else
                                   -1 if backward is True and forward is False else None)
        return all(value in {0, 1} for value in comparisons) and 1 in comparisons

    winners = [identifier for identifier, params in applicable
               if all(identifier == other or better(params, other_params)
                      for other, other_params in applicable)]
    return (winners[0], None) if len(winners) == 1 else (None, "ambiguous_overload")


TYPE_KINDS = {"class", "struct", "record", "interface"}


class CallResolver:
    def __init__(self, graph, names, signatures, arguments, local_scopes, bindings, binding_at, awaited,
                 configuration_callers, configuration_paths, value_type_ids):
        self.graph = graph
        self.nodes = {node["id"]: node for node in graph["nodes"]}
        self.names = names
        self.signatures = signatures
        self.arguments = arguments
        self.local_scopes = local_scopes
        self.bindings = bindings
        self.binding_at = binding_at
        self.awaited = awaited
        self.configuration_callers = configuration_callers
        self.configuration_paths = configuration_paths
        self._value_type_ids = value_type_ids
        self.configuration_types = {node["qualified_name"] for node in self.nodes.values()
                                    if node.get("path") in configuration_paths and "qualified_name" in node}
        self._type_ids_by_name = defaultdict(set)
        self._callable_ids_by_owner_and_name = defaultdict(set)
        self._data_members_by_owner_and_name = defaultdict(list)
        self._declaring_type_id_by_member = {}
        for node in self.nodes.values():
            if node["kind"] in TYPE_KINDS and "qualified_name" in node:
                self._type_ids_by_name[node["qualified_name"]].add(node["id"])
        for edge in graph["edges"]:
            source, target = self.nodes[edge["source"]], self.nodes[edge["target"]]
            if source["kind"] in TYPE_KINDS and edge["relation"] in {"method", "defines"}:
                self._declaring_type_id_by_member[target["id"]] = source["id"]
                if target["id"] in signatures:
                    self._callable_ids_by_owner_and_name[source["id"], target["name"]].add(target["id"])
                else:
                    self._data_members_by_owner_and_name[source["id"], target["name"]].append(target)

    def _enclosing_callable_ids(self, caller):
        chain = [caller]
        while caller in self.local_scopes:
            caller = self.local_scopes[caller][0]
            chain.append(caller)
        return chain

    def _declaring_type_id(self, caller):
        return self._declaring_type_id_by_member.get(self._enclosing_callable_ids(caller)[-1])

    def _is_static_context(self, caller):
        return any(self.signatures[index].static for index in self._enclosing_callable_ids(caller))

    def _resolve_type_name(self, spelling, source):
        if spelling is None or spelling == "dynamic":
            return None
        if spelling.startswith("System.") and source["path"] not in self.names.short_lookup_paths:
            return None
        if spelling.removeprefix("global::").startswith("System."):
            # CLR-looking names still obey lexical namespace/type shadowing in source.
            keys = self.names.visible(spelling, source["path"], source)
            if keys:
                return next(iter(keys)) if len(keys) == 1 else None
            if not spelling.startswith("global::"):
                scopes = [*source.get("enclosing_types", ()),
                          *_enclosing_namespaces(source.get("namespace", ""))]
                if "System" in source.get("type_parameters", ()) or any(
                    f"{scope}.System" in self.names.known or f"{scope}.System" in self.names.namespaces
                    for scope in scopes
                ):
                    return None
        primitive = _normalize_builtin_type(spelling)
        if primitive is not None:
            return primitive
        keys = self.names.visible(spelling.removesuffix("?"), source["path"], source)
        return next(iter(keys)) if len(keys) == 1 and not keys & self.configuration_types else None

    def _find_visible_binding(self, caller, name, position):
        bindings = self.bindings.get(caller, ())
        claimed = any(binding.name == name and binding.scope_start <= position < binding.scope_end
                      for binding in bindings)
        return self.binding_at(bindings, name, position), claimed

    def _data_member_type_annotation(self, owner, name):
        members = self._data_members_by_owner_and_name.get((owner, name), ())
        if len(members) != 1:
            return None, None
        member = members[0]
        uses = [use for use in member.get("type_uses", ())
                if use["role"] == "declared_type" and use["can_resolve"]]
        return (uses[0]["name"], member) if len(uses) == 1 else (None, None)

    def _resolve_data_member_type(self, owner, name):
        spelling, declaration = self._data_member_type_annotation(owner, name)
        return self._resolve_type_name(spelling, declaration) if spelling is not None else None

    def _typed_receiver_owners(self, spelling, source, *, conditional):
        name = self._resolve_type_name(spelling, source)
        owners = self._type_ids_by_name.get(name, ())
        # A plain W? receiver is Nullable<W>; only ?. exposes W for instance lookup.
        if not conditional and spelling and spelling.endswith("?") and self._value_type_ids.intersection(owners):
            return (), "nullable_value_receiver"
        return owners, None

    def _resolve_receiver_chain_type_id(self, receiver, caller, position):
        parts = [part.strip() for part in receiver.split(".")]
        if len(parts) < 2 or not all(part.isidentifier() for part in parts):
            return None
        # Require a typed local/parameter at the root; an unknown name may be a type or alias.
        binding, _ = self._find_visible_binding(caller, parts[0], position)
        spelling = binding.declared_type if binding is not None else None
        if not spelling or spelling.endswith("?"):
            return None
        name = self._resolve_type_name(spelling, self.nodes[caller])
        for member_name in parts[1:]:
            owners = self._type_ids_by_name.get(name, ())
            if len(owners) != 1:
                return None
            owner = next(iter(owners))
            if self.nodes[owner].get("is_partial"):
                return None
            fields = self._data_members_by_owner_and_name.get((owner, member_name), ())
            if len(fields) != 1 or not fields[0].get("public_instance_readable"):
                return None
            # Resolve the member's type at its declaration, not at the calling site.
            field = fields[0]
            uses = [use for use in field.get("type_uses", ())
                    if use["role"] == "declared_type" and use["can_resolve"]]
            if len(uses) != 1 or uses[0]["name"].endswith("?"):
                return None
            name = self._resolve_type_name(uses[0]["name"], field)
        owners = self._type_ids_by_name.get(name, ())
        if len(owners) != 1:
            return None
        target_owner = next(iter(owners))
        return None if self.nodes[target_owner].get("is_partial") else target_owner

    def _infer_argument_type(self, argument, site):
        literal = _infer_literal_type(argument)
        if literal:
            return literal
        caller = site["caller"]
        source = self.nodes[caller]
        if argument.declared_type:
            return self._resolve_type_name(argument.declared_type, source)
        if argument.kind == "identifier":
            binding, claimed = self._find_visible_binding(caller, argument.text, (site["line"], site["byte_column"]))
            if claimed:
                return self._resolve_type_name(binding.declared_type, source) if binding is not None else None
            return self._resolve_data_member_type(self._declaring_type_id(caller), argument.text)
        return None

    def _collect_visible_local_candidates(self, site):
        chain = self._enclosing_callable_ids(site["caller"])
        position = site["line"], site["byte_column"]
        visible = [(chain.index(parent), start, identifier)
                   for identifier, (parent, start, end) in self.local_scopes.items()
                   if parent in chain and start <= position < end and self.nodes[identifier]["name"] == site["name"]]
        if not visible:
            return None
        nearest = min(depth for depth, _, _ in visible)
        innermost = max(start for depth, start, _ in visible if depth == nearest)
        return {identifier for depth, start, identifier in visible if depth == nearest and start == innermost}

    def _collect_call_candidates(self, site):
        caller = site["caller"]
        owner = self._declaring_type_id(caller)
        position = site["line"], site["byte_column"]
        if site.get("kind") == "generic_invocation":
            return (), None, "unsupported_generic_call"
        if site.get("kind") == "constructor":
            name = self._resolve_type_name(site["name"], self.nodes[caller])
            owners = self._type_ids_by_name.get(name, ())
            if len(owners) != 1:
                return (), None, "unknown_or_ambiguous_type"
            constructed = next(iter(owners))
            return {identifier for identifier in self._callable_ids_by_owner_and_name.get((constructed, self.nodes[constructed]["name"]), ())
                    if self.nodes[identifier]["kind"] == "constructor"
                    and (constructed == owner or self.signatures[identifier].visibility == "public")}, None, None
        receiver = site["receiver"]
        if receiver is None:
            _, claimed = self._find_visible_binding(caller, site["name"], position)
            if claimed or self._data_members_by_owner_and_name.get((owner, site["name"])):
                return (), None, "shadowed_callable"
            locals_ = self._collect_visible_local_candidates(site)
            if locals_ is not None:
                return locals_, None, None
            candidates = self._callable_ids_by_owner_and_name.get((owner, site["name"]), ())
            return {target for target in candidates if self.nodes[target]["kind"] == "method"
                    and (not self._is_static_context(caller) or self.signatures[target].static)}, None, None
        if receiver == "this":
            if self._is_static_context(caller):
                return (), None, "instance_in_static_context"
            return {target for target in self._callable_ids_by_owner_and_name.get((owner, site["name"]), ())
                    if self.nodes[target]["kind"] == "method" and not self.signatures[target].static}, None, None
        if not receiver.isidentifier() or receiver == "base":
            chain_owner = self._resolve_receiver_chain_type_id(receiver, caller, position)
            if chain_owner is None:
                return (), None, "unsupported_receiver"
            return self._collect_instance_method_candidates((chain_owner,), owner, site["name"]), None, None
        binding, claimed = self._find_visible_binding(caller, receiver, position)
        evidence = reason = None
        if claimed:
            if binding is None:
                return (), None, "unknown_receiver_binding"
            if binding.await_initializer is not None:
                owners, evidence = self.awaited(site, binding, self.bindings.get(caller, ()))
            else:
                owners, reason = self._typed_receiver_owners(
                    binding.declared_type, self.nodes[caller], conditional=site.get("conditional", False)
                )
        else:
            spelling, declaration = self._data_member_type_annotation(owner, receiver)
            owners, reason = self._typed_receiver_owners(
                spelling, declaration, conditional=site.get("conditional", False)
            )
        if reason is not None:
            return (), None, reason
        # Awaited partial fragments are merged only by the dedicated evidence path.
        if len(owners) != 1 and not (evidence and owners):
            return (), None, "unknown_or_ambiguous_receiver"
        candidates = self._collect_instance_method_candidates(owners, owner, site["name"])
        return candidates, evidence, None

    def _collect_instance_method_candidates(self, receiver_type_ids, caller_type_id, method_name):
        # Apply the same visibility rule to simple receivers and typed member chains.
        return {
            target
            for receiver_type_id in receiver_type_ids
            for target in self._callable_ids_by_owner_and_name.get((receiver_type_id, method_name), ())
            if self.nodes[target]["kind"] == "method"
            and not self.signatures[target].static
            and (
                receiver_type_id == caller_type_id
                or self.signatures[target].visibility == "public"
                or self.nodes[receiver_type_id]["kind"] == "interface"
            )
        }

    def resolve(self):
        edges = []
        for site in self.graph["call_sites"]:
            if site["caller"] in self.configuration_callers or site["path"] in self.configuration_paths:
                site.update(resolution="unresolved", reason="unknown_build_configuration")
                continue
            candidates, evidence, reason = self._collect_call_candidates(site)
            args = self.arguments.get((site["caller"], site["line"], site["byte_column"]), [])
            target = None
            if not reason:
                types = [self._infer_argument_type(argument, site) for argument in args]
                target, reason = _select_overload(
                    candidates, self.signatures, args, types,
                    lambda name, identifier: self._resolve_type_name(name, self.nodes[identifier]),
                )
            if target is not None and self.nodes[target]["path"] in self.configuration_paths:
                target, reason = None, "unknown_build_configuration"
            if target is None:
                site.update(resolution="unresolved", reason=reason or "no_applicable_target")
                continue
            site["resolution"] = "resolved"
            edge = {"source": site["caller"], "target": target, "relation": "calls",
                    "path": site["path"], "line": site["line"], "byte_column": site["byte_column"],
                    "confidence": "INFERRED"}
            if site.get("conditional"):
                edge["conditional"] = True
            if evidence:
                edge["type_evidence"] = evidence
            edges.append(edge)
        return edges
