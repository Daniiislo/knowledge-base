"""Choose what only a person can settle, so that nobody has to read every rule."""

import json
from pathlib import Path

from tools.knowledge_base.contracts import parse_locator


def rejection_reasons(path: Path) -> dict[str, str]:
    """Read the reviewer's reasons. An agent writes this file, so a wrong shape only means that no reason is known."""
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = rows if isinstance(rows, list) else []
    return {row["claim_id"]: row["reason"] for row in rows if isinstance(row, dict)
            and isinstance(row.get("claim_id"), str) and isinstance(row.get("reason"), str)}


def disputed_rules(catalog: dict, draft: dict, review: dict, reasons: dict[str, str],
                   earlier: list[dict] = ()) -> list[dict]:
    """Keep each rule that the last review rejected, and the earlier ones that no later draft or source change settled."""
    rejected = set(review["rejected_claim_ids"])
    rows = [{"id": claim["id"], "text": claim["text"], "locator_refs": claim["locator_refs"],
             "reason": reasons.get(claim["id"])} for claim in draft["claims"] if claim["id"] in rejected]
    # Each source hash shows whether the text behind an earlier dispute is still the same.
    hashes = {source["id"]: source["sha256"] for source in catalog["sources"]}
    for row in rows:
        row["sources"] = {name: hashes[name] for name in sorted({parse_locator(ref)[0] for ref in row["locator_refs"]})}
    drafted = {claim["id"] for claim in draft["claims"]}
    return rows + [row for row in earlier if row["id"] not in drafted
                   and all(hashes.get(name) == value for name, value in row["sources"].items())]


def _same_place(first: str, second: str) -> bool:
    one, other = parse_locator(first), parse_locator(second)
    if one[:2] != other[:2]:
        return False
    return one == other if one[1] == "block" else one[2] <= other[3] and other[2] <= one[3]


def _same_cause(first: dict, second: dict) -> bool:
    """Two areas often report one disagreement. It is the same one when both of its places are the same."""
    def shared(one: dict, other: dict) -> int:
        return sum(any(_same_place(ref, known) for entry in other["statements"] for ref in row["locator_refs"]
                       for known in entry["locator_refs"]) for row in one["statements"])

    return shared(first, second) > 1 and shared(second, first) > 1


def _conflicts(area: str, catalog: dict, claims: dict[str, dict]) -> list[dict]:
    """Join the approved claims of one area that contradict each other, directly or through a third one."""
    documents = {source["id"] for source in catalog["sources"] if source["kind"] == "document"}
    groups = []
    for name, claim in claims.items():
        linked = {name, *(other for other in claim["conflicts_with"] if other in claims)}
        if len(linked) > 1:
            groups = [group for group in groups if not group & linked] + [
                linked.union(*(group for group in groups if group & linked))]
    return [{"kind": "conflict", "statements": [
        {"area": area, "claim_id": name, "text": claims[name]["text"], "locator_refs": claims[name]["locator_refs"],
         "side": "document" if documents & set(claims[name]["evidence_ids"]) else "code"}
        for name in claims if name in group]} for group in groups]


def list_points(rules: list[tuple[dict, dict, dict, list[dict]]]) -> dict:
    """Sort open matters of (catalog, draft, review, disputed rules) into points for a person and everything else.

    The command and the page number the points alike, because both call this function on the same records.
    """
    found, others = [], []
    for catalog, draft, review, disputed in rules:
        area, coverage = draft["capability_id"], review["reviewed_coverage"]
        approved = set(review["approved_claim_ids"])
        claims = {claim["id"]: claim for claim in draft["claims"] if claim["id"] in approved}

        def asked(key: str, names: set[str], entries: list[dict]) -> list[str]:
            return [f"{area}/{entry['question_id']}" for entry in entries if names & set(entry[key])]

        for point in _conflicts(area, catalog, claims):
            names = {row["claim_id"] for row in point["statements"]}
            found.append({**point, "areas": [area], "questions": asked("claim_ids", names, coverage)})
        for gap in draft["gaps"]:
            row = {"areas": [area], "text": gap["text"], "questions": asked("gap_ids", {gap["id"]}, coverage)}
            if gap.get("settled_by") == "person":
                found.append({"kind": "question", **row})
            else:
                others.append({"area": area, "text": gap["text"], "settled_by": gap.get("settled_by")})
        found += [{"kind": "disputed", "areas": [area], "text": row["text"], "reason": row["reason"],
                   "locator_refs": row["locator_refs"],
                   "questions": asked("claim_ids", {row["id"]}, draft["question_coverage"])} for row in disputed]

    joined: list[dict] = []
    for point in found:
        same = next((known for known in joined if known["kind"] == point["kind"] and (
            _same_cause(known, point) if point["kind"] == "conflict" else
            point["kind"] == "question" and known["text"].casefold().split() == point["text"].casefold().split())), None)
        if same is None:
            joined.append(point)
            continue
        same["areas"] += [area for area in point["areas"] if area not in same["areas"]]
        same["questions"] += point["questions"]
        if point["kind"] == "conflict":
            same["statements"] += point["statements"]

    # The behavior is clear when only code disagrees, for example with an old comment. That is for developers.
    code_only = [point for point in joined if point["kind"] == "conflict"
                 and all(row["side"] == "code" for row in point["statements"])]
    order = [rule[1]["capability_id"] for rule in rules]
    points = sorted((point for point in joined if point not in code_only),
                    key=lambda point: (order.index(point["areas"][0]), -len(point["questions"])))
    return {"points": [{"number": number, **point} for number, point in enumerate(points, 1)],
            "code_findings": code_only, "other_gaps": others}
