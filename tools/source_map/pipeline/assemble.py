"""Assign stable node IDs and assemble adapter facts into the shared graph."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
import json

from tools.source_map.models import BatchFileFacts, FileFacts, ResolvedFile


@dataclass(frozen=True)
class SourceInput:
    path: str
    name: str
    record: str | FileFacts | BatchFileFacts
    has_file_node: bool = True


def _node_id(*parts: str | int) -> str:
    # Encode the components without ambiguous separators in file or symbol names.
    return json.dumps(parts, ensure_ascii=True, separators=(",", ":"))



def assemble_graph(inputs: Iterable[SourceInput]) -> tuple[dict, list[ResolvedFile], list[ResolvedFile]]:
    """Assemble in inventory order and return facts for deferred resolution."""
    graph = {"nodes": [], "edges": [], "skipped": [], "call_sites": [], "diagnostics": []}

    namespaces = set()
    files = []
    batch_context = []
    batch_ids = {}
    batch_calls = []
    batch_relations = []
    batch_modules = []

    # Reuse one node when multiple files import or declare the same namespace.
    def namespace_node(language: str, name: str) -> str:
        namespace_id = _node_id("namespace", language, name)
        if namespace_id not in namespaces:
            namespaces.add(namespace_id)
            graph["nodes"].append({"id": namespace_id, "kind": "namespace", "name": name,
                                   "language": language})
        return namespace_id

    for item in inputs:
        relative, record = item.path, item.record
        if not item.has_file_node:
            graph["skipped"].append({"path": relative, "reason": record})
            continue

        # Keep a file node even when no extractor supports its language.
        file_id = _node_id("file", relative)
        file_node = {"id": file_id, "kind": "file", "name": item.name, "path": relative}
        graph["nodes"].append(file_node)
        if isinstance(record, str):
            graph["skipped"].append({"path": relative, "reason": record})
            continue
        facts = record.facts if isinstance(record, BatchFileFacts) else record

        # Keep partial-file evidence separate from files that were skipped entirely.
        graph["diagnostics"].extend({"path": relative, **entry._asdict()} for entry in facts.diagnostics)

        # Turn declarations into nodes and link each one to its source file.
        file_node["language"] = facts.language
        declarations = facts.declarations
        occurrences = Counter()
        symbol_ids = []
        for index, (kind, name, line) in enumerate(declarations):
            # Keep same-named declarations distinct without tying identity to line numbers.
            occurrences[kind, name] += 1
            symbol_id = _node_id("declaration", relative, kind, name, occurrences[kind, name])
            symbol_ids.append(symbol_id)
            # Core identity fields take precedence over adapter-supplied metadata.
            symbol = {**facts.metadata.get(index, {}), "id": symbol_id, "kind": kind,
                      "name": name, "path": relative, "line": line, "language": facts.language}
            graph["nodes"].append(symbol)
            graph["edges"].append(
                {
                    "source": file_id,
                    "target": symbol_id,
                    "relation": "contains",
                    "path": relative,
                    "line": line,
                }
            )

        if isinstance(record, BatchFileFacts):
            batch_ids[relative] = symbol_ids
            batch_context.append(ResolvedFile(relative, facts, symbol_ids))
            if record.module_references:
                batch_modules.append((file_node, record.module_references))
        else:
            files.append(ResolvedFile(relative, facts, symbol_ids))

        # A using directive links the file to a namespace it imports.
        for name, line in facts.namespace_imports:
            namespace_id = namespace_node(facts.language, name)
            graph["edges"].append(
                {
                    "source": file_id,
                    "target": namespace_id,
                    "relation": "imports",
                    "path": relative,
                    "line": line,
                }
            )

        # Link each declaring file to its namespace and each namespace to its top-level types.
        for name, line, members in facts.namespace_memberships:
            namespace_id = namespace_node(facts.language, name)
            graph["edges"].append(
                {"source": file_id, "target": namespace_id, "relation": "contains",
                 "path": relative, "line": line}
            )
            for index in members:
                graph["edges"].append(
                    {"source": namespace_id, "target": symbol_ids[index], "relation": "contains",
                     "path": relative, "line": declarations[index][2]}
                )

        # Add structural membership separately from call resolution.
        for owner, member, relation in facts.relationships:
            graph["edges"].append(
                {"source": symbol_ids[owner], "target": symbol_ids[member], "relation": relation,
                 "path": relative, "line": declarations[member][2]}
            )

        # Keep observed call sites separate from edges until a resolver can identify their targets.
        first_call = len(graph["call_sites"])
        for site in facts.call_sites:
            graph["call_sites"].append(
                {
                    "caller": file_id if site.caller_index is None else symbol_ids[site.caller_index],
                    "receiver": site.receiver,
                    "name": site.name,
                    "path": relative,
                    "line": site.line,
                    "byte_column": site.byte_column,
                    "argument_count": site.argument_count,
                    **({"kind": site.kind} if site.kind != "invocation" else {}),
                    **({"conditional": True} if site.conditional else {}),
                }
            )

        # The list exists only when an adapter looked for requests, so a reader can tell "none" from "not read".
        if facts.http_calls is not None:
            graph.setdefault("http_calls", []).extend(
                {"caller": file_id if call.caller_index is None else symbol_ids[call.caller_index], "path": relative,
                 "line": call.line, "byte_column": call.byte_column, "method": call.method, "base": call.base,
                 "address": call.address, **({"conditional": True} if call.conditional else {})}
                for call in facts.http_calls)

        if isinstance(record, BatchFileFacts):
            batch_calls.extend(zip(
                graph["call_sites"][first_call:], record.targets, record.reasons, strict=True,
            ))
            batch_relations.extend((relative, entry) for entry in record.relations)

    # Only assembly can translate a verified declaration reference to a graph ID.
    for site, target, reason in batch_calls:
        if target is None:
            site.update(resolution="unresolved", reason=reason)
        else:
            ids = batch_ids.get(target.path)
            if ids is None:
                # A working-tree file may have disappeared between inventory and assembly.
                site.update(resolution="unresolved", reason="batch_target_unavailable")
                continue
            site["resolution"] = "resolved"
            evidence = {} if target.target_evidence is None else {"target_evidence": target.target_evidence}
            site.update(evidence)
            graph["edges"].append({
                "source": site["caller"], "target": ids[target.declaration_index],
                "relation": "calls", "path": site["path"], "line": site["line"],
                "byte_column": site["byte_column"], "confidence": "INFERRED", **evidence,
                **({"conditional": True} if site.get("conditional") else {}),
                # Passing a method is not calling it, so a reader must be able to tell the two apart.
                **({"kind": site["kind"]} if site.get("kind") == "method_reference" else {}),
            })

    # A relation can join two files, so link it only after every file has its IDs.
    for relative, entry in batch_relations:
        # Either file may have disappeared between inventory and assembly.
        if entry.source.path in batch_ids and entry.target.path in batch_ids:
            graph["edges"].append({
                "source": batch_ids[entry.source.path][entry.source.declaration_index],
                "target": batch_ids[entry.target.path][entry.target.declaration_index],
                "relation": entry.relation, "path": relative, "line": entry.line, "confidence": "INFERRED",
            })

    # Module references target file nodes, not symbols.
    for file_node, modules in batch_modules:
        references = []
        for ref in modules:
            details = {"specifier": ref.specifier, "kind": ref.kind, "line": ref.line,
                       "byte_column": ref.byte_column, **({"type_only": True} if ref.type_only else {})}
            if ref.target_path not in batch_ids:
                references.append({**details, "resolution": "unresolved",
                                   "reason": "no_scoped_compiler_module"})
                continue
            references.append({**details, "resolution": "resolved", "target_path": ref.target_path})
            graph["edges"].append({"source": file_node["id"], "target": _node_id("file", ref.target_path),
                                   "relation": "imports", "path": file_node["path"], **details})
        file_node["module_references"] = references

    return graph, files, batch_context
