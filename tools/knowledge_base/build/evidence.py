"""Collect bounded, located evidence for one capability from approved sources."""

from tools.knowledge_base.contracts import canonical_digest, text
from tools.knowledge_base.sources.catalog import read_source
from tools.knowledge_base.sources.ingest import blocks
from tools.knowledge_base.sources.maps import map_state
from tools.source_map.navigation import find_nodes, search_words, tokens, walk


SEED_LIMIT = 10
TEXT_LIMIT = 20
PACKET_VIEWS = frozenset({"full", "overview"})


def _from_map(catalog: dict, graph: dict, query: str) -> tuple[list[dict], list[dict], bool]:
    by_path = {source["relative_path"]: source["id"] for source in catalog["sources"]
               if source["kind"] != "document"}
    evidence, gaps = [], []
    # Rank the whole map, then keep approved files, so other files cannot use up the seed limit.
    found = find_nodes(graph, query, max(1, len(graph["nodes"])))["matches"]
    approved = [match["node"]["id"] for match in found if match["node"].get("path") in by_path]
    if len(approved) < len(found):
        gaps.append({"code": "map_match_unregistered",
                     "detail": f"{len(found) - len(approved)} matching symbols are in unregistered files"})
    if not approved:
        return [], gaps or [{"code": "map_no_match", "detail": "No mapped symbol matched the capability words"}], False
    route = walk(graph, approved[:SEED_LIMIT], "both", [])
    names = {entry["node"]["id"]: entry["node"] for entry in route["nodes"]}

    def cite(path: str, line: int, **detail) -> None:
        # Relationships into code outside the catalog are reported, never read.
        if path in by_path:
            evidence.append({"source_id": by_path[path], "locator": f"{by_path[path]}#L{line}-L{line}",
                             "found_by": "map", **detail})
        else:
            gaps.append({"code": "unregistered_dependency", "detail": path})

    for entry in route["nodes"]:
        if "path" in entry["node"] and "line" in entry["node"]:
            cite(entry["node"]["path"], entry["node"]["line"], symbol=entry["node"]["name"], depth=entry["depth"])
    for edge in route["edges"]:
        if edge["relation"] != "contains" and "line" in edge:
            target = names.get(edge["target"])
            cite(edge["path"], edge["line"], relation=edge["relation"],
                 target=target["name"] if target else None)
    for site in route["unresolved"]:
        gaps.append({"code": "unresolved_reference", "source_id": by_path.get(site["path"]),
                     "detail": f"{site['name']} at line {site['line']}: {site.get('reason')}"})
    for entry in route["scope"]["diagnostics"]:
        gaps.append({"code": "map_diagnostic", "source_id": by_path.get(entry["path"]),
                     "detail": f"{entry['reason']} at line {entry['line']}"})
    if route["missing_endpoints"]:
        gaps.append({"code": "missing_endpoint", "detail": f"{len(route['missing_endpoints'])} map targets"})
    return evidence, gaps, len(approved) > SEED_LIMIT or route["truncated"]


def _from_text(source: dict, wanted: set[str]) -> tuple[list[dict], bool, int, int]:
    """Search original text too: a missing map edge does not prove a missing condition."""
    if source["kind"] == "document":
        lines = source["text"].splitlines()
        units = [(f"H{item['heading']}P{item['paragraph']}", " ".join(lines[item["start"] - 1:item["end"]]))
                 for item in blocks(source)]
    else:
        units = [(f"L{number}-L{number}", line) for number, line in enumerate(source["text"].splitlines(), 1)]
    scored = [(-len(wanted & tokens(body)), order, place) for order, (place, body) in enumerate(units)
              if wanted & tokens(body)]
    scored.sort()
    return ([{"source_id": source["id"], "locator": f"{source['id']}#{place}", "found_by": "text"}
             for _, _, place in scored[:TEXT_LIMIT]], len(scored) > TEXT_LIMIT, len(units), len(scored))


def _priority_reason(kind: str, map_status: str, map_hits: int, text_hits: int) -> str:
    if kind == "document":
        return "approved_document"
    if map_status == "mapped" and (map_hits or text_hits):
        return "mapped_and_matched"
    if map_status == "unmapped" and text_hits:
        return "unmapped_text_match"
    if text_hits:
        return "text_match"
    if map_status == "unmapped":
        return "unmapped_no_match"
    return "registered_no_match"


