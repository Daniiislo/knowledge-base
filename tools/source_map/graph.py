from collections import Counter
import json
from pathlib import Path

from .extract import UnsupportedSourceError, read_file_facts
from .inventory import list_source_paths
from .models import ResolvedFile
from .registry import resolve_graph


def _node_id(*parts: str | int) -> str:
    # Encode the components without ambiguous separators in file or symbol names.
    return json.dumps(parts, ensure_ascii=True, separators=(",", ":"))


def build_graph(
    repo_root: Path, *, allow: tuple[str, ...], exclude: tuple[str, ...] = ()
) -> dict:
    """Build a source graph from approved working-tree files."""
    # Start with an empty graph and a list of skipped files.
    root = repo_root.resolve()
    graph = {"nodes": [], "edges": [], "skipped": [], "call_sites": [], "diagnostics": []}

    namespaces = set()
    files = []

    # Reuse one node when multiple files import or declare the same namespace.
    def namespace_node(language: str, name: str) -> str:
        namespace_id = _node_id("namespace", language, name)
        if namespace_id not in namespaces:
            namespaces.add(namespace_id)
            graph["nodes"].append({"id": namespace_id, "kind": "namespace", "name": name,
                                   "language": language})
        return namespace_id

    # Scan approved, Git-tracked paths and skip missing or redirected files.
    for relative in list_source_paths(root, allow=allow, exclude=exclude):
        path = root / relative
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError:
            graph["skipped"].append({"path": relative, "reason": "missing"})
            continue

        if resolved != path or not resolved.is_file():
            graph["skipped"].append({"path": relative, "reason": "not_regular_path"})
            continue

        # Keep a file node even when no extractor supports its language.
        file_id = _node_id("file", relative)
        file_node = {"id": file_id, "kind": "file", "name": path.name, "path": relative}
        graph["nodes"].append(file_node)
        try:
            facts = read_file_facts(resolved, relative=relative)
        except UnsupportedSourceError:
            graph["skipped"].append({"path": relative, "reason": "unsupported_language"})
            continue

        except UnicodeDecodeError:
            graph["skipped"].append({"path": relative, "reason": "invalid_source_encoding"})
            continue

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

    # Resolve only after every approved file has contributed its declarations.
    resolve_graph(graph, files, root)
    return graph
