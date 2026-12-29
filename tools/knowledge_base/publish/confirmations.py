"""Record what a person settled about single rules, and drop each record when its rule changes."""

from datetime import date
import json
from pathlib import Path

from tools.knowledge_base.contracts import (
    SCHEMA, canonical_digest, choice, digest, fields, identifier, items, read_json, require_schema, text,
)
from tools.knowledge_base.publish.snapshots import file_digest, linked_snapshots, load_snapshot, replace_expected, unlinked


CONFIRMATIONS = "confirmations.json"
# A rule is right, a rule is the intended one of a conflict, or a disputed rule stays out of the knowledge base.
DECISIONS = frozenset({"confirmed", "intended", "left_out"})


def rule_digest(rule: dict) -> str:
    """Identify what a rule says. A citation that only moved does not change the rule."""
    return canonical_digest({key: rule[key] for key in ("text", "kind", "role") if key in rule})


def _validated(document: dict) -> list[dict]:
    fields(document, {"schema", "confirmations"}, "confirmations")
    require_schema(document)
    for row in items(document["confirmations"], "confirmations"):
        fields(row, {"area", "claim_id", "rule_digest", "snapshot_id", "decision", "statement", "role", "date",
                     *(["against"] if row.get("decision") == "intended" else [])}, "confirmation")
        for key in ("area", "claim_id", "snapshot_id"):
            identifier(row[key], key)
        digest(row["rule_digest"], "rule digest")
        choice(row["decision"], DECISIONS, "decision")
        for name, value in row.get("against", {}).items():
            identifier(name, "claim")
            digest(value, "rule digest")
        text(row["statement"], "statement of the person", 1024)
        text(row["role"], "role of the person", 128)
        date.fromisoformat(text(row["date"], "date"))
    return document["confirmations"]


def read_confirmations(kb_root: Path) -> list[dict]:
    path = kb_root / CONFIRMATIONS
    try:
        return _validated(read_json(path)) if path.is_file() else []
    except (AttributeError, OSError, ValueError) as error:
        raise ValueError(f"{CONFIRMATIONS} is damaged, for example by a merge; repair or restore it first") from error


def _write(kb_root: Path, rows: list[dict], expected: str | None) -> None:
    rows = sorted(rows, key=lambda row: (row["area"], row["claim_id"], row["decision"]))
    document = {"schema": SCHEMA, "confirmations": rows}
    _validated(document)
    body = (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    replace_expected(kb_root / CONFIRMATIONS, body, expected, "confirmations")


def _active(kb_root: Path) -> dict[str, tuple[str, dict[str, dict]]]:
    """Return the active snapshot and the published rules of each area."""
    index, result = kb_root / "index.md", {}
    for name in linked_snapshots(index) if index.is_file() else []:
        content = load_snapshot(kb_root, name)["content"]
        result[content["capability_id"]] = name, {claim["id"]: claim for claim in content["claims"]}
    return result


def confirm_rules(kb_root: Path, rules: list[tuple[str, str]], decision: str, statement: str, role: str,
                  disputed: dict[tuple[str, str], dict], today: str) -> list[dict]:
    """Record one statement of a person about the named rules. `disputed` holds the rules that were left out."""
    root = unlinked(kb_root)
    path = root / CONFIRMATIONS
    before = file_digest(path) if path.is_file() else None
    rows, active, added = read_confirmations(root), _active(root), []
    for area, name in rules:
        if area not in active:
            raise ValueError("Name an area that has a page")
        snapshot, claims = active[area]
        rule = disputed.get((area, name)) if decision == "left_out" else claims.get(name)
        if rule is None:
            raise ValueError("Name a disputed rule" if decision == "left_out" else "Name a rule of the active page")
        if decision == "intended":
            if not rule["conflicts_with"]:
                raise ValueError("Only a rule that conflicts with another one can be the intended one")
            if {name for place, name in rules if place == area} & set(rule["conflicts_with"]):
                raise ValueError("Two rules that contradict each other cannot both be the intended one")
            # A new decision for the other side replaces the earlier one.
            rows = [row for row in rows if not (row["area"] == area and row["decision"] == "intended"
                                                and row["claim_id"] in rule["conflicts_with"])]
        rows = [row for row in rows if (row["area"], row["claim_id"], row["decision"]) != (area, name, decision)]
        added.append({"area": area, "claim_id": name, "rule_digest": rule_digest(rule), "snapshot_id": snapshot,
                      "decision": decision, "statement": statement, "role": role, "date": today,
                      # The person saw these other sides. A contradiction that appears later is a new question.
                      **({"against": {other: rule_digest(claims[other]) for other in rule["conflicts_with"]}}
                         if decision == "intended" else {})})
    _write(root, [*rows, *added], before)
    return added


def carry_confirmations(kb_root: Path, area: str) -> None:
    """After a new page became active, keep the records of its unchanged rules and drop the others."""
    root = unlinked(kb_root)
    path = root / CONFIRMATIONS
    if not path.is_file():
        return
    before, rows = file_digest(path), read_confirmations(root)
    snapshot, claims = _active(root)[area]
    digests, kept = {name: rule_digest(claim) for name, claim in claims.items()}, []
    for row in rows:
        if row["area"] != area:
            kept.append(row)
            continue
        row = {**row, "snapshot_id": snapshot}
        if row["decision"] == "intended":
            # The person decided against these exact statements. A reworded one is a new question.
            row["against"] = {name: value for name, value in row["against"].items() if digests.get(name) == value}
        if row["decision"] == "left_out" or (digests.get(row["claim_id"]) == row["rule_digest"] and row.get("against", True)):
            kept.append(row)
    if kept != rows:
        _write(root, kept, before)
