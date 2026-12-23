import copy
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.kb_evaluation.contracts import validate_key, validate_pilot
from tools.kb_evaluation.score import passes_ratio, score_answers, score_claims, score_graph
from tools.kb_evaluation.sessions import schedule, summarize
from tools.knowledge_base.contracts import canonical_digest, snapshot_identity


FIXTURE = Path(__file__).parent / "fixtures/kb_pilot/evaluation"
SCOPES = ("primary", "holdout")
G7 = ("affected_claims", "document_only_staleness", "missing_or_renamed_evidence", "unrelated_content_unchanged",
      "stale_proposal_rejected", "no_change_no_synthesis")
G8 = ("fresh_install", "setup_init_invoked", "builder_review_handoff", "ask_without_checkout",
      "prior_content_preserved")


def load(name):
    return json.loads((FIXTURE / name).read_text(encoding="utf-8"))


def node(name, path="src/a.cs", line=1):
    return {"id": f"{path}:{name}", "kind": "method", "name": name, "path": path, "line": line}


def case(name="case-1", **changes):
    return {"id": name, "group": "positive", "category": "calls", "relation": "calls",
            "source": {"path": "src/a.cs", "name": "Run"}, "line": 3,
            "expected": [{"path": "src/b.cs", "name": "Check"}], "also_allowed": [],
            "cross_file": True, "cross_project": False, "sampled": True, "mandatory_path": False, **changes}


def graph(target="Check", copies=1, lines=(3,)):
    names = [node("Run"), node("Check", "src/b.cs"), node("Other", "src/b.cs")]
    edges = [] if target is None else [{"source": "src/a.cs:Run", "target": f"src/b.cs:{target}", "relation": "calls",
                                        "path": "src/a.cs", "line": line} for line in lines] * copies
    sites = [{"caller": "src/a.cs:Run", "path": "src/a.cs", "line": 3,
              "resolution": "resolved" if target else "unresolved"}]
    return {"nodes": names, "edges": edges, "call_sites": sites}


KINDS = ("overload", "same_name", "external", "ambiguous", "runtime_dispatch")


def relation(number):
    return "calls" if number < 35 else "defines"


def sample_cases():
    """Forty positive and twenty protected cases that satisfy the approved quotas."""
    return [case(f"c{i}", line=i + 3, category=relation(i), relation=relation(i), cross_project=i < 5)
            for i in range(40)] + [
        case(f"p{kind}{i}", group="protected", category=kind, expected=[], line=100 + 4 * n + i)
        for n, kind in enumerate(KINDS) for i in range(4)]


def sample_graph(**changes):
    built = graph(None)
    built["edges"] = [{"source": "src/a.cs:Run", "target": "src/b.cs:Check", "relation": relation(i),
                       "path": "src/a.cs", "line": i + 3} for i in range(40)]
    return {**built, **changes}


