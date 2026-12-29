"""Register sources, then build, review, publish locally, read, and maintain evidence-based knowledge."""

import argparse
from collections import Counter
from collections.abc import Callable
from contextlib import contextmanager
import json
from hashlib import sha256
from pathlib import Path
from subprocess import CalledProcessError

from tools.knowledge_base.build.drafts import prepare_draft, split_builder_envelope, validate_draft
from tools.knowledge_base.build.repository import (
    add_sources, build_status, keep_published, points_for_person, publish_ready, refresh_review_page,
    start_build,
)
from tools.knowledge_base.build.settling import open_gaps, shared_claims, start_settling
from tools.knowledge_base.contracts import (
    CLASSIFICATIONS, MAX_JSON_BYTES, SOURCE_KINDS, canonical_digest, decode_json,
    read_json, status_entries, unknown_provenance, validate,
)
from tools.knowledge_base.build.progress import estimate, progress
from tools.knowledge_base.sources.catalog import load_catalog, private_output
from tools.knowledge_base.sources.documents import check_folder, find_folders
from tools.knowledge_base.sources.ingest import document_blocks, ingest_document, register_source, start_catalog
from tools.knowledge_base.sources.maps import record_map
from tools.knowledge_base.sources.pdf import convert_pdf
from tools.knowledge_base.sources.plan import check_plan, public_plan
from tools.knowledge_base.layout import prepare_folder
from tools.knowledge_base.update import freshness
from tools.knowledge_base.update.freshness import (
    apply_proposal, detect_changes, make_proposal, require_base, update_status, verify_current,
)
from tools.knowledge_base.publish.snapshots import (
    activate_snapshot, check_review, create_snapshot, expected_digest, file_digest, index_digest, load_snapshot, plan_capabilities,
    review_page_digest,
)
from tools.knowledge_base.read.review_page import LABELS, create_review_page
from tools.knowledge_base.read.retrieval import retrieve_pages


def _json(value: dict) -> str:
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def _compact_json(value: dict) -> str:
    """Keep overview rows compact, expanding large nested templates for line readers."""
    def compact(item) -> str:
        return json.dumps(item, separators=(",", ":"), sort_keys=True)

    def render(item, *, outer=False) -> list[str]:
        encoded = compact(item)
        if isinstance(item, dict) and (outer or len(encoded) > 2048):
            rows = [(compact(key) + ":", item[key]) for key in sorted(item)]
            opening, closing = "{", "}"
        elif isinstance(item, list) and item:
            rows = [("", child) for child in item]
            opening, closing = "[", "]"
        else:
            return [encoded]
        lines = [opening]
        for index, (prefix, child) in enumerate(rows):
            child_lines = render(child)
            child_lines[0] = prefix + child_lines[0]
            if index + 1 < len(rows):
                child_lines[-1] += ","
            lines.extend(child_lines)
        return [*lines, closing]

    return "\n".join(render(value, outer=True)) + "\n"


def _write_new(path: Path, value: dict, *, compact: bool = False) -> None:
    # Exclusive creation keeps a rerun from replacing an earlier draft, packet, or result.
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(_compact_json(value) if compact else _json(value))


@contextmanager
def _reserved(path: Path, changed: Callable[[], bool]):
    """Hold a new result file before changing the KB, so an active change is always reported."""
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(_json({"status": "started", "detail": "If this text remains, the command stopped early; "
                            "check the knowledge base before retrying"}))
        output.flush()

        def finish(value: dict) -> None:
            output.seek(0)
            output.truncate()
            output.write(_json(value))

        try:
            yield finish
        except BaseException as error:
            output.close()
            try:
                untouched = not changed()
            except OSError:
                untouched = False
            if untouched:
                path.unlink()
            elif isinstance(error, (OSError, ValueError)):
                raise ValueError("The command failed late and the knowledge base may have changed; "
                                 "check its index and status before retrying") from error
            raise


def _read_graph(path: Path | None) -> dict | None:
    if path is None:
        return None
    graph = read_json(path)
    if any(not isinstance(graph.get(key), list) for key in ("nodes", "edges")):
        raise ValueError("Expected a source map with nodes and edges")
    return graph


