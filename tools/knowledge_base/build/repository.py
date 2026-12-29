"""Build every capability of an approved plan, and derive the progress from the files that exist.

There is no separate progress record. An interrupted run therefore continues from what was really finished.
"""

from collections.abc import Callable
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from tools.knowledge_base.build.drafts import prepare_draft, validate_draft
from tools.knowledge_base.build.progress import choose_areas, compared_pages, read_run, record_compared
from tools.knowledge_base.contracts import SCHEMA, canonical_digest, read_json, validate
from tools.knowledge_base.sources.catalog import check_scope, contained_file, load_catalog, private_output
from tools.knowledge_base.sources.ingest import hash_text, ingest_document, start_catalog
from tools.knowledge_base.sources.maps import record_map
from tools.knowledge_base.sources.plan import check_plan, source_kind
from tools.knowledge_base.layout import CODE_MAP, KB_FOLDER, REVIEW_PAGE
from tools.knowledge_base.update.freshness import apply_proposal, compare_update, confirm_status
from tools.knowledge_base.publish.confirmations import carry_confirmations, read_confirmations
from tools.knowledge_base.publish.snapshots import (
    activate_snapshot, build_snapshot, check_review, create_snapshot, index_digest, linked_snapshots, make_staging_dir,
    refuse_private_text, verify_snapshot,
)
from tools.knowledge_base.read.points import disputed_rules, list_points, rejection_reasons
from tools.knowledge_base.read.review_page import render_review_page
from tools.source_map.pipeline.inventory import list_tracked_paths
from tools.source_map.pipeline.revision import checked_out, matches_blob


_DRAFT = re.compile(r"draft-([1-9]\d{0,3})\.json")
# Draft 1 is the first attempt, draft 2 adds the missing rules, and draft 3 answers the review.
_LAST_CORRECTION = 3
# A published page that another page could correct or complete is opened once more in this folder.
SETTLING = "settling"
# A published page whose sources changed is corrected in this folder.
UPDATING = "updating"
# Each marker says that the pass in its folder is complete.
_FINISHED = {UPDATING: "updated.json", SETTLING: "settled.json"}
_DISPUTED = "disputed.json"


def _source_id(path: str) -> str:
    """Name a file the same way in every catalog, so claims of two capabilities about it can be compared."""
    stem = re.sub(r"[^a-z0-9]+", "-", Path(path).stem.casefold()).strip("-")[:40] or "file"
    return f"{stem}-{hashlib.sha256(path.encode('utf-8', 'surrogateescape')).hexdigest()[:6]}"


def assigned_paths(assigned: dict) -> list[tuple[str, str]]:
    return [(kind, name if folder == "." else f"{folder}/{name}") for kind in ("files", "documents")
            for folder, names in assigned[kind].items() for name in names]


def registered_paths(catalog: dict) -> set[tuple[str, str]]:
    return {("documents" if source["root_id"] == "documents" else "files", source["relative_path"])
            for source in catalog["sources"]}


def planned_paths(checked: dict) -> set[tuple[str, str]]:
    """List what the owner approved for any capability. Files excluded from the plan are not part of it."""
    return {path for row in checked["capabilities"] for path in assigned_paths(row["sources"])}


def register_files(plan: dict, entry: dict, paths: list[tuple[str, str]], git: tuple, classification: str,
             context: dict | None) -> tuple[dict, list[dict]]:
    """Register the given files at once. Files without usable text are reported, not hidden."""
    document_root = Path(plan["document_root"]) if plan["document_root"] is not None else None
    catalog = start_catalog(entry["id"], entry["vocabulary"], code_root=Path(plan["code_root"]), allow=plan["allow"],
                            exclude=plan["exclude"], document_root=document_root, context=context)
    revision, blobs = git
    code_root, sources, skipped, documents = Path(plan["code_root"]), [], [], set()
    for kind, path in paths:
        root_id = "code" if kind == "files" else "documents"
        root = Path(catalog["roots"][root_id])
        try:
            file = contained_file(root, path)
            digest = hash_text(file)
            if kind == "documents" and digest in documents:
                raise ValueError("Another registered document has the same content")
        except ValueError as error:
            skipped.append({"path": path, "reason": str(error)})
            continue
        version = f"content {digest[:12]}"
        if file.is_relative_to(code_root) and revision is not None:
            blob = (blobs or {}).get(file.relative_to(code_root).as_posix())
            # A label must not name a revision that does not contain these bytes.
            clean = blob is not None and matches_blob(file.read_bytes(), blob)
            version = revision if clean else f"{revision[:12]} with local content {digest[:12]}"
        if kind == "documents":
            documents.add(digest)
        form = "document" if kind == "documents" else source_kind(path)
        # Readers see this label. A private file must not give away its name, not even without the suffix.
        label = Path(path).stem if classification == "reader_approved" else f"Private {form}"
        sources.append({"id": _source_id(f"{root_id}/{path}"), "kind": form, "root_id": root_id,
                        "relative_path": path, "sha256": digest, "version": version,
                        "classification": classification, "reader_label": label})
    return check_scope(validate({**catalog, "sources": sources}, "catalog")), skipped