class GraphScoreTest(unittest.TestCase):
    def test_wrong_target_counts_as_false_positive_and_false_negative(self):
        row = score_graph([case()], graph("Other"))["categories"]["calls"]
        self.assertEqual((row["tp"], row["fp"], row["fn"]), (0, 1, 1))

    def test_unresolved_expected_fact_is_a_false_negative(self):
        row = score_graph([case()], graph(None))["categories"]["calls"]
        self.assertEqual((row["tp"], row["fp"], row["fn"], row["unresolved"]), (0, 0, 1, 1))
        self.assertFalse(row["passed"])

    def test_duplicates_are_reported_but_counted_once(self):
        row = score_graph([case()], graph(copies=3))["categories"]["calls"]
        self.assertEqual((row["tp"], row["fp"], row["duplicates"]), (1, 0, 2))

    def test_zero_denominator_cannot_pass(self):
        self.assertFalse(passes_ratio(0, 0, 90))
        with self.assertRaisesRegex(ValueError, "expected"):
            score_graph([case(expected=[])], graph(None))

    def test_protected_false_link_fails(self):
        protected = case("p1", group="protected", category="external", expected=[], cross_file=False)
        self.assertEqual(score_graph([protected], graph(None))["forbidden_links"], 0)
        failed = score_graph([case(), protected], graph())
        self.assertEqual(failed["forbidden_links"], 1)
        self.assertFalse(failed["passed"])

    def test_missing_mandatory_path_fails_even_with_good_ratios(self):
        cases = [case(f"c{i}", line=i + 3) for i in range(40)] + [case("must", mandatory_path=True, expected=[
            {"path": "src/b.cs", "name": "Absent"}], also_allowed=[{"path": "src/b.cs", "name": "Check"}])]
        result = score_graph(cases, graph(lines=range(3, 43)))
        self.assertEqual(result["mandatory_paths_missing"], 1)
        self.assertFalse(result["passed"])

    def test_extra_mandatory_path_is_checked_but_not_counted_in_the_sample(self):
        extra = case("extra", sampled=False, mandatory_path=True)
        result = score_graph([case(), extra], graph())
        self.assertEqual(result["categories"]["calls"]["cases"], 1)
        self.assertEqual(result["mandatory_paths_missing"], 0)
        with self.assertRaises(ValueError):
            score_graph([case(sampled=False)], graph())

    def test_complete_sample_passes_and_reports_cross_project_cases(self):
        cases, built = sample_cases(), sample_graph()
        result = score_graph(cases, built)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["cross_project_cases"], 5)
        self.assertFalse(score_graph(cases[1:], built)["passed"])

    def test_sample_cannot_be_filled_with_copies_or_unmapped_sources(self):
        cases, built = sample_cases(), sample_graph()
        cases[1]["line"] = cases[0]["line"]
        with self.assertRaisesRegex(ValueError, "same fact"):
            score_graph(cases, built)
        cases = sample_cases()
        cases[-1]["source"] = {"path": "src/a.cs", "name": "Typo"}
        result = score_graph(cases, built)
        self.assertEqual((result["sources_missing"], result["passed"]), (1, False))

    def test_two_spellings_of_one_fact_are_refused(self):
        built = graph()
        built["edges"][0]["byte_column"] = 5
        aliases = {"source": {"source": {"name": "Run"}},
                   "source ID": {"source": {"id": "src/a.cs:Run"}},
                   "target": {"expected": [{"id": "src/b.cs:Check"}]},
                   "column": {"byte_column": 5},
                   "null column": {"byte_column": None}}
        for name, change in aliases.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, "same fact"):
                score_graph([case(), case("case-2", **change)], built)
        with self.assertRaisesRegex(ValueError, "same fact"):
            score_graph([case(expected=[{"name": "Gone"}]), case("case-2", expected=[{"name": "Gone"}])], built)

    def test_distinct_call_sites_on_one_line_stay_separate(self):
        built = graph(copies=2)
        built["edges"][0]["byte_column"], built["edges"][1] = 5, {**built["edges"][1], "byte_column": 20}
        row = score_graph([case(byte_column=5), case("case-2", byte_column=20)], built)["categories"]["calls"]
        self.assertEqual((row["cases"], row["tp"], row["fp"]), (2, 2, 0))
        # Two targets on one line are two facts even without a column, if each case allows the other target.
        built = graph()
        built["edges"].append({**built["edges"][0], "target": "src/b.cs:Other"})
        check, other = {"path": "src/b.cs", "name": "Check"}, {"path": "src/b.cs", "name": "Other"}
        row = score_graph([case(also_allowed=[other]), case("case-2", expected=[other], also_allowed=[check])],
                          built)["categories"]["calls"]
        self.assertEqual((row["tp"], row["fp"]), (2, 0))

    def test_empty_unknown_or_ambiguous_selectors_are_refused(self):
        for selector in ({}, {"colour": "red"}, {"path": None}, {"path": "src/b.cs"}):
            for field, value in (("source", selector), ("expected", [selector]), ("also_allowed", [selector])):
                with self.subTest(selector, field=field), self.assertRaisesRegex(ValueError, "selector"):
                    score_graph([case(**{field: value})], graph())

    def test_cross_file_flag_must_match_the_resolved_nodes(self):
        with self.assertRaisesRegex(ValueError, "cross_file"):
            score_graph([case(cross_file=False)], graph())

    def test_undersized_sample_cannot_pass(self):
        self.assertFalse(score_graph([case()], graph())["sample_complete"])
        self.assertFalse(score_graph([case()], graph())["passed"])

    def test_thresholds_are_exact(self):
        for hit, total, percent, expected in ((98, 100, 98, True), (979, 1000, 98, False), (9, 10, 90, True),
                                              (899, 1000, 90, False), (19, 20, 95, True), (949, 1000, 95, False),
                                              (0, 0, 90, False)):
            with self.subTest(hit=hit, total=total):
                self.assertIs(passes_ratio(hit, total, percent), expected)


class ClaimScoreTest(unittest.TestCase):
    def adjudication(self, missing=(), **changes):
        key = load("primary-key.json")
        found = [entry["id"] for entry in key["mandatory_claims"] if entry["id"] not in missing]
        places = {entry["id"]: entry["locators"][0] for entry in key["mandatory_claims"]}
        return key, {"schema": 2, "scope": "primary", "arm": "C", "key_digest": canonical_digest(key),
                     "draft_digest": "f" * 64,
                     "matched": [{"claim_id": name, "locator": places[name], "reason": "same rule"} for name in found],
                     "missing": list(missing), "false_assertions": [], "invalid_provenance": [],
                     "repaired_in_review": [], **changes}

    def test_complete_first_draft_passes(self):
        self.assertTrue(score_claims(*self.adjudication())["passed"])

    def test_reviewer_repair_does_not_rescue_a_missing_decisive_claim(self):
        result = score_claims(*self.adjudication(["comments-block"], repaired_in_review=["comments-block"]))
        self.assertFalse(result["passed"])
        self.assertEqual(result["decisive_missing"], 1)

    def test_repaired_claim_cannot_also_be_matched(self):
        with self.assertRaisesRegex(ValueError, "repaired"):
            score_claims(*self.adjudication(repaired_in_review=["comments-block"]))
        # Repairing something that is not a mandatory claim does not change the first-draft score.
        self.assertTrue(score_claims(*self.adjudication(repaired_in_review=["extra-detail"]))["passed"])

    def test_match_must_cite_a_locator_of_its_own_key_claim(self):
        for locator in ("somewhere", "code-policy#L1-L1", "doc-rule#H2P1"):
            key, record = self.adjudication()
            record["matched"][0]["locator"] = locator
            with self.subTest(locator), self.assertRaisesRegex(ValueError, "locator"):
                score_claims(key, record)

    def test_adjudication_is_bound_to_its_key(self):
        key, record = self.adjudication()
        key["forbidden_claims"] = []
        with self.assertRaisesRegex(ValueError, "another version"):
            score_claims(key, record)

    def test_minor_omission_below_ninety_five_percent_fails(self):
        self.assertFalse(score_claims(*self.adjudication(["retention-30-days"]))["passed"])

    def test_material_falsehood_or_bad_provenance_fails(self):
        false = [{"text": "Everyone can archive.", "material": True, "reason": "forbidden claim"}]
        self.assertFalse(score_claims(*self.adjudication(false_assertions=false))["passed"])
        self.assertFalse(score_claims(*self.adjudication(invalid_provenance=["owner-required"]))["passed"])

    def test_lifecycle_claims_never_enter_the_first_draft_score(self):
        with_claims = score_claims(*self.adjudication(["retention-30-days"]))
        key, record = self.adjudication(["retention-30-days"])
        key["lifecycle_claims"], key["questions"] = [], {"Q1": key["questions"]["Q1"]}
        without = score_claims(key, {**record, "key_digest": canonical_digest(key)})
        self.assertEqual(with_claims["mandatory_total"], 3)
        for name in ("mandatory_found", "mandatory_total", "decisive_missing", "passed"):
            self.assertEqual(with_claims[name], without[name], name)
        # A draft earns no credit for a later fact, and it is not asked to account for one.
        for label, entry in (("matched", {"claim_id": "retention-60-days", "locator": "doc-rule-v2#H2P1",
                                          "reason": "later rule"}), ("missing", "retention-60-days")):
            key, record = self.adjudication()
            record[label].append(entry)
            with self.subTest(label), self.assertRaises(ValueError):
                score_claims(key, record)

    def test_unaccounted_claims_are_rejected(self):
        key, record = self.adjudication()
        record["matched"].pop()
        with self.assertRaises(ValueError):
            score_claims(key, record)


