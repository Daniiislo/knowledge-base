"""Resolve static PowerShell script-root dot sources in approved repository files."""
from pathlib import PurePosixPath

from tools.source_map.models import ResolvedFile


def _relative(script: str, target: str) -> str | None:
    parts = list(PurePosixPath(script).parent.parts)
    for part in target.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    edges = []
    for script in files:
        source = nodes[script.path]
        references = []
        for site in script.facts.resolver_data or ():
            detail = {"line": site.line, "byte_column": site.byte_column}
            target = None
            reason = site.reason
            if site.target is not None:
                path = _relative(script.path, site.target)
                target = nodes.get(path)
                reason = "outside_repository" if path is None else "target_not_in_scan"
            if target:
                detail.update(resolution="resolved", target=target["id"], anchor="ps_script_root")
                edges.append({"source": source["id"], "target": target["id"], "path": script.path,
                              "relation": "powershell_dot_source", "confidence": "INFERRED",
                              "anchor": "ps_script_root", "line": site.line, "byte_column": site.byte_column})
            else:
                detail.update(resolution="unresolved", reason=reason)
            references.append(detail)
        if references:
            source["dot_source_references"] = references
    return edges
