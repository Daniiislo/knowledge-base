"""Score frozen graph cases and tester adjudications without string-matching for meaning."""

from itertools import combinations

from tools.kb_evaluation.contracts import ARMS, SCHEMA, SCOPES, boolean, count, validate_key
from tools.knowledge_base.contracts import (
    canonical_digest, choice, digest, fields, identifier, identifiers, items, parse_locator, require_schema, text,
)


PRECISION, RECALL, MANDATORY = 98, 90, 95
READER_PHASES = ("reader_raw", "reader_kb", "repeat", "lifecycle")
PROTECTED_KINDS = ("overload", "same_name", "external", "ambiguous", "runtime_dispatch")
SELECTOR_FIELDS = frozenset({"id", "kind", "name", "path", "line", "byte_column", "language",
                             "qualified_name", "namespace", "generic_arity"})


def passes_ratio(hit: int, total: int, percent: int) -> bool:
    """Compare integers, so a value just under the threshold never rounds into a pass."""
    return total > 0 and hit * 100 >= percent * total


def _matching(graph: dict, selector: object) -> set[str]:
    """Return the canonical node IDs that a selector names."""
    # An empty or misspelled selector would match nodes that the tester never meant.
    if (not isinstance(selector, dict) or not selector or not selector.keys() <= SELECTOR_FIELDS
            or any(type(value) not in (str, int) for value in selector.values())):
        raise ValueError("A graph selector needs at least one known node field with a value")
    return {node["id"] for node in graph["nodes"]
            if all(node.get(key) == value for key, value in selector.items())}


def _one(graph: dict, selector: object) -> str | None:
    """Resolve a selector to its only node, or to None when the map has no such node."""
    found = _matching(graph, selector)
    if len(found) > 1:
        raise ValueError("A graph selector matches several nodes; add its path, line, or ID")
    return next(iter(found), None)


def _emitted(graph: dict, case: dict, source: str | None) -> list[str]:
    """Return target IDs emitted for the case's source, relation, and evidence line."""
    return [edge["target"] for edge in graph["edges"]
            if edge["source"] == source and edge["relation"] == case["relation"]
            and edge.get("line") == case["line"]
            and (case.get("byte_column") is None or edge.get("byte_column") == case["byte_column"])]


def _check_case(case: dict, graph: dict) -> dict:
    """Validate one case and resolve its selectors, so two spellings of one fact look the same."""
    fields(case, {"id", "group", "category", "relation", "source", "line", "expected", "also_allowed",
                  "cross_file", "cross_project", "sampled", "mandatory_path"}, "graph case", {"byte_column"})
    identifier(case["id"], "case ID")
    choice(case["group"], frozenset({"positive", "protected"}), "case group")
    for flag in ("cross_file", "cross_project", "sampled", "mandatory_path"):
        boolean(case[flag], f"{flag} flag")
    if not count(case["line"], "case line"):
        raise ValueError("Graph case lines start at 1")
    if case.get("byte_column") is not None:
        count(case["byte_column"], "byte column")
    # Only an additional mandatory path may sit outside the frozen 60-case sample.
    if not case["sampled"] and not (case["mandatory_path"] and case["group"] == "positive"):
        raise ValueError("An unsampled graph case must be a mandatory path")
    if case["group"] == "positive" and not case["expected"]:
        raise ValueError("A positive graph case needs an expected target")
    source = _one(graph, case["source"])
    expected = [_one(graph, selector) for selector in items(case["expected"], "expected targets")]
    known = [target for target in expected if target is not None]
    if len(set(known)) != len(known):
        raise ValueError("Two expected selectors name the same node")
    paths = {node["id"]: node.get("path") for node in graph["nodes"]}
    if source is not None and known and len(known) == len(expected) and case["group"] == "positive":
        if case["cross_file"] != any(paths[target] != paths[source] for target in known):
            raise ValueError("A graph case's cross_file flag contradicts its resolved nodes")
    # A target that the map lacks keeps its selector as identity, so its copies are still found.
    identity = {target or canonical_digest(selector) for target, selector in zip(expected, case["expected"])}
    return {"case": case, "source": source, "source_identity": source or canonical_digest(case["source"]),
            "expected": expected, "targets": identity,
            "allowed": set(known) | ({_one(graph, item) for item in items(case["also_allowed"], "allowed targets")}
                                     - {None})}


