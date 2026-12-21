"""Resolve CSS import declarations within the approved files."""
from pathlib import PurePosixPath

from tools.source_map.models import ResolvedFile


def _relative_path(source: str, target: str) -> str | None:
    # Normalize only slash-relative segments and never escape the repository.
    result = list(PurePosixPath(source).parent.parts)
    for part in target.split("/"):
        if part == "..":
            if not result:
                return None
            result.pop()
        elif part != ".":
            result.append(part)
    return "/".join(result)


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    file_nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    edges = []
    for css in files:
        source = file_nodes[css.path]
        imports = []
        for reference in css.facts.resolver_data or ():
            location = {"line": reference.line, "byte_column": reference.byte_column}
            detail = {**location, "conditional": reference.conditional}
            target = None
            reason = reference.reason
            if reference.target is not None:
                path = _relative_path(css.path, reference.target)
                target = file_nodes.get(path)
                if path is None:
                    reason = "outside_repository"
                elif target is None:
                    reason = "target_not_in_scan"
            if target is None:
                detail.update(resolution="unresolved", reason=reason)
            else:
                detail.update(resolution="resolved", target=target["id"])
                edges.append({"source": source["id"], "target": target["id"], "path": css.path,
                              "relation": "css_import", "confidence": "INFERRED", **location,
                              "conditional": reference.conditional})
            imports.append(detail)
        if imports:
            source["stylesheet_imports"] = imports
    return edges
