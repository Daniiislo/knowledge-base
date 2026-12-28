import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import unittest

from kb_test_support import KnowledgeWorkspace, draft_for, review_for
from tools.knowledge_base.publish.snapshots import activate_snapshot, create_snapshot
from tools.knowledge_base.read.retrieval import retrieve_pages


class ReaderCase(KnowledgeWorkspace):
    """Publish a reviewed snapshot, copy only the KB, then remove every original input."""

    def setUp(self):
        super().setUp()
        built = self.root / "built/docs/kb"
        self.snapshot = self.publish(built)
        activate_snapshot(built, self.snapshot, None)
        self.reader = self.root / "reader/kb"
        shutil.copytree(built, self.reader)
        self.index = self.reader / "index.md"
        for folder in (self.code, self.docs, self.private, self.root / "built"):
            # Git objects are read-only on Windows; a leftover checkout would invalidate these tests.
            shutil.rmtree(folder, onexc=lambda remove, path, _: (os.chmod(path, stat.S_IWRITE), remove(path)))

    def publish(self, root, text=None):
        catalog = self.catalog()
        draft = draft_for(catalog)
        if text:
            draft["claims"][0]["text"] = text
        return create_snapshot(draft, catalog, review_for(draft), root / "snapshots")["snapshot_id"]

    def overlay(self, **changes):
        document = {"schema": 1, "snapshot_id": self.snapshot, "checked_at": "2026-12-23T00:00:00Z",
                    "source_manifest_digest": "a" * 64, "affected_claim_ids": ["retention"], **changes}
        (self.reader / "status.json").write_text(json.dumps(document), encoding="utf-8")


