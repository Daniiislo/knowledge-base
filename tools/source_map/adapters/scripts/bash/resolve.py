"""Resolve supported source sites to approved shell file nodes."""

from pathlib import PurePosixPath

from tools.source_map.models import ResolvedFile


def _source_target(importer: str, target: str) -> str | None:
    parts = list(PurePosixPath(importer).parent.parts)
    for part in target.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    file_nodes = {n["path"]: n for n in graph["nodes"] if n["kind"] == "file"}
    edges = []
    for shell in files:
        source = file_nodes[shell.path]
        sites = []
        for reference in shell.facts.resolver_data or ():
            location = {"line": reference.line, "byte_column": reference.byte_column}
            detail = {**location}
            if reference.anchor:
                detail["anchor"] = reference.anchor
            reason = reference.reason
            target = None
            if reference.target is not None:
                path = _source_target(shell.path, reference.target)
                target = file_nodes.get(path)
                reason = "outside_repository" if path is None else "target_not_in_scan"
            if target is None:
                detail.update(resolution="unresolved", reason=reason)
            else:
                detail.update(resolution="resolved", target=target["id"])
                edges.append({"source": source["id"], "target": target["id"], "path": shell.path,
                              "relation": "shell_source", "confidence": "INFERRED", **location,
                              "anchor": reference.anchor})
            sites.append(detail)
        if sites:
            source["source_references"] = sites
    return edges
