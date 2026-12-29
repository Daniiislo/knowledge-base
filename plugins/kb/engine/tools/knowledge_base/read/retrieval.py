"""Find reviewed pages for a question using only the files of an exported knowledge base."""

from datetime import datetime
import os
from pathlib import Path

from tools.knowledge_base.contracts import SCHEMA, read_json, status_entries, unknown_provenance, validate
from tools.knowledge_base.publish.snapshots import (
    index_digest, linked_snapshots, planned_capabilities, unlinked, verify_snapshot,
)
from tools.source_map.navigation import search_words, tokens


def read_status(kb_root: Path) -> list[dict] | None:
    """Return the freshness entries supplied by the last update check, if there are any."""
    path = unlinked(kb_root / "status.json")
    if not os.path.lexists(path):
        return None
    if not path.is_file():
        raise ValueError("The freshness overlay must be a regular file")
    return status_entries(validate(read_json(path), "status"))


def _entry_for(manifest: dict, entries: list[dict]) -> dict | None:
    """Prefer the entry of this snapshot; otherwise report an older one of the same capability."""
    # A pilot overlay does not name its capability, so it could be meant for this one.
    own = [entry for entry in entries if entry["capability_id"] in (None, manifest["capability_id"])]
    return next((entry for entry in own if entry["snapshot_id"] == manifest["snapshot_id"]), own[0] if own else None)


def _reader_page(root: Path, manifest: dict, status: dict | None) -> dict:
    name = manifest["snapshot_id"]
    folder = f"snapshots/{name}"
    content = read_json(root / folder / "coverage.json")
    page = f"{folder}/pages/{manifest['capability_id']}.md"
    # An overlay written for another snapshot says nothing about this one.
    bound = status is not None and status["snapshot_id"] == name
    affected = set(status["affected_claim_ids"]) if bound else set()
    public_ids = {claim["id"] for claim in content["claims"]}
    if bound and not affected <= public_ids:
        raise ValueError("The freshness overlay names an unknown claim for this snapshot")
    state = "snapshot_build_time" if not bound else "needs_reverification" if affected else "checked"
    # Apply a matching overlay even when checked_at precedes stated reviewed_at, and surface the anomaly explicitly.
    time_order_anomaly = bool(
        bound and datetime.fromisoformat(status["checked_at"]) < datetime.fromisoformat(manifest["reviewed_at"])
    )
    overlay_state = "matched" if bound else ("mismatched" if status is not None else "absent")
    stale_claim_ids = sorted(claim["id"] for claim in content["claims"] if claim["id"] in affected)
    current_claim_ids = sorted(claim["id"] for claim in content["claims"] if claim["id"] not in affected)
    return {
        "capability_id": manifest["capability_id"], "snapshot_id": name, "page": page,
        "vocabulary": content["vocabulary"],
        # Nothing protects the review time from an edit, so it is shown as a statement and not as an observation.
        "freshness": {"status": state, "observed_at": status["checked_at"] if bound else None,
                      "stated_review_time": manifest["reviewed_at"]},
        # Additive overlay diagnostics separate absent vs mismatched overlays and surface timestamp anomalies.
        "overlay": {"status": overlay_state, "applied": bound,
                    "snapshot_id": status["snapshot_id"] if status is not None else None,
                    "checked_at": status["checked_at"] if bound else None,
                    "time_order_anomaly": time_order_anomaly},
        "stale_claim_ids": stale_claim_ids,
        "current_claim_ids": current_claim_ids,
        "unknown_provenance": unknown_provenance(manifest),
        "claims": [{**{key: claim[key] for key in ("id", "text", "kind", "role", "conflicts_with")},
                    "stale": claim["id"] in affected,
                    "stale_conflicts": sorted(other for other in claim["conflicts_with"] if other in affected),
                    "citation": f"{page}#{claim['id']}",
                    "evidence": [{"id": ref, "path": f"{folder}/evidence/{ref}.md"} for ref in claim["evidence"]]}
                   for claim in content["claims"]],
        "coverage": [{"question_id": entry["question_id"], "claim_ids": entry["claim_ids"],
                      "stale_claim_ids": [cid for cid in entry["claim_ids"] if cid in affected],
                      "current_claim_ids": [cid for cid in entry["claim_ids"] if cid not in affected],
                      "status": ("needs_reverification" if affected & set(entry["claim_ids"]) else entry["status"]),
                      "gaps": [content["gaps"][gap] for gap in entry["gap_ids"]]}
                     for entry in content["questions"]],
    }


def retrieve_pages(index_path: Path, query: str, limit: int = 3) -> dict:
    """Rank reviewed pages for a question using only files inside the exported KB."""
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")
    index = unlinked(index_path)
    root = index.parent
    if not index.is_file():
        raise ValueError("The knowledge index does not exist")
    wanted = search_words(query)
    status = read_status(root) or []
    ranked, capabilities = [], []
    for name in linked_snapshots(index):
        manifest = verify_snapshot(root, name)
        page = _reader_page(root, manifest, _entry_for(manifest, status))
        capabilities.append({"capability_id": page["capability_id"], "page": page["page"],
                             "state": "needs_reverification" if page["stale_claim_ids"] else "covered"})
        label = tokens(" ".join((page["capability_id"], *page["vocabulary"])))
        statements = tokens(" ".join(f"{claim['id']} {claim['text']}" for claim in page["claims"]))
        score = (len(wanted & label), len(wanted & statements))
        if any(score):
            ranked.append(((-score[0], -score[1], page["capability_id"], name), page))
    ranked.sort(key=lambda entry: entry[0])
    # A reader must be able to say that a planned topic has no page, instead of answering from another one.
    active = {entry["capability_id"] for entry in capabilities}
    capabilities += [{"capability_id": name, "state": "not_covered", "summary": summary}
                     for name, summary in planned_capabilities(index).items() if name not in active]
    return {"schema": SCHEMA, "status": "matched" if ranked else "no_match", "query": query,
            "index_digest": index_digest(root), "matches": [page for _, page in ranked[:limit]],
            "capabilities": sorted(capabilities, key=lambda entry: entry["capability_id"]), "total": len(ranked), "truncated": len(ranked) > limit}