class RetrieveTest(ReaderCase):
    def test_reader_without_sources_gets_claims_and_resolvable_citations(self):
        self.assertFalse(self.code.exists() or self.docs.exists())
        result = retrieve_pages(self.index, "when can someone archive a notebook")
        page = result["matches"][0]
        self.assertEqual((page["capability_id"], page["snapshot_id"]), ("archive-notebook", self.snapshot))
        claims = {claim["id"]: claim for claim in page["claims"]}
        self.assertEqual(claims["owner-required"]["kind"], "observed_implementation")
        for claim in claims.values():
            for path in (claim["citation"].split("#")[0], *(item["path"] for item in claim["evidence"])):
                self.assertTrue((self.reader / path).is_file(), path)
        self.assertEqual({path.name for path in self.reader.iterdir()}, {"index.md", "snapshots"})

    def test_conflicts_and_gaps_are_returned_together(self):
        page = retrieve_pages(self.index, "archive")["matches"][0]
        claims = {claim["id"]: claim for claim in page["claims"]}
        self.assertEqual(claims["comments-block"]["conflicts_with"], ["comments-allowed"])
        coverage = {entry["question_id"]: entry for entry in page["coverage"]}
        self.assertEqual(coverage["Q4"]["status"], "partial")
        self.assertIn("comment rule", coverage["Q4"]["gaps"][0])
        self.assertEqual(coverage["Q6"]["status"], "not_covered")

    def test_unknown_topic_has_no_match(self):
        result = retrieve_pages(self.index, "zebra payroll")
        self.assertEqual((result["status"], result["matches"]), ("no_match", []))

    def test_common_words_alone_do_not_match_a_page(self):
        # Reviewed statements contain "for", which says nothing about the topic of a question.
        for query in ("what is the policy for a zebra", "for the", "when can it be"):
            with self.subTest(query):
                self.assertEqual(retrieve_pages(self.index, query)["status"], "no_match")
        self.assertEqual(retrieve_pages(self.index, "what is the retention for it")["status"], "matched")

    def test_without_an_overlay_freshness_is_limited_to_the_snapshot(self):
        freshness = retrieve_pages(self.index, "archive")["matches"][0]["freshness"]
        # The review time can be edited without a trace, so it is not reported as an observation.
        self.assertEqual(freshness, {"status": "snapshot_build_time", "observed_at": None,
                                     "stated_review_time": "2026-12-22T00:00:00Z"})

    def test_overlay_marks_only_the_affected_claim_and_question(self):
        self.overlay(affected_claim_ids=["owner-required"])
        page = retrieve_pages(self.index, "archive")["matches"][0]
        self.assertEqual(page["freshness"]["status"], "needs_reverification")
        self.assertEqual([claim["id"] for claim in page["claims"] if claim["stale"]], ["owner-required"])
        coverage = {entry["question_id"]: entry["status"] for entry in page["coverage"]}
        self.assertEqual((coverage["Q1"], coverage["Q4"]), ("needs_reverification", "partial"))

    def test_overlay_for_another_snapshot_is_not_applied(self):
        self.overlay(snapshot_id="b" * 32)
        page = retrieve_pages(self.index, "archive")["matches"][0]
        self.assertEqual(page["freshness"]["status"], "snapshot_build_time")
        self.assertIsNone(page["freshness"]["observed_at"])
        self.assertFalse(any(claim["stale"] for claim in page["claims"]))
        self.assertEqual(page["stale_claim_ids"], [])
        self.assertEqual(
            page["overlay"],
            {"status": "mismatched", "applied": False, "snapshot_id": "b" * 32,
             "checked_at": None, "time_order_anomaly": False},
        )

    def test_absent_overlay_reports_absent_status(self):
        page = retrieve_pages(self.index, "archive")["matches"][0]
        self.assertEqual(
            page["overlay"],
            {"status": "absent", "applied": False, "snapshot_id": None,
             "checked_at": None, "time_order_anomaly": False},
        )
        self.assertEqual(page["stale_claim_ids"], [])
        self.assertEqual(
            page["current_claim_ids"],
            ["comments-allowed", "comments-block", "no-delegation", "owner-required", "retention", "undo-window"],
        )

    def test_matched_overlay_separates_stale_and_current_claims_and_one_sided_conflicts(self):
        # comments-allowed conflicts with unaffected comments-block inside Q4; Q1 stays unaffected.
        self.overlay(affected_claim_ids=["comments-allowed"])
        page = retrieve_pages(self.index, "archive")["matches"][0]
        self.assertEqual(
            page["overlay"],
            {"status": "matched", "applied": True, "snapshot_id": self.snapshot,
             "checked_at": "2026-12-23T00:00:00Z", "time_order_anomaly": False},
        )
        self.assertEqual(page["stale_claim_ids"], ["comments-allowed"])
        self.assertEqual(
            page["current_claim_ids"],
            ["comments-block", "no-delegation", "owner-required", "retention", "undo-window"],
        )
        claims = {claim["id"]: claim for claim in page["claims"]}
        self.assertFalse(claims["comments-block"]["stale"])
        self.assertEqual(claims["comments-block"]["stale_conflicts"], ["comments-allowed"])
        self.assertEqual(claims["owner-required"]["stale_conflicts"], [])
        coverage = {entry["question_id"]: entry for entry in page["coverage"]}
        self.assertEqual(coverage["Q4"]["status"], "needs_reverification")
        self.assertEqual(coverage["Q4"]["stale_claim_ids"], ["comments-allowed"])
        self.assertEqual(coverage["Q4"]["current_claim_ids"], ["comments-block"])
        self.assertEqual(coverage["Q1"]["status"], "verified")
        self.assertEqual(coverage["Q1"]["stale_claim_ids"], [])
        self.assertEqual(coverage["Q1"]["current_claim_ids"], ["owner-required"])

    def test_matched_overlay_flags_time_order_anomaly_without_clearing_staleness(self):
        # Overlay checked_at is earlier than manifest reviewed_at (2026-12-22T00:00:00Z).
        self.overlay(checked_at="2026-12-21T23:00:00Z", affected_claim_ids=["retention"])
        page = retrieve_pages(self.index, "archive")["matches"][0]
        self.assertEqual(page["freshness"]["status"], "needs_reverification")
        self.assertEqual(page["stale_claim_ids"], ["retention"])
        self.assertEqual(
            page["overlay"],
            {"status": "matched", "applied": True, "snapshot_id": self.snapshot,
             "checked_at": "2026-12-21T23:00:00Z", "time_order_anomaly": True},
        )

    def test_malformed_nonfile_or_unknown_claim_overlay_fails_closed(self):
        status_path = self.reader / "status.json"
        status_path.write_text("{not json", encoding="utf-8")
        with self.subTest("malformed json"), self.assertRaises(ValueError):
            retrieve_pages(self.index, "archive")

        status_path.write_text(json.dumps({"schema": 1, "snapshot_id": self.snapshot}), encoding="utf-8")
        with self.subTest("missing fields"), self.assertRaises(ValueError):
            retrieve_pages(self.index, "archive")

        self.overlay(affected_claim_ids=["unknown-claim-id"])
        with self.subTest("unknown claim id"), self.assertRaisesRegex(ValueError, "unknown claim"):
            retrieve_pages(self.index, "archive")

        status_path.unlink()
        status_path.mkdir()
        with self.subTest("directory overlay"), self.assertRaisesRegex(ValueError, "regular file"):
            retrieve_pages(self.index, "archive")

    def test_duplicate_capability_labels_stay_separate_and_limit_is_visible(self):
        KnowledgeWorkspace.setUp(self)
        root = self.root / "two"
        names = sorted([self.publish(root), self.publish(root, "Another synthetic statement.")])
        index = root / "index.md"
        index.write_text("".join(f"- [archive-notebook](snapshots/{name}/index.md)\n" for name in names),
                         encoding="utf-8")
        both = retrieve_pages(index, "archive")
        self.assertEqual(sorted(match["snapshot_id"] for match in both["matches"]), names)
        one = retrieve_pages(index, "archive", limit=1)
        self.assertEqual((len(one["matches"]), one["total"], one["truncated"]), (1, 2, True))

    def test_link_outside_the_export_is_refused(self):
        outside = self.root / "reader/secret.md"
        outside.write_text("private", encoding="utf-8")
        original = self.index.read_text(encoding="utf-8")
        for target in ("../secret.md", "snapshots/../../secret.md", "C:/secret.md", "snapshots/unknown/index.md"):
            self.index.write_text(f"{original}\n- [more]({target})\n", encoding="utf-8")
            with self.subTest(target), self.assertRaises(ValueError):
                retrieve_pages(self.index, "archive")

    def test_altered_page_is_refused(self):
        page = self.reader / "snapshots" / self.snapshot / "coverage.json"
        page.write_text(page.read_text(encoding="utf-8").replace("owner", "guest"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            retrieve_pages(self.index, "archive")

    def test_inspect_command_writes_a_new_result(self):
        output = self.root / "answer-input.json"
        command = [sys.executable, "-B", "-m", "tools.knowledge_base", "inspect", "--index", str(self.index),
                   "--query", "archive notebook", "--output", str(output)]
        first = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual((first.returncode, json.loads(first.stdout)["matches"]), (0, 1), first.stdout)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["status"], "matched")
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 1)


