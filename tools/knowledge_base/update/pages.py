"""Find what changed behind the published pages, and reopen only the pages that it concerns."""

from collections.abc import Iterator
from functools import partial
import hashlib
import json
from pathlib import Path
import shutil

from tools.knowledge_base.build.progress import compared_pages, estimate_update, record_compared, record_update
from tools.knowledge_base.build.repository import (
    SETTLING, UPDATING, active_snapshots, assigned_paths, build_status, check_work_folder, planned_paths, reader_draft,
    register_files, registered_paths, set_aside, source_versions, write_record,
)
from tools.knowledge_base.contracts import SCHEMA, read_json, validate
from tools.knowledge_base.publish.snapshots import file_digest, index_digest, load_snapshot, make_staging_dir
from tools.knowledge_base.read.retrieval import read_status
from tools.knowledge_base.sources.documents import check_folder
from tools.knowledge_base.sources.ingest import document_blocks, ingest_document
from tools.knowledge_base.sources.maps import compiler_context, record_map
from tools.knowledge_base.sources.plan import check_plan
from tools.knowledge_base.update.freshness import (
    compiler_changed, confirm_status, detect_changes, now, require_base, update_status,
)
from tools.source_map.pipeline.revision import checked_out


def _current_catalog(plan: dict, entry: dict, assigned: dict, planned: set, git: tuple,
                     previous: dict) -> tuple[dict, list]:
    """Register the same files again. A file with the same content keeps its record, so only real changes differ."""
    paths = assigned_paths(assigned["sources"])
    # Authors may have added files of other areas. They stay while the plan still names them.
    registered = registered_paths(previous)
    paths += sorted((registered & planned) - set(paths))
    # Of two files with the same content only the first is read, and that must stay the one that the page cites.
    paths.sort(key=lambda path: path not in registered)
    classification = previous["sources"][0]["classification"] if previous["sources"] else "private"
    current, skipped = register_files(plan, entry, paths, git, classification, previous["context"])
    known = {(source["root_id"], source["relative_path"]): source for source in previous["sources"]}
    sources = []
    for source in current["sources"]:
        old = known.get((source["root_id"], source["relative_path"]))
        if old is not None and old["classification"] == "private" and (
                old["reader_label"] == Path(old["relative_path"]).stem):
            # Earlier versions showed the name of a private file. The next page must not repeat it.
            old = {**old, "reader_label": source["reader_label"]}
        if old is not None and old["sha256"] == source["sha256"]:
            source = old
        elif old is not None:
            source = {**source, **{key: old[key] for key in ("id", "kind", "classification", "reader_label")}}
        sources.append(source)
    return validate({**current, "sources": sources, "tool_identity": previous["tool_identity"], "map": previous["map"]},
                    "catalog"), skipped


def _code(catalog: dict) -> dict[str, str]:
    return {source["relative_path"]: source["sha256"] for source in catalog["sources"] if source["kind"] != "document"}


def _same_text(old: dict, current: dict, source: dict) -> bool:
    """Tell whether only the line endings of a file differ, for example after a checkout with other Git settings."""
    data = (Path(current["roots"][source["root_id"]]) / source["relative_path"]).read_bytes().replace(b"\r\n", b"\n")
    return old["sha256"] in {hashlib.sha256(body).hexdigest() for body in (data, data.replace(b"\n", b"\r\n"))}


def _doubts(folder: Path, page: dict) -> list[str]:
    """Return the rules that an unfinished pass had to check again although their files did not change."""
    if (folder / "updated.json").is_file():
        return []
    try:
        named = json.loads((folder / "recheck.json").read_text(encoding="utf-8"))
        if read_json(folder / "open.json")["snapshot_id"] != page["snapshot_id"]:
            return []
    except (KeyError, OSError, ValueError):
        return []
    return [name for name in named if name in page["dependencies"]["claims"]] if isinstance(named, list) else []


