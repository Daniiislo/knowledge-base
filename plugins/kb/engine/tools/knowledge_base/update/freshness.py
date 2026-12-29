"""Find claims affected by changed evidence and apply only current, reviewed corrections."""

from collections.abc import Callable
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

from tools.knowledge_base.contracts import (
    CHANGES_SCHEMA, PROPOSAL_SCHEMA, SCHEMA, canonical_digest, claim_digest, read_json, status_entries,
    validate,
)
from tools.knowledge_base.sources.catalog import load_catalog
from tools.knowledge_base.sources.ingest import document_blocks
from tools.knowledge_base.publish.snapshots import (
    activate_snapshot, build_snapshot, create_snapshot, file_digest, index_digest, linked_snapshots, load_snapshot,
    replace_expected, successor_index, unlinked, verify_snapshot,
)
from tools.knowledge_base.read.retrieval import read_status


# A question without affected evidence may not move up in this order.
_STANDING = {"not_covered": 0, "needs_reverification": 1, "partial": 2, "verified": 3}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compiler_changed(previous: dict, current: dict) -> bool:
    """Compare what the recorded maps say about the compiler and its settings.

    A newer map tool alone does not matter: rules cite the code itself, and that did not change.
    """
    before, after = previous["map"] or {}, current["map"] or {}
    # Losing a known version is a change. Learning one that was unknown before cannot be compared.
    return before.get("compiler_context") is not None and before["compiler_context"] != after.get("compiler_context")


def detect_changes(previous: dict, current: dict, dependencies: dict, current_blocks: dict,
                   recheck: tuple[str, ...] | list[str] = ()) -> dict:
    """Compare two approved catalogs. Unused evidence never invalidates a claim.

    An edited document affects the claims that cite an edited block. `recheck` can only add claims.
    """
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
                       != (current["context"], current["tool_identity"]) or compiler_changed(previous, current))
    stale = {*changed, *removed, *reclassified}
    if context_changed:
        # Defines, references, or tool behavior can change what the same code means.
        stale.update(name for name, source in before.items() if source["kind"] != "document")
    if not set(recheck) <= dependencies["claims"].keys():
        raise ValueError("A claim to recheck is not part of the reviewed draft")

    # Compare an edited document by block when both versions are described. Otherwise all of it is stale.
    recorded, locators = dependencies.get("blocks", {}), dependencies.get("locators", {})
    compared = [name for name in changed if name in recorded and name in current_blocks]
    stale -= set(compared) - set(reclassified)
    moved, lost, blocks, sections = {}, set(), {}, set()
    for name in compared:
        places: dict[str, tuple[list[str], list[str]]] = {}
        for side, entries in enumerate((recorded[name], current_blocks[name])):
            for label, identity in entries:
                places.setdefault(identity, ([], []))[side].append(label)
        # Repeated text keeps its order. When its count differs, no pairing can be trusted.
        pairs = {old: new for olds, news in places.values() if len(olds) == len(news)
                 for old, new in zip(olds, news)}
        gone = [label for label, _ in recorded[name] if label not in pairs]
        kept = set(pairs.values())
        fresh = [label for label, _ in current_blocks[name] if label not in kept]
        blocks[name] = {"added": [f"{name}#{label}" for label in fresh], "removed": [f"{name}#{label}" for label in gone]}
        lost.update(f"{name}#{label}" for label in gone)
        moved.update({f"{name}#{old}": f"{name}#{new}" for old, new in pairs.items()})
        # Remember each section by its heading in the new version. Text before any heading has no heading block.
        headings = {f"{label.split('P')[0]}P0" for label in fresh}
        headings |= {pairs.get(old, old if old == "H0P0" else None) for old in (f"{label.split('P')[0]}P0" for label in gone)}
        sections.update(f"{name}#{heading}" for heading in headings if heading)
    affected = sorted(name for name, sources in dependencies["claims"].items()
                      if stale & set(sources) or lost & set(locators.get(name, ())) or name in recheck)
    cited = {reference for references in locators.values() for reference in references}
    nearby = sorted(name for name, references in locators.items() if name not in affected and any(
        f"{moved[reference].rsplit('P', 1)[0]}P0" in sections for reference in references if reference in moved))
    return validate({
        "schema": CHANGES_SCHEMA, "status": "no_change" if before_digest == after_digest else "changed",
        "synthesis_required": bool(affected), "capability_id": current["capability_id"],
        "previous_manifest_digest": before_digest, "current_manifest_digest": after_digest,
        "draft_digest": dependencies["draft_digest"], "context_changed": context_changed, "changed": changed,
        "removed": removed, "renamed": renamed, "added": added, "reclassified": reclassified,
        "possible_renames": possible, "affected_claim_ids": affected,
        "affected_pages": [current["capability_id"]] if affected else [],
        # Only a reader can tell whether an added block is an exception to a nearby claim.
        "document_blocks": blocks, "nearby_claim_ids": nearby,
        "relocated": {old: new for old, new in moved.items() if old != new and old in cited},
        "claim_digests": dependencies["claim_digests"],
        "inputs": {"previous": previous, "current": current, "dependencies": dependencies,
                   "current_blocks": {name: current_blocks[name] for name in compared},
                   "recheck": sorted(set(recheck))}}, "changes")