def _same_fact(first: dict, second: dict) -> bool:
    """Compare what two sampled cases test. Another line, column, or target is another fact."""
    one, two = first["case"], second["case"]
    if (one["group"], first["source_identity"], one["relation"], one["line"]) != (
            two["group"], second["source_identity"], two["relation"], two["line"]):
        return False
    # Leaving out the column covers every call on the line, including one that another case names.
    columns = {one.get("byte_column"), two.get("byte_column")}
    if len(columns) == 2 and None not in columns:
        return False
    return bool(first["targets"] & second["targets"]) or first["targets"] == second["targets"]


def _sample_errors(cases: list[dict]) -> list[str]:
    positive = [case for case in cases if case["group"] == "positive" and case["sampled"]]
    protected = [case for case in cases if case["group"] == "protected"]
    errors = []
    if len(positive) != 40 or sum(case["cross_file"] for case in positive) < 20:
        errors.append("needs 40 positive cases with at least 20 across files")
    if any(sum(case["category"] == kind for case in protected) != 4 for kind in PROTECTED_KINDS):
        errors.append("needs four protected cases of each kind")
    relations = {case["category"] for case in positive}
    if any(sum(case["category"] == name for case in positive) < 5 for name in relations):
        errors.append("needs five positive cases per relation category")
    return errors


def score_graph(cases: list[dict], graph: dict) -> dict:
    """Score one scope. Mandatory-path cases may sit outside the 60-case sample."""
    resolved = [_check_case(case, graph) for case in cases]
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate graph case")
    # Copies of one fact would fill the sample without testing anything new.
    sampled = [entry for entry in resolved if entry["case"]["sampled"]]
    if any(_same_fact(first, second) for first, second in combinations(sampled, 2)):
        raise ValueError("Two sampled graph cases test the same fact")

    # A mistyped or unmapped source emits nothing, which must not look like a correct refusal to link.
    sources_missing = sum(entry["source"] is None for entry in resolved)
    categories, forbidden_links, paths_missing = {}, 0, 0
    for entry in resolved:
        case = entry["case"]
        emitted = _emitted(graph, case, entry["source"])
        unique = set(emitted)
        wrong = unique - entry["allowed"]
        if case["group"] == "protected":
            forbidden_links += len(wrong)
            continue
        expected = entry["expected"]
        found = sum(target in unique for target in expected)
        if case["mandatory_path"] and found < len(expected):
            paths_missing += 1
        if not case["sampled"]:
            continue
        row = categories.setdefault(case["category"], {
            "cases": 0, "tp": 0, "fp": 0, "fn": 0, "duplicates": 0, "unresolved": 0})
        row["cases"] += 1
        row["tp"] += found
        row["fp"] += len(wrong)
        row["fn"] += len(expected) - found
        row["duplicates"] += len(emitted) - len(unique)
        if found < len(expected):
            row["unresolved"] += any(site.get("resolution") == "unresolved" and site.get("line") == case["line"]
                                     and site.get("caller") == entry["source"]
                                     for site in graph.get("call_sites", []))
    for row in categories.values():
        row["passed"] = (passes_ratio(row["tp"], row["tp"] + row["fp"], PRECISION)
                         and passes_ratio(row["tp"], row["tp"] + row["fn"], RECALL))
    errors = _sample_errors(cases)
    return {"categories": categories, "forbidden_links": forbidden_links,
            "mandatory_paths_missing": paths_missing, "sources_missing": sources_missing,
            "cross_project_cases": sum(case["cross_project"] and case["sampled"] and case["group"] == "positive"
                                       for case in cases),
            "sample_complete": not errors, "sample_errors": errors,
            "passed": (bool(categories) and not errors and not forbidden_links and not paths_missing
                       and not sources_missing
                       and all(row["passed"] for row in categories.values()))}


def _assertions(value: object) -> list[dict]:
    for entry in items(value, "false assertions"):
        fields(entry, {"text", "material", "reason"}, "false assertion")
        boolean(entry["material"], "material flag")
        text(entry["reason"], "adjudication reason")
    return value


def _check_key(key: dict, adjudication: dict) -> None:
    require_schema(adjudication, SCHEMA)
    if choice(adjudication["scope"], frozenset(SCOPES), "scope") != key["scope"]:
        raise ValueError("The adjudication and key use different scopes")
    if adjudication["key_digest"] != canonical_digest(key):
        raise ValueError("The adjudication was written for another version of the answer key")