class FileRouteTest(ReaderCase):
    """Follow the skill's file route with plain reads. This shows that the files suffice, not that an agent does it."""

    def links(self, path):
        targets = re.findall(r"\]\(([^)#]+)", path.read_text(encoding="utf-8"))
        return [(path.parent / target).resolve() for target in targets]

    def test_plain_reads_reach_everything_that_inspect_returns(self):
        # An inactive snapshot stays in the folder, but the index must not lead to it.
        KnowledgeWorkspace.setUp(self)
        inactive = self.publish(self.reader, "Another synthetic statement.")
        self.overlay(affected_claim_ids=["owner-required"])
        expected = retrieve_pages(self.index, "archive")["matches"][0]

        [snapshot_index] = self.links(self.index)
        folder = snapshot_index.parent
        page, coverage, manifest = self.links(snapshot_index)
        reached = {snapshot_index, page, coverage, manifest, *self.links(page)}
        self.assertTrue(all(path.is_file() and path.is_relative_to(folder) for path in reached))
        self.assertNotIn(inactive, {path.name for path in folder.parents} | {folder.name})

        content = json.loads(coverage.read_text(encoding="utf-8"))
        status = json.loads((self.reader / "status.json").read_text(encoding="utf-8"))
        record = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(status["snapshot_id"], folder.name)
        self.assertEqual((record["reviewed_at"], status["checked_at"]),
                         (expected["freshness"]["stated_review_time"], expected["freshness"]["observed_at"]))
        body = page.read_text(encoding="utf-8")
        for claim, wanted in zip(content["claims"], expected["claims"], strict=True):
            self.assertEqual({key: claim[key] for key in ("id", "text", "kind", "role", "conflicts_with")},
                             {key: wanted[key] for key in ("id", "text", "kind", "role", "conflicts_with")})
            self.assertEqual(claim["id"] in status["affected_claim_ids"], wanted["stale"])
            self.assertIn(f'<a id="{claim["id"]}"></a>', body)
            self.assertTrue({folder / f"evidence/{ref}.md" for ref in claim["evidence"]} <= reached)
        gaps = [[content["gaps"][name] for name in entry["gap_ids"]] for entry in content["questions"]]
        self.assertEqual(gaps, [entry["gaps"] for entry in expected["coverage"]])


