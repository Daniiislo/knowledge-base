"""Find what changed behind the published pages, and reopen only the pages that it concerns."""

from collections.abc import Iterator
from functools import partial
import json
from pathlib import Path
import shutil

from tools.knowledge_base.build.progress import estimate_update, record_update
from tools.knowledge_base.build.repository import (
    SETTLING, UPDATING, active_snapshots, assigned_paths, check_work_folder, planned_paths, reader_draft, register_files,
    registered_paths, set_aside, write_record,
)
from tools.knowledge_base.contracts import SCHEMA, read_json, validate
from tools.knowledge_base.publish.snapshots import file_digest, index_digest, load_snapshot, make_staging_dir
from tools.knowledge_base.sources.documents import check_folder
from tools.knowledge_base.sources.ingest import document_blocks, ingest_document
from tools.knowledge_base.sources.maps import record_map
from tools.knowledge_base.sources.plan import check_plan
from tools.knowledge_base.update.freshness import detect_changes, now, require_base, update_status
from tools.source_map.pipeline.revision import checked_out


def _current_catalog(plan: dict, entry: dict, assigned: dict, planned: set, git: tuple,
                     previous: dict) -> tuple[dict, list]:
    """Register the same files again. A file with the same content keeps its record, so only real changes differ."""
    paths = assigned_paths(assigned["sources"])
    # Authors may have added files of other areas. They stay while the plan still names them.
    paths += sorted((registered_paths(previous) & planned) - set(paths))
    classification = previous["sources"][0]["classification"] if previous["sources"] else "private"
    current, skipped = register_files(plan, entry, paths, git, classification, previous["context"])
    known = {(source["root_id"], source["relative_path"]): source for source in previous["sources"]}
    sources = []
    for source in current["sources"]:
        old = known.get((source["root_id"], source["relative_path"]))
        if old is not None and old["sha256"] == source["sha256"]:
            source = old
        elif old is not None:
            source = {**source, **{key: old[key] for key in ("id", "kind", "classification", "reader_label")}}
        sources.append(source)
    return validate({**current, "sources": sources, "tool_identity": previous["tool_identity"], "map": previous["map"]},
                    "catalog"), skipped


def _code(catalog: dict) -> dict[str, str]:
    return {source["relative_path"]: source["sha256"] for source in catalog["sources"] if source["kind"] != "document"}


def _pages(plan: dict, work: Path, kb_root: Path, checked: dict) -> Iterator[dict]:
    """Compare every published page with the current files of its area."""
    active, planned, git = active_snapshots(kb_root), planned_paths(checked), checked_out(Path(plan["code_root"]))
    for entry, assigned in zip(plan["capabilities"], checked["capabilities"], strict=True):
        name = entry["id"]
        if name not in active:
            continue
        records = work / name / "published" / active[name]
        try:
            previous = validate(read_json(records / "catalog.json"), "catalog")
            dependencies = read_json(records / "validation.json")["dependencies"]
            draft, review = read_json(records / "draft.json"), read_json(records / "review.json")
        except (OSError, ValueError, KeyError):
            yield {"id": name, "without_records": True}
            continue
        register = partial(_current_catalog, plan, entry, assigned, planned, git)
        current, skipped = register(previous)
        changes = detect_changes(previous, current, dependencies, document_blocks(current))
        before = {source["id"]: source["relative_path"] for source in previous["sources"]}
        after = {source["id"]: source["relative_path"] for source in current["sources"]}
        yield {"id": name, "snapshot_id": active[name], "records": records, "previous": previous, "current": current,
               "dependencies": dependencies, "draft": draft, "review": review, "changes": changes, "skipped": skipped,
               "register": register,
               "files": {"changed": sorted(after[key] for key in changes["changed"]),
                         "removed": sorted(before[key] for key in changes["removed"]),
                         "added": sorted(after[key] for key in changes["added"])}}