def require_base(manifest: dict, changes: dict) -> None:
    """Accept a change record only if it follows from this snapshot's own reviewed inputs."""
    inputs = changes["inputs"]
    if (manifest["source_manifest_digest"] != changes["previous_manifest_digest"]
            or manifest["draft_digest"] != changes["draft_digest"]
            or manifest["dependencies_digest"] != canonical_digest(inputs["dependencies"])):
        raise ValueError("The detected changes do not start from this snapshot")
    # Repeat the comparison, so a claim that was edited out of the record cannot stay unnoticed.
    if detect_changes(**inputs) != changes:
        raise ValueError("The change record does not match the catalogs that it compares")


def _require_active(root: Path, snapshot_id: str, expected_index_digest: str | None) -> None:
    if expected_index_digest is None or index_digest(root) != expected_index_digest:
        raise ValueError("The index changed or does not match the expected digest")
    if snapshot_id not in linked_snapshots(root / "index.md"):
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
    entry = {"capability_id": snapshot["manifest"]["capability_id"], "snapshot_id": snapshot_id,
             "checked_at": checked_at, "source_manifest_digest": changes["current_manifest_digest"],
             "affected_claim_ids": sorted(public & set(changes["affected_claim_ids"]))}
    path = root / "status.json"
    if (file_digest(path) if path.is_file() else None) != expected_status_digest:
        raise ValueError("The status changed or does not match the expected digest")
    status = _with_entry(root, entry)
    # An overlay for a snapshot that was replaced meanwhile would hide the status of the new one.
    replace_expected(root / "status.json", _status_body(status), expected_status_digest, "status",
                     lambda: _require_active(root, snapshot_id, expected_index_digest))
    return status


def _with_entry(root: Path, entry: dict) -> dict:
    """Replace the entry of one capability. A check says nothing about the others, so theirs stay."""
    kept = {}
    for other in read_status(root) or []:
        manifest = root / "snapshots" / other["snapshot_id"] / "manifest.json"
        # The pilot did not name the capability; its snapshot does, unless it is gone.
        name = other["capability_id"] or (read_json(manifest)["capability_id"] if manifest.is_file() else None)
        if name is not None:
            kept[name] = {**other, "capability_id": name}
    kept[entry["capability_id"]] = entry
    return validate({"schema": SCHEMA, "capabilities": [kept[name] for name in sorted(kept)]}, "status")