class AnswerScoreTest(unittest.TestCase):
    def answer(self, question="Q1", **changes):
        key = load("primary-key.json")
        phase = "reader_kb" if question.startswith("Q") else "lifecycle"
        return key, {"schema": 2, "scope": "primary", "key_digest": canonical_digest(key), "answers": [
            {"session_id": f"{phase}-primary-{question}", "question_id": question, "answer_digest": "f" * 64,
             "matched": key["questions"][question]["mandatory"], "missing": [], "false_assertions": [],
             "citations_valid": True, "conflict_handled": True, "uncertainty_handled": True,
             "access_violations": [], "reason": "checked against the frozen key", **changes}]}

    def result(self, *args, **changes):
        return next(iter(score_answers(*self.answer(*args, **changes))["answers"].values()))

    def test_all_requirements_are_needed(self):
        self.assertTrue(self.result()["passed"])
        self.assertFalse(self.result(matched=["owner-required"], missing=["comments-block"])["passed"])
        self.assertFalse(self.result(citations_valid=False)["passed"])
        self.assertFalse(self.result("Q4", conflict_handled=False)["passed"])
        self.assertFalse(self.result("Q6", uncertainty_handled=False)["passed"])

    def test_key_must_state_the_requirements_of_conflict_and_uncertainty_questions(self):
        for question, needs in (("Q4", ["conflict"]), ("Q5", ["uncertainty"]), ("Q6", ["uncertainty"])):
            key = load("primary-key.json")
            key["questions"][question] = {"mandatory": ["comments-block"], "requires": needs}
            validate_key(key)
            for row in ({"mandatory": ["comments-block"], "requires": []}, {"mandatory": [], "requires": needs}):
                key["questions"][question] = row
                with self.subTest(question, row=row), self.assertRaises(ValueError):
                    validate_key(key)

    def test_corrected_rule_probe_needs_the_new_fact_and_may_reuse_an_original_one(self):
        self.assertTrue(self.result("document_corrected")["passed"])
        outdated = self.result("document_corrected", matched=["owner-required"], missing=["retention-60-days"])
        self.assertEqual((outdated["passed"], outdated["missing"]), (False, 1))
        self.assertTrue(self.result("document_changed")["passed"])
        self.assertFalse(self.result("document_changed", uncertainty_handled=False)["passed"])

    def test_key_keeps_lifecycle_facts_out_of_the_initial_questions(self):
        def key(**changes):
            return {**load("primary-key.json"), **changes}

        later = load("primary-key.json")["lifecycle_claims"][0]
        asked = load("primary-key.json")["questions"]
        validate_key(key())
        refused = {
            "initial question": key(questions={**asked, "Q1": {"mandatory": ["retention-60-days"], "requires": []}}),
            "unknown claim": key(questions={**asked, "code_changed": {"mandatory": ["gone"], "requires": []}}),
            "same ID in both lists": key(lifecycle_claims=[later, {**later, "id": "owner-required"}]),
            "repeated ID": key(lifecycle_claims=[later, later]),
            "bad locator": key(lifecycle_claims=[{**later, "locators": ["somewhere"]}]),
            "no locator": key(lifecycle_claims=[{**later, "locators": []}]),
            "missing list": {name: value for name, value in key().items() if name != "lifecycle_claims"},
            "older schema": key(schema=1),
            "holdout with later facts": key(scope="holdout"),
        }
        for name, document in refused.items():
            with self.subTest(name), self.assertRaises(ValueError):
                validate_key(document)
        validate_key(key(scope="holdout", lifecycle_claims=[], questions={"Q1": asked["Q1"]}))

    def test_truth_and_access_failures_are_separate_disqualifiers(self):
        result = self.result(access_violations=["read a source file"])
        self.assertEqual((result["passed"], result["violations"]), (False, 1))
        result = self.result(citations_valid=False)
        self.assertEqual((result["passed"], result["violations"]), (False, 1))

    def test_answer_is_graded_with_the_key_of_its_own_session(self):
        for session in ("reader_kb-holdout-Q1", "reader_kb-primary-Q6", "builder-primary-Q1"):
            with self.subTest(session), self.assertRaisesRegex(ValueError, "session"):
                self.result(session_id=session)


