"""Resolve literal project references only against authorized tracked file nodes."""

import posixpath

from tools.source_map.adapters.dotnet.msbuild.extract import ProjectFacts, ProjectPlatform
from tools.source_map.models import ResolvedFile


def _platform_evidence(item: ProjectPlatform) -> dict:
    location = {"value": item.value, "line": item.line, "byte_column": item.byte_column}
    if item.condition_scopes:
        location.update(conditional=True, condition_scopes=list(item.condition_scopes))
    return location


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Attach declaration evidence, not a claim about the evaluated MSBuild graph."""
    by_path = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    edges = []
    for file in files:
        facts = file.facts.resolver_data
        if not isinstance(facts, ProjectFacts):
            continue
        references = []
        source = by_path[file.path]
        if facts.frameworks:
            source["target_frameworks"] = [_platform_evidence(item) for item in facts.frameworks]
        if facts.sdk is not None:
            source["project_sdk"] = _platform_evidence(facts.sdk)
        for item in facts.references:
            reason = item.reason
            target = None
            if item.path is not None:
                candidate = posixpath.normpath(posixpath.join(posixpath.dirname(file.path), item.path))
                if candidate in {".", ".."} or candidate.startswith(("../", "/")):
                    reason = "outside_scan_root"
                elif candidate not in by_path:
                    reason = "project_not_in_scan"
                else:
                    target = by_path[candidate]["id"]
            evidence = {"line": item.line, "byte_column": item.byte_column}
            if item.condition_scopes:
                evidence.update(conditional=True, condition_scopes=list(item.condition_scopes))
            if target is None:
                references.append({**evidence, "resolution": "unresolved", "reason": reason})
            else:
                references.append({**evidence, "resolution": "resolved", "target": target})
                edges.append({**evidence, "source": source["id"], "target": target, "path": file.path,
                              "relation": "project_reference", "confidence": "INFERRED",
                              "evidence": "literal_project_reference_include"})
        if references:
            source["project_references"] = references
    return edges
