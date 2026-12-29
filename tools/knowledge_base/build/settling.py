"""Compare the published pages, and open once more only those that another page could correct or complete."""

from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
import shutil

from tools.knowledge_base.build.drafts import validate_draft
from tools.knowledge_base.build.progress import COMPARED
from tools.knowledge_base.build.repository import (
    SETTLING, active_snapshots, check_work_folder, latest_draft, write_record,
)
from tools.knowledge_base.contracts import SCHEMA, parse_locator, read_json, validate
from tools.knowledge_base.sources.catalog import load_catalog
from tools.knowledge_base.sources.ingest import ingest_document
from tools.knowledge_base.publish.snapshots import check_review, make_staging_dir


def _reviewed(plan: dict, work: Path, kb_root: Path) -> Iterator[tuple[str, dict, dict]]:
    """Return the draft and review of each capability as readers see it, or its newest reviewed draft."""
    active = active_snapshots(kb_root)
    for entry in plan["capabilities"]:
        folder = work / entry["id"]
        published = folder / "published" / active.get(entry["id"], "")
        names = ("draft.json", "review.json")
        if entry["id"] not in active or not published.is_dir():
            number = latest_draft(folder) if folder.is_dir() else 0
            published, names = folder, (f"draft-{number}.json", f"review-{number}.json")
        try:
            draft, review = (validate(read_json(published / file), kind)
                             for file, kind in zip(names, ("draft", "review")))
        except (OSError, ValueError):
            continue
        yield entry["id"], draft, review


def open_gaps(plan: dict, work: Path, kb_root: Path) -> list[dict]:
    """List what each page leaves open, so that one agent can look for the answers in the other pages."""
    return [{"capability_id": name, "gap_id": gap["id"], "text": gap["text"]}
            for name, draft, _ in _reviewed(plan, work, kb_root) for gap in draft["gaps"]]


def shared_claims(plan: dict, work: Path, kb_root: Path) -> dict:
    """Group approved claims of different capabilities that cite the same lines, because they could disagree.

    An agent reads the result, so each statement appears once and the groups only name it.
    """
    found, statements = defaultdict(list), {}
    for capability, draft, review in _reviewed(plan, work, kb_root):
        texts = {claim["id"]: claim["text"] for claim in draft["claims"] if claim["id"] in review["approved_claim_ids"]}
        for claim in draft["claims"]:
            if claim["id"] not in texts:
                continue
            row = f"{capability}/{claim['id']}"
            # One page may know a contradiction that another page about the same lines does not show.
            known = [f"{capability}/{name}" for name in claim["conflicts_with"] if name in texts]
            statements[row] = {"text": claim["text"], **({"conflicts_with": known} if known else {})}
            for reference in claim["locator_refs"]:
                source, form, first, second = parse_locator(reference)
                start, end = (first, second) if form == "lines" else ((first, second), (first, second))
                found[source].append((start, end, row))
    groups = []
    for source, cited in sorted(found.items()):
        # Overlapping ranges form one group; IDs decide the order of equal ranges.
        chains, last = [], None
        for start, end, row in sorted(cited):
            if last is None or start > last:
                chains.append([])
                last = end
            last = max(last, end)
            if row not in chains[-1]:
                chains[-1].append(row)
        groups += [set(rows) for rows in chains if len({row.partition("/")[0] for row in rows}) > 1]
    # The same statements often share several places; comparing them once is enough.
    largest = []
    for group in sorted(groups, key=lambda rows: (-len(rows), sorted(rows))):
        if not any(group <= other for other in largest):
            largest.append(group)
    named = set().union(*largest)
    named |= {other for name in named for other in statements[name].get("conflicts_with", [])}
    return {"statements": {name: statements[name] for name in sorted(named)},
            "groups": sorted(map(sorted, largest))}


def _check_lists(plan: dict, conflicts: object, gaps: object) -> None:
    """Agents write both lists. A misspelled name must not silently leave a page closed."""
    if not isinstance(conflicts, list) or not all(
            isinstance(row, dict) and isinstance(row.get("statements"), list)
            and all(isinstance(entry, dict) and "capability_id" in entry for entry in row["statements"])
            for row in conflicts):
        raise ValueError("Each conflict needs statements that name their capability_id")
    if not isinstance(gaps, list) or not all(
            isinstance(row, dict) and row.keys() == {"capability_id", "gap_id", "look_at"}
            and all(isinstance(value, str) and value.strip() for value in row.values()) for row in gaps):
        raise ValueError("Each gap needs capability_id, gap_id, and look_at")
    named = [entry["capability_id"] for row in conflicts for entry in row["statements"]]
    named += [row["capability_id"] for row in gaps]
    if any(name not in [entry["id"] for entry in plan["capabilities"]] for name in named):
        raise ValueError("A conflict or gap names a capability_id that is not in the plan")