def _changed_bytes(page: dict) -> int:
    names, total = {*page["changes"]["changed"], *page["changes"]["added"]}, 0
    for source in page["current"]["sources"]:
        if source["id"] in names:
            total += (Path(page["current"]["roots"][source["root_id"]]) / source["relative_path"]).stat().st_size
    return total


def find_changes(plan: dict, work: Path, kb_root: Path) -> dict:
    """List changed, removed and new files with the rules that they concern. Nothing is written."""
    check_work_folder(plan, work)
    checked = check_plan(plan)
    areas, unchanged, missing, sizes = [], [], [], []
    code_changed = bool(checked["unassigned"]["files"])
    for page in _pages(plan, work, kb_root, checked):
        if "without_records" in page:
            missing.append(page["id"])
        elif not any(page["files"].values()):
            unchanged.append(page["id"])
        else:
            code_changed |= _code(page["previous"]) != _code(page["current"])
            sizes.append(_changed_bytes(page))
            areas.append({"id": page["id"], **page["files"], "affected_rules": page["changes"]["affected_claim_ids"],
                          "rules": len(page["review"]["approved_claim_ids"]),
                          **({"skipped": page["skipped"]} if page["skipped"] else {})})
    # Git decides which files belong to the project, so a new document can stay unseen until it is added there.
    folder = plan["document_root"]
    not_in_git = check_folder(Path(plan["code_root"]), Path(folder))["not_in_git"] if folder is not None else []
    found = areas or any(checked["unassigned"].values()) or checked["unmatched"] or not_in_git
    return {"schema": SCHEMA, "status": "changed" if found else "unchanged", "areas": areas, "unchanged_areas": unchanged,
            "new_files": checked["unassigned"], "missing_paths": checked["unmatched"], "documents_not_in_git": not_in_git,
            "code_changed": code_changed, "estimate": estimate_update(sizes),
            **({"without_records": missing} if missing else {})}


def _inputs(catalog: dict) -> set[tuple]:
    return {(source["root_id"], source["relative_path"], source["sha256"]) for source in catalog["sources"]}


def _obsolete(folder: Path, page: dict) -> bool:
    """An earlier pass is replaced when it is complete, has failed, or was opened for other sources."""
    if (folder / "updated.json").is_file() or (folder / "failed.json").is_file():
        return True
    try:
        opened = validate(read_json(folder / "catalog.json"), "catalog")
        # Its author may have added files, so compare it with the current versions of its own files.
        return (read_json(folder / "open.json")["snapshot_id"] != page["snapshot_id"]
                or _inputs(opened) != _inputs(page["register"](opened)[0]))
    except (OSError, ValueError):
        return True


def start_update(plan: dict, work: Path, kb_root: Path, graph: dict | None = None, only: list[str] | None = None,
                 at_once: int | None = None, recheck: dict[str, list[str]] | None = None) -> list[dict]:
    """Reopen each page whose files changed, or whose rules in `recheck` somebody called wrong.

    Readers keep the page, with a mark on the rules that need a new check.
    """
    recheck = recheck or {}
    checked = check_plan(plan)
    if checked["status"] != "ready":
        raise ValueError("The plan is not ready; assign new files and remove missing paths first")
    check_work_folder(plan, work)
    if {*(only or ()), *recheck} - {entry["id"] for entry in plan["capabilities"]}:
        raise ValueError("Name areas of the approved plan")
    results, opened = [], []
    for page in _pages(plan, work, kb_root, checked):
        name = page["id"]
        if "without_records" in page:
            results.append({"id": name, "status": "without_records"})
            continue
        doubted = recheck.get(name, [])
        if not any(page["files"].values()) and not doubted:
            results.append({"id": name, "status": "unchanged"})
            continue
        if only is not None and name not in only and not doubted:
            results.append({"id": name, "status": "later"})
            continue
        folder = work / name / UPDATING
        if folder.is_dir() and not _obsolete(folder, page):
            _doubt(folder, doubted, page["dependencies"])
            opened.append(name)
            results.append({"id": name, "status": "kept"})
            continue
        current = page["current"]
        if _code(page["previous"]) != _code(current):
            if graph is not None:
                current = record_map(current, graph)
            elif current["map"] is not None:
                raise ValueError("Code changed; create the source map again and name it with --graph")
        blocks = document_blocks(current)
        changes = detect_changes(page["previous"], current, page["dependencies"], blocks, doubted)
        require_base(load_snapshot(kb_root, page["snapshot_id"])["manifest"], changes)
        _open(work, name, page, current, changes, doubted)
        status = kb_root / "status.json"
        update_status(kb_root, page["snapshot_id"], changes, file_digest(status) if status.is_file() else None,
                      index_digest(kb_root), now())
        opened.append(name)
        results.append({"id": name, "status": "started", "affected_rules": len(changes["affected_claim_ids"])})
    if opened:
        record_update(work, opened, at_once)
    return results