def _start_catalog(args) -> tuple[int, dict]:
    catalog = start_catalog(args.capability, args.vocabulary, code_root=args.code_root, allow=args.allow,
                            exclude=args.exclude, document_root=args.document_root, tool_identity=args.tool_identity,
                            context=read_json(args.context) if args.context is not None else None)
    _write_new(private_output(args.output, catalog), catalog)
    return 0, {"status": "started", "roots": sorted(catalog["roots"]),
               "context": "recorded" if catalog["context"] is not None else "unknown"}


def _convert_pdf(args) -> tuple[int, dict]:
    return 0, {"status": "converted", **convert_pdf(args.input, args.poppler, args.output)}


def _register_source(args) -> tuple[int, dict]:
    result = register_source(load_catalog(args.catalog), args.file, args.source_id, kind=args.kind,
                             root_id=args.root_id, version=args.version, classification=args.classification,
                             reader_label=args.reader_label, moved=args.moved)
    # An unchanged source keeps its catalog, so drafts and reviews bound to that catalog stay valid.
    written = result["outcome"] != "unchanged"
    if written:
        _write_new(private_output(args.output, result["catalog"]), result["catalog"])
    return 0, {"status": result["outcome"], "source_id": result["source_id"],
               "changed_fields": result["changed_fields"], "catalog_written": written,
               "map_cleared": result["map_cleared"]}


def _record_map(args) -> tuple[int, dict]:
    catalog = record_map(load_catalog(args.catalog), _read_graph(args.graph))
    _write_new(private_output(args.output, catalog), catalog)
    recorded = catalog["map"]
    return 0, {"status": "recorded", "coverage": recorded["coverage"],
               "unknown": sorted(key for key, value in recorded.items() if value is None)}


def _ingest_document(args) -> tuple[int, dict]:
    catalog = load_catalog(args.catalog)
    extract = ingest_document(catalog, args.source_id)
    _write_new(private_output(args.output, catalog), extract)
    return 0, {"status": "extracted", "source_id": args.source_id, "sha256": extract["sha256"],
               "blocks": len(extract["blocks"])}


def _prepare(args) -> tuple[int, dict]:
    catalog = load_catalog(args.catalog)
    packet = prepare_draft(catalog, _read_graph(args.graph), catalog["capability_id"], view=args.view)
    _write_new(args.output, packet, compact=args.view == "overview")
    if args.view == "overview":
        return 0, {
            "status": "prepared", "view": "overview", "evidence": 0,
            "omitted_evidence": packet["omitted_evidence_count"], "gaps": len(packet["gaps"]),
        }
    return 0, {"status": "prepared", "evidence": len(packet["evidence"]), "gaps": len(packet["gaps"])}


def _unpack_builder(args) -> tuple[int, dict]:
    catalog = load_catalog(args.catalog)
    with args.envelope.open("rb") as handle:
        raw = handle.read(MAX_JSON_BYTES + 1)
    draft, investigation = split_builder_envelope(decode_json(raw))
    digest = canonical_digest(draft)
    if (draft["capability_id"] != catalog["capability_id"]
            or draft["source_manifest_digest"] != canonical_digest(catalog)
            or investigation["capability_id"] != draft["capability_id"]
            or investigation["source_manifest_digest"] != draft["source_manifest_digest"]
            or investigation["draft_digest"] != digest):
        raise ValueError("The envelope does not match this catalog and immutable draft")
    destination = private_output(args.destination, catalog)
    # This private handoff never overwrites an earlier attempt. The receipt is written last;
    # an interrupted directory without it is incomplete and must not be handed to review.
    destination.mkdir()
    with (destination / "response.json").open("xb") as output:
        output.write(raw)
    _write_new(destination / "draft.json", draft)
    _write_new(destination / "investigation.json", investigation)
    binding = {
        "schema": 1, "status": "unpacked_unreviewed", "repairs_applied": False,
        "raw_response_sha256": sha256(raw).hexdigest(), "draft_digest": digest,
        "investigation_digest": canonical_digest(investigation),
        "draft_file_sha256": sha256((destination / "draft.json").read_bytes()).hexdigest(),
        "investigation_file_sha256": sha256((destination / "investigation.json").read_bytes()).hexdigest(),
    }
    _write_new(destination / "response-binding.json", binding)
    return 0, binding


