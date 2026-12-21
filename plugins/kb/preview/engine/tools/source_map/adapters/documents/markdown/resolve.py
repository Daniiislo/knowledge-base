"""Bind literal Markdown links against exact approved file and heading IDs."""
from pathlib import PurePosixPath

from tools.source_map.adapters.documents.markdown.extract import DocumentFacts
from tools.source_map.models import ResolvedFile


def _relative(document: str, target: str) -> str | None:
    if not target:
        return document
    parts = list(PurePosixPath(document).parent.parts)
    for part in target.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    file_nodes = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    headings = {}
    for document in files:
        facts = document.facts.resolver_data
        if isinstance(facts, DocumentFacts) and facts.anchors_verified:
            headings[document.path] = dict(zip(facts.headings, document.symbol_ids, strict=True))
    edges = []
    for document in files:
        facts = document.facts.resolver_data
        if not isinstance(facts, DocumentFacts):
            continue
        source = file_nodes[document.path]
        references = []
        for reference in facts.links:
            location = {"line": reference.line, "byte_column": reference.byte_column}
            detail = {**location}
            target = None
            reason = reference.reason
            if reference.path is not None:
                path = _relative(document.path, reference.path)
                if path is None:
                    reason = "outside_repository"
                elif path not in file_nodes:
                    reason = "target_not_in_scan"
                elif reference.fragment is not None:
                    target = headings.get(path, {}).get(reference.fragment)
                    reason = "heading_not_verified"
                else:
                    target = file_nodes[path]["id"]
            if target is None:
                detail.update(resolution="unresolved", reason=reason)
            else:
                detail.update(resolution="resolved", target=target)
                edges.append({"source": source["id"], "target": target, "path": document.path,
                              "relation": "markdown_links_to", "confidence": "INFERRED", **location})
            references.append(detail)
        if references:
            source["document_links"] = references
    return edges