def prepare_evidence(catalog: dict, graph: dict | None, query: str, *, view: str = "full") -> dict:
    """Return source IDs, locators, deterministic inventory, and visible gaps. Excerpts stay private."""
    if view not in PACKET_VIEWS:
        raise ValueError("Unsupported packet view; use 'full' or 'overview'")
    text(query, "query", 1024)
    if not catalog["sources"]:
        raise ValueError("Register at least one approved source before preparing evidence")
    freshness, gaps = map_state(catalog, graph)
    recorded, used = catalog["map"], canonical_digest(graph) if graph is not None else None
    if recorded is not None and recorded["digest"] != used:
        raise ValueError("The catalog records another source map; pass that map or record the new one")
    if graph is not None and recorded is None:
        gaps.append({"code": "map_not_recorded",
                     "detail": "The catalog does not name this map, so a snapshot would report it as unknown"})
    sources = [read_source(catalog, source["id"]) for source in catalog["sources"]]
    wanted = search_words(" ".join((query, *catalog["vocabulary"])))
    evidence, truncated = [], False
    if graph is not None:
        # Exact symbols rank first; the capability vocabulary covers different project wording.
        for phrase in dict.fromkeys((query, " ".join(catalog["vocabulary"]))):
            if phrase.strip():
                mapped, map_gaps, capped = _from_map(catalog, graph, phrase)
                evidence += mapped
                gaps += map_gaps
                truncated |= capped
    text_stats: dict[str, tuple[int, bool, int, int]] = {}
    for source in sources:
        located, capped, unit_count, matched_total = _from_text(source, wanted)
        evidence += located
        text_stats[source["id"]] = (len(located), capped, unit_count, matched_total)
        if source["kind"] == "document" and capped:
            # Retain TEXT_LIMIT=20 to keep packets bounded, but flag truncated documents explicitly.
            gaps.append({
                "code": "document_text_truncated",
                "source_id": source["id"],
                "detail": (f"{matched_total} matched blocks of {unit_count} total; packet lists {TEXT_LIMIT} "
                           "— read document extract directly"),
            })
        truncated |= capped
    if truncated:
        gaps.append({"code": "truncated", "detail": "More matches exist than this packet contains"})

    # Read every source again so one packet cannot mix two versions.
    for source in catalog["sources"]:
        read_source(catalog, source["id"])

    def unique(rows: list[dict]) -> list[dict]:
        return list({canonical_digest(row): row for row in rows}.values())

    deduped_evidence = unique(evidence)
    deduped_gaps = unique(gaps)
    map_hits_by_source: dict[str, int] = {}
    for row in deduped_evidence:
        if row.get("found_by") == "map":
            map_hits_by_source[row["source_id"]] = map_hits_by_source.get(row["source_id"], 0) + 1
    unmapped_ids = {gap["source_id"] for gap in deduped_gaps if gap["code"] == "source_not_mapped"}
    inventory = []
    for source in sources:
        sid = source["id"]
        if source["kind"] == "document":
            mstatus = "not_applicable"
        elif graph is None or sid in unmapped_ids:
            mstatus = "unmapped"
        elif freshness == "unknown":
            mstatus = "unknown"
        else:
            mstatus = "mapped"
        text_hits, text_capped, unit_count, matched_total = text_stats[sid]
        mhits = map_hits_by_source.get(sid, 0)
        inventory.append({
            "source_id": sid,
            "kind": source["kind"],
            "sha256": source["sha256"],
            "version": source["version"],
            "map_status": mstatus,
            "map_hits": mhits,
            "text_hits": text_hits,
            "text_matches_total": matched_total,
            "text_truncated": text_capped,
            "unit_count": unit_count,
            "priority_reason": _priority_reason(source["kind"], mstatus, mhits, text_hits),
        })

    manifest = canonical_digest(catalog)
    if view == "overview":
        # Overview is navigation metadata only: omit bulky raw hit rows and duplicate sources metadata,
        # while retaining every gap, truncation flag, map state, and per-source inventory hash/count.
        return {
            "schema": 1, "view": "overview", "navigation_only": True,
            "capability_id": catalog["capability_id"], "query": query,
            "source_manifest_digest": manifest, "map": {"freshness": freshness, "digest": used},
            "investigation_inventory": inventory, "gaps": deduped_gaps, "truncated": truncated,
            "evidence_omitted": True, "omitted_evidence_count": len(deduped_evidence),
        }
    return {"schema": 1, "capability_id": catalog["capability_id"], "query": query,
            "source_manifest_digest": manifest, "map": {"freshness": freshness, "digest": used},
            "sources": [{key: source[key] for key in ("id", "kind", "sha256", "version")} for source in sources],
            "investigation_inventory": inventory,
            "evidence": deduped_evidence, "gaps": deduped_gaps, "truncated": truncated}