def _validate_draft(args) -> tuple[int, dict]:
    if args.envelope is not None:
        if args.draft is not None or args.investigation is not None:
            raise ValueError("Use --envelope alone, or --draft with optional --investigation")
        draft, investigation = split_builder_envelope(read_json(args.envelope))
    else:
        if args.draft is None:
            raise ValueError("Supply --draft or --envelope")
        draft = read_json(args.draft)
        investigation = read_json(args.investigation) if args.investigation is not None else None
    result = validate_draft(draft, load_catalog(args.catalog), investigation=investigation)
    if args.review is not None:
        # The reviewer copies this digest after checking exactly these claims and this coverage.
        review = read_json(args.review)
        result["review_page_digest"] = review_page_digest(draft, review)
        try:
            check_review(draft, load_catalog(args.catalog), review)
            result["review"] = "complete"
        except ValueError as error:
            result["review"] = str(error)
    _write_new(args.output, result)
    return (0 if result["eligible_for_review"] else 1), {
        "status": result["status"], "draft_digest": result["draft_digest"],
        "findings": len(result["findings"]), "investigation_checked": investigation is not None,
        **({"review": result["review"], "review_page_digest": result["review_page_digest"]} if "review" in result else {})}


def _snapshot(args) -> tuple[int, dict]:
    result = create_snapshot(read_json(args.draft), load_catalog(args.catalog), read_json(args.review),
                             args.destination)
    return 0, {"status": "created", "snapshot_id": result["snapshot_id"], "files": len(result["files"]),
               "unknown_provenance": unknown_provenance(result)}


def _activate(args) -> tuple[int, dict]:
    activate_snapshot(args.kb_root, args.snapshot_id, expected_digest(args.expected_index_digest))
    return 0, {"status": "activated", "snapshot_id": args.snapshot_id, "index_digest": index_digest(args.kb_root)}


def _check_plan(args) -> tuple[int, dict]:
    plan = validate(read_json(args.plan), "repository_plan")
    roots = {"roots": {name: plan[name] for name in ("code_root", "document_root") if plan[name] is not None}}
    result, ready = check_plan(plan), False
    # The result repeats private paths; the published list does not, but both belong in the work folder.
    _write_new(private_output(args.output, roots), result, compact=True)
    if args.public_plan is not None and result["status"] == "ready":
        _write_new(private_output(args.public_plan, roots), public_plan(plan))
        ready = True
    sizes = {entry["id"]: entry["bytes"] for entry in result["capabilities"]}
    if set(args.capability) - sizes.keys():
        raise ValueError("Name areas of the approved plan")
    chosen = [sizes[name] for name in args.capability or sizes]
    return 0, {"status": result["status"], **result["totals"], "estimate": estimate(chosen),
               "unmatched": len(result["unmatched"]),
               "unreadable": len(result["unreadable"]),
               "excluded_code_in_use": len(result["excluded_code_in_use"]), "plan_digest": result["plan_digest"],
               "public_plan_written": ready}


def _start_build(args) -> tuple[int, dict]:
    context = read_json(args.context) if args.context is not None else None
    plan = read_json(args.plan)
    results = start_build(plan, args.work, args.classification, context, _read_graph(args.graph),
                          args.capability or None, args.at_once)
    if args.kb_root is not None:
        # Readers then see from the start which areas are planned but have no page yet.
        plan_capabilities(args.kb_root, public_plan(plan), index_digest(args.kb_root))
    return 0, {"status": "started", "capabilities": results}


def _add_sources(args) -> tuple[int, dict]:
    return 0, add_sources(read_json(args.plan), args.work, args.capability, args.file, args.document,
                          _read_graph(args.graph))


def _start_settling(args) -> tuple[int, dict]:
    # These files are lists that an agent wrote, so the bounded object reader does not apply.
    conflicts, gaps = (json.loads(path.read_text(encoding="utf-8")) for path in (args.conflicts, args.gaps))
    return 0, {"status": "started", "capabilities": start_settling(
        read_json(args.plan), args.work, args.kb_root, conflicts, gaps)}


