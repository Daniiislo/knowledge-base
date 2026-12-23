"""Find claims affected by changed evidence and apply only current, reviewed corrections."""

from collections.abc import Callable
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

from tools.knowledge_base.contracts import (
    CHANGES_SCHEMA, PROPOSAL_SCHEMA, SCHEMA, canonical_digest, claim_digest, validate,
)
from tools.knowledge_base.intake.catalog import read_source
from tools.knowledge_base.publish.snapshots import (
    activate_snapshot, build_snapshot, create_snapshot, index_body, index_digest, linked_snapshots,
    load_snapshot, replace_expected, unlinked, verify_snapshot,
)
from tools.knowledge_base.read.retrieval import read_status


# A question without affected evidence may not move up in this order.
_STANDING = {"not_covered": 0, "needs_reverification": 1, "partial": 2, "verified": 3}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _map_changed(previous: dict, current: dict) -> bool:
    """Compare what the recorded maps say about the compiler and the map tool."""
    before, after = previous["map"] or {}, current["map"] or {}
    # Losing a known version is a change. Learning one that was unknown before cannot be compared.
    return any(before.get(key) is not None and before[key] != after.get(key)
               for key in ("compiler_context", "tool_digest"))


def detect_changes(previous: dict, current: dict, dependencies: dict) -> dict:
    """Compare two approved catalogs. Unused evidence never invalidates a claim."""
    for catalog in (previous, current):
        validate(catalog, "catalog")
    validate(dependencies, "dependencies")
    before_digest, after_digest = canonical_digest(previous), canonical_digest(current)
    if dependencies["source_manifest_digest"] != before_digest:
        raise ValueError("The dependency record belongs to another source version")
    if previous["capability_id"] != current["capability_id"]:
        raise ValueError("The catalogs describe different capabilities")
    before = {source["id"]: source for source in previous["sources"]}
    after = {source["id"]: source for source in current["sources"]}
    shared = sorted(before.keys() & after.keys())

    def differs(*keys: str) -> list[str]:
        return [name for name in shared if any(before[name][key] != after[name][key] for key in keys)]

    changed, removed = differs("sha256", "kind"), sorted(before.keys() - after.keys())
    renamed, reclassified = differs("root_id", "relative_path"), differs("classification")
    added = sorted(after.keys() - before.keys())
    # Same bytes under a new ID suggest a rename, but only the maintainer can confirm it.
    possible = [{"from": old, "to": new} for old in removed for new in added
                if before[old]["sha256"] == after[new]["sha256"]]
    context_changed = ((previous["context"], previous["tool_identity"])
                       != (current["context"], current["tool_identity"]) or _map_changed(previous, current))
    stale = {*changed, *removed, *reclassified}
    if context_changed:
        # Defines, references, or tool behavior can change what the same code means.
        stale.update(name for name, source in before.items() if source["kind"] != "document")
    affected = sorted(name for name, sources in dependencies["claims"].items() if stale & set(sources))
    return validate({
        "schema": CHANGES_SCHEMA, "status": "no_change" if before_digest == after_digest else "changed",
        "synthesis_required": bool(affected), "capability_id": current["capability_id"],
        "previous_manifest_digest": before_digest, "current_manifest_digest": after_digest,
        "draft_digest": dependencies["draft_digest"], "context_changed": context_changed, "changed": changed,
        "removed": removed, "renamed": renamed, "added": added, "reclassified": reclassified,
        "possible_renames": possible, "affected_claim_ids": affected,
        "affected_pages": [current["capability_id"]] if affected else [],
        "claim_digests": dependencies["claim_digests"],
        "inputs": {"previous": previous, "current": current, "dependencies": dependencies}}, "changes")


def verify_current(catalog: dict) -> None:
    """Confirm that every registered source still has its recorded bytes."""
    for source in catalog["sources"]:
        read_source(catalog, source["id"])


def require_base(manifest: dict, changes: dict) -> None:
    """Accept a change record only if it follows from this snapshot's own reviewed inputs."""
    inputs = changes["inputs"]
    if (manifest["source_manifest_digest"] != changes["previous_manifest_digest"]
            or manifest["draft_digest"] != changes["draft_digest"]
            or manifest["dependencies_digest"] != canonical_digest(inputs["dependencies"])):
        raise ValueError("The detected changes do not start from this snapshot")
    # Repeat the comparison, so a claim that was edited out of the record cannot stay unnoticed.
    if detect_changes(inputs["previous"], inputs["current"], inputs["dependencies"]) != changes:
        raise ValueError("The change record does not match the catalogs that it compares")