def write_record(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")


def _replace(path: Path, value: object) -> None:
    working = path.with_name(f".{path.name}.new")
    write_record(working, value)
    os.replace(working, path)


def check_work_folder(plan: dict, work: Path) -> None:
    roots = [plan[name] for name in ("code_root", "document_root") if plan[name] is not None]
    private_output(work / "x", {"roots": dict(enumerate(roots))})


def _keeps_names_hidden(work: Path) -> bool:
    """Tell whether an earlier area of this knowledge base was built with hidden file names."""
    for path in work.glob("*/catalog.json"):
        try:
            if any(source["classification"] == "private" for source in validate(read_json(path), "catalog")["sources"]):
                return True
        except (OSError, ValueError):
            continue
    return False


def start_build(plan: dict, work: Path, classification: str, context: dict | None = None,
                graph: dict | None = None, only: list[str] | None = None, at_once: int | None = None) -> list[dict]:
    """Create one work folder per capability with its catalog, document extracts, and overview packet.

    `only` limits this run to some capabilities. The others keep their place in the plan and can be built later.
    """
    checked = check_plan(plan)
    if checked["status"] != "ready":
        raise ValueError("The plan is not ready; run check-plan and resolve what it reports")
    check_work_folder(plan, work)
    if _keeps_names_hidden(work):
        # The user decided this once for the whole knowledge base, so an area that is added later follows it.
        classification = "private"
    chosen = choose_areas(work, [entry["id"] for entry in plan["capabilities"]], only, at_once)
    git, results = checked_out(Path(plan["code_root"])), []
    for entry, assigned in zip(plan["capabilities"], checked["capabilities"], strict=True):
        folder = work / entry["id"]
        if folder.exists():
            results.append({"id": entry["id"], "status": "kept"})
            continue
        if entry["id"] not in chosen:
            results.append({"id": entry["id"], "status": "later"})
            continue
        catalog, skipped = register_files(plan, entry, assigned_paths(assigned["sources"]), git, classification, context)
        if graph is not None and any(source["kind"] != "document" for source in catalog["sources"]):
            catalog = record_map(catalog, graph)
        # Rename a finished folder into place, so an interrupted start never looks complete.
        working = make_staging_dir(work, ".start-")
        try:
            if not catalog["sources"]:
                # There is nothing to write about. The other capabilities go on, and the run report shows this one.
                write_record(working / "skipped.json", {"schema": SCHEMA, "skipped": skipped})
                write_record(working / "failed.json", {"reason": "None of its files has text that can be read"})
                working.rename(folder)
                results.append({"id": entry["id"], "status": "failed", "sources": 0, "skipped": len(skipped)})
                continue
            (working / "extracts").mkdir()
            for source in catalog["sources"]:
                if source["kind"] == "document":
                    write_record(working / f"extracts/{source['id']}.json", ingest_document(catalog, source["id"]))
            write_record(working / "packet.json", prepare_draft(catalog, graph, entry["id"], view="overview"))
            write_record(working / "skipped.json", {"schema": SCHEMA, "skipped": skipped})
            write_record(working / "catalog.json", catalog)
            working.rename(folder)
        except BaseException:
            shutil.rmtree(working, ignore_errors=True)
            raise
        results.append({"id": entry["id"], "status": "started", "sources": len(catalog["sources"]),
                        "skipped": len(skipped)})
    return results


def _open_folder(work: Path, name: str) -> Path:
    """Return the folder where the next draft of this capability belongs."""
    unfinished = [folder for reopened, marker in _FINISHED.items()
                  if (folder := work / name / reopened).is_dir() and not (folder / marker).is_file()]
    # A pass that failed must not hide a later one that still has work to do.
    unfinished.sort(key=lambda folder: (folder / "failed.json").is_file())
    return unfinished[0] if unfinished else work / name


def set_aside(folder: Path) -> None:
    """Keep the records of an earlier pass, and make room for a new one."""
    number = 1
    while (target := folder.with_name(f"{folder.name}-{number}")).exists():
        number += 1
    folder.rename(target)


def reader_draft(draft: dict, review: dict) -> dict:
    """Return the draft as readers see it, without the claims that the reviewer rejected."""
    approved = set(review["approved_claim_ids"])
    return {**draft, "question_coverage": review["reviewed_coverage"], "claims": [
        {**claim, "conflicts_with": [other for other in claim["conflicts_with"] if other in approved]}
        for claim in draft["claims"] if claim["id"] in approved]}


def add_sources(plan: dict, work: Path, capability: str, files: list[str], documents: list[str],
                graph: dict | None = None) -> dict:
    """Register files of other capabilities that settle a rule of this one.

    The approved plan stays the limit: a file that it excludes or does not name is refused.
    """
    checked = check_plan(plan)
    [entry] = [entry for entry in plan["capabilities"] if entry["id"] == capability] or [None]
    if checked["status"] != "ready" or entry is None:
        raise ValueError("Name a capability of a plan that is ready")
    check_work_folder(plan, work)
    folder = _open_folder(work, capability)
    catalog = load_catalog(folder / "catalog.json")
    wanted = {*(("files", path) for path in files), *(("documents", path) for path in documents)}
    if wanted - planned_paths(checked):
        raise ValueError("A file is not part of the approved plan")
    new = sorted(wanted - registered_paths(catalog))
    if not new:
        return {"status": "unchanged", "source_manifest_digest": canonical_digest(catalog), "added": []}
    extra, skipped = register_files(plan, entry, new, checked_out(Path(plan["code_root"])),
                              catalog["sources"][0]["classification"], catalog["context"])
    known = {source["sha256"] for source in catalog["sources"] if source["kind"] == "document"}
    if skipped or any(source["kind"] == "document" and source["sha256"] in known for source in extra["sources"]):
        raise ValueError(skipped[0]["reason"] if skipped else "Another registered document has the same content")
    updated = check_scope(validate({**catalog, "sources": [*catalog["sources"], *extra["sources"]]}, "catalog"))
    if catalog["map"] is not None:
        if graph is None or canonical_digest(graph) != catalog["map"]["digest"]:
            raise ValueError("Name the source map that this catalog records")
        updated = record_map(updated, graph)
    for source in extra["sources"]:
        if source["kind"] == "document":
            write_record(folder / f"extracts/{source['id']}.json", ingest_document(updated, source["id"]))
    _replace(folder / "catalog.json", updated)
    return {"status": "added", "source_manifest_digest": canonical_digest(updated),
            "added": [{"id": source["id"], "path": source["relative_path"]} for source in extra["sources"]]}


def active_snapshots(kb_root: Path) -> dict[str, str]:
    index = kb_root / "index.md"
    names = linked_snapshots(index) if index.is_file() else []
    return {read_json(kb_root / "snapshots" / name / "manifest.json")["capability_id"]: name for name in names}


def source_versions(catalog: dict) -> set[tuple]:
    return {(source["root_id"], source["relative_path"], source["sha256"]) for source in catalog["sources"]}


def latest_draft(folder: Path) -> int:
    return max((int(match[1]) for path in folder.iterdir() if (match := _DRAFT.fullmatch(path.name))), default=0)


def _answered_gaps(path: Path) -> set[str]:
    """Read which gaps the reviewer could answer. The review itself must keep every gap visible."""
    try:
        names = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {name for name in names if isinstance(name, str)} if isinstance(names, list) else set()


def _progress(folder: Path, current: dict | None, reopened: str | None = None,
              propose: Callable[..., dict] | None = None) -> dict:
    """Return the next action for one draft that readers cannot see yet.

    `reopened` names the first step of a pass over a published page. `propose` compares its draft with that page.
    """
    def step(action: str, detail: str | None = None, **more) -> dict:
        return {"next": action, **({"detail": detail} if detail else {}), **more}

    if not folder.is_dir():
        return step("start")
    if (folder / "failed.json").is_file():
        return step("failed", str(read_json(folder / "failed.json").get("reason", "No reason was recorded")))
    try:
        catalog = load_catalog(folder / "catalog.json")
    except (OSError, ValueError):
        catalog = None
    if catalog is None or current is None or source_versions(catalog) != source_versions(current):
        return step("restart", "The sources or the plan of this capability changed after its build started")

    number = latest_draft(folder)
    # Until the missing rules are listed, only the first draft counts.
    write = "draft" if number < 2 else reopened if reopened and number == 2 else "correct"
    if number == 0:
        return step("draft", draft=1)
    if number == 1:
        # The second draft may already have added sources, so the first one is not checked against them again.
        try:
            json.loads((folder / "missing-1.json").read_text(encoding="utf-8"))
            return step("correct", draft=2)
        except (OSError, ValueError):
            if reopened:
                return step(reopened, draft=2)
    try:
        draft = read_json(folder / f"draft-{number}.json")
        checked = validate_draft(draft, catalog, investigation=read_json(folder / f"investigation-{number}.json"))
    except (OSError, ValueError) as error:
        detail = str(error) if type(error) is ValueError else "The draft or its investigation is missing"
        return step(write, detail, draft=number)
    codes = {row["code"] for row in checked["findings"]}
    if "stale_manifest" in codes and (folder / f"review-{number}.json").is_file():
        # The author added a source after this draft was reviewed. The next draft uses it.
        return step("correct" if number <= _LAST_CORRECTION else "failed", "Sources were added after the review",
                    draft=min(number, _LAST_CORRECTION) + 1)
    if codes:
        return step(write, "Findings: " + ", ".join(sorted(codes)), draft=number)
    if number == 1:
        return step("find_missing_rules", draft=1)
    try:
        if propose:
            propose(draft)
    except ValueError as error:
        return step(write, str(error), draft=number)
    try:
        review = read_json(folder / f"review-{number}.json")
        check_review(draft, catalog, review)
    except (OSError, ValueError) as error:
        return step("review", str(error) if type(error) is ValueError else None, draft=number)
    if number < _LAST_CORRECTION:
        if review["rejected_claim_ids"]:
            return step("correct", "The review rejected claims", draft=number + 1)
        if _answered_gaps(folder / f"answered-gaps-{number}.json") & {gap["id"] for gap in draft["gaps"]}:
            return step("correct", "The review found files that answer open gaps", draft=number + 1)
    try:
        if propose:
            propose(draft, review)
        build_snapshot(draft, catalog, review)
    except ValueError as error:
        # One more draft may fix a refused page. Without this limit, author and reviewer could repeat forever.
        if number > _LAST_CORRECTION:
            return step("failed", str(error), draft=number)
        return step("correct", str(error), draft=number + 1)
    return step("publish", draft=number, rejected=len(review["rejected_claim_ids"]))


def build_status(plan: dict, work: Path, kb_root: Path) -> dict:
    """Name the next action of every capability in the plan."""
    checked, active = check_plan(plan), active_snapshots(kb_root)
    check_work_folder(plan, work)
    capabilities, planned, run = [], planned_paths(checked), read_run(work)
    for entry, assigned in zip(plan["capabilities"], checked["capabilities"], strict=True):
        folder = _open_folder(work, entry["id"])
        reopened, published = folder.name if folder.name in _FINISHED else None, {}
        if entry["id"] in active:
            snapshot = active[entry["id"]]
            records = work / entry["id"] / "published" / snapshot
            published = {"snapshot_id": snapshot, **({"records": str(records)} if records.is_dir() else {})}
            # Without records nobody can update the page. An area that was started again then replaces it.
            if reopened is None and ("records" in published or not (folder / "catalog.json").is_file()):
                capabilities.append({"id": entry["id"], "next": "done", **published})
                continue
        if run is not None and entry["id"] not in run["areas"] and not folder.is_dir():
            capabilities.append({"id": entry["id"], "next": "later"})
            continue
        paths = assigned_paths(assigned["sources"])
        try:
            # Authors may have added files of other capabilities. They count while the plan still names them.
            catalog = validate(read_json(folder / "catalog.json"), "catalog")
            paths += sorted((registered_paths(catalog) & planned) - set(paths))
        except (OSError, ValueError):
            pass
        try:
            current, _ = register_files(plan, entry, paths, (None, None), "private", None)
        except (OSError, ValueError):
            current = None
        progress = _progress(folder, current, {SETTLING: "settle", UPDATING: "update"}.get(reopened), (
            partial(compare_update, work, kb_root, entry["id"], folder) if reopened == UPDATING else None))
        if "records" in published and progress["next"] in ("failed", "restart"):
            # Readers keep the reviewed page that they already have. Its folder holds the records of that page, so the
            # run never asks to start it again.
            progress = {"next": "done", "settling_failed" if reopened == SETTLING else "update_failed":
                        progress["detail"] if progress["next"] == "failed" else
                        "Its sources changed during the pass; update the page"}
        capabilities.append({"id": entry["id"], **published, **({"reopened": reopened} if reopened else {}), **progress})
    remaining = [entry for entry in capabilities if entry["next"] not in ("done", "failed", "later")]
    return {"schema": SCHEMA, "status": "unfinished" if remaining else "finished", "plan": checked["status"],
            "capabilities": capabilities}


def publish_ready(plan: dict, work: Path, kb_root: Path) -> list[dict]:
    """Export and activate every capability whose review is complete, one after another."""
    results = []
    # Each new page carries the decisions on, so a damaged file has to be repaired before the first one.
    read_confirmations(kb_root)
    for entry in build_status(plan, work, kb_root)["capabilities"]:
        if entry["next"] != "publish":
            continue
        folder, number = _open_folder(work, entry["id"]), entry["draft"]
        try:
            catalog = load_catalog(folder / "catalog.json")
            draft, review = read_json(folder / f"draft-{number}.json"), read_json(folder / f"review-{number}.json")
            name = build_snapshot(draft, catalog, review)[0]["snapshot_id"]
            keep_published(work, name, catalog, draft, review, read_json(folder / f"investigation-{number}.json"),
                           rejection_reasons(folder / f"review-notes-{number}.json"), entry.get("snapshot_id"))
            if folder.name == UPDATING and entry["snapshot_id"] != name:
                # Compare once more with the page that readers see, right before it is replaced.
                apply_proposal(compare_update(work, kb_root, entry["id"], folder, draft), review, catalog, kb_root,
                               index_digest(kb_root))
            elif (kb_root / "snapshots" / name).is_dir():
                # An interrupted run exported it but did not activate it.
                verify_snapshot(kb_root, name)
            else:
                create_snapshot(draft, catalog, review, kb_root / "snapshots")
            compared = compared_pages(work)
            if folder.name == SETTLING and compared.get(entry["id"]) == entry["snapshot_id"]:
                # This page is the result of the comparison. Comparing it again could go on forever.
                record_compared(work, {**compared, entry["id"]: name})
            if active_snapshots(kb_root).get(entry["id"]) != name:
                activate_snapshot(kb_root, name, index_digest(kb_root))
            # Also a page that was found right as it is loses its marks.
            confirm_status(kb_root, read_json(kb_root / "snapshots" / name / "manifest.json"))
            carry_confirmations(kb_root, entry["id"])
            if folder.name in _FINISHED:
                write_record(folder / _FINISHED[folder.name], {"schema": SCHEMA, "snapshot_id": name})
            results.append({"id": entry["id"], "status": "published", "snapshot_id": name})
        except (OSError, ValueError) as error:
            # One failure must not stop the others; it stays visible here and in the next status.
            results.append({"id": entry["id"], "status": "failed",
                            "reason": str(error) if type(error) is ValueError else type(error).__name__})
    return results


def keep_published(work: Path, snapshot_id: str, catalog: dict, draft: dict, review: dict,
                   investigation: dict | None = None, reasons: dict[str, str] | None = None,
                   replaced: str | None = None) -> None:
    """Keep the records behind one snapshot. A later update and the review page need exactly these versions."""
    private_output(work / "x", catalog)
    folder = work / catalog["capability_id"] / "published" / snapshot_id
    folder.mkdir(parents=True, exist_ok=True)
    for name, record in (("catalog", catalog), ("draft", draft), ("review", review),
                         ("validation", validate_draft(draft, catalog)), ("investigation", investigation)):
        if record is not None:
            write_record(folder / f"{name}.json", record)
    if replaced != snapshot_id:
        earlier = _disputed(folder.parent / replaced) if replaced is not None else []
        if disputed := disputed_rules(catalog, draft, review, reasons or {}, earlier):
            write_record(folder / _DISPUTED, disputed)


def _disputed(folder: Path) -> list[dict]:
    path = folder / _DISPUTED
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def _published_rules(work: Path, kb_root: Path) -> tuple[list[tuple], list[str]]:
    """Read the records behind every active page, and name the pages whose records are not on this computer."""
    rules, missing = [], []
    for name, snapshot in sorted(active_snapshots(kb_root).items()):
        folder = work / name / "published" / snapshot
        try:
            rules.append((*(validate(read_json(folder / f"{kind}.json"), kind)
                            for kind in ("catalog", "draft", "review")), _disputed(folder)))
        except (OSError, ValueError):
            # Built by an older version or on another computer.
            missing.append(name)
    return rules, missing


def points_for_person(work: Path, kb_root: Path) -> dict:
    """List what only a person can settle in the published pages."""
    rules, missing = _published_rules(work, kb_root.resolve(strict=True))
    return {**list_points(rules, read_confirmations(kb_root)), **({"without_records": missing} if missing else {})}


def refuse_private_words(work: Path, kb_root: Path, areas: set[str], words: list[str]) -> None:
    """The words of a person are shared like a page, so they must keep the same things private."""
    rules, missing = _published_rules(work, kb_root.resolve(strict=True))
    if areas & set(missing):
        raise ValueError("The private records of this area are needed, and they are not on this computer")
    for catalog, *_ in rules:
        refuse_private_text(catalog, words)


def disputed_by_rule(work: Path, kb_root: Path) -> dict[tuple[str, str], dict]:
    """Return the rules that were left out of the active pages because the last review rejected them."""
    return {(name, row["id"]): row for name, snapshot in active_snapshots(kb_root).items()
            for row in _disputed(work / name / "published" / snapshot)}


def _all_in_repository(catalogs: list[dict], kb_root: Path) -> bool:
    """Require catalog-matched evidence in the committed tree before sharing its text."""
    repo = kb_root.parent.parent
    if kb_root != repo / KB_FOLDER or not (repo / ".git").exists():
        return False
    tracked = set(list_tracked_paths(repo))
    _, blobs = checked_out(repo)
    if blobs is None:
        return False
    for catalog in catalogs:
        for source in catalog["sources"]:
            try:
                file = contained_file(Path(catalog["roots"][source["root_id"]]).resolve(), source["relative_path"])
                if not file.is_relative_to(repo):
                    return False
                path = file.relative_to(repo).as_posix()
                data = file.read_bytes()
            except (OSError, ValueError):
                return False
            # Checking the catalog hash also binds this decision to the bytes the renderer may quote later.
            if (path not in tracked or path not in blobs or hashlib.sha256(data).hexdigest() != source["sha256"]
                    or not matches_blob(data, blobs[path])):
                return False
    return True


def refresh_review_page(work: Path, kb_root: Path, language: str | None = None) -> dict:
    """Write the page of all published rules again, so it never lags behind the knowledge base.

    It quotes sources. It therefore sits beside the index only when their text is already committed.
    """
    kb_root = kb_root.resolve(strict=True)
    rules, missing = _published_rules(work, kb_root)
    if not rules:
        raise ValueError("The work folder has no records of a published page")
    catalogs = [catalog for catalog, *_ in rules]
    for catalog in catalogs:
        private_output(work / "x", catalog)
    shared, private = kb_root / REVIEW_PAGE, work / REVIEW_PAGE
    target, other = (shared, private) if _all_in_repository(catalogs, kb_root) else (private, shared)
    if language is None:
        # Keep the language that the owner chose for the current page.
        before = next((page.read_text(encoding="utf-8")[:200] for page in (target, other) if page.is_file()), "")
        language = "vi" if '<html lang="vi">' in before else "en"
    page, result = render_review_page([rule[:3] for rule in rules], language,
                                      CODE_MAP if (target.parent / CODE_MAP).is_file() else None,
                                      list_points(rules, read_confirmations(kb_root)))
    handle, name = tempfile.mkstemp(prefix=".review-", dir=target.parent)
    working = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as output:
            output.write(page)
        os.replace(working, target)
    finally:
        working.unlink(missing_ok=True)
    # Never leave an older copy that looks current or shows a source that is no longer shared.
    other.unlink(missing_ok=True)
    return {"path": str(target), "shared": target == shared, "claims": result["claims"],
            "changed_sources": result["changed_sources"], "points": result["points"],
            **({"without_records": missing} if missing else {})}
