"""Choose what only a person can settle, so that nobody has to read every rule."""

import json
from pathlib import Path
import re

from tools.knowledge_base.contracts import parse_locator
from tools.knowledge_base.publish.confirmations import rule_digest
from tools.knowledge_base.sources.catalog import read_source


_COMMENT = re.compile(r"//|/\*|\*/|\*(?:\s|$)|<!--")
# In other languages these signs start a directive or an expression, such as `#define` in C.
_COMMENT_IN = {**dict.fromkeys((".conf", ".env", ".ini", ".ps1", ".py", ".rb", ".sh", ".toml", ".yaml", ".yml"),
                               re.compile("#")), ".sql": re.compile(r"--|/\*|\*/"), ".vb": re.compile("'")}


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
    """Two areas often report one disagreement, and may cite different code for the same document paragraph."""
    def shared(one: dict, other: dict) -> list[str]:
        return [row["side"] for row in one["statements"] if any(
            _same_place(ref, known) for entry in other["statements"] for ref in row["locator_refs"]
            for known in entry["locator_refs"])]

    here, there = shared(first, second), shared(second, first)
    if "document" in here and not set(first["areas"]) & set(second["areas"]):
        return True
    return len(here) > 1 and len(there) > 1


def _side(catalog: dict, claim: dict) -> str:
    """Name what a statement rests on. A comment only describes the code, so it is never what the code does."""
    sources = {source["id"]: source for source in catalog["sources"]}
    if any(name in sources and sources[name]["kind"] == "document" for name in claim["evidence_ids"]):
        return "document"
    for reference in claim["locator_refs"]:
        name, form, first, last = parse_locator(reference)
        try:
            lines = read_source(catalog, name)["text"].splitlines()[first - 1:last]
        except (OSError, ValueError):
            return "code"
        comment = _COMMENT_IN.get(Path(sources[name]["relative_path"]).suffix.lower(), _COMMENT)
        if form != "lines" or not all(comment.match(line.strip()) for line in lines if line.strip()):
            return "code"
    return "comment"


def _joined(pairs: list[set[str]]) -> list[set[str]]:
    groups: list[set[str]] = []
    for pair in pairs:
        groups = [group for group in groups if not group & pair] + [pair.union(*(group for group in groups if group & pair))]
    return groups


def _conflicts(area: str, catalog: dict, claims: dict[str, dict], decided: dict[str, dict]) -> list[dict]:
    """Join the approved claims of one area that contradict each other, directly or through a third one.

    A decision settles only the contradictions that the person saw. Others that touch the same rules stay open.
    """
    def is_settled(pair: set[str]) -> bool:
        return any(decided.get(name, {}).get(other) == rule_digest(claims[other])
                   for name in pair for other in pair - {name})

    pairs = [{name, other} for name, claim in claims.items() for other in claim["conflicts_with"] if other in claims]
    points = []
    for group, settled in [*((group, False) for group in _joined([pair for pair in pairs if not is_settled(pair)])),
                           *((group, True) for group in _joined([pair for pair in pairs if is_settled(pair)]))]:
        rows = [{"area": area, "claim_id": name, "text": claims[name]["text"],
                 "kind": claims[name]["kind"], "role": claims[name]["role"],
                 "locator_refs": claims[name]["locator_refs"], "side": _side(catalog, claims[name])}
                for name in claims if name in group]
        # Without its comments, does a document still disagree with something? Otherwise the intention is clear.
        real = {row["claim_id"]: row["side"] for row in rows if row["side"] != "comment"}
        open_matter = any(side == "document" and real.keys() & set(claims[name]["conflicts_with"])
                          for name, side in real.items())
        points.append({"kind": "conflict" if open_matter else "code_finding", "statements": rows, "settled": settled})
    return points


def list_points(rules: list[tuple[dict, dict, dict, list[dict]]], confirmations: list[dict] = ()) -> dict:
    """Sort open matters of (catalog, draft, review, disputed rules) into points for a person and everything else.

    The command and the page number the points alike, because both call this function on the same records.
    """
    found, others = [], []
    decisions = {(row["decision"], row["area"], row["claim_id"], row["rule_digest"]): row for row in confirmations}

    for catalog, draft, review, disputed in rules:
        area, coverage = draft["capability_id"], review["reviewed_coverage"]
        approved = set(review["approved_claim_ids"])
        claims = {claim["id"]: claim for claim in draft["claims"] if claim["id"] in approved}

        def asked(key: str, names: set[str], entries: list[dict]) -> list[str]:
            return [f"{area}/{entry['question_id']}" for entry in entries if names & set(entry[key])]

        # A decision counts while its rule still says the same.
        intended = {name: row["against"] for name, claim in claims.items()
                    if (row := decisions.get(("intended", area, name, rule_digest(claim))))}
        for point in _conflicts(area, catalog, claims, intended):
            names = {row["claim_id"] for row in point["statements"]}
            found.append({**point, "areas": [area], "questions": asked("claim_ids", names, coverage)})
        for gap in draft["gaps"]:
            row = {"areas": [area], "text": gap["text"], "questions": asked("gap_ids", {gap["id"]}, coverage)}
            if gap.get("settled_by") == "person":
                found.append({"kind": "question", "settled": False, **row})
            else:
                others.append({"area": area, "text": gap["text"], "settled_by": gap.get("settled_by")})
        found += [{"kind": "disputed", "areas": [area], "area": area, "claim_id": row["id"], "text": row["text"],
                   "reason": row["reason"], "locator_refs": row["locator_refs"],
                   "settled": ("left_out", area, row["id"], rule_digest({"text": row["text"]})) in decisions,
                   "questions": asked("claim_ids", {row["id"]}, draft["question_coverage"])} for row in disputed]

    joined: list[dict] = []
    for point in found:
        same = next((known for known in joined if (known["kind"], known["settled"]) == (point["kind"], point["settled"]) and (
            _same_cause(known, point) if "statements" in point else
            point["kind"] == "question" and known["text"].casefold().split() == point["text"].casefold().split())), None)
        if same is None:
            joined.append(point)
            continue
        same["areas"] += [area for area in point["areas"] if area not in same["areas"]]
        same["questions"] += point["questions"]
        if "statements" in point:
            same["statements"] += point["statements"]

    # The behavior is clear when only code disagrees, for example with an old comment. That is for developers.
    settled = [point for point in joined if point.pop("settled")]
    joined = [point for point in joined if point not in settled]
    code_only = [point for point in joined if point["kind"] == "code_finding"]
    order = [rule[1]["capability_id"] for rule in rules]
    points = sorted((point for point in joined if point["kind"] != "code_finding"),
                    key=lambda point: (order.index(point["areas"][0]), -len(point["questions"])))
    return {"points": [{"number": number, **point} for number, point in enumerate(points, 1)],
            "settled": len(settled), "code_findings": code_only, "other_gaps": others}