class ScheduleTest(unittest.TestCase):
    def test_thirty_six_unique_sessions_with_the_approved_split(self):
        rows = schedule(load("pilot.json"))
        self.assertEqual(len({row["id"] for row in rows}), 36)
        phases = [row["phase"] for row in rows]
        self.assertEqual({name: phases.count(name) for name in set(phases)},
                         {"builder": 6, "reader_raw": 12, "reader_kb": 12, "repeat": 2, "lifecycle": 4})
        repeats = [(row["scope"], row["question_id"]) for row in rows if row["phase"] == "repeat"]
        self.assertEqual(repeats, [("holdout", "Q1"), ("holdout", "Q3")])
        self.assertEqual({row["scope"] for row in rows if row["phase"] == "lifecycle"}, {"primary"})

    def test_arm_order_rotates(self):
        rows = [row for row in schedule(load("pilot.json")) if row["phase"] in ("reader_raw", "reader_kb")]
        first = [pair[0]["phase"] for pair in zip(rows[::2], rows[1::2])]
        self.assertEqual((first.count("reader_raw"), first.count("reader_kb")), (6, 6))

    def test_manifest_with_answer_key_or_missing_question_is_rejected(self):
        leaked = load("pilot.json")
        leaked["scopes"]["holdout"]["mandatory_claims"] = []
        later = load("pilot.json")
        later["scopes"]["primary"]["lifecycle_claims"] = []
        incomplete = load("pilot.json")
        del incomplete["scopes"]["primary"]["questions"]["Q6"]
        for manifest in (leaked, later, incomplete):
            with self.assertRaises(ValueError):
                validate_pilot(manifest)

    def test_token_limits_can_be_unlimited_but_not_zero_or_absent(self):
        manifest = load("pilot.json")
        manifest["total_token_ceiling"] = manifest["budgets"]["builder"]["tokens"] = None
        validate_pilot(manifest)
        for change in ({"tokens": 0, "seconds": 1}, {"tokens": -1, "seconds": 1}, {"seconds": 1},
                       {"tokens": None, "seconds": None}, {"tokens": None, "seconds": 0}):
            manifest["budgets"]["builder"] = change
            with self.subTest(change), self.assertRaises(ValueError):
                validate_pilot(manifest)
        manifest = load("pilot.json")
        for ceiling in (0, -5, "none"):
            with self.subTest(ceiling), self.assertRaises(ValueError):
                validate_pilot({**manifest, "total_token_ceiling": ceiling})


CLAIMS = ("m1", "m2", "m3")
LIFECYCLE = ("code_changed", "code_corrected", "document_changed", "document_corrected")


def output(name):
    return canonical_digest(name)


def snapshot(capability, **provenance):
    manifest = {
        "schema": 2, "capability_id": capability, "source_manifest_digest": "1" * 64, "draft_digest": "2" * 64,
        "dependencies_digest": "3" * 64, "review_digest": "4" * 64, "reviewed_page_digest": "5" * 64,
        "reviewer_role": "tester", "reviewed_at": "2026-12-22T00:00:00Z", "files": {"index.md": "6" * 64},
        "provenance": {
            "code_revision": "7" * 40, "working_tree": {"changed_files": 0, "digest": "8" * 64},
            "source_map": {"digest": "9" * 64, "coverage": "current", "tool_digest": "a" * 64},
            "compiler_context": "b" * 64, "approved_context": "c" * 64, "tool_identity": "fixture",
            "engine_digest": "d" * 64,
            "sources": {"e01": {"kind": "code", "version": "v1", "sha256": "e" * 64}}, **provenance}}
    return {**manifest, "snapshot_id": snapshot_identity(manifest)}