def _require_active(root: Path, snapshot_id: str, expected_index_digest: str | None) -> None:
    if expected_index_digest is None or index_digest(root) != expected_index_digest:
        raise ValueError("The index changed or does not match the expected digest")
    if linked_snapshots(root / "index.md") != [snapshot_id]:
        raise ValueError("Only the active snapshot can receive a freshness status")


def update_status(kb_root: Path, snapshot_id: str, changes: dict, expected_status_digest: str | None,
                  expected_index_digest: str | None, checked_at: str) -> dict:
    """Record which public claims of the active snapshot need re-verification. Reviewed pages stay unchanged."""
    validate(changes, "changes")
    root = unlinked(kb_root)
    _require_active(root, snapshot_id, expected_index_digest)
    snapshot = load_snapshot(kb_root, snapshot_id)
    require_base(snapshot["manifest"], changes)
    # A rejected claim was never published, so its private ID must not appear here.
    public = {claim["id"] for claim in snapshot["content"]["claims"]}
    status = validate({"schema": SCHEMA, "snapshot_id": snapshot_id, "checked_at": checked_at,
                       "source_manifest_digest": changes["current_manifest_digest"],
                       "affected_claim_ids": sorted(public & set(changes["affected_claim_ids"]))}, "status")
    # An overlay for a snapshot that was replaced meanwhile would hide the status of the new one.
    replace_expected(root / "status.json", _status_body(status), expected_status_digest, "status",
                     lambda: _require_active(root, snapshot_id, expected_index_digest))
    return status