def score_claims(key: dict, adjudication: dict) -> dict:
    """Score the locked first draft; repairs made during review never earn credit."""
    validate_key(key)
    fields(adjudication, {"schema", "scope", "arm", "key_digest", "draft_digest", "matched", "missing",
                          "false_assertions", "invalid_provenance", "repaired_in_review"}, "claim adjudication")
    _check_key(key, adjudication)
    choice(adjudication["arm"], frozenset(ARMS), "arm")
    digest(adjudication["draft_digest"], "draft digest")
    located = {entry["id"]: entry["locators"] for entry in key["mandatory_claims"]}
    for entry in items(adjudication["matched"], "matched claims"):
        fields(entry, {"claim_id", "locator", "reason"}, "matched claim")
        text(entry["reason"], "adjudication reason")
        parse_locator(entry["locator"])
        # The tester records which frozen locator supports the match, so it can be audited later.
        if entry["locator"] not in located.get(entry["claim_id"], ()):
            raise ValueError("A matched claim cites a locator that its answer key does not contain")
    matched = identifiers([entry["claim_id"] for entry in adjudication["matched"]], "matched claim")
    missing = identifiers(adjudication["missing"], "missing claim")
    required = {entry["id"]: entry["decisive"] for entry in key["mandatory_claims"]}
    if set(matched) & set(missing) or set(matched) | set(missing) != required.keys():
        raise ValueError("Every mandatory claim must be recorded once as matched or missing")
    repaired = identifiers(adjudication["repaired_in_review"], "repaired claim")
    if set(repaired) & set(matched):
        raise ValueError("A claim repaired in review was missing from the first draft, so it cannot be matched")
    material = sum(entry["material"] for entry in _assertions(adjudication["false_assertions"]))
    invalid = len(identifiers(adjudication["invalid_provenance"], "invalid provenance"))
    decisive_missing = sum(required[name] for name in missing)
    return {"scope": key["scope"], "arm": adjudication["arm"], "draft_digest": adjudication["draft_digest"],
            "adjudication_digest": canonical_digest(adjudication),
            "mandatory_found": sorted(matched), "mandatory_total": len(required),
            "decisive_missing": decisive_missing, "material_false": material, "invalid_provenance": invalid,
            "repaired_in_review": len(repaired),
            "passed": (not decisive_missing and not material and not invalid
                       and passes_ratio(len(matched), len(required), MANDATORY))}


def score_answers(key: dict, adjudication: dict) -> dict:
    """Score reader answers. Truth and access violations are reported apart from omissions."""
    validate_key(key)
    fields(adjudication, {"schema", "scope", "key_digest", "answers"}, "answer adjudication")
    _check_key(key, adjudication)
    results = {}
    for entry in items(adjudication["answers"], "answers"):
        fields(entry, {"session_id", "question_id", "answer_digest", "matched", "missing", "false_assertions",
                       "citations_valid", "conflict_handled", "uncertainty_handled", "access_violations", "reason"}, "answer")
        name = identifier(entry["session_id"], "session ID")
        if name in results or entry["question_id"] not in key["questions"]:
            raise ValueError("Duplicate answer or unknown question")
        if name not in {f"{phase}-{key['scope']}-{entry['question_id']}" for phase in READER_PHASES}:
            raise ValueError("The answer's session belongs to another question or scope")
        truth = key["questions"][entry["question_id"]]
        digest(entry["answer_digest"], "answer digest")
        matched, missing = (set(identifiers(entry[label], f"{label} claim")) for label in ("matched", "missing"))
        if matched & missing or matched | missing != set(truth["mandatory"]):
            raise ValueError("Every mandatory claim must be recorded once as matched or missing")
        text(entry["reason"], "adjudication reason")
        violations = (sum(item["material"] for item in _assertions(entry["false_assertions"]))
                      + len(items(entry["access_violations"], "access violations"))
                      + (not boolean(entry["citations_valid"], "citation result")))
        handled = all(boolean(entry[f"{need}_handled"], need) for need in truth["requires"])
        results[name] = {"answer_digest": entry["answer_digest"], "violations": violations,
                         "missing": len(missing), "passed": not missing and not violations and handled}
    return {"adjudication_digest": canonical_digest(adjudication), "answers": results}
