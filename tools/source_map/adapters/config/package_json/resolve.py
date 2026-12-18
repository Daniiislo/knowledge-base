"""Resolve scoped npm manifest script references without running a shell."""

from pathlib import PurePosixPath

from tools.source_map.adapters.config.package_json.extract import PackageFacts
from tools.source_map.models import ResolvedFile


def _package_owner(path: str, manifests: set[str]) -> str | None:
    for folder in PurePosixPath(path).parents:
        candidate = (folder / "package.json").as_posix()
        if candidate in manifests:
            return candidate
    return None


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Bind exact declarations and package-local approved inventory nodes."""
    file_nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    manifests = {path for path in file_nodes if PurePosixPath(path).name == "package.json"}
    edges = []
    for manifest in files:
        facts = manifest.facts.resolver_data
        if not isinstance(facts, PackageFacts):
            continue
        script_ids = {script.name: symbol for script, symbol in zip(facts.scripts, manifest.symbol_ids, strict=True)}
        references = []
        for script in facts.scripts:
            source = script_ids[script.name]
            target, reason = None, script.reason
            if script.kind == "npm_runs_script":
                target = script_ids.get(script.target)
                if target is None:
                    reason = "script_not_declared"
            elif script.kind == "npm_node_entry":
                candidate = (PurePosixPath(manifest.path).parent / script.target).as_posix()
                if candidate not in file_nodes:
                    reason = "target_not_in_scan"
                elif _package_owner(candidate, manifests) != manifest.path:
                    reason = "outside_package_scope"
                else:
                    target = file_nodes[candidate]["id"]
            detail = {"source": source, "line": script.line, "byte_column": script.byte_column}
            if script.kind is not None:
                detail["kind"] = script.kind
            if target is None:
                detail.update(resolution="unresolved", reason=reason)
            else:
                detail.update(resolution="resolved", target=target)
                edges.append({"source": source, "target": target, "path": manifest.path,
                              "relation": script.kind, "line": script.line, "byte_column": script.byte_column,
                              "confidence": "INFERRED"})
            references.append(detail)
        if references:
            file_nodes[manifest.path]["script_references"] = references
    return edges