def _status_body(status: dict) -> bytes:
    return (json.dumps(status, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _compare_claims(base: dict[str, dict], draft: dict[str, dict], changes: dict) -> list[dict]:
    """List differences in affected or new claims; other reviewed claims must stay as they are."""
    affected = set(changes["affected_claim_ids"])
    open_ids = affected | (draft.keys() - base.keys())
    locators = changes["inputs"]["dependencies"].get("locators", {})
    rows = []
    for name in sorted(base.keys() | draft.keys()):
        old, new = base.get(name), draft.get(name)
        same = old is not None and new is not None and all(old[key] == new[key] for key in ("text", "kind", "role"))
        if name in base and name not in affected:
            # Conflict links may change only where the other claim is itself under review.
            # Its citations must follow the document exactly: an old locator may now name another rule.
            reviewed = locators.get(name, new["locator_refs"] if new else [])
            if (not same or new["locator_refs"] != [changes["relocated"].get(entry, entry) for entry in reviewed]
                    or claim_digest({**new, "locator_refs": reviewed}) != changes["claim_digests"].get(name)
                    or (set(old["conflicts_with"]) ^ set(new["conflicts_with"])) - open_ids):
                raise ValueError("The replacement draft changes or drops an unaffected reviewed claim")
            continue
        change = "added" if old is None else "removed" if new is None else "reconfirmed" if same else "modified"
        rows.append({"claim_id": name, "change": change, "before": old["text"] if old else None,
                     "after": new["text"] if new else None})
    return rows


def _only_extends(old: dict, new: dict | None, added: set[str], fresh: set[str]) -> bool:
    """Allow an unaffected question to gain claims. Only one from new evidence may close a gap or raise the status."""
    if new is None:
        return False
    before, after = set(old["claim_ids"]), set(new["claim_ids"])
    return before < after and after - before <= added and (
        bool((after - before) & fresh)
        or (set(old["gaps"]) <= set(new["gaps"]) and _STANDING[new["status"]] <= _STANDING[old["status"]]))


def _compare_coverage(content: dict, questions: list[dict], gaps: dict[str, str], draft: dict, changes: dict) -> list[dict]:
    """List coverage differences. A question may be answered differently only when its evidence changed."""
    base = {claim["id"]: claim for claim in content["claims"]}
    claims = {claim["id"]: claim for claim in draft["claims"]}
    added = claims.keys() - base.keys()
    fresh = {name for name in added if _cites_new_evidence(claims[name], changes)}
    # A statement that gained or lost a contradiction changes what its questions can say.
    affected = set(changes["affected_claim_ids"]) | {
        name for name in base.keys() & claims.keys()
        if set(base[name]["conflicts_with"]) != set(claims[name]["conflicts_with"])}

    def describe(entries: list[dict], texts: dict[str, str]) -> dict[str, dict]:
        return {entry["question_id"]: {"status": entry["status"], "claim_ids": entry["claim_ids"],
                                       "gaps": [texts[name] for name in entry["gap_ids"]]} for entry in entries}

    before, after = describe(content["questions"], content["gaps"]), describe(questions, gaps)
    rows = []
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        if old is not None and not affected & set(old["claim_ids"]) and not _only_extends(old, new, added, fresh):
            raise ValueError("The coverage of an unaffected question was changed or dropped")
        rows.append({"question_id": name, "before": old, "after": new})
    return rows


def _cites_new_evidence(claim: dict, changes: dict) -> bool:
    blocks = changes["document_blocks"]
    # A changed code file cannot be compared by paragraph, so all of it counts as new.
    sources = {*changes["added"], *(name for name in changes["changed"] if name not in blocks)}
    return any(reference.split("#")[0] in sources or reference in blocks.get(reference.split("#")[0], {}).get("added", ())
               for reference in claim["locator_refs"])


def make_proposal(snapshot: dict, changes: dict, replacement_draft: dict | None) -> dict:
    """Describe a bounded correction. It stays a proposal until a reviewer approves its draft."""
    validate(changes, "changes")
    manifest = validate(snapshot["manifest"], "snapshot")
    require_base(manifest, changes)
    base = {claim["id"]: claim for claim in snapshot["content"]["claims"]}
    affected = set(changes["affected_claim_ids"])
    rows, coverage, unresolved = [], [], []
    # New evidence can hold a rule that no claim covers, and a page must also be able to let go of a file that no
    # claim cites. So a draft is welcome after any change, even when no claim is affected.
    changed = changes["status"] == "changed"
    if not changes["synthesis_required"] and not (changed and replacement_draft is not None):
        if replacement_draft is not None:
            raise ValueError("No source changed, so no replacement is needed")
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
                                     replacement_draft, changes)
    return validate({
        "schema": PROPOSAL_SCHEMA, "status": status, "capability_id": manifest["capability_id"],
        "base_snapshot_id": manifest["snapshot_id"],
        "base_page_digest": manifest["files"][f"pages/{manifest['capability_id']}.md"],
        "base_manifest_digest": manifest["source_manifest_digest"],
        "current_manifest_digest": changes["current_manifest_digest"],
        "draft_digest": canonical_digest(replacement_draft) if replacement_draft is not None else None,
        "draft": replacement_draft, "changed_claims": rows, "changed_coverage": coverage,
        "unresolved_claim_ids": unresolved, "changes": changes}, "proposal")


def compare_update(work: Path, kb_root: Path, capability: str, folder: Path, draft: dict,
                   review: dict | None = None) -> dict:
    """Compare the draft of a reopened page, and its review, with the page that readers had when it was opened."""
    base = read_json(folder / "open.json")["snapshot_id"]
    records, current = work / capability / "published" / base, load_catalog(folder / "catalog.json")
    path = folder / "recheck.json"
    recheck = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    if not isinstance(recheck, list) or not all(isinstance(name, str) for name in recheck):
        raise ValueError("recheck.json must be a list of claim IDs")
    changes = detect_changes(validate(read_json(records / "catalog.json"), "catalog"), current,
                             read_json(records / "validation.json")["dependencies"], document_blocks(current), recheck)
    snapshot = load_snapshot(kb_root, base)
    proposal = make_proposal(snapshot, changes, draft)
    if review is not None:
        check_update_review(proposal, review, snapshot["content"])
    return proposal


def check_update_review(proposal: dict, review: dict, content: dict) -> None:
    """Refuse a review that takes something away that the changed sources did not touch."""
    validate(review, "review")
    changes = proposal["changes"]
    untouched = {claim["id"] for claim in content["claims"]} - set(changes["affected_claim_ids"])
    if untouched & set(review["rejected_claim_ids"]):
        raise ValueError("The review rejects an unaffected claim; the author must list it in recheck.json")
    _compare_coverage(content, review["reviewed_coverage"],
                      {gap["id"]: gap["text"] for gap in proposal["draft"]["gaps"]}, proposal["draft"], changes)


def _reuse_snapshot(root: Path, manifest: dict) -> Callable[[], None]:
    """Accept a stored snapshot with the same identity, for example one left by an interrupted run.

    An old overlay for it described other sources, so it is refreshed. The result undoes that refresh.
    """
    name = manifest["snapshot_id"]
    verify_snapshot(root, name)
    path = root / "status.json"
    original = path.read_bytes() if path.is_file() else None
    if original is None or all(entry["snapshot_id"] != name for entry in status_entries(json.loads(original))):
        return lambda: None
    body = _status_body(_with_entry(root, {
        "capability_id": manifest["capability_id"], "snapshot_id": name, "checked_at": now(),
        "source_manifest_digest": manifest["source_manifest_digest"], "affected_claim_ids": []}))
    replace_expected(path, body, hashlib.sha256(original).hexdigest(), "status")
    return lambda: replace_expected(path, original, hashlib.sha256(body).hexdigest(), "status")


def confirm_status(root: Path, manifest: dict) -> None:
    """Replace the entry of the previous snapshot. The successor was just checked against its sources."""
    path = root / "status.json"
    try:
        original = path.read_bytes() if path.is_file() else None
        if original is not None:
            replace_expected(path, _status_body(_with_entry(root, {
                "capability_id": manifest["capability_id"], "snapshot_id": manifest["snapshot_id"],
                "checked_at": now(), "source_manifest_digest": manifest["source_manifest_digest"],
                "affected_claim_ids": []})), hashlib.sha256(original).hexdigest(), "status")
    except (OSError, ValueError):
        # The update is already active. Readers ignore an entry that names another snapshot.
        pass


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
    if base not in linked_snapshots(root / "index.md"):
        raise ValueError("The proposal's base snapshot is no longer the active one")
    snapshot = load_snapshot(root, base)
    # Rebuild the comparison, so an edited draft or summary cannot pass as the reviewed proposal.
    if make_proposal(snapshot, proposal["changes"], proposal["draft"]) != proposal:
        raise ValueError("The proposal does not match its base snapshot or its listed differences")
    if canonical_digest(current_catalog) != proposal["current_manifest_digest"]:
        raise ValueError("The proposal was written for another source version")
    check_update_review(proposal, review, snapshot["content"])
    # The record names the blocks that it compared, so confirm them against the files themselves.
    actual = document_blocks(current_catalog)
    if any(actual.get(name) != entries for name, entries in proposal["changes"]["inputs"]["current_blocks"].items()):
        raise ValueError("The change record does not match the current documents")
    manifest, _ = build_snapshot(proposal["draft"], current_catalog, review)
    successor = manifest["snapshot_id"]
    stored = (root / "snapshots" / successor).exists()
    if stored:
        restore_status = _reuse_snapshot(root, manifest)
    else:
        create_snapshot(proposal["draft"], current_catalog, review, root / "snapshots")
    try:
        # Prepare the result first: after activation, nothing else may fail before it is reported.
        body = successor_index(root, successor, expected_index_digest)
        result = {"schema": SCHEMA, "status": "applied", "base_snapshot_id": base, "snapshot_id": successor,
                  "index_digest": hashlib.sha256(body).hexdigest()}
        activate_snapshot(root, successor, expected_index_digest)
    except BaseException:
        # Remove only a successor this run created, while the previous index is provably still in place.
        if index_digest(root) == expected_index_digest:
            if stored:
                restore_status()
            else:
                shutil.rmtree(root / "snapshots" / successor)
        raise
    confirm_status(root, manifest)
    return result