def _status_body(status: dict) -> bytes:
    return (json.dumps(status, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _compare_claims(base: dict[str, dict], draft: dict[str, dict], changes: dict) -> list[dict]:
    """List differences in affected or new claims; other reviewed claims must stay as they are."""
    affected = set(changes["affected_claim_ids"])
    open_ids = affected | (draft.keys() - base.keys())
    rows = []
    for name in sorted(base.keys() | draft.keys()):
        old, new = base.get(name), draft.get(name)
        same = old is not None and new is not None and all(old[key] == new[key] for key in ("text", "kind", "role"))
        if name in base and name not in affected:
            # Conflict links may change only where the other claim is itself under review.
            if (not same or claim_digest(new) != changes["claim_digests"].get(name)
                    or (set(old["conflicts_with"]) ^ set(new["conflicts_with"])) - open_ids):
                raise ValueError("The replacement draft changes or drops an unaffected reviewed claim")
            continue
        change = "added" if old is None else "removed" if new is None else "reconfirmed" if same else "modified"
        rows.append({"claim_id": name, "change": change, "before": old["text"] if old else None,
                     "after": new["text"] if new else None})
    return rows


def _only_extends(old: dict, new: dict | None, added: set[str]) -> bool:
    """Allow an unaffected question to gain new claims or gaps, but never a better status or a lost gap."""
    if new is None:
        return False
    before, after = set(old["claim_ids"]), set(new["claim_ids"])
    return (before < after and after - before <= added and set(old["gaps"]) <= set(new["gaps"])
            and _STANDING[new["status"]] <= _STANDING[old["status"]])


def _compare_coverage(content: dict, questions: list[dict], gaps: dict[str, str], affected: set[str],
                      added: set[str]) -> list[dict]:
    """List coverage differences. Only a question with an affected claim may be answered differently."""
    def describe(entries: list[dict], texts: dict[str, str]) -> dict[str, dict]:
        return {entry["question_id"]: {"status": entry["status"], "claim_ids": entry["claim_ids"],
                                       "gaps": [texts[name] for name in entry["gap_ids"]]} for entry in entries}

    before, after = describe(content["questions"], content["gaps"]), describe(questions, gaps)
    rows = []
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        if old is not None and not affected & set(old["claim_ids"]) and not _only_extends(old, new, added):
            raise ValueError("The coverage of an unaffected question was changed or dropped")
        rows.append({"question_id": name, "before": old, "after": new})
    return rows


def _added(base: dict[str, dict], draft: dict) -> set[str]:
    return {claim["id"] for claim in draft["claims"]} - base.keys()


def make_proposal(snapshot: dict, changes: dict, replacement_draft: dict | None) -> dict:
    """Describe a bounded correction. It stays a proposal until a reviewer approves its draft."""
    validate(changes, "changes")
    manifest = validate(snapshot["manifest"], "snapshot")
    require_base(manifest, changes)
    base = {claim["id"]: claim for claim in snapshot["content"]["claims"]}
    affected = set(changes["affected_claim_ids"])
    rows, coverage, unresolved = [], [], []
    if not changes["synthesis_required"]:
        if replacement_draft is not None:
            raise ValueError("No reviewed claim is affected, so no replacement is needed")
        status = "no_change"
    elif replacement_draft is None:
        status, unresolved = "unresolved", sorted(affected & base.keys())
    else:
        status = "needs_review"
        validate(replacement_draft, "draft")
        if (replacement_draft["source_manifest_digest"] != changes["current_manifest_digest"]
                or replacement_draft["capability_id"] != changes["capability_id"]):
            raise ValueError("The replacement draft was not written from the current sources")
        rows = _compare_claims(base, {claim["id"]: claim for claim in replacement_draft["claims"]}, changes)
        coverage = _compare_coverage(snapshot["content"], replacement_draft["question_coverage"],
                                     {gap["id"]: gap["text"] for gap in replacement_draft["gaps"]},
                                     affected, _added(base, replacement_draft))
    return validate({
        "schema": PROPOSAL_SCHEMA, "status": status, "capability_id": manifest["capability_id"],
        "base_snapshot_id": manifest["snapshot_id"],
        "base_page_digest": manifest["files"][f"pages/{manifest['capability_id']}.md"],
        "base_manifest_digest": manifest["source_manifest_digest"],
        "current_manifest_digest": changes["current_manifest_digest"],
        "draft_digest": canonical_digest(replacement_draft) if replacement_draft is not None else None,
        "draft": replacement_draft, "changed_claims": rows, "changed_coverage": coverage,
        "unresolved_claim_ids": unresolved, "changes": changes}, "proposal")


def _reuse_snapshot(root: Path, manifest: dict) -> Callable[[], None]:
    """Accept a stored snapshot with the same identity, for example one left by an interrupted run.

    An old overlay for it described other sources, so it is refreshed. The result undoes that refresh.
    """
    name = manifest["snapshot_id"]
    verify_snapshot(root, name)
    path = root / "status.json"
    original = path.read_bytes() if path.is_file() else None
    status = read_status(root)
    if original is None or status["snapshot_id"] != name:
        return lambda: None
    body = _status_body({**status, "checked_at": now(), "affected_claim_ids": [],
                         "source_manifest_digest": manifest["source_manifest_digest"]})
    replace_expected(path, body, hashlib.sha256(original).hexdigest(), "status")
    return lambda: replace_expected(path, original, hashlib.sha256(body).hexdigest(), "status")


def apply_proposal(proposal: dict, review: dict, current_catalog: dict, kb_root: Path,
                   expected_index_digest: str) -> dict:
    """Activate a successor snapshot after rechecking the base, sources, review, and index."""
    validate(proposal, "proposal")
    if proposal["status"] != "needs_review":
        raise ValueError("Only a proposal that is ready for review can be applied")
    root = unlinked(kb_root)
    if index_digest(root) != expected_index_digest:
        raise ValueError("The index changed or does not match the expected digest")
    base = proposal["base_snapshot_id"]
    if linked_snapshots(root / "index.md") != [base]:
        raise ValueError("The proposal's base snapshot is no longer the active one")
    snapshot = load_snapshot(root, base)
    # Rebuild the comparison, so an edited draft or summary cannot pass as the reviewed proposal.
    if make_proposal(snapshot, proposal["changes"], proposal["draft"]) != proposal:
        raise ValueError("The proposal does not match its base snapshot or its listed differences")
    if canonical_digest(current_catalog) != proposal["current_manifest_digest"]:
        raise ValueError("The proposal was written for another source version")
    public = {claim["id"]: claim for claim in snapshot["content"]["claims"]}
    affected = set(proposal["changes"]["affected_claim_ids"])
    validate(review, "review")
    if (public.keys() - affected) & set(review["rejected_claim_ids"]):
        raise ValueError("The review rejects an unaffected claim; that needs a new full draft")
    _compare_coverage(snapshot["content"], review["reviewed_coverage"],
                      {gap["id"]: gap["text"] for gap in proposal["draft"]["gaps"]}, affected,
                      _added(public, proposal["draft"]))
    manifest, _ = build_snapshot(proposal["draft"], current_catalog, review)
    successor = manifest["snapshot_id"]
    stored = (root / "snapshots" / successor).exists()
    if stored:
        restore_status = _reuse_snapshot(root, manifest)
    else:
        create_snapshot(proposal["draft"], current_catalog, review, root / "snapshots")
    # Prepare the result first: after activation, nothing else may fail before it is reported.
    result = {"schema": SCHEMA, "status": "applied", "base_snapshot_id": base, "snapshot_id": successor,
              "index_digest": hashlib.sha256(index_body(proposal["capability_id"], successor)).hexdigest()}
    try:
        activate_snapshot(root, successor, expected_index_digest)
    except BaseException:
        # Remove only a successor this run created, while the previous index is provably still in place.
        if index_digest(root) == expected_index_digest:
            if stored:
                restore_status()
            else:
                shutil.rmtree(root / "snapshots" / successor)
        raise
    return result