def _doubt(folder: Path, claims: list[str], dependencies: dict) -> None:
    """Add claims to those that the author may change although their sources stayed the same."""
    if set(claims) - dependencies["claims"].keys():
        raise ValueError("A claim to recheck is not part of the reviewed draft")
    path = folder / "recheck.json"
    known = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    if set(claims) - set(known):
        write_record(path, sorted({*known, *claims}))


def _open(work: Path, name: str, page: dict, current: dict, changes: dict, doubted: list[str]) -> None:
    """Prepare the folder for the author: the page as readers see it, bound to the new files, and what changed."""
    draft = reader_draft(page["draft"], page["review"])
    lost = {reference for entry in changes["document_blocks"].values() for reference in entry["removed"]}
    # The old text of a code file is not kept, so nobody can say where its lines are now.
    unknown = {*changes["changed"], *changes["removed"]} - changes["document_blocks"].keys()
    affected = set(changes["affected_claim_ids"])
    draft = {**draft, "source_manifest_digest": changes["current_manifest_digest"], "claims": [
        {**claim, "locator_refs": [changes["relocated"].get(entry, entry) for entry in claim["locator_refs"]]}
        for claim in draft["claims"]]}
    paths = {source["id"]: source["relative_path"] for source in (*page["previous"]["sources"], *current["sources"])}
    # Whoever misread a source once may have misread it elsewhere on the page.
    suspect = {source for claim in draft["claims"] if claim["id"] in doubted for source in claim["evidence_ids"]}
    nearby = set(changes["nearby_claim_ids"]) | {
        claim["id"] for claim in draft["claims"] if suspect & set(claim["evidence_ids"]) and claim["id"] not in affected}
    working = make_staging_dir(work / name, ".updating-")
    try:
        (working / "extracts").mkdir()
        for source in current["sources"]:
            if source["kind"] == "document":
                write_record(working / f"extracts/{source['id']}.json", ingest_document(current, source["id"]))
        if (page["records"] / "investigation.json").is_file():
            shutil.copyfile(page["records"] / "investigation.json", working / "investigation-1.json")
        write_record(working / "open.json", {
            "schema": SCHEMA, "snapshot_id": page["snapshot_id"],
            "files": {kind: {key: paths[key] for key in changes[kind]} for kind in ("changed", "added", "removed")},
            "document_blocks": changes["document_blocks"],
            "affected_claims": [{**{key: claim[key] for key in ("id", "text", "locator_refs")},
                                 "changed_locators": [
                                     entry for entry in claim["locator_refs"] if entry in lost or entry.split("#")[0] in unknown]}
                                for claim in draft["claims"] if claim["id"] in affected],
            "nearby_claims": [{"id": claim["id"], "text": claim["text"]} for claim in draft["claims"] if claim["id"] in nearby]})
        _doubt(working, doubted, page["dependencies"])
        write_record(working / "draft-1.json", draft)
        write_record(working / "catalog.json", current)
        # The folder of the last pass moves away only after the new one is complete.
        for earlier in (work / name / UPDATING, work / name / SETTLING):
            if earlier.is_dir():
                set_aside(earlier)
        working.rename(work / name / UPDATING)
    except BaseException:
        shutil.rmtree(working, ignore_errors=True)
        raise
