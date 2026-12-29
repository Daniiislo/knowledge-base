"""Compare a source map with the catalog and record which map supports its code evidence."""

from tools.knowledge_base.contracts import canonical_digest, validate


def map_state(catalog: dict, graph: dict | None) -> tuple[str, list[dict]]:
    """Compare the map with the catalog before any relationship is trusted."""
    if graph is None:
        return "absent", [{"code": "map_absent", "detail": "Evidence was found by text search only"}]
    provenance = graph.get("provenance")
    if not isinstance(provenance, dict) or not isinstance(provenance.get("sources"), dict):
        return "unknown", [{"code": "map_freshness_unknown", "detail": "The map does not record its source hashes"}]
    skipped = {entry["path"]: entry["reason"] for entry in graph.get("skipped", [])}
    present = {node.get("path") for node in graph["nodes"]}
    gaps, code = [], [source for source in catalog["sources"] if source["kind"] != "document"]
    for source in code:
        path = source["relative_path"]
        recorded = provenance["sources"].get(path)
        if recorded is not None and recorded != source["sha256"]:
            raise ValueError("The source map was built from another version of an approved source")
        # A recorded hash only proves that the file was seen; it must also have been read into the map.
        if recorded is None or path in skipped or path not in present:
            gaps.append({"code": "source_not_mapped", "source_id": source["id"],
                         "detail": skipped.get(path, "The map does not cover this approved source")})
    return "uncovered" if len(gaps) == len(code) else "partial" if gaps else "current", gaps


def compiler_context(graph: dict) -> str | None:
    """Identify the compilers and settings behind a map. One that did not report its identity makes all of it unknown."""
    provenance = graph.get("provenance")
    context = (provenance.get("context") if isinstance(provenance, dict) else None) or {}
    identified = "digest" in context and all(entry.get("identity") is not None for entry in context["adapters"])
    return context["digest"] if identified else None


def record_map(catalog: dict, graph: dict) -> dict:
    """Return a new catalog that names this map, its code revision, and its compiler context.

    The catalog digest then carries these versions through the draft and the review into the snapshot.
    """
    if not any(source["kind"] != "document" for source in catalog["sources"]):
        raise ValueError("Register the code sources before recording their map")
    coverage, _ = map_state(catalog, graph)
    provenance = graph.get("provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    tool = provenance.get("tool") or {}
    revision = provenance.get("code_revision")
    record = {"digest": canonical_digest(graph), "coverage": coverage, "code_revision": revision,
              # Without a revision there was nothing to compare, so an empty list would not mean clean.
              "dirty": provenance.get("dirty") if revision is not None else None,
              "compiler_context": compiler_context(graph), "tool_digest": tool.get("digest")}
    return validate({**catalog, "map": record}, "catalog")