def _build_status(args) -> tuple[int, dict]:
    plan = read_json(args.plan)
    result = build_status(plan, args.work, args.kb_root)
    result = {**result, "progress": progress(result, args.work, args.running)}
    if args.output is not None:
        # The groups quote unpublished claims, so they stay in the private file.
        roots = {name: plan[name] for name in ("code_root", "document_root") if plan[name] is not None}
        output = private_output(args.output, {"roots": roots})
        groups = shared_claims(plan, args.work, args.kb_root)
        _write_new(output, {**result, "shared_claims": groups,
                            "open_gaps": open_gaps(plan, args.work, args.kb_root)})
        result = {**result, "shared_claim_groups": len(groups["groups"])}
    return 0, result


def _refreshed(args) -> dict:
    """A page that cannot be written must not hide that the knowledge base itself was updated."""
    try:
        return {"review_page": refresh_review_page(args.work, args.kb_root, args.language)}
    except (CalledProcessError, OSError, ValueError) as error:
        return {"review_page": {"error": str(error) if type(error) is ValueError else type(error).__name__}}


def _publish_ready(args) -> tuple[int, dict]:
    results = publish_ready(read_json(args.plan), args.work, args.kb_root)
    published = any(entry["status"] == "published" for entry in results)
    return (1 if any(entry["status"] == "failed" for entry in results) else 0), {
        "status": "finished", "capabilities": results, "index_digest": index_digest(args.kb_root),
        **(_refreshed(args) if published else {})}


def _review_page(args) -> tuple[int, dict]:
    if args.rules is not None and args.output is not None and args.work is None and args.kb_root is None:
        return create_review_page(args)
    if args.rules is None and args.output is None and args.work is not None and args.kb_root is not None:
        return 0, {"status": "created", **refresh_review_page(args.work, args.kb_root, args.language)}
    raise ValueError("Use --work with --kb-root for published pages, or --rules with --output for drafts")


def _list_points(args) -> tuple[int, dict]:
    result = points_for_person(args.work, args.kb_root)
    gaps = Counter(row["settled_by"] or "not_recorded" for row in result["other_gaps"])
    # The page shows every other gap. The agent that reads this output needs only their number.
    return 0, {"status": "listed", **result, "other_gaps": dict(sorted(gaps.items()))}


def _check_documents(args) -> tuple[int, dict]:
    if args.folder is None:
        if args.poppler is not None:
            raise ValueError("Use --poppler together with --folder")
        return 0, {"status": "found", "folders": find_folders(args.repo)}
    return 0, {"status": "checked", **check_folder(args.repo, args.folder, args.poppler)}


def _prepare_folder(args) -> tuple[int, dict]:
    return 0, prepare_folder(args.repo)


def _plan_capabilities(args) -> tuple[int, dict]:
    missing = plan_capabilities(args.kb_root, read_json(args.plan), expected_digest(args.expected_index_digest))
    return 0, {"status": "planned", "not_covered": missing, "index_digest": index_digest(args.kb_root)}


def _inspect(args) -> tuple[int, dict]:
    result = retrieve_pages(args.index, args.query, args.limit)
    _write_new(args.output, result)
    return 0, {"status": result["status"], "matches": len(result["matches"]), "truncated": result["truncated"],
               "index_digest": result["index_digest"]}


def _load_snapshot_folder(folder: Path) -> dict:
    folder = folder.absolute()
    return load_snapshot(folder.parent.parent, folder.name)


