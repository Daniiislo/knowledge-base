"""Resolve only same-workflow jobs and exact approved script paths."""
from tools.source_map.adapters.config.ci_yaml.extract import WorkflowFacts
from tools.source_map.models import ResolvedFile


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    file_nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    edges = []
    for workflow in files:
        facts = workflow.facts.resolver_data
        if not isinstance(facts, WorkflowFacts):
            continue
        jobs = {name: symbol for (_, name, _), symbol in
                zip(workflow.facts.declarations, workflow.symbol_ids, strict=True)}
        references = []
        for reference in facts.references:
            source = jobs[reference.job]
            location = {"source": source, "line": reference.line, "byte_column": reference.byte_column}
            detail = {**location, "kind": reference.kind}
            target = None
            if reference.target is not None:
                target = (jobs.get(reference.target) if reference.kind == "ci_needs_job"
                          else file_nodes.get(reference.target, {}).get("id"))
                if target == source:
                    target = None
            if target is not None:
                edges.append({**location, "target": target, "path": workflow.path,
                              "relation": reference.kind, "confidence": "INFERRED"})
                detail.update(resolution="resolved", target=target)
            else:
                detail.update(resolution="unresolved", reason=reference.reason or "target_not_in_scan")
            references.append(detail)
        if references:
            file_nodes[workflow.path]["ci_references"] = references
    return edges