def _code_rules(catalog: dict, dependencies: dict) -> list[str]:
    """Name the rules that rest on code. Only these can depend on compiler settings."""
    code = {source["id"] for source in catalog["sources"] if source["kind"] != "document"}
    return sorted(name for name, sources in dependencies["claims"].items() if code & set(sources))


def _known_compiler(graph: dict | None, folder: Path, snapshot_id: str, previous: dict) -> dict:
    """Return the newest record of the compiler settings: the named map, an unfinished pass, or the published page."""
    if graph is not None:
        return {"map": {"compiler_context": compiler_context(graph)}}
    if not (folder / "updated.json").is_file():
        try:
            if read_json(folder / "open.json")["snapshot_id"] == snapshot_id:
                return validate(read_json(folder / "catalog.json"), "catalog")
        except (KeyError, OSError, ValueError):
            pass
    return previous


def _pages(plan: dict, work: Path, kb_root: Path, checked: dict, graph: dict | None = None) -> Iterator[dict]:
    """Compare every published page with the current files of its area, and with the compiler settings of the map."""
    active, planned, git = active_snapshots(kb_root), planned_paths(checked), checked_out(Path(plan["code_root"]))
    marked = {row["snapshot_id"] for row in read_status(kb_root) or [] if row["affected_claim_ids"]}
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
        old, folder = {source["id"]: source for source in previous["sources"]}, work / name / UPDATING
        edited = {source["id"] for source in current["sources"] if source["id"] in changes["changed"]
                  and not _same_text(old[source["id"]], current, source)}
        compiler = _known_compiler(graph, folder, active[name], previous)
        code_rules = _code_rules(previous, dependencies)
        yield {"id": name, "snapshot_id": active[name], "records": records, "previous": previous, "current": current,
               "compiler": compiler, "code_rules": code_rules,
               "compiler_changed": bool(code_rules) and compiler_changed(previous, compiler),
               "dependencies": dependencies, "draft": draft, "review": review, "changes": changes, "skipped": skipped,
               "register": register, "folder": folder,
               # Readers still see its marks, also when the change behind them was undone.
               "unfinished": active[name] in marked or folder.is_dir() and not (folder / "updated.json").is_file(),
               "files": {"changed": sorted(after[key] for key in edited),
                         "removed": sorted(before[key] for key in changes["removed"]),
                         "added": sorted(after[key] for key in changes["added"])}}


def _changed_bytes(page: dict) -> int:
    names, total = {*page["changes"]["changed"], *page["changes"]["added"]}, 0
    if page["compiler_changed"]:
        names |= {source for rule in page["code_rules"] for source in page["dependencies"]["claims"][rule]}
    for source in page["current"]["sources"]:
        if source["id"] in names:
            total += (Path(page["current"]["roots"][source["root_id"]]) / source["relative_path"]).stat().st_size
    return total


def _check_recheck(name: str, claims: list[str], dependencies: dict) -> None:
    if set(claims) - dependencies["claims"].keys():
        raise ValueError(f"A rule to recheck is not part of the page {name}")


def _check_areas(plan: dict, names: set[str]) -> None:
    if names - {entry["id"] for entry in plan["capabilities"]}:
        raise ValueError("Name areas of the approved plan")


