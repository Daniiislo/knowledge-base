"""A rule may depend on a file of another capability. Authors can add it, and published pages get one more pass."""

import json
import subprocess
import sys
import unittest

from kb_test_support import claim, inherits_windows_permissions, investigation_for, map_for, review_for
from test_kb_repository_build import ARCHIVE, SHARE, BuildCase
from tools.knowledge_base.build.repository import (
    add_sources, build_status, publish_ready, refresh_review_page, start_build,
)
from tools.knowledge_base.build.settling import open_gaps, shared_claims, start_settling
from tools.knowledge_base.contracts import canonical_digest, read_json
from tools.knowledge_base.publish.snapshots import linked_snapshots, load_snapshot


ACTION = "src/Action.cs"
# Both pages state something about these lines, and one statement disagrees.
CONFLICT = {"id": "who", "statements": [{"capability_id": SHARE, "claim_id": "owner"}]}


class SettlingCase(BuildCase):
    def add(self, name=SHARE, files=(ACTION,), documents=(), graph=None):
        return add_sources(self.plan, self.work, name, list(files), list(documents), graph)

    def settle(self, conflicts=(CONFLICT,), gaps=()):
        return {entry["id"]: entry
                for entry in start_settling(self.plan, self.work, self.kb, list(conflicts), list(gaps))}

    def published(self):
        self.start()
        for name in (ARCHIVE, SHARE):
            self.ready(name)
        self.assertEqual([entry["status"] for entry in publish_ready(self.plan, self.work, self.kb)], ["published"] * 2)

    def pages(self):
        return {manifest["capability_id"]: name for name in linked_snapshots(self.kb / "index.md")
                for manifest in [load_snapshot(self.kb, name)["manifest"]]}

    def entry(self, name=SHARE):
        return next(row for row in build_status(self.plan, self.work, self.kb)["capabilities"] if row["id"] == name)

    def next_draft(self, number, text, name=SHARE):
        """Write one draft of the pass; it may cite a file that belongs to another capability."""
        folder = self.work / name / "settling"
        catalog = read_json(folder / "catalog.json")
        source = next(row["id"] for row in catalog["sources"] if row["relative_path"] == ACTION)
        base = read_json(folder / "draft-1.json")
        draft = {**base, "source_manifest_digest": canonical_digest(catalog),
                 "claims": [*base["claims"], claim("elsewhere", "observed_implementation", "blocker",
                                                   [f"{source}#L12-L12"], text=text)]}
        self.put(name, f"settling/draft-{number}.json", draft)
        self.put(name, f"settling/investigation-{number}.json", investigation_for(draft, catalog))
        return draft


