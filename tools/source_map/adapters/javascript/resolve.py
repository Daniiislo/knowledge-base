"""Resolve bounded TypeScript and JavaScript links without project execution."""

from dataclasses import dataclass
import posixpath

from tools.source_map.adapters.javascript.extract import Binding, CallContext, TypeScriptFacts, Write
from tools.source_map.models import ResolvedFile


_TYPESCRIPT_SUFFIXES = (".ts", ".tsx", ".mts", ".cts")
_JAVASCRIPT_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs")
_DECLARATION_SUFFIXES = (".d.ts", ".d.mts", ".d.cts")
_REPLACEMENTS = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}


@dataclass(frozen=True)
class Target:
    path: str
    index: int | None = None

    # An absent index means an ES module namespace, never a callable symbol.


def _relative_candidates(path: str, reference: str, language: str) -> tuple[str, ...]:
    # Resolution is restricted to repository-relative, scanned filenames.
    if not reference.startswith(("./", "../")) or "\\" in reference or "\0" in reference:
        return ()
    candidate = posixpath.normpath(posixpath.join(posixpath.dirname(path), reference))
    if candidate in (".", "..") or candidate.startswith(("../", "/")):
        return ()
    base, suffix = posixpath.splitext(candidate)
    if suffix in _JAVASCRIPT_SUFFIXES:
        # JavaScript ESM denotes a runtime path, not a TypeScript source substitution.
        if language == "javascript":
            return (candidate,)
        return (candidate, *(base + ext for ext in _REPLACEMENTS[suffix]))
    if suffix in _TYPESCRIPT_SUFFIXES:
        return () if language == "javascript" else (candidate,)
    # JavaScript does not reinterpret explicit asset suffixes as scripts.
    if language == "javascript" and suffix:
        return (candidate,)
    # Preserve TypeScript's dotted-stem lookup (e.g. "./feature.test" -> feature.test.ts).
    suffixes = _JAVASCRIPT_SUFFIXES
    if language == "typescript":
        suffixes = _TYPESCRIPT_SUFFIXES + suffixes
    return (candidate, *(candidate + ext for ext in suffixes),
            *(f"{candidate}/index{ext}" for ext in suffixes))