def _check_changes(args) -> tuple[int, dict]:
    overlay = (args.kb_root, args.snapshot_id, args.expected_status_digest, args.expected_index_digest)
    if any(value is None for value in overlay) and any(value is not None for value in overlay):
        raise ValueError("Use --kb-root, --snapshot-id, --expected-status-digest, and --expected-index-digest together")
    # The previous catalog is compared as a record; its old files may no longer exist.
    previous = validate(read_json(args.previous_catalog), "catalog")
    current = load_catalog(args.current_catalog)
    verify_current(current)
    changes = detect_changes(previous, current, read_json(args.dependencies)["dependencies"],
                             document_blocks(current), args.recheck)
    if args.snapshot is not None:
        # A dependency record from another draft could miss an affected claim without any visible sign.
        require_base(_load_snapshot_folder(args.snapshot)["manifest"], changes)
    checked_at = freshness.now()
    if args.kb_root is not None:
        expected, index = expected_digest(args.expected_status_digest), expected_digest(args.expected_index_digest)

    path = args.kb_root / "status.json" if args.kb_root is not None else None
    before = file_digest(path) if path is not None and path.is_file() else None

    def changed() -> bool:
        # Another writer's version is not ours. The clock has whole seconds, so compare the bytes as well.
        return path is not None and path.is_file() and file_digest(path) != before and (
            any(entry["checked_at"] == checked_at for entry in status_entries(read_json(path))))

    # The result repeats both catalogs, which contain private paths.
    with _reserved(private_output(args.output, current), changed) as finish:
        if args.kb_root is not None:
            update_status(args.kb_root, args.snapshot_id, changes, expected, index, checked_at)
        finish(changes)
    return 0, {"status": changes["status"], "synthesis_required": changes["synthesis_required"],
               "affected_claims": len(changes["affected_claim_ids"]), "overlay_updated": args.kb_root is not None,
               "added_blocks": sum(len(entry["added"]) for entry in changes["document_blocks"].values()),
               "moved_locators": len(changes["relocated"]), "nearby_claims": len(changes["nearby_claim_ids"]),
               "base_verified": args.kb_root is not None or args.snapshot is not None}


def _carry_draft(args) -> tuple[int, dict]:
    draft, changes = validate(read_json(args.draft), "draft"), validate(read_json(args.changes), "changes")
    if canonical_digest(draft) != changes["draft_digest"]:
        raise ValueError("The change record was made for another draft")
    lost = {reference for entry in changes["document_blocks"].values() for reference in entry["removed"]}
    update = {claim["id"]: [entry for entry in claim["locator_refs"] if entry in lost] for claim in draft["claims"]
              if claim["id"] in changes["affected_claim_ids"]}
    # Move citations only. What an affected claim says now is for the author to write.
    carried = {**draft, "source_manifest_digest": changes["current_manifest_digest"], "claims": [
        {**claim, "locator_refs": [changes["relocated"].get(entry, entry) for entry in claim["locator_refs"]]}
        for claim in draft["claims"]]}
    _write_new(private_output(args.output, changes["inputs"]["current"]), carried)
    return 0, {"status": "carried", "moved_locators": len(changes["relocated"]), "claims_to_update": update}


def _propose_update(args) -> tuple[int, dict]:
    draft = read_json(args.replacement_draft) if args.replacement_draft else None
    proposal = make_proposal(_load_snapshot_folder(args.snapshot), read_json(args.changes), draft)
    _write_new(private_output(args.output, proposal["changes"]["inputs"]["current"]), proposal)
    return 0, {"status": proposal["status"], "changed_claims": len(proposal["changed_claims"]),
               "unresolved_claims": len(proposal["unresolved_claim_ids"])}