def find_changes(plan: dict, work: Path, kb_root: Path, recheck: dict[str, list[str]] | None = None,
                 graph: dict | None = None) -> dict:
    """List changed, removed and new files with the rules that they concern. Nothing is written.

    `recheck` names rules that somebody called wrong; their pages count as changed. A new map in `graph` shows whether
    other compiler settings can change what the same code means.
    """
    recheck = recheck or {}
    _check_areas(plan, {*recheck})
    check_work_folder(plan, work)
    checked = check_plan(plan)
    areas, unchanged, unfinished, missing, sizes = [], [], [], [], []
    code_changed = bool(checked["unassigned"]["files"])
    for page in _pages(plan, work, kb_root, checked, graph):
        if "without_records" in page:
            missing.append(page["id"])
            continue
        _check_recheck(page["id"], recheck.get(page["id"], []), page["dependencies"])
        doubted = sorted({*recheck.get(page["id"], ()), *_doubts(page["folder"], page)})
        if page["unfinished"]:
            unfinished.append(page["id"])
        if not any(page["files"].values()) and not page["compiler_changed"] and not doubted:
            unchanged.append(page["id"])
        else:
            code_changed |= _code(page["previous"]) != _code(page["current"])
            sizes.append(_changed_bytes(page))
            affected = sorted({*page["changes"]["affected_claim_ids"], *doubted,
                               *(page["code_rules"] if page["compiler_changed"] else ())})
            areas.append({"id": page["id"], **page["files"], "compiler_changed": page["compiler_changed"],
                          "affected_rules": affected,
                          "rules": len(page["review"]["approved_claim_ids"]),
                          **({"skipped": page["skipped"]} if page["skipped"] else {})})
    # Git decides which files belong to the project, so a new document can stay unseen until it is added there.
    folder = plan["document_root"]
    documents = check_folder(Path(plan["code_root"]), Path(folder)) if folder is not None else {}
    not_in_git = documents.get("not_in_git", [])
    found = (areas or unfinished or any(checked["unassigned"].values()) or checked["unmatched"] or checked["unreadable"]
             or not_in_git)
    planned_areas = {entry["id"] for entry in plan["capabilities"]}
    return {"schema": SCHEMA, "status": "changed" if found else "unchanged", "areas": areas, "unchanged_areas": unchanged,
            "unfinished_areas": unfinished, "new_files": checked["unassigned"], "missing_paths": checked["unmatched"],
            "unreadable_files": checked["unreadable"], "documents_not_in_git": not_in_git,
            # These need a person, and they stay listed until somebody acts. So they alone do not count as a change.
            "unread_documents": documents.get("unread", []),
            "documents_ignored_by_git": documents.get("ignored_by_git", []),
            "pages_outside_plan": sorted(active_snapshots(kb_root).keys() - planned_areas),
            "code_changed": code_changed, "estimate": estimate_update(sizes),
            **({"without_records": missing} if missing else {})}


def _obsolete(folder: Path, page: dict) -> bool:
    """An earlier pass is replaced when it is complete, has failed, or was opened for other sources."""
    if (folder / "updated.json").is_file() or (folder / "failed.json").is_file():
        return True
    try:
        opened = validate(read_json(folder / "catalog.json"), "catalog")
        # Its author may have added files, so compare it with the current versions of its own files.
        return (read_json(folder / "open.json")["snapshot_id"] != page["snapshot_id"]
                or bool(page["code_rules"]) and compiler_changed(opened, page["compiler"])
                or source_versions(opened) != source_versions(page["register"](opened)[0]))
    except (OSError, ValueError):
        return True