class _Resolver:
    def __init__(self, graph: dict, files: list[ResolvedFile]):
        self.files = {entry.path: entry for entry in files}
        self.facts = {entry.path: entry.facts.resolver_data for entry in files
                      if isinstance(entry.facts.resolver_data, TypeScriptFacts)}
        self.file_ids = {node["path"]: node["id"] for node in graph["nodes"] if node["kind"] == "file"}
        self.file_nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
        self.nodes = {node["id"]: node for node in graph["nodes"] if node["kind"] != "file"}
        self.module_cache: dict[tuple[str, str], tuple[str | None, str | None]] = {}
        self.export_cache: dict[tuple[str, str, bool], tuple[Target | None, str | None]] = {}
        self.reassigned: set[tuple[str, int, str]] = set()
        self.written_members: set[tuple[Target, bool, str | None]] = set()
        self.index_writes()

    def index_writes(self) -> None:
        # Index lexical mutations before resolving writes through member receivers.
        for path, data in self.facts.items():
            for write in data.writes:
                if write.receiver is None and write.name is not None:
                    scope, _ = self.lookup_scope(path, write.scope, write.name)
                    if scope is not None:
                        self.reassigned.add((path, scope, write.name))
        for path, data in self.facts.items():
            for write in data.writes:
                if write.receiver is None:
                    continue
                target, static = self.written_receiver(path, write)
                if target is not None:
                    self.written_members.add((target, static, write.name))

    def written_receiver(self, path: str, write: Write) -> tuple[Target | None, bool]:
        if write.receiver == "this" and write.class_owner is not None and not write.qualifiers:
            return Target(path, write.class_owner), write.static
        if write.receiver is None:
            return None, False
        binding = self.lookup(path, write.scope, write.receiver)
        if binding is None:
            return None, False
        static = binding.kind != "instance" and not write.prototype
        if binding.kind == "instance":
            binding = self.instance_constructor(path, binding)
        if binding is None:
            return None, static
        target, _ = self.binding_target(path, binding)
        # Known namespace exports can lead to the actual class being reassigned.
        for qualifier in write.qualifiers:
            if target is None or target.index is not None:
                return None, static
            target, _ = self.export(target.path, qualifier)
        return target, static

    def module(self, path: str, name: str | None) -> tuple[str | None, str | None]:
        if name is None:
            return None, "unknown_module_source"
        key = (path, name)
        if key not in self.module_cache:
            language = self.files[path].facts.language
            options = _relative_candidates(path, name, language)
            present = [candidate for candidate in options if candidate in self.file_ids]
            if len(present) > 1:
                result = None, "ambiguous_module"
            elif not options:
                result = None, "external_or_unconfigured_module"
            elif not present or present[0] not in self.facts:
                result = None, f"module_not_in_scanned_{language}"
            elif self.files[present[0]].facts.language == "javascript" and self.facts[present[0]].runtime_uncertain:
                result = None, "javascript_module_syntax_not_verified"
            else:
                result = present[0], None
            self.module_cache[key] = result
        return self.module_cache[key]

    def node(self, target: Target) -> dict:
        assert target.index is not None
        return self.nodes[self.files[target.path].symbol_ids[target.index]]

    def lookup_scope(self, path: str, scope: int | None, name: str, *,
                     types: bool = False) -> tuple[int | None, Binding | None]:
        scopes = self.facts[path].scopes
        while scope is not None:
            current = scopes[scope]
            bindings = current.bindings.get(name, [])
            relevant = [entry for entry in bindings if types or entry.kind != "type"]
            if relevant:
                return scope, relevant[0] if len(relevant) == 1 else Binding("ambiguous")
            scope = current.parent
        return None, None

    def lookup(self, path: str, scope: int, name: str, *, types: bool = False) -> Binding | None:
        found, binding = self.lookup_scope(path, scope, name, types=types)
        if not types and found is not None and (path, found, name) in self.reassigned:
            return Binding("reassigned")
        return binding

    def instance_constructor(self, path: str, binding: Binding) -> Binding | None:
        constructor = self.lookup(path, binding.origin_scope, binding.name or "")
        if constructor is None or constructor.kind == "instance" or constructor.starts_at > binding.starts_at:
            return None
        return constructor

    def export(self, path: str, name: str, *, types: bool = False) -> tuple[Target | None, str | None]:
        cache_key = path, name, types
        cached = self.export_cache.get(cache_key)
        if cached is not None:
            return cached
        # Traverse aliases/barrels explicitly; cycles and long chains cannot overflow Python.
        pending = [(path, name)]
        visited = set()
        targets: set[Target] = set()
        blocked: set[str] = set()
        while pending:
            module, public = pending.pop()
            if (module, public) in visited:
                continue
            visited.add((module, public))
            data = self.facts[module]
            if not types and (module.endswith(_DECLARATION_SUFFIXES) or data.has_syntax_error):
                blocked.add("runtime_export_not_verified")
                continue
            explicit = data.exports.get(public)
            if explicit is None and public != "default":
                # Each star might define the name. An unscanned star is unknown, not empty.
                for reference in data.stars:
                    other, reason = self.module(module, reference)
                    if other is None:
                        blocked.add(reason or "unresolved_star_module")
                    else:
                        pending.append((other, public))
                continue
            for binding in explicit or ():
                if binding.kind == "local":
                    binding = self.lookup(module, 0, binding.name or "", types=types) or Binding("unknown")
                if binding.kind == "module":
                    other, reason = self.module(module, binding.source)
                    if other is not None:
                        targets.add(Target(other))
                    else:
                        blocked.add(reason or "unknown_namespace")
                elif binding.kind == "import" or (types and binding.kind == "type_only" and binding.source):
                    other, reason = self.module(module, binding.source)
                    if other is not None and binding.name is not None:
                        pending.append((other, binding.name))
                    else:
                        blocked.add(reason or "unknown_export_alias")
                elif binding.kind in {"symbol", "type"} and binding.declaration is not None:
                    if types or binding.kind == "symbol":
                        targets.add(Target(module, binding.declaration))
                elif binding.kind not in {"type", "type_only"}:
                    blocked.add("export_binding_not_statically_known")
        if len(targets) > 1:
            result = None, "ambiguous_export"
        elif blocked:
            result = None, sorted(blocked)[0]
        elif targets:
            result = next(iter(targets)), None
        else:
            result = None, "no_matching_export"
        self.export_cache[cache_key] = result
        return result

    def binding_target(self, path: str, binding: Binding, *, types: bool = False) -> tuple[Target | None, str | None]:
        if binding.kind == "symbol" or (types and binding.kind == "type"):
            if binding.declaration is not None:
                return Target(path, binding.declaration), None
        if binding.kind in {"module", "import"} or (types and binding.kind == "type_only" and binding.source):
            other, reason = self.module(path, binding.source)
            if other is None:
                return None, reason
            if binding.kind == "module":
                return Target(other), None
            if binding.name is not None:
                return self.export(other, binding.name, types=types)
        if binding.kind == "type_only":
            return None, "type_only_binding"
        if binding.kind == "reassigned":
            return None, "reassigned_binding"
        if binding.kind == "ambiguous":
            return None, "ambiguous_lexical_binding"
        return None, "binding_target_not_statically_known"

    def visible_binding(self, path: str, context: CallContext, name: str,
                        caller: str) -> tuple[Binding | None, str | None]:
        binding = self.lookup(path, context.scope, name)
        if binding is None:
            return None, "no_lexical_binding"
        if context.offset < binding.starts_at:
            recursion = (binding.declaration is not None
                         and self.files[path].symbol_ids[binding.declaration] == caller)
            if not recursion:
                return None, "binding_not_initialized"
        return binding, None

    def class_member(self, target: Target, name: str, *, static: bool) -> tuple[Target | None, str | None]:
        if target.index is None or self.node(target)["kind"] != "class":
            return None, "receiver_not_known_as_class"
        if ((target, static, name) in self.written_members
                or (target, static, None) in self.written_members):
            return None, "reassigned_class_member"
        indexes = self.facts[target.path].members.get((target.index, static, name), [])
        indexes = [index for index in indexes
                   if not self.node(Target(target.path, index)).get("signature_only")]
        callable_members = [index for index in indexes
                            if self.node(Target(target.path, index))["kind"] in {"method", "constructor"}]
        if len(callable_members) == 1 and len(indexes) == 1:
            return Target(target.path, callable_members[0]), None
        if len(indexes) > 1:
            return None, "ambiguous_class_member"
        return None, "class_member_not_statically_callable"

    def receiver_member(self, path: str, context: CallContext, name: str, receiver: str,
                        caller: str) -> tuple[Target | None, str | None]:
        if receiver == "this" and context.class_owner is not None:
            return self.class_member(Target(path, context.class_owner), name, static=context.static)
        binding, reason = self.visible_binding(path, context, receiver, caller)
        if binding is None:
            return None, reason
        is_instance = binding.kind == "instance"
        if is_instance:
            constructor = self.instance_constructor(path, binding)
            if constructor is None:
                return None, "instance_constructor_not_statically_known"
            binding = constructor
        target, reason = self.binding_target(path, binding)
        if target is None:
            return None, reason
        if target.index is None and not is_instance:
            return self.export(target.path, name)
        return self.class_member(target, name, static=not is_instance)

    def call_target(self, call: dict, context: CallContext) -> tuple[Target | None, str | None]:
        path, name, caller = call["path"], call["name"], call["caller"]
        if self.facts[path].has_syntax_error:
            return None, "file_has_syntax_errors"
        if self.facts[path].javascript_syntax_unverified:
            return None, "javascript_syntax_not_verified"
        if path.endswith(_DECLARATION_SUFFIXES):
            return None, "declaration_file_no_runtime"
        if not context.direct:
            return None, "dynamic_or_computed_target"
        if call["receiver"] is not None:
            target, reason = self.receiver_member(path, context, name, call["receiver"], caller)
        else:
            binding, reason = self.visible_binding(path, context, name, caller)
            if binding is None:
                return None, reason
            target, reason = self.binding_target(path, binding)
        if target is None or target.index is None:
            return None, reason or "module_namespace_not_callable"
        node = self.node(target)
        if self.facts[target.path].runtime_uncertain or node.get("ambient"):
            return None, "runtime_declaration_not_verified"
        if call.get("kind") == "constructor":
            if node["kind"] != "class":
                return None, "constructor_target_not_known_as_class"
            constructors = self.facts[target.path].members.get((target.index, False, "constructor"), [])
            definitions = [index for index in constructors
                           if self.node(Target(target.path, index))["kind"] == "constructor"]
            if len(definitions) > 1:
                return None, "ambiguous_constructor"
            # A class with no declared constructor still has meaningful source identity.
            return (Target(target.path, definitions[0]) if definitions else target), None
        if node["kind"] not in {"method", "function"}:
            return None, "declaration_not_callable"
        return target, None

    def module_edges(self, file: ResolvedFile) -> list[dict]:
        result = []
        records = []
        for reference in self.facts[file.path].modules:
            if file.facts.language == "javascript" and self.facts[file.path].runtime_uncertain:
                target, reason = None, "javascript_module_syntax_not_verified"
            else:
                target, reason = self.module(file.path, reference.source)
            detail = {
                "specifier": reference.spelling,
                "kind": reference.kind,
                "line": reference.line,
                "byte_column": reference.byte_column,
                **({"type_only": True} if reference.type_only else {}),
            }
            if target is None:
                records.append({**detail, "resolution": "unresolved", "reason": reason})
            else:
                records.append({**detail, "resolution": "resolved", "target_path": target})
                result.append({"source": self.file_ids[file.path], "target": self.file_ids[target],
                               "relation": "imports", "path": file.path, **detail})
        if records:
            self.file_nodes[file.path]["module_references"] = records
        return result

    def type_edges(self, file: ResolvedFile) -> list[dict]:
        if file.facts.language == "javascript" and self.facts[file.path].runtime_uncertain:
            return []
        result = []
        for ref in self.facts[file.path].types:
            binding = self.lookup(file.path, ref.scope, ref.name, types=True)
            if binding is None:
                continue
            target, _ = self.binding_target(file.path, binding, types=True)
            if target is not None and target.index is not None:
                node = self.node(target)
                if node["kind"] in {"class", "interface", "type_alias"}:
                    result.append({
                        "source": file.symbol_ids[ref.owner], "target": node["id"],
                        "relation": ref.relation, "path": file.path, "line": ref.line,
                        "byte_column": ref.byte_column, "confidence": "INFERRED",
                    })
        return result


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Resolve TS modules and calls after the shared graph has assigned IDs."""
    resolver = _Resolver(graph, files)
    edges = []
    for file in files:
        if file.path in resolver.facts:
            edges.extend(resolver.module_edges(file))
            edges.extend(resolver.type_edges(file))
    by_path = {path: iter(data.calls) for path, data in resolver.facts.items()}
    for call in graph["call_sites"]:
        contexts = by_path.get(call["path"])
        if contexts is None:
            continue
        context = next(contexts)
        target, reason = resolver.call_target(call, context)
        if target is None:
            call.update(resolution="unresolved", reason=reason or "unknown_target")
        else:
            node = resolver.node(target)
            call.update(resolution="resolved")
            edges.append({
                "source": call["caller"], "target": node["id"], "relation": "calls",
                "path": call["path"], "line": call["line"], "byte_column": call["byte_column"],
                "confidence": "INFERRED", **({"conditional": True} if call.get("conditional") else {}),
            })
    return edges