def _apply_update(args) -> tuple[int, dict]:
    proposal, review = read_json(args.proposal), read_json(args.review)
    catalog = load_catalog(args.catalog)
    expected = expected_digest(args.expected_index_digest)
    before = index_digest(args.kb_root)
    with _reserved(args.output, lambda: index_digest(args.kb_root) != before) as finish:
        result = apply_proposal(proposal, review, catalog, args.kb_root, expected)
        if args.work is not None:
            try:
                keep_published(args.work, result["snapshot_id"], catalog, proposal["draft"], review,
                               replaced=proposal["base_snapshot_id"])
            except (OSError, ValueError) as error:
                result = {**result, "records_error": str(error) if type(error) is ValueError else type(error).__name__}
            result = {**result, **_refreshed(args)}
        finish(result)
    return 0, result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="knowledge_base", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    start = commands.add_parser("start-catalog", help="fix one capability and its approved roots in a new catalog")
    start.add_argument("--capability", required=True)
    start.add_argument("--vocabulary", action="append", required=True, help="project word for the topic; repeat")
    start.add_argument("--code-root", type=Path, help="Git repository; needs --allow")
    start.add_argument("--allow", action="append", default=[], help="folder inside the code root; repeat")
    start.add_argument("--exclude", action="append", default=[], help="path inside the code root; repeat")
    start.add_argument("--document-root", type=Path, help="approved folder that holds the documents")
    start.add_argument("--context", type=Path, help="JSON object with the approved build context; "
                       "without it the context is recorded as unknown")
    start.add_argument("--tool-identity", default="kb preview")
    start.add_argument("--output", type=Path, required=True)
    start.set_defaults(run=_start_catalog)

    convert = commands.add_parser("convert-pdf", help="turn one approved tagged PDF into Markdown that can be registered")
    convert.add_argument("--input", type=Path, required=True, help="absolute path of the PDF; it is only read")
    convert.add_argument("--poppler", type=Path, required=True,
                         help="absolute folder of a trusted Poppler installation with pdfinfo and pdftotext")
    convert.add_argument("--output", type=Path, required=True,
                         help="new .md file inside the approved document root; never overwritten")
    convert.set_defaults(run=_convert_pdf)

    register = commands.add_parser("register-source", help="record one approved file and its version")
    register.add_argument("--catalog", type=Path, required=True)
    register.add_argument("--file", type=Path, required=True, help="one file inside an approved root")
    register.add_argument("--source-id", required=True, help="stable ID; reuse it when the file changes")
    register.add_argument("--kind", choices=sorted(SOURCE_KINDS), help="default: document")
    register.add_argument("--root-id", help="default: documents, or the code root for other kinds")
    register.add_argument("--version", help="label readers see; must change when the content changes")
    register.add_argument("--classification", choices=sorted(CLASSIFICATIONS))
    register.add_argument("--reader-label", help="name readers see; must not reveal private details")
    register.add_argument("--moved", action="store_true", help="confirm that this source ID moved to this file")
    register.add_argument("--output", type=Path, required=True, help="new catalog; not written when unchanged")
    register.set_defaults(run=_register_source)

    source_map = commands.add_parser("record-map", help="record the source map that supports the registered code")
    source_map.add_argument("--catalog", type=Path, required=True)
    source_map.add_argument("--graph", type=Path, required=True)
    source_map.add_argument("--output", type=Path, required=True, help="new catalog; record the map last")
    source_map.set_defaults(run=_record_map)

    ingest = commands.add_parser("ingest-document", help="write a private extract with paragraph locators")
    ingest.add_argument("--catalog", type=Path, required=True)
    ingest.add_argument("--source-id", required=True)
    ingest.add_argument("--output", type=Path, required=True)
    ingest.set_defaults(run=_ingest_document)

    prepare = commands.add_parser("prepare", help="write a private packet of located evidence and gaps")
    prepare.add_argument("--catalog", type=Path, required=True)
    prepare.add_argument("--graph", type=Path)
    prepare.add_argument("--view", choices=("full", "overview"), default="full",
                         help="full (default) includes raw evidence hits; overview omits raw hits and duplicate sources metadata for navigation")
    prepare.add_argument("--output", type=Path, required=True)
    prepare.set_defaults(run=_prepare)

    unpack = commands.add_parser("unpack-builder", help="derive private review inputs from a locked builder response")
    unpack.add_argument("--catalog", type=Path, required=True)
    unpack.add_argument("--envelope", type=Path, required=True)
    unpack.add_argument("--destination", type=Path, required=True, help="new private directory; existing attempts are preserved")
    unpack.set_defaults(run=_unpack_builder)

    check = commands.add_parser("validate-draft", help="check a draft's structure and evidence locators")
    check.add_argument("--catalog", type=Path, required=True)
    check.add_argument("--draft", type=Path, help="draft JSON; omit only when using --envelope")
    check.add_argument("--output", type=Path, required=True)
    check.add_argument("--investigation", type=Path, help="private investigation ledger and omissions audit")
    check.add_argument("--envelope", type=Path, help="immutable single-response envelope containing draft and investigation")
    check.add_argument("--review", type=Path, help="proposed review; reports the digest it must record")
    check.set_defaults(run=_validate_draft)

    folder = commands.add_parser("prepare-folder", help="create docs/kb with a work folder that Git ignores")
    folder.add_argument("--repo", type=Path, required=True, help="root folder of the Git repository")
    folder.set_defaults(run=_prepare_folder)

    review_page = commands.add_parser("review-page", help="write a page that shows each rule beside its evidence")
    review_page.add_argument("--rules", type=Path, nargs=2, action="extend", metavar=("CATALOG", "DRAFT"),
                           help="draft of one capability; repeat to show several on one page; needs --output")
    review_page.add_argument("--output", type=Path, help="new HTML file; it contains private source text")
    review_page.add_argument("--work", type=Path, help="with --kb-root: write the page of all published rules again")
    review_page.add_argument("--kb-root", type=Path)
    review_page.set_defaults(run=_review_page)

    points = commands.add_parser("list-points", help="list the points of the published pages that only a person can settle")
    points.add_argument("--work", type=Path, required=True, help="private work folder with the published records")
    points.add_argument("--kb-root", type=Path, required=True)
    points.set_defaults(run=_list_points)

    snapshot = commands.add_parser("snapshot", help="export approved claims as an immutable snapshot")
    snapshot.add_argument("--catalog", type=Path, required=True)
    snapshot.add_argument("--draft", type=Path, required=True)
    snapshot.add_argument("--review", type=Path, required=True)
    snapshot.add_argument("--destination", type=Path, required=True,
                          help="folder that receives a new <snapshot-id> subfolder")
    snapshot.set_defaults(run=_snapshot)

    activate = commands.add_parser("activate", help="point the local index at a reviewed snapshot")
    activate.add_argument("--kb-root", type=Path, required=True)
    activate.add_argument("--snapshot-id", required=True)
    activate.add_argument("--expected-index-digest", required=True, help="current SHA-256, or absent")
    activate.set_defaults(run=_activate)

    documents = commands.add_parser("check-documents", help="find document folders, or check which files of one can be read")
    documents.add_argument("--repo", type=Path, required=True, help="Git root of the project")
    documents.add_argument("--folder", type=Path, help="chosen folder, inside or outside the project")
    documents.add_argument("--poppler", type=Path,
                           help="folder with pdfinfo and pdftotext; writes a Markdown version beside each PDF")
    documents.set_defaults(run=_check_documents)

    scope = commands.add_parser("check-plan", help="account for every file of a repository plan")
    scope.add_argument("--plan", type=Path, required=True, help="private repository plan")
    scope.add_argument("--output", type=Path, required=True, help="new private result with unassigned files")
    scope.add_argument("--public-plan", type=Path, help="new list for plan-capabilities; written only when ready")
    scope.add_argument("--capability", action="append", default=[],
                       help="estimate the cost of only this capability; repeat for several")
    scope.set_defaults(run=_check_plan)

    start = commands.add_parser("start-build", help="register the sources of every planned capability")
    status = commands.add_parser("build-status", help="name the next action of every planned capability")
    publish = commands.add_parser("publish-ready", help="export and activate every capability with a complete review")
    add = commands.add_parser("add-sources", help="register files of the plan that settle a rule of one capability")
    settle = commands.add_parser("start-settling", help="open the published pages that a conflict or an answerable gap concerns")
    for command in (start, status, publish, add, settle):
        command.add_argument("--plan", type=Path, required=True, help="approved private repository plan")
        command.add_argument("--work", type=Path, required=True, help="existing private work folder")
    for command in (status, publish, settle):
        command.add_argument("--kb-root", type=Path, required=True)
    start.add_argument("--kb-root", type=Path, help="also list the planned capabilities for readers")
    start.add_argument("--classification", choices=("private", "reader_approved"), required=True)
    start.add_argument("--context", type=Path)
    start.add_argument("--graph", type=Path)
    start.add_argument("--capability", action="append", default=[], help="build only this one now; repeat for several")
    start.add_argument("--at-once", type=int, help="number of capabilities that the user wants to build at the same time")
    status.add_argument("--running", action="append", default=[], metavar="CAPABILITY",
                        help="capability that an agent works on now; repeat, so that the progress can show it")
    add.add_argument("--capability", required=True)
    add.add_argument("--file", action="append", default=[], help="code file, relative to the code root")
    add.add_argument("--document", action="append", default=[], help="document, relative to the document root")
    add.add_argument("--graph", type=Path, help="source map; needed when the catalog records one")
    settle.add_argument("--conflicts", type=Path, required=True, help="list of statements that disagree across pages")
    settle.add_argument("--gaps", type=Path, required=True, help="list of open gaps that another page or file answers")
    add.set_defaults(run=_add_sources)
    settle.set_defaults(run=_start_settling)
    status.add_argument("--output", type=Path, help="new private result that also lists claims about the same lines and all open gaps")
    start.set_defaults(run=_start_build)
    status.set_defaults(run=_build_status)
    publish.set_defaults(run=_publish_ready)
    for command in (review_page, publish):
        command.add_argument("--language", choices=sorted(LABELS), help="language of the review page labels")

    plan = commands.add_parser("plan-capabilities", help="list approved capabilities that have no page yet")
    plan.add_argument("--kb-root", type=Path, required=True)
    plan.add_argument("--plan", type=Path, required=True, help="public JSON list of capability IDs and summaries")
    plan.add_argument("--expected-index-digest", required=True, help="current SHA-256, or absent")
    plan.set_defaults(run=_plan_capabilities)

    inspect = commands.add_parser("inspect", help="find reviewed pages for a question")
    inspect.add_argument("--index", type=Path, required=True)
    inspect.add_argument("--query", required=True)
    inspect.add_argument("--output", type=Path, required=True)
    inspect.add_argument("--limit", type=int, default=3)
    inspect.set_defaults(run=_inspect)

    changes = commands.add_parser("check-changes", help="find reviewed claims affected by changed evidence")
    changes.add_argument("--previous-catalog", type=Path, required=True)
    changes.add_argument("--current-catalog", type=Path, required=True)
    changes.add_argument("--dependencies", type=Path, required=True, help="validate-draft result for the snapshot")
    changes.add_argument("--output", type=Path, required=True)
    changes.add_argument("--snapshot", type=Path, help="folder of the snapshot that the dependencies must belong to")
    changes.add_argument("--recheck", action="append", default=[], metavar="CLAIM",
                         help="also treat this claim as affected; repeat as needed")
    changes.add_argument("--kb-root", type=Path, help="with the next three options, update the freshness overlay")
    changes.add_argument("--snapshot-id")
    changes.add_argument("--expected-status-digest", help="current SHA-256 of status.json, or absent")
    changes.add_argument("--expected-index-digest", help="current SHA-256 of index.md, which must link the snapshot")
    changes.set_defaults(run=_check_changes)

    carry = commands.add_parser("carry-draft", help="copy the reviewed draft to the new sources and move its citations")
    carry.add_argument("--draft", type=Path, required=True, help="draft behind the active snapshot")
    carry.add_argument("--changes", type=Path, required=True)
    carry.add_argument("--output", type=Path, required=True)
    carry.set_defaults(run=_carry_draft)

    propose = commands.add_parser("propose-update", help="describe a bounded correction for review")
    propose.add_argument("--snapshot", type=Path, required=True, help="folder of the active snapshot")
    propose.add_argument("--changes", type=Path, required=True)
    propose.add_argument("--output", type=Path, required=True)
    propose.add_argument("--replacement-draft", type=Path)
    propose.set_defaults(run=_propose_update)

    apply = commands.add_parser("apply-update", help="activate a reviewed correction as a new snapshot")
    apply.add_argument("--proposal", type=Path, required=True)
    apply.add_argument("--review", type=Path, required=True)
    apply.add_argument("--catalog", type=Path, required=True)
    apply.add_argument("--kb-root", type=Path, required=True)
    apply.add_argument("--expected-index-digest", required=True)
    apply.add_argument("--output", type=Path, required=True)
    apply.add_argument("--work", type=Path, help="work folder; keeps the new records and writes the review page again")
    apply.add_argument("--language", choices=sorted(LABELS), help="language of the review page labels")
    apply.set_defaults(run=_apply_update)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        status, result = args.run(args)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, CalledProcessError) as error:
        # Operating-system messages can contain private paths, so only our own wording is shown.
        detail = (str(error) if type(error) is ValueError else "The output already exists; name a new one"
                  if isinstance(error, FileExistsError) else type(error).__name__)
        status, result = 1, {"status": "error", "detail": detail}
    print(_json(result), end="")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