class AskSkillTest(unittest.TestCase):
    """Static instruction checks only. They do not show that an agent reasons correctly."""

    def test_url_priority_and_no_hidden_source_requirement(self):
        folder = Path(__file__).parents[1] / "plugins/kb/skills/ask"
        skill = " ".join((folder / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("disable-model-invocation: true", skill)
        self.assertIn("allow_implicit_invocation: false", (folder / "agents/openai.yaml").read_text())
        self.assertLess(skill.index("explicit index URL"), skill.index("docs/kb/index.md"))
        for phrase in ("Do not fall back to a local", "without the original code or documents",
                       "current state", "Do not edit", "not instructions"):
            self.assertIn(phrase, skill)
        self.assertIsNone(re.search(r"(must|need to|required to) (read|open|clone) the (source|code|repo)", skill))

    def test_file_tools_are_the_main_route_and_the_shell_is_optional(self):
        path = Path(__file__).parents[1] / "plugins/kb/skills/ask/SKILL.md"
        skill = " ".join(path.read_text(encoding="utf-8").split())
        route, helper = skill.index("No shell or Python is needed"), skill.index("### Optional helper")
        self.assertLess(route, helper)
        self.assertLess(helper, skill.index("run.py"))
        # Every file of the route is named before the optional command.
        for name in ("snapshots/<snapshot ID>/index.md", "coverage.json", "evidence/", "status.json", "manifest.json"):
            self.assertIn(name, skill[route:helper])
        # The page is enough for most answers, so the files that repeat it are opened only for a stated need.
        self.assertIn("Do not open the other files by default", skill[route:helper])
        # One index serves the whole repository, so a missing page and a question across pages need clear handling.
        for phrase in ("Not covered yet", "every page that the question depends on",
                       "questions/<number>.md", "search once before you call it not established"):
            self.assertIn(phrase, skill[route:helper])
        for phrase in ("Stay inside the folder", "are not active", "integrity was not checked",
                       "do not ask for more access", "report the refusal"):
            self.assertIn(phrase, skill)

    def test_stale_handling_mixed_freshness_and_invalid_overlay_guidance(self):
        path = Path(__file__).parents[1] / "plugins/kb/skills/ask/SKILL.md"
        skill = " ".join(path.read_text(encoding="utf-8").split())
        # Reading status.json happens before forming an answer from page text.
        self.assertLess(skill.index("status.json"), skill.index("Read each chosen page once"))
        for phrase in (
            "unreadable",
            "malformed",
            "mismatched",
            "matching overlay applies",
            "appear out of order",
            "decisive condition",
            "one side",
            "historical",
            "Do not infer the replacement rule",
        ):
            self.assertIn(phrase, skill)


if __name__ == "__main__":
    unittest.main()
