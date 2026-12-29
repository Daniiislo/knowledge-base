"""A person must see exactly what needs a decision, and nothing that is only waiting to be read."""

import contextlib
import copy
import io
import json
import re
import subprocess
import unittest

import test_kb_repository_build as builds
from kb_test_support import claim, investigation_for, review_for
from tools.knowledge_base.__main__ import main
from tools.knowledge_base.build.repository import points_for_person, publish_ready, refresh_review_page
from tools.knowledge_base.contracts import canonical_digest, read_json, validate
from tools.knowledge_base.read.points import _side, disputed_rules, rejection_reasons


ARCHIVE, SHARE = builds.ARCHIVE, builds.SHARE


class PointsTest(builds.BuildCase):
    def setUp(self):
        super().setUp()
        # Both areas cite the same paragraph and the same code line.
        self.plan["capabilities"][1]["documents"] = ["rules.md", "guide.txt"]
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8").rstrip("\n") + "\n// An old remark.\n", encoding="utf-8", newline="\n")
        self.comment = len(policy.read_text(encoding="utf-8").splitlines())

    def build(self, name, claims, gaps=(), rejected=(), reasons=None):
        catalog = self.catalog_of(name)
        draft = {"schema": 1, "capability_id": name, "source_manifest_digest": canonical_digest(catalog),
                 "claims": claims, "gaps": list(gaps), "question_coverage": [
                     {"question_id": "main", "status": "partial" if gaps or any(row["conflicts_with"] for row in claims)
                      or rejected else "verified",
                      "claim_ids": [row["id"] for row in claims], "gap_ids": [gap["id"] for gap in gaps]}]}
        self.put(name, "missing-1.json", [])
        for number in (1, 2, 3) if rejected else (1, 2):
            self.put(name, f"draft-{number}.json", draft)
            self.put(name, f"investigation-{number}.json", investigation_for(draft, catalog))
        coverage = [{**draft["question_coverage"][0],
                     "claim_ids": [row["id"] for row in claims if row["id"] not in rejected]}]
        self.put(name, f"review-{number}.json", review_for(draft, rejected=rejected, coverage=coverage))
        if reasons is not None:
            self.put(name, f"review-notes-{number}.json", reasons)

    def conflict(self, name, prefix=""):
        rule, policy = self.source(name, "rules"), self.source(name, "Policy")
        return [claim(f"{prefix}code-says", "observed_implementation", "blocker", [f"{policy}#L16-L16"], [f"{prefix}rule-says"]),
                claim(f"{prefix}rule-says", "intended_policy", "exception", [f"{rule}#H3P1"], [f"{prefix}code-says"])]

    def publish(self):
        self.assertEqual({row["status"] for row in publish_ready(self.plan, self.work, self.kb)}, {"published"})

    def every_kind(self):
        self.start()
        action = self.source(ARCHIVE, "Action")
        policy = self.source(ARCHIVE, "Policy")
        self.build(ARCHIVE, [
            *self.conflict(ARCHIVE),
            claim("comment-says", "observed_implementation", "description", [f"{action}#L12-L12"], ["code-does"]),
            claim("code-does", "observed_implementation", "outcome", [f"{action}#L13-L13"], ["comment-says"]),
            # The document agrees with the code, and only the comment differs from both.
            claim("old-comment", "observed_implementation", "description", [f"{policy}#L{self.comment}-L{self.comment}"],
                  ["limit-in-code", "limit-in-rules"]),
            claim("limit-in-code", "observed_implementation", "blocker", [f"{policy}#L17-L17"], ["old-comment"]),
            claim("limit-in-rules", "intended_policy", "blocker", [f"{self.source(ARCHIVE, 'rules')}#H2P1"], ["old-comment"]),
            claim("plain", "observed_implementation", "prerequisite", [f"{policy}#L17-L17"]),
            claim("unclear", "observed_implementation", "blocker", [f"{policy}#L18-L18"], text="Two readings.")],
            [{"id": "period", "text": "How long is it kept?", "settled_by": "person"},
             {"id": "driver", "text": "Does the driver retry?", "settled_by": "library_or_runtime"},
             {"id": "closed", "text": "A closed file decides this.", "settled_by": "outside_scope"},
             {"id": "old", "text": "Written by an older version."}],
            rejected=["unclear"], reasons=[{"claim_id": "unclear", "reason": "The branch means the opposite."}])
        # The other area cites another code line for the same paragraph of the document.
        elsewhere = self.conflict(SHARE, "other-")
        elsewhere[0]["locator_refs"] = [f"{self.source(SHARE, 'Policy')}#L18-L18"]
        self.build(SHARE, elsewhere, [{"id": "same", "text": "how long is it  kept?", "settled_by": "person"}])
        self.publish()

    def test_exactly_the_points_for_a_person_are_listed_once(self):
        self.every_kind()
        result = points_for_person(self.work, self.kb)
        self.assertEqual([(row["number"], row["kind"], row["areas"]) for row in result["points"]],
                         [(1, "conflict", [ARCHIVE, SHARE]), (2, "question", [ARCHIVE, SHARE]), (3, "disputed", [ARCHIVE])])
        conflict, _, disputed = result["points"]
        self.assertEqual({row["side"] for row in conflict["statements"]}, {"document", "code"})
        self.assertEqual((len(conflict["statements"]), len(conflict["questions"])), (4, 2))
        self.assertEqual((disputed["text"], disputed["reason"]), ("Two readings.", "The branch means the opposite."))
        self.assertEqual([{row["claim_id"]: row["side"] for row in finding["statements"]} for finding in result["code_findings"]],
                         [{"comment-says": "code", "code-does": "code"},
                          {"old-comment": "comment", "limit-in-code": "code", "limit-in-rules": "document"}])
        self.assertEqual({row["settled_by"] for row in result["other_gaps"]},
                         {"library_or_runtime", "outside_scope", None})
        self.assertNotIn("Synthetic statement for plain.", json.dumps(result))

    def test_command_and_page_show_the_same_numbers(self):
        self.every_kind()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = main(["list-points", "--work", str(self.work), "--kb-root", str(self.kb)])
        listed = json.loads(printed.getvalue())
        self.assertEqual((code, listed["other_gaps"]), (0, {"library_or_runtime": 1, "not_recorded": 1, "outside_scope": 1}))
        page = refresh_review_page(self.work, self.kb)
        self.assertEqual(page["points"], 3)
        with open(page["path"], encoding="utf-8") as file:
            shown = json.loads(re.search(r'id="data">(.*?)</script>', file.read(), re.S)[1])["points"]
        self.assertEqual(shown["points"], listed["points"])

    def test_nothing_is_invented_when_nothing_is_open(self):
        self.start()
        for name in (ARCHIVE, SHARE):
            self.ready(name)
        self.publish()
        self.assertEqual(points_for_person(self.work, self.kb), {"points": [], "settled": 0, "code_findings": [], "other_gaps": []})

    def test_records_of_an_older_version_without_the_dispute_file_stay_readable(self):
        self.every_kind()
        for path in self.work.glob("*/published/*/disputed.json"):
            path.unlink()
        self.assertEqual([row["kind"] for row in points_for_person(self.work, self.kb)["points"]], ["conflict", "question"])

    def test_dispute_survives_a_later_version_until_the_rule_or_its_source_changes(self):
        self.every_kind()
        [path] = self.work.glob(f"{ARCHIVE}/published/*/disputed.json")
        earlier = json.loads(path.read_text(encoding="utf-8"))
        catalog = read_json(path.with_name("catalog.json"))
        draft, review = read_json(path.with_name("draft.json")), read_json(path.with_name("review.json"))
        later = {**draft, "claims": [row for row in draft["claims"] if row["id"] != "unclear"]}
        clean = {**review, "rejected_claim_ids": []}
        self.assertEqual(disputed_rules(catalog, later, clean, {}, earlier), earlier)
        self.assertEqual(disputed_rules(catalog, draft, clean, {}, earlier), [])
        changed = copy.deepcopy(catalog)
        for source in changed["sources"]:
            source["sha256"] = "0" * 64
        self.assertEqual(disputed_rules(changed, later, clean, {}, earlier), [])

    def test_sign_that_starts_a_comment_depends_on_the_language(self):
        rows = {"rule.h": ("#define DAYS 14", "code"), "job.py": ("# 14 days", "comment"), "view.sql": ("-- 14 days", "comment"),
                "Rule.cs": ("// 14 days", "comment"), "rule.c": ("*days = 14;", "code"), "Doc.cs": (" * 14 days", "comment")}
        for name, (line, expected) in rows.items():
            (self.code / "src" / name).write_text(line + "\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.code), "add", "."], check=True, capture_output=True)
        self.start()
        catalog = self.catalog_of(ARCHIVE)
        for name, (_, expected) in rows.items():
            [source] = [row["id"] for row in catalog["sources"] if row["relative_path"] == f"src/{name}"]
            found = _side(catalog, {"evidence_ids": [source], "locator_refs": [f"{source}#L1-L1"]})
            self.assertEqual(found, expected, name)

    def test_reasons_in_another_shape_are_ignored(self):
        path = self.private / "notes.json"
        for text in ("not json", '{"unclear": "x"}', '[1, {"claim_id": 2, "reason": "x"}]'):
            path.write_text(text, encoding="utf-8")
            self.assertEqual(rejection_reasons(path), {})

    def test_draft_accepts_only_known_names_for_who_settles_a_gap(self):
        self.start()
        draft = self.draft(SHARE, 1)
        for value, valid in (("person", True), ("someone", False)):
            changed = {**draft, "gaps": [{"id": "open", "text": "Open.", "settled_by": value}]}
            if valid:
                validate(changed, "draft")
            else:
                with self.assertRaises(ValueError):
                    validate(changed, "draft")


if __name__ == "__main__":
    unittest.main()