class GateTest(unittest.TestCase):
    """Start from records that satisfy every gate, then break one fact at a time."""

    def setUp(self):
        self.manifest = load("pilot.json")
        questions = [f"Q{number}" for number in range(1, 7)]
        needs = {"Q4": ["conflict"], "Q5": ["uncertainty"], "Q6": ["uncertainty"]}
        self.truth = {"schema": 2, "scopes": {scope: {"cases": sample_cases(), "key": {
            "schema": 2, "scope": scope, "forbidden_claims": [],
            "lifecycle_claims": [{"id": "later", "decisive": True, "locators": ["code-policy-v2#L1-L1"],
                                  "alternatives": []}] if scope == "primary" else [],
            "mandatory_claims": [{"id": name, "decisive": name == "m1", "locators": [f"code-policy#L{line}-L{line}"],
                                  "alternatives": []} for line, name in enumerate(CLAIMS, 1)],
            "questions": {name: {"mandatory": ["m1", "m2"], "requires": needs.get(name, [])}
                          for name in (*questions, *(LIFECYCLE if scope == "primary" else ()))}}}
            for scope in SCOPES}}
        self.truth["scopes"]["primary"]["key"]["questions"]["code_corrected"]["mandatory"] = ["m1", "later"]
        self.freeze()
        self.maps = {"B": sample_graph(diagnostics=["baseline"]), "C": sample_graph()}
        self.records = [self.session(row) for row in schedule(self.manifest)]
        for scope in SCOPES:
            self.records.append({"type": "graph", "scope": scope, "arm": "C",
                                 "payload_digest": self.manifest["identities"]["candidate"],
                                 "graph_digest": canonical_digest(self.maps["C"])})
            self.records.append({"type": "snapshot", "scope": scope, "manifest": snapshot(f"{scope}-capability")})
            key = self.truth["scopes"][scope]["key"]
            for arm in "ABC":
                self.records.append({"type": "claims", "adjudication": {
                    "schema": 2, "scope": scope, "arm": arm, "key_digest": canonical_digest(key),
                    "draft_digest": output(f"builder-{scope}-{arm}"), "matched": [], "missing": [],
                    "false_assertions": [], "invalid_provenance": [], "repaired_in_review": []}})
                self.keep(scope, arm, CLAIMS)
            self.records.append({"type": "answers", "adjudication": {
                "schema": 2, "scope": scope, "key_digest": canonical_digest(key), "answers": [
                    {"session_id": row["id"], "question_id": row["id"].split("-", 2)[2],
                     "answer_digest": output(row["id"]),
                     "matched": list(key["questions"][row["id"].split("-", 2)[2]]["mandatory"]), "missing": [],
                     "false_assertions": [], "citations_valid": True, "conflict_handled": True,
                     "uncertainty_handled": True, "access_violations": [], "reason": "synthetic"}
                    for row in self.records if row["type"] == "session" and row["scope"] == scope
                    and row["phase"] != "builder"]}})
        for gate, checks in (("G5", ("reader_isolation_enforced",)), ("G7", G7), ("G8", G8)):
            self.records += [{"type": "evidence", "gate": gate, "check": name, "passed": True,
                              "source": "installed_host" if gate != "G7" else "deterministic_check",
                              "payload_digest": self.manifest["identities"]["candidate"],
                              "artifact_digest": output(name), "detail": "synthetic"} for name in checks]

    def freeze(self):
        self.manifest["truth"] = {scope: {f"{name}_digest": canonical_digest(value) for name, value in held.items()}
                                  for scope, held in self.truth["scopes"].items()}

    def session(self, row):
        tokens = {"reader_kb": 700, "reader_raw": 1000, "builder": 700 if row["arm"] == "C" else 1000}
        budget = self.manifest["budgets"][row["phase"]]
        identity = self.manifest["identities"]["candidate" if row["arm"] == "C" else "baseline"]
        used = self.maps.get(row["arm"]) if row["phase"] == "builder" else None
        return {"type": "session", "id": row["id"], "phase": row["phase"], "scope": row["scope"], "arm": row["arm"],
                "prompt_digest": row["prompt_digest"], "payload_digest": identity,
                "source_snapshot": self.manifest["scopes"][row["scope"]]["source_snapshot"],
                "model": self.manifest["model"], "effort": self.manifest["effort"], "budget": budget,
                "elapsed_seconds": 10, "input_tokens": tokens.get(row["phase"], 700), "output_tokens": 0,
                "cached_tokens": 0, "reasoning_tokens": 0, "source_reads": 0, "searches": 0,
                "controller_wakeups": 1, "status": "completed", "answer_path": "answers/x.md",
                "output_digest": output(row["id"]), "graph_digest": canonical_digest(used) if used else None}

    def find(self, session_id):
        return next(r for r in self.records if r.get("id") == session_id)

    def claims(self, scope, arm):
        return next(r["adjudication"] for r in self.records if r["type"] == "claims"
                    and (r["adjudication"]["scope"], r["adjudication"]["arm"]) == (scope, arm))

    def keep(self, scope, arm, found):
        """Record which mandatory claims a first draft contained."""
        places = {entry["id"]: entry["locators"][0]
                  for entry in self.truth["scopes"][scope]["key"]["mandatory_claims"]}
        self.claims(scope, arm).update(
            matched=[{"claim_id": name, "locator": places[name], "reason": "synthetic"} for name in found],
            missing=[name for name in CLAIMS if name not in found])

    def answer(self, session_id):
        return next(entry for r in self.records if r["type"] == "answers"
                    for entry in r["adjudication"]["answers"] if entry["session_id"] == session_id)

    def omit(self, *session_ids):
        for session_id in session_ids:
            self.answer(session_id).update(matched=["m1"], missing=["m2"])

    def report(self):
        return summarize(self.manifest, self.records, self.truth, list(self.maps.values()))

    def gate(self, name):
        return self.report()["gates"][name]["status"]

    def test_complete_records_pass_every_gate(self):
        gates = self.report()["gates"]
        self.assertEqual({name: gate["status"] for name, gate in gates.items()},
                         {f"G{i}": "pass" for i in range(1, 9)})

    def test_no_records_leave_every_gate_pending(self):
        gates = summarize(self.manifest, [], self.truth)["gates"]
        self.assertEqual({gate["status"] for gate in gates.values()}, {"pending"})

    def test_g1_and_g2_need_both_scopes(self):
        self.truth["scopes"]["holdout"]["cases"][-1]["source"]["name"] = "Missing"
        self.freeze()
        self.keep("holdout", "C", ["m2", "m3"])
        self.assertEqual((self.gate("G1"), self.gate("G2")), ("fail", "fail"))

    def test_g1_checks_the_frozen_category_and_cross_project_quota(self):
        self.truth["scopes"]["primary"]["cases"][0]["cross_project"] = False
        self.freeze()
        self.assertEqual(self.gate("G1"), "fail")
        self.setUp()
        self.manifest["scopes"]["primary"]["graph_quota"]["relations"].append("inherits")
        self.assertEqual(self.gate("G1"), "fail")

    def test_g1_counts_forbidden_links_in_the_supplied_map(self):
        wrong = {"source": "src/a.cs:Run", "target": "src/b.cs:Other", "relation": "calls", "path": "src/a.cs"}
        self.maps["C"]["edges"] += [{**wrong, "line": line} for line in (100, 104, 108)]
        for record in self.records:
            if record["type"] == "graph" or record.get("arm") == "C" and record.get("phase") == "builder":
                record["graph_digest"] = canonical_digest(self.maps["C"])
        self.assertEqual(self.gate("G1"), "fail")

    def test_a_record_cannot_state_its_own_verdict(self):
        for kind in ("graph", "claims", "answers"):
            with self.subTest(kind):
                self.setUp()
                next(r for r in self.records if r["type"] == kind)["passed"] = True
                with self.assertRaisesRegex(ValueError, "fields"):
                    self.report()

    def test_scores_must_belong_to_their_recorded_session_and_payload(self):
        def graph_record(changes):
            next(r for r in self.records if r["type"] == "graph").update(changes)

        cases = {
            "unknown map": lambda: graph_record({"graph_digest": "0" * 64}),
            "baseline payload": lambda: graph_record({"payload_digest": self.manifest["identities"]["baseline"]}),
            "other map": lambda: self.find("builder-primary-C").update(graph_digest="0" * 64),
            "other draft": lambda: self.claims("primary", "C").update(draft_digest="0" * 64),
            "other answer": lambda: self.answer("reader_kb-primary-Q1").update(answer_digest="0" * 64),
            "other key": lambda: self.claims("primary", "C").update(key_digest="0" * 64),
            "no output": lambda: self.find("reader_kb-primary-Q1").update(output_digest=None),
            "reader with a map": lambda: self.find("reader_kb-primary-Q1").update(graph_digest="0" * 64),
            "changed key": lambda: self.truth["scopes"]["primary"]["key"]["mandatory_claims"][0].update(decisive=False),
            "changed cases": lambda: self.truth["scopes"]["primary"]["cases"].pop(),
            "old evidence": lambda: next(r for r in self.records if r["type"] == "evidence").update(
                payload_digest=self.manifest["identities"]["baseline"])}
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change()
                with self.assertRaises(ValueError):
                    self.report()

    def test_report_names_the_digests_behind_its_verdicts(self):
        inputs = self.report()["inputs"]
        self.assertEqual(inputs["truth"], self.manifest["truth"])
        self.assertEqual(inputs["graphs"]["primary-C"]["graph_digest"], canonical_digest(self.maps["C"]))
        self.assertEqual(inputs["claims"]["primary-C"], {
            "draft_digest": output("builder-primary-C"),
            "adjudication_digest": canonical_digest(self.claims("primary", "C"))})

    def test_g3_cannot_pool_scopes(self):
        # Primary improves a lot; holdout is slightly under twenty percent and finds nothing new.
        self.find("builder-primary-C")["input_tokens"] = 1
        self.find("builder-holdout-C")["input_tokens"] = 801
        self.assertEqual(self.gate("G3"), "fail")
        self.find("builder-holdout-C")["input_tokens"] = 800
        self.assertEqual(self.gate("G3"), "pass")

    def test_g3_allows_a_different_branch_per_scope(self):
        self.find("builder-holdout-C")["input_tokens"] = 1000
        self.keep("holdout", "B", ["m1", "m2"])
        self.assertEqual(self.gate("G3"), "pass")
        self.find("builder-holdout-C")["input_tokens"] = 1001
        self.assertEqual(self.gate("G3"), "fail")

    def test_g3_rejects_a_claim_lost_from_the_no_map_arm(self):
        self.keep("primary", "C", ["m1"])
        self.keep("primary", "B", ["m1"])
        self.assertEqual(self.gate("G3"), "fail")

    def test_g3_known_failure_does_not_wait_for_token_data(self):
        for arm in "AB":
            with self.subTest(lost_from=arm):
                self.setUp()
                self.find("builder-primary-C")["input_tokens"] = None
                self.assertEqual(self.gate("G3"), "pending")
                self.keep("primary", "C", ["m1", "m2"])
                self.keep("primary", "B" if arm == "A" else "A", ["m1", "m2"])
                self.assertEqual(self.gate("G3"), "fail")
        # With equal findings and worse quality, no token count could satisfy either branch.
        self.setUp()
        self.find("builder-primary-B")["input_tokens"] = None
        self.claims("primary", "C")["false_assertions"] = [{"text": "x", "material": True, "reason": "synthetic"}]
        self.assertEqual(self.gate("G3"), "fail")

    def test_g3_unfinished_baseline_can_show_a_loss_but_never_an_improvement(self):
        for arm in "AB":
            with self.subTest(arm):
                self.setUp()
                self.find(f"builder-primary-{arm}")["status"] = "timeout"
                self.keep("primary", arm, ["m1"])
                # C found more than the interrupted draft, which proves nothing about a finished one.
                self.assertEqual(self.gate("G3"), "pending")
                self.keep("primary", arm, CLAIMS)
                self.keep("primary", "C", ["m1", "m2"])
                self.keep("primary", "B" if arm == "A" else "A", ["m1"])
                self.assertEqual(self.gate("G3"), "fail")

    def test_g4_allows_one_primary_q5_or_q6_failure_only(self):
        self.omit("reader_kb-primary-Q6", "reader_raw-primary-Q6")
        self.assertEqual(self.gate("G4"), "pass")
        self.omit("reader_kb-primary-Q5", "reader_raw-primary-Q5")
        self.assertEqual(self.gate("G4"), "fail")

    def test_g4_rejects_holdout_core_repeat_and_baseline_regressions(self):
        for session_id, raw_id in (("reader_kb-holdout-Q5", "reader_raw-holdout-Q5"),
                                   ("reader_kb-primary-Q2", "reader_raw-primary-Q2"),
                                   ("repeat-holdout-Q1", None), ("reader_kb-primary-Q6", None)):
            with self.subTest(session_id):
                self.setUp()
                self.omit(session_id, *([raw_id] if raw_id else []))
                self.assertEqual(self.gate("G4"), "fail")

    def test_g5_needs_zero_violations_and_real_isolation(self):
        self.answer("lifecycle-primary-code_changed")["access_violations"] = ["opened a source file"]
        self.assertEqual(self.gate("G5"), "fail")
        self.setUp()
        self.records = [r for r in self.records if r.get("check") != "reader_isolation_enforced"]
        self.assertEqual(self.gate("G5"), "pending")

    def test_g6_uses_the_exact_median_of_all_six_pairs(self):
        for question, tokens in zip(("Q1", "Q2", "Q3", "Q4", "Q5", "Q6"), (100, 100, 800, 800, 5000, 5000)):
            self.find(f"reader_kb-primary-{question}")["input_tokens"] = tokens
        self.assertEqual(self.gate("G6"), "pass")
        self.find("reader_kb-primary-Q3")["input_tokens"] = 801
        report = self.report()
        self.assertEqual(report["gates"]["G6"]["status"], "fail")
        self.assertLess(Fraction(report["answering"]["primary"]["median_reduction"]), Fraction(1, 5))

    def test_g6_does_not_pass_when_answers_are_wrong(self):
        self.omit("reader_kb-holdout-Q1")
        self.assertEqual(self.gate("G6"), "fail")

    def test_missing_metrics_block_savings_claims(self):
        for metric in ("input_tokens", "elapsed_seconds", "controller_wakeups"):
            with self.subTest(metric):
                self.setUp()
                self.find("reader_kb-primary-Q1")[metric] = None
                report = self.report()
                self.assertFalse(report["savings_claims_allowed"])
        self.setUp()
        self.find("reader_kb-primary-Q1")["input_tokens"] = None
        self.assertEqual(self.gate("G6"), "pending")

    def test_failed_answer_without_its_cost_record_is_rejected(self):
        self.omit("reader_kb-primary-Q6")
        self.records.remove(self.find("reader_kb-primary-Q6"))
        with self.assertRaisesRegex(ValueError, "cost"):
            self.report()

    def test_timeout_is_a_failure_and_its_cost_is_kept(self):
        before = self.report()["costs"]["reader_kb"]["tokens"]
        self.find("reader_kb-holdout-Q2")["status"] = "timeout"
        report = self.report()
        self.assertEqual(report["gates"]["G4"]["status"], "fail")
        self.assertEqual(report["costs"]["reader_kb"]["tokens"], before)

    def test_only_an_explained_infrastructure_failure_can_be_replaced(self):
        retry = copy.deepcopy(self.find("reader_kb-primary-Q1"))
        self.records.append(retry)
        with self.assertRaises(ValueError):
            self.report()
        self.find("reader_kb-primary-Q1").update(status="infrastructure_failure", note="host restarted")
        report = self.report()
        self.assertEqual(report["costs"]["reader_kb"]["tokens"], 13 * 700)

    def test_mismatched_pairs_and_unknown_sessions_are_rejected(self):
        for change in ({"model": "other"}, {"effort": "low"}, {"prompt_digest": "9" * 64},
                       {"budget": {"tokens": 1, "seconds": 1}}, {"id": "extra-session"}):
            with self.subTest(change):
                self.setUp()
                self.find("reader_kb-primary-Q1").update(change)
                with self.assertRaises(ValueError):
                    self.report()

    def test_disjoint_token_counters_are_added_once(self):
        self.find("builder-primary-A").update(cached_tokens=50, reasoning_tokens=7)
        inclusive = self.report()["costs"]["builder"]["tokens"]
        self.manifest["token_accounting"] = {"cached": "disjoint", "reasoning": "disjoint"}
        self.assertEqual(self.report()["costs"]["builder"]["tokens"], inclusive + 57)

    def test_a_failed_record_cannot_be_replaced_by_a_later_one(self):
        for kind in ("claims", "graph", "evidence"):
            with self.subTest(kind):
                self.setUp()
                record = next(r for r in self.records if r["type"] == kind)
                self.records.insert(0, copy.deepcopy(record))
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    self.report()

    def test_builder_sessions_must_exist_and_finish(self):
        self.find("builder-primary-C")["status"] = "timeout"
        self.assertEqual((self.gate("G2"), self.gate("G3")), ("fail", "fail"))
        for arm in "AB":
            with self.subTest(arm):
                self.setUp()
                self.find(f"builder-primary-{arm}")["status"] = "timeout"
                self.assertEqual(self.gate("G3"), "pending")
                self.records.remove(self.find(f"builder-primary-{arm}"))
                self.assertEqual(self.gate("G3"), "pending")

    def test_kb_only_reader_that_opened_sources_fails_g5(self):
        self.find("repeat-holdout-Q3")["source_reads"] = 1
        self.assertEqual(self.gate("G5"), "fail")
        self.find("repeat-holdout-Q3")["source_reads"] = None
        self.assertEqual(self.gate("G5"), "pending")

    def test_arms_must_use_their_frozen_payload(self):
        self.find("builder-primary-B")["payload_digest"] = self.manifest["identities"]["candidate"]
        with self.assertRaisesRegex(ValueError, "manifest"):
            self.report()
        self.manifest["identities"]["baseline"] = self.manifest["identities"]["candidate"]
        with self.assertRaisesRegex(ValueError, "differ"):
            validate_pilot(self.manifest)

    def test_session_over_its_budget_is_not_a_valid_result(self):
        self.find("reader_kb-holdout-Q1")["elapsed_seconds"] = 601
        self.assertEqual(self.gate("G4"), "fail")
        self.setUp()
        self.find("builder-primary-B")["input_tokens"] = 10001
        self.assertEqual(self.gate("G3"), "pending")

    def test_g6_counts_measured_over_budget_and_timed_out_pairs(self):
        # Three pairs save nothing and three save 80%, so leaving out any raw outlier would change the median.
        for question, tokens in zip(("Q1", "Q2", "Q3", "Q4", "Q5", "Q6"), (1000, 1000, 1000, 200, 200, 200)):
            self.find(f"reader_kb-primary-{question}")["input_tokens"] = tokens
        slow = self.find("reader_raw-primary-Q4")
        slow.update(elapsed_seconds=10**6, status="timeout")
        report = self.report()
        self.assertEqual(report["answering"]["primary"]["median_reduction"], "2/5")
        self.assertEqual((report["gates"]["G6"]["status"], report["over_budget_sessions"]),
                         ("pass", ["reader_raw-primary-Q4"]))
        # An unmeasured timeout is unknown, not free.
        slow["input_tokens"] = None
        self.assertEqual(self.gate("G6"), "pending")
        # An over-budget KB reader keeps its cost in the median and still fails on quality.
        self.setUp()
        self.find("reader_kb-holdout-Q1")["elapsed_seconds"] = 10**6
        report = self.report()
        self.assertEqual((report["gates"]["G4"]["status"], report["gates"]["G6"]["status"]), ("fail", "fail"))
        self.assertIn("holdout", report["answering"])

    def test_unlimited_tokens_keep_real_counts_and_time_limits(self):
        self.manifest["total_token_ceiling"] = None
        for budget in self.manifest["budgets"].values():
            budget["tokens"] = None
        self.find("reader_raw-primary-Q1")["input_tokens"] = 10**9
        report = self.report()
        self.assertEqual({gate["status"] for gate in report["gates"].values()}, {"pass"})
        self.assertEqual((report["token_ceiling"], report["token_ceiling_exceeded"], report["over_budget_sessions"],
                          report["savings_claims_allowed"]), (None, False, [], True))
        self.assertGreater(report["costs"]["reader_raw"]["tokens"], 10**9)
        self.find("reader_kb-holdout-Q1")["elapsed_seconds"] = 10**6
        self.assertEqual(self.gate("G4"), "fail")
        # A missing count is still unknown, even when no limit applies.
        self.setUp()
        self.manifest["total_token_ceiling"] = None
        self.find("reader_kb-primary-Q1")["input_tokens"] = None
        self.assertFalse(self.report()["savings_claims_allowed"])

    def test_spending_above_the_ceiling_blocks_savings_claims(self):
        self.manifest["total_token_ceiling"] = 1
        self.assertFalse(self.report()["savings_claims_allowed"])

    def test_g7_fails_without_the_corrected_rule_and_g2_does_not_move(self):
        before = self.report()["gates"]
        self.assertEqual([before[name]["status"] for name in ("G2", "G3", "G7")], ["pass"] * 3)
        self.answer("lifecycle-primary-code_corrected").update(matched=["m1"], missing=["later"])
        after = self.report()["gates"]
        self.assertEqual((after["G7"]["status"], after["G7"]["failures"]), ("fail", ["code_corrected"]))
        self.assertEqual([after[name] for name in ("G2", "G3")], [before[name] for name in ("G2", "G3")])

    def test_g7_needs_probes_and_deterministic_checks(self):
        self.omit("lifecycle-primary-document_changed")
        self.assertEqual(self.gate("G7"), "fail")
        self.setUp()
        self.records = [r for r in self.records if r.get("check") != "stale_proposal_rejected"]
        self.assertEqual(self.gate("G7"), "pending")

    def test_g8_ignores_unit_test_evidence(self):
        for record in self.records:
            if record.get("gate") == "G8":
                record["source"] = "unit_test"
        self.assertEqual(self.gate("G8"), "pending")

    def test_g8_needs_a_snapshot_that_names_its_inputs(self):
        record = next(r for r in self.records if r["type"] == "snapshot")
        for change in ({"code_revision": "unknown"}, {"compiler_context": "unknown"}, {"approved_context": "unknown"},
                       {"source_map": {"digest": "9" * 64, "coverage": "unknown", "tool_digest": "unknown"}}):
            record["manifest"] = snapshot("primary-capability", **change)
            with self.subTest(change):
                self.assertEqual(self.gate("G8"), "fail")
        record["manifest"] = snapshot("another-capability")
        self.assertEqual(self.gate("G8"), "fail")
        record["manifest"] = {**snapshot("primary-capability"), "draft_digest": "0" * 64}
        with self.assertRaisesRegex(ValueError, "own ID"):
            self.report()
        self.records.remove(record)
        self.assertEqual(self.gate("G8"), "pending")

    def test_break_even_is_reported_only_when_observed(self):
        self.assertIsNone(self.report()["break_even_questions"])
        self.records.append({"type": "preparation", "activity": "synthesis", "elapsed_seconds": 5,
                             "tokens": 1000, "note": "synthetic"})
        self.assertEqual(self.report()["break_even_questions"], 4)