def start_settling(plan: dict, work: Path, kb_root: Path, conflicts: list[dict], gaps: list[dict]) -> list[dict]:
    """Open the pages that a listed conflict or an answerable gap concerns. All others stay as they are.

    Reading sources is most of the cost, so each page also gets the few claims that its entries are about.
    The page that readers see stays active until its successor is reviewed.
    """
    _check_lists(plan, conflicts, gaps)
    check_work_folder(plan, work)
    active, results = active_snapshots(kb_root), []
    cited = {(name, claim["id"]): {"text": claim["text"], "locator_refs": claim["locator_refs"]}
             for name, draft, _ in _reviewed(plan, work, kb_root) for claim in draft["claims"]}
    # Each author must open the lines behind both statements, so the engine adds them instead of the agent.
    conflicts = [{**row, "statements": [{**entry, **cited.get((entry["capability_id"], entry.get("claim_id")), {})}
                                        for entry in row["statements"]]} for row in conflicts]
    for name in (entry["id"] for entry in plan["capabilities"]):
        folder = work / name / SETTLING
        own = [row for row in conflicts if any(entry["capability_id"] == name for entry in row["statements"])]
        look_at = {row["gap_id"]: row["look_at"] for row in gaps if row["capability_id"] == name}
        if name not in active or folder.exists():
            # One pass is the limit. An existing folder is unfinished work or the finished pass.
            results.append({"id": name, "status": "kept" if name in active else "not_published"})
            continue
        if not own and not look_at:
            results.append({"id": name, "status": "nothing_to_settle"})
            continue
        records = work / name / "published" / active[name]
        try:
            catalog = load_catalog(records / "catalog.json")
            draft, review = read_json(records / "draft.json"), read_json(records / "review.json")
            if validate_draft(draft, catalog)["findings"]:
                raise ValueError("The sources changed; update this page first")
            check_review(draft, catalog, review)
            if look_at.keys() - {gap["id"] for gap in draft["gaps"]}:
                raise ValueError("The list names a gap that this page does not have")
        except (OSError, ValueError) as error:
            results.append({"id": name, "status": "refused",
                            "reason": str(error) if type(error) is ValueError else "Its private records are missing"})
            continue
        # Start from what readers see, without the claims that the reviewer rejected.
        approved = set(review["approved_claim_ids"])
        draft = {**draft, "question_coverage": review["reviewed_coverage"], "claims": [
            {**claim, "conflicts_with": [other for other in claim["conflicts_with"] if other in approved]}
            for claim in draft["claims"] if claim["id"] in approved]}
        concerned = {entry.get("claim_id") for row in own for entry in row["statements"]
                     if entry["capability_id"] == name}
        questions = [entry for entry in draft["question_coverage"] if look_at.keys() & set(entry["gap_ids"])]
        concerned.update(claim for entry in questions for claim in entry["claim_ids"])
        listed = [{**gap, "look_at": look_at[gap["id"]]} for gap in draft["gaps"] if gap["id"] in look_at]
        working = make_staging_dir(work / name, ".settling-")
        try:
            (working / "extracts").mkdir()
            for source in catalog["sources"]:
                if source["kind"] == "document":
                    write_record(working / f"extracts/{source['id']}.json", ingest_document(catalog, source["id"]))
            if (records / "investigation.json").is_file():
                shutil.copyfile(records / "investigation.json", working / "investigation-1.json")
            write_record(working / "open.json", {
                "schema": SCHEMA, "snapshot_id": active[name], "gaps": listed, "conflicts": own,
                "questions": questions, "claims": [claim for claim in draft["claims"] if claim["id"] in concerned]})
            write_record(working / "draft-1.json", draft)
            write_record(working / "catalog.json", catalog)
            working.rename(folder)
        except BaseException:
            shutil.rmtree(working, ignore_errors=True)
            raise
        results.append({"id": name, "status": "started", "gaps": len(listed), "conflicts": len(own)})
    if not any(row["status"] == "refused" for row in results):
        # The lists were empty or every page they name is open, so this comparison need not be repeated.
        write_record(work / COMPARED, {"schema": SCHEMA, "areas": sorted(active)})
    return results