class AddSourcesTest(SettlingCase):
    def test_author_can_cite_a_file_of_another_capability(self):
        self.start()
        self.draft(SHARE, 1)
        self.put(SHARE, "missing-1.json", [])
        result = self.add(documents=["rules.md"])
        self.assertEqual([entry["path"] for entry in result["added"]], ["rules.md", ACTION])
        catalog = self.catalog_of(SHARE)
        self.assertEqual(result["source_manifest_digest"], canonical_digest(catalog))
        document = next(row["id"] for row in catalog["sources"] if row["relative_path"] == "rules.md")
        self.assertTrue((self.work / SHARE / f"extracts/{document}.json").is_file())
        # The first draft was checked before the file was added, so the work continues with the second one.
        self.assertEqual((self.entry()["next"], self.entry()["draft"]), ("correct", 2))
        self.draft(SHARE, 2)
        self.assertEqual(self.entry()["next"], "review")
        self.assertEqual(self.add()["status"], "unchanged")

    def test_plan_stays_the_limit(self):
        (self.code / "src/Secret.cs").write_text("class Secret {}\n", encoding="utf-8")
        (self.code / "Outside.cs").write_text("class Outside {}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.code), "add", "."], check=True, capture_output=True)
        self.plan["excluded"] = [{"reason": "Holds secrets.", "files": ["src/Secret.cs"], "documents": []}]
        self.start()
        before = self.catalog_of(SHARE)
        for name in ("src/Secret.cs", "Outside.cs", "src/Missing.cs", "../code/src/Action.cs"):
            with self.assertRaisesRegex(ValueError, "approved plan"):
                self.add(files=[name])
        self.assertEqual(self.catalog_of(SHARE), before)

    def test_file_added_after_a_review_moves_to_the_next_draft(self):
        self.start()
        self.draft(SHARE, 1)
        self.put(SHARE, "missing-1.json", [])
        self.put(SHARE, "review-2.json", review_for(self.draft(SHARE, 2), rejected=["extra"]))
        self.add()
        self.assertEqual((self.entry()["next"], self.entry()["draft"]), ("correct", 3))

    def test_changed_added_file_restarts_the_capability(self):
        self.start()
        self.add()
        self.assertEqual(self.entry()["next"], "draft")
        action = self.code / ACTION
        action.write_text(action.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        self.assertEqual(self.entry()["next"], "restart")

    def test_recorded_map_is_kept_and_must_be_the_same_one(self):
        graph = map_for(self.code)
        start_build(self.plan, self.work, "private", None, graph)
        for wrong in (None, {**graph, "diagnostics": [{"detail": "another map"}]}):
            with self.assertRaisesRegex(ValueError, "source map"):
                self.add(graph=wrong)
        self.add(graph=graph)
        self.assertEqual(self.catalog_of(SHARE)["map"]["digest"], canonical_digest(graph))


    def test_reviewer_can_send_back_a_gap_that_a_file_answers_once(self):
        self.start()
        self.draft(SHARE, 1)
        self.put(SHARE, "missing-1.json", [])
        for number, step in ((2, "correct"), (3, "publish")):
            draft = self.draft(SHARE, number)
            draft["gaps"] = [{"id": "who-calls", "text": "The caller is not settled."}]
            draft["question_coverage"][0].update(status="partial", gap_ids=["who-calls"])
            self.put(SHARE, f"draft-{number}.json", draft)
            self.put(SHARE, f"investigation-{number}.json", investigation_for(draft, self.catalog_of(SHARE)))
            self.put(SHARE, f"review-{number}.json", review_for(draft))
            self.put(SHARE, f"answered-gaps-{number}.json", ["who-calls"])
            self.assertEqual(self.entry()["next"], step)


class SettlingTest(SettlingCase):
    def test_published_page_gets_one_reviewed_correction(self):
        self.published()
        before = self.pages()
        result = self.settle()
        # Reading sources is the main cost, so a page without an entry stays closed.
        self.assertEqual({name: entry["status"] for name, entry in result.items()},
                         {ARCHIVE: "nothing_to_settle", SHARE: "started"})
        self.assertEqual(self.entry(ARCHIVE)["next"], "done")
        opened = read_json(self.work / SHARE / "settling/open.json")
        [statement] = opened["conflicts"][0]["statements"]
        self.assertEqual((statement["claim_id"], statement["text"]), ("owner", "Only the owner can do this."))
        self.assertTrue(statement["locator_refs"])
        self.assertEqual([entry["id"] for entry in opened["claims"]], ["owner"])
        self.assertEqual((self.entry()["next"], self.entry()["draft"]), ("settle", 2))
        self.add()
        self.assertEqual(self.entry()["next"], "settle")
        draft = self.next_draft(2, "Archiving needs an owner.")
        self.assertEqual(self.entry()["next"], "review")
        # Readers keep the old page until the new one is reviewed.
        self.assertEqual(self.pages(), before)
        self.put(SHARE, "settling/review-2.json", review_for(draft))
        [published] = publish_ready(self.plan, self.work, self.kb)
        after = self.pages()
        self.assertEqual((after[ARCHIVE], after[SHARE]), (before[ARCHIVE], published["snapshot_id"]))
        self.assertNotEqual(after[SHARE], before[SHARE])
        self.assertEqual(self.entry()["next"], "done")
        self.assertEqual(refresh_review_page(self.work, self.kb)["claims"], 5)
        # One pass is the limit.
        self.assertEqual(self.settle()[SHARE]["status"], "kept")
        self.assertEqual(self.entry()["next"], "done")
        compared = shared_claims(self.plan, self.work, self.kb)["statements"]
        self.assertIn("Only the owner can do this.", {row["text"] for row in compared.values()})

    def test_page_without_a_change_is_finished_too(self):
        self.published()
        before = self.pages()
        self.settle()
        folder = self.work / SHARE / "settling"
        draft = read_json(folder / "draft-1.json")
        self.put(SHARE, "settling/draft-2.json", draft)
        self.put(SHARE, "settling/investigation-2.json", investigation_for(draft, read_json(folder / "catalog.json")))
        review = read_json(self.work / SHARE / "published" / before[SHARE] / "review.json")
        self.put(SHARE, "settling/review-2.json", review)
        self.assertEqual([entry["status"] for entry in publish_ready(self.plan, self.work, self.kb)], ["published"])
        self.assertEqual((self.pages(), self.entry()["next"]), (before, "done"))

    def test_refused_correction_stops_and_keeps_the_page(self):
        self.published()
        before = self.pages()
        self.settle()
        self.add()
        steps = []
        for number in range(2, 5):
            draft = self.next_draft(number, f"The rule is stored in {self.code}.")
            self.put(SHARE, f"settling/review-{number}.json", review_for(draft, rejected=["extra"]))
            steps.append(self.entry()["next"])
        self.assertEqual(steps, ["correct", "correct", "done"])
        self.assertTrue(self.entry()["settling_failed"])
        self.assertEqual(self.pages(), before)

    @unittest.skipUnless(sys.platform == "win32", "Access rules are inherited on Windows only")
    def test_opened_folder_inherits_the_permissions_of_the_work_folder(self):
        self.published()
        self.settle()
        self.assertTrue(inherits_windows_permissions(self.work / SHARE / "settling"))

    def test_source_that_changes_during_the_pass_ends_it_and_keeps_the_records(self):
        self.published()
        before = self.pages()
        self.settle()
        policy = self.code / "src/Policy.cs"
        original = policy.read_text(encoding="utf-8")
        policy.write_text(original + "// changed\n", encoding="utf-8")
        # Renaming the folder, as for a build that must restart, would take the records of the published page away.
        entry = self.entry()
        self.assertEqual((entry["next"], entry["snapshot_id"]), ("done", before[SHARE]))
        self.assertIn("curate", entry["settling_failed"])
        self.assertEqual(self.entry(ARCHIVE)["next"], "done")
        self.assertEqual(self.pages(), before)
        self.assertTrue((self.work / SHARE / "published" / before[SHARE] / "catalog.json").is_file())
        policy.write_text(original, encoding="utf-8")
        self.assertEqual(self.entry()["next"], "settle")

    def test_changed_source_must_be_updated_first(self):
        self.published()
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        self.assertEqual(self.settle()[SHARE]["status"], "refused")
        self.assertEqual(self.entry()["next"], "done")

    def test_answerable_gap_opens_its_page_with_the_claims_of_its_questions(self):
        self.start()
        self.draft(SHARE, 1)
        self.put(SHARE, "missing-1.json", [])
        draft = self.draft(SHARE, 2)
        draft["gaps"] = [{"id": name, "text": f"Not settled: {name}."} for name in ("who-calls", "when")]
        draft["question_coverage"][0].update(status="partial", claim_ids=["owner"], gap_ids=["who-calls", "when"])
        self.put(SHARE, "draft-2.json", draft)
        self.put(SHARE, "investigation-2.json", investigation_for(draft, self.catalog_of(SHARE)))
        self.put(SHARE, "review-2.json", review_for(draft))
        publish_ready(self.plan, self.work, self.kb)
        self.assertEqual([(row["capability_id"], row["gap_id"]) for row in open_gaps(self.plan, self.work, self.kb)],
                         [(SHARE, "who-calls"), (SHARE, "when")])
        wrong = {"capability_id": SHARE, "gap_id": "who", "look_at": ACTION}
        self.assertIn("does not have", self.settle([], [wrong])[SHARE]["reason"])
        self.assertEqual(self.settle([], [{**wrong, "gap_id": "who-calls"}])[SHARE]["status"], "started")
        opened = read_json(self.work / SHARE / "settling/open.json")
        self.assertEqual([(gap["id"], gap["look_at"]) for gap in opened["gaps"]], [("who-calls", ACTION)])
        self.assertEqual([entry["id"] for entry in opened["claims"]], ["owner"])
        # The draft still holds everything, so nothing is lost when the author changes one entry.
        self.assertEqual(len(read_json(self.work / SHARE / "settling/draft-1.json")["gaps"]), 2)

    def test_gaps_must_be_complete_and_name_a_planned_capability(self):
        self.published()
        for wrong, message in (({"capability_id": SHARE, "gap_id": "x"}, "look_at"), ("text", "look_at"),
                               ({"capability_id": "typo", "gap_id": "x", "look_at": ACTION}, "not in the plan")):
            with self.assertRaisesRegex(ValueError, message):
                self.settle([], [wrong])

    def test_conflicts_must_name_their_capabilities(self):
        self.published()
        for wrong in ([{"id": "x"}], [{"statements": ["text"]}], [json.dumps({})]):
            with self.assertRaisesRegex(ValueError, "capability_id"):
                self.settle(wrong)


if __name__ == "__main__":
    unittest.main()