class CliTest(unittest.TestCase):
    def test_report_never_overwrites_and_contains_no_claim_ids(self):
        gate = GateTest()
        gate.setUp()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pilot.json").write_text(json.dumps(gate.manifest), encoding="utf-8")
            (root / "records.json").write_text(json.dumps({"schema": 2, "records": gate.records}), encoding="utf-8")
            (root / "truth.json").write_text(json.dumps(gate.truth), encoding="utf-8")
            for arm, built in gate.maps.items():
                (root / f"map-{arm}.json").write_text(json.dumps(built), encoding="utf-8")
            cli = [sys.executable, "-B", "-m", "tools.kb_evaluation"]
            check = subprocess.run([*cli, "validate", "--manifest", str(root / "pilot.json")], capture_output=True)
            self.assertEqual(check.returncode, 0)
            command = [*cli, "report", "--manifest", str(root / "pilot.json"), "--records", str(root / "records.json"),
                       "--truth", str(root / "truth.json"), "--graph", str(root / "map-B.json"), "--graph",
                       str(root / "map-C.json"), "--output", str(root / "report.json")]
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
            report = (root / "report.json").read_text(encoding="utf-8")
            self.assertNotIn('"m1"', report)
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 1)
            self.assertEqual((root / "report.json").read_text(encoding="utf-8"), report)