def start_update(plan: dict, work: Path, kb_root: Path, graph: dict | None = None, only: list[str] | None = None,
                 at_once: int | None = None, recheck: dict[str, list[str]] | None = None) -> list[dict]:
    """Reopen each page whose files or compiler settings changed, or whose rules in `recheck` somebody called wrong.

    Readers keep the page, with a mark on the rules that need a new check.
    """
    recheck = recheck or {}
    checked = check_plan(plan)
    if checked["status"] != "ready":
        if checked["unreadable"]:
            raise ValueError(f"Files are missing or too large to read: {', '.join(checked['unreadable'][:5])}")
        raise ValueError("The plan is not ready; assign new files and remove missing paths first")
    check_work_folder(plan, work)
    _check_areas(plan, {*(only or ()), *recheck})
    results, opened = [], []
    # An update that used up its corrections has no marker of its own; only the status knows it.
    stuck = {row["id"] for row in build_status(plan, work, kb_root)["capabilities"] if "update_failed" in row}
    for page in _pages(plan, work, kb_root, checked, graph):
        name = page["id"]
        if "without_records" in page:
            results.append({"id": name, "status": "without_records"})
            continue
        _check_recheck(name, recheck.get(name, []), page["dependencies"])
        folder, earlier = page["folder"], _doubts(page["folder"], page)
        doubted = sorted({*recheck.get(name, ()), *earlier})
        same = not any(page["files"].values()) and not page["compiler_changed"]
        if same and not doubted and not page["unfinished"]:
            results.append({"id": name, "status": "unchanged"})
            continue
        if only is not None and name not in only and name not in recheck:
            results.append({"id": name, "status": "later"})
            continue
        if same and not doubted:
            # The change behind an earlier pass was undone, so the page is right again.
            confirm_status(kb_root, load_snapshot(kb_root, page["snapshot_id"])["manifest"])
            if folder.is_dir():
                set_aside(folder)
            results.append({"id": name, "status": "unchanged"})
            continue
        # A rule that is doubted later needs a new pass, because the author may already have finished this one.
        if folder.is_dir() and doubted == earlier and name not in stuck and not _obsolete(folder, page):
            catalog = validate(read_json(folder / "catalog.json"), "catalog")
            # An interruption may have come between opening the pass and marking its rules.
            _mark(kb_root, page, detect_changes(page["previous"], catalog, page["dependencies"],
                                                document_blocks(catalog), doubted))
            opened.append(name)
            results.append({"id": name, "status": "kept"})
            continue
        current = page["current"]
        if not _code(current):
            current = {**current, "map": None}
        elif graph is not None:
            # Also without a change in the code, because authors can use only the map that is there now.
            current = record_map(current, graph)
        elif current["map"] is not None and (page["compiler_changed"] or _code(page["previous"]) != _code(current)):
            raise ValueError("Code or compiler settings changed; create the source map again and name it with --graph")
        blocks = document_blocks(current)
        changes = detect_changes(page["previous"], current, page["dependencies"], blocks, doubted)
        require_base(load_snapshot(kb_root, page["snapshot_id"])["manifest"], changes)
        _open(work, name, page, current, changes, doubted)
        _mark(kb_root, page, changes)
        opened.append(name)
        results.append({"id": name, "status": "started", "affected_rules": len(changes["affected_claim_ids"])})
    if opened:
        record_update(work, opened, at_once)
    return results


def _mark(kb_root: Path, page: dict, changes: dict) -> None:
    """Show readers which rules of the page need another check."""
    status = kb_root / "status.json"
    update_status(kb_root, page["snapshot_id"], changes, file_digest(status) if status.is_file() else None,
                  index_digest(kb_root), now())


def _doubt(folder: Path, claims: list[str]) -> None:
    """Add claims to those that the author may change although their sources stayed the same."""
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
    open_again = {claim["id"]: [entry for entry in claim["locator_refs"] if entry in lost or entry.split("#")[0] in unknown]
                  for claim in draft["claims"] if claim["id"] in affected}
    # The place of an edited paragraph stays, but the number of a removed one may now belong to other text.
    edited = {reference for entry in changes["document_blocks"].values() for reference in entry["added"]}
    draft = {**draft, "source_manifest_digest": changes["current_manifest_digest"], "claims": [
        {**claim, "locator_refs": [changes["relocated"].get(entry, entry) for entry in claim["locator_refs"]
                                   if entry not in lost or entry in edited]}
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
                                 "changed_locators": open_again[claim["id"]]}
                                for claim in draft["claims"] if claim["id"] in affected],
            "nearby_claims": [{"id": claim["id"], "text": claim["text"]} for claim in draft["claims"] if claim["id"] in nearby]})
        _doubt(working, doubted)
        write_record(working / "draft-1.json", draft)
        write_record(working / "catalog.json", current)
        if (work / name / SETTLING).is_dir() and not (work / name / SETTLING / "settled.json").is_file():
            # What the comparison found for this page is not settled yet, so the page is due again.
            record_compared(work, {area: snapshot for area, snapshot in compared_pages(work).items() if area != name})
        # The folder of the last pass moves away only after the new one is complete.
        for earlier in (work / name / UPDATING, work / name / SETTLING):
            if earlier.is_dir():
                set_aside(earlier)
        working.rename(work / name / UPDATING)
    except BaseException:
        shutil.rmtree(working, ignore_errors=True)
        raise
