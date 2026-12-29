"""An update corrects only the pages concerned, and readers keep the old page until the new one is checked."""

import shutil
import unittest

from kb_test_support import claim, investigation_for, map_for, review_for
from test_kb_repository_build import ARCHIVE, SHARE
import test_kb_update as updates
from tools.knowledge_base.build.progress import progress
from tools.knowledge_base.build.repository import add_sources, build_status, start_build
from tools.knowledge_base.build.settling import start_settling
from tools.knowledge_base.contracts import canonical_digest, read_json
from tools.knowledge_base.publish.snapshots import load_snapshot
from tools.knowledge_base.update.pages import find_changes


class PassTest(updates.UpdateCase):
    def test_only_the_affected_rule_and_page_change(self):
        self.longer()
        self.assertEqual(self.update(), {ARCHIVE: "started", SHARE: "unchanged"})
        opened = read_json(self.work / ARCHIVE / "updating/open.json")
        self.assertEqual([row["id"] for row in opened["affected_claims"]], ["kept"])
        self.assertEqual(list(opened["files"]["changed"].values()), ["rules.md"])
        # Readers keep the reviewed page and see which rule needs a new check.
        [marked] = read_json(self.kb / "status.json")["capabilities"]
        self.assertEqual((self.pages(), marked["affected_claim_ids"]), (self.first, ["kept"]))
        self.assertEqual((self.entry()["next"], self.entry()["draft"]), ("update", 2))

        draft = self.answer(self.longer_rule(), review=False)
        self.assertEqual(self.entry()["next"], "review")
        self.answer(draft)
        self.assertEqual(self.publish(), ["published"])
        after = self.pages()
        self.assertEqual(after[SHARE], self.first[SHARE])
        texts = {row["id"]: row["text"] for row in load_snapshot(self.kb, after[ARCHIVE])["content"]["claims"]}
        self.assertEqual(texts["kept"], "Archived notebooks are kept for 60 days.")
        self.assertEqual(read_json(self.kb / "status.json")["capabilities"][0]["affected_claim_ids"], [])
        self.assertEqual((self.entry()["next"], self.find()["status"]), ("done", "unchanged"))

        # A later change starts from the new page, and the records of the first pass stay.
        self.change(self.docs / "rules.md", "kept for 60 days", "kept for 90 days")
        self.assertEqual(self.update()[ARCHIVE], "started")
        self.assertTrue((self.work / ARCHIVE / "updating-1/updated.json").is_file())
        self.assertIn("60 days", self.carried()["claims"][0]["text"])

    def test_unaffected_rule_is_protected_until_the_author_names_it(self):
        self.longer()
        self.update()
        draft = self.longer_rule()
        draft["claims"][1]["text"] = "Open comments block archiving for everyone."
        self.answer(draft, review=False)
        self.assertEqual(self.entry()["next"], "update")
        self.assertIn("unaffected", self.entry()["detail"])
        self.put(ARCHIVE, "updating/recheck.json", ["comments-block"])
        self.assertEqual(self.entry()["next"], "review")
        self.put(ARCHIVE, "updating/recheck.json", ["unknown"])
        self.assertEqual(self.entry()["next"], "update")

    def test_review_cannot_drop_an_unaffected_rule_without_a_correction(self):
        self.longer()
        self.update()
        coverage = [{"question_id": "how-long", "status": "partial", "claim_ids": ["kept"], "gap_ids": ["who-deletes"]},
                    {"question_id": "comments", "status": "partial", "claim_ids": ["comments-allowed"], "gap_ids": []}]
        self.answer(self.longer_rule(), rejected=["comments-block"], coverage=coverage)
        self.assertEqual((self.entry()["next"], self.entry()["draft"]), ("correct", 3))
        self.answer(self.longer_rule(), number=3, rejected=["comments-block"], coverage=coverage)
        self.assertEqual(self.entry()["next"], "correct")
        self.assertIn("recheck.json", self.entry()["detail"])

    def test_new_document_can_answer_an_open_question(self):
        (self.docs / "fees.md").write_text("# Deletion\n\nThe owner deletes the notebook.\n", encoding="utf-8")
        self.plan["capabilities"][0]["documents"].append("fees.md")
        self.assertEqual(self.update(), {ARCHIVE: "started", SHARE: "unchanged"})
        source = next(row["id"] for row in read_json(self.work / ARCHIVE / "updating/catalog.json")["sources"]
                      if row["relative_path"] == "fees.md")
        draft = self.carried()
        draft["claims"].append(claim("owner-deletes", "intended_policy", "outcome", [f"{source}#H1P1"]))
        draft["question_coverage"][0].update(status="verified", claim_ids=["kept", "owner-deletes"], gap_ids=[])
        draft["gaps"] = []
        self.answer(draft)
        self.assertEqual(self.publish(), ["published"])
        questions = {row["question_id"]: row["status"] for row in
                     load_snapshot(self.kb, self.pages()[ARCHIVE])["content"]["questions"]}
        self.assertEqual(questions["how-long"], "verified")

    def test_new_contradiction_lowers_the_questions_of_the_old_rule(self):
        self.change(self.docs / "guide.txt", "Support staff", "It stays visible to admins.\n\nSupport staff")
        self.update()
        draft = self.carried(SHARE)
        source = draft["claims"][0]["locator_refs"][0].split("#")[0]
        draft["claims"].append(claim("visible", "intended_policy", "exception", [f"{source}#H0P2"], ["hidden"]))
        draft["claims"][0]["conflicts_with"] = ["visible"]
        draft["question_coverage"][0]["status"] = "partial"
        self.answer(draft)
        self.assertEqual(self.publish(), ["published"])

    def test_code_change_needs_a_new_map(self):
        for folder in (self.work, self.kb):
            shutil.rmtree(folder)
        self.work.mkdir()
        self.publish_both(map_for(self.code))
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        result = self.find()
        self.assertTrue(result["code_changed"])
        self.assertEqual({row["id"]: row["affected_rules"] for row in result["areas"]}, {ARCHIVE: ["comments-block"], SHARE: []})
        with self.assertRaisesRegex(ValueError, "source map"):
            self.update()
        self.assertEqual(self.update(graph=map_for(self.code)), {ARCHIVE: "started", SHARE: "started"})
        [row] = read_json(self.work / ARCHIVE / "updating/open.json")["affected_claims"]
        self.assertEqual(row["changed_locators"], row["locator_refs"])
        # A page can stay as it is when the reader of the change finds no rule in it.
        self.answer(self.carried(SHARE))
        self.assertEqual(self.publish(), ["published"])

    def test_rule_that_a_person_calls_wrong_is_reopened_without_a_changed_file(self):
        with self.assertRaisesRegex(ValueError, "not part"):
            self.update(recheck={ARCHIVE: ["unknown"]})
        self.assertEqual(self.update(recheck={ARCHIVE: ["kept"]}), {ARCHIVE: "started", SHARE: "unchanged"})
        opened = read_json(self.work / ARCHIVE / "updating/open.json")
        # The other rule from the same document could contain the same mistake.
        self.assertEqual(([row["id"] for row in opened["affected_claims"]], [row["id"] for row in opened["nearby_claims"]]),
                         (["kept"], ["comments-allowed"]))
        # A rule that is doubted later joins the first one in a new pass, and readers are warned about both.
        self.assertEqual(self.update(recheck={ARCHIVE: ["comments-allowed"]})[ARCHIVE], "started")
        self.assertEqual(self.marks(), ["comments-allowed", "kept"])
        self.assertEqual(self.update()[ARCHIVE], "kept")
        self.answer(self.longer_rule("An archived notebook is kept for 30 days, then deleted."))
        self.assertEqual(self.publish(), ["published"])

    def marks(self):
        return read_json(self.kb / "status.json")["capabilities"][0]["affected_claim_ids"]

    def test_rule_that_was_right_loses_its_mark(self):
        self.update(recheck={ARCHIVE: ["kept"]})
        self.assertEqual(self.marks(), ["kept"])
        self.answer(self.carried())
        self.assertEqual((self.publish(), self.pages(), self.marks()), (["published"], self.first, []))

    def test_change_that_was_undone_closes_its_pass(self):
        before = (self.docs / "rules.md").read_bytes()
        self.longer()
        self.update()
        (self.docs / "rules.md").write_bytes(before)
        self.assertEqual((self.find()["status"], self.find()["unfinished_areas"]), ("changed", [ARCHIVE]))
        self.assertEqual((self.update()[ARCHIVE], self.marks()), ("unchanged", []))
        self.assertEqual((self.find()["status"], self.entry()["next"], "update_failed" in self.entry()), ("unchanged", "done", False))

    def test_undone_code_change_with_other_line_endings_closes_its_pass(self):
        policy = self.code / "src/Policy.cs"
        before = policy.read_bytes().replace(b"\r\n", b"\n")
        policy.write_bytes(before + b"// changed\n")
        self.update()
        self.assertEqual(self.marks(), ["comments-block"])
        policy.write_bytes(before.replace(b"\n", b"\r\n"))
        self.update()
        self.assertEqual((self.marks(), self.find()["status"]), ([], "unchanged"))

    def test_update_that_used_up_its_corrections_can_start_again(self):
        self.longer()
        self.update()
        coverage = [{"question_id": "how-long", "status": "partial", "claim_ids": ["kept"], "gap_ids": ["who-deletes"]},
                    {"question_id": "comments", "status": "partial", "claim_ids": ["comments-allowed"], "gap_ids": []}]
        for number in (2, 3, 4):
            self.answer(self.longer_rule(), number=number, rejected=["comments-block"], coverage=coverage)
        self.assertIn("update_failed", self.entry())
        self.assertEqual((self.update()[ARCHIVE], self.entry()["next"]), ("started", "update"))

    def test_updated_page_is_compared_with_the_others_again(self):
        def compared():
            result = progress(build_status(self.plan, self.work, self.kb), self.work)
            return result["stage"], result["to_compare"]

        start_settling(self.plan, self.work, self.kb, [], [])
        self.assertEqual(compared(), ("finished", []))
        self.longer()
        self.update()
        self.answer(self.longer_rule())
        self.publish()
        self.assertEqual(compared(), ("comparing", [ARCHIVE]))
        # The page that the comparison itself corrects does not start another one.
        gap = {"capability_id": ARCHIVE, "gap_id": "who-deletes", "look_at": "guide.txt"}
        self.assertEqual(start_settling(self.plan, self.work, self.kb, [], [gap])[0]["status"], "started")
        catalog = read_json(self.work / ARCHIVE / "settling/catalog.json")
        draft = {**read_json(self.work / ARCHIVE / "settling/draft-1.json"), "source_manifest_digest": canonical_digest(catalog)}
        draft["claims"][0]["text"] = "Archived notebooks are kept for 60 days before deletion."
        self.put(ARCHIVE, "settling/draft-2.json", draft)
        self.put(ARCHIVE, "settling/investigation-2.json", investigation_for(draft, catalog))
        self.put(ARCHIVE, "settling/review-2.json", review_for(draft))
        self.assertEqual((self.publish(), compared()), (["published"], ("finished", [])))

    def test_comparison_that_an_update_interrupts_is_done_again(self):
        gap = {"capability_id": ARCHIVE, "gap_id": "who-deletes", "look_at": "guide.txt"}
        start_settling(self.plan, self.work, self.kb, [], [gap])
        before = (self.docs / "rules.md").read_bytes()
        self.longer()
        self.update()
        (self.docs / "rules.md").write_bytes(before)
        self.update()
        result = progress(build_status(self.plan, self.work, self.kb), self.work)
        self.assertEqual((result["stage"], result["to_compare"]), ("comparing", [ARCHIVE]))

    def test_removed_file_that_no_rule_cites_can_be_taken_in(self):
        self.plan["capabilities"][0]["files"] = ["src/Action.cs"]
        self.plan["capabilities"][1]["files"] = []
        self.plan["excluded"] = [{"files": ["src/Policy.cs"], "documents": [], "reason": "Replaced."}]
        [_, share] = self.find()["areas"]
        self.assertEqual((share["removed"], share["affected_rules"]), (["src/Policy.cs"], []))
        self.update()
        self.answer(self.carried(SHARE))
        self.assertEqual((self.publish(), self.find()["unchanged_areas"]), (["published"], [SHARE]))

    def test_other_compiler_settings_reopen_the_rules_about_code(self):
        for folder in (self.work, self.kb):
            shutil.rmtree(folder)
        self.work.mkdir()
        self.publish_both(map_for(self.code))
        graph = map_for(self.code, context={"adapters": [{"language": "csharp", "identity": "compiler-1"}], "digest": "e" * 64})
        self.assertEqual(find_changes(self.plan, self.work, self.kb, graph=map_for(self.code))["status"], "unchanged")
        result = find_changes(self.plan, self.work, self.kb, graph=graph)
        [area] = result["areas"]
        self.assertEqual((area["id"], area["compiler_changed"], area["affected_rules"]), (ARCHIVE, True, ["comments-block"]))
        # The other page cites no code, so its rules cannot depend on the compiler.
        self.assertEqual(result["unchanged_areas"], [SHARE])
        self.longer()
        self.assertEqual(self.update(), {ARCHIVE: "started", SHARE: "unchanged"})
        self.assertEqual(self.marks(), ["kept"])
        self.assertEqual(self.update(graph=graph), {ARCHIVE: "started", SHARE: "unchanged"})
        self.assertEqual((self.marks(), self.update(graph=graph)[ARCHIVE]), (["comments-block", "kept"], "kept"))
        # Without the map, the settings of the open pass still count. When they are undone, only the document is left.
        self.assertEqual((self.update()[ARCHIVE], self.marks()), ("kept", ["comments-block", "kept"]))
        self.assertEqual((self.update(graph=map_for(self.code))[ARCHIVE], self.marks()), ("started", ["kept"]))
        self.assertEqual(self.update(graph=graph)[ARCHIVE], "started")
        self.answer(self.longer_rule())
        self.publish()
        self.assertEqual(find_changes(self.plan, self.work, self.kb, graph=graph)["status"], "unchanged")

    def test_author_can_add_a_code_file_with_the_new_map(self):
        for folder in (self.work, self.kb):
            shutil.rmtree(folder)
        self.work.mkdir()
        self.publish_both(map_for(self.code))
        self.longer()
        # The map file was replaced after a change elsewhere, and only the new one is left.
        graph = map_for(self.code, code_revision="b" * 40)
        self.update(graph=graph)
        self.assertEqual(self.marks(), ["kept"])
        added = add_sources(self.plan, self.work, ARCHIVE, ["src/Action.cs"], [], graph)
        self.assertIn(added["status"], ("added", "unchanged"))
        self.assertEqual(read_json(self.work / ARCHIVE / "updating/catalog.json")["map"]["code_revision"], "b" * 40)

    def test_interrupted_start_still_warns_readers(self):
        self.longer()
        self.update()
        (self.kb / "status.json").unlink()
        self.assertEqual((self.update()[ARCHIVE], self.marks()), ("kept", ["kept"]))

    def test_area_without_code_left_needs_no_map(self):
        for folder in (self.work, self.kb):
            shutil.rmtree(folder)
        self.work.mkdir()
        self.publish_both(map_for(self.code))
        self.plan["capabilities"][1]["files"] = []
        self.plan["excluded"] = [{"files": ["src/Policy.cs"], "documents": [], "reason": "Replaced."}]
        self.assertEqual(self.update(graph=map_for(self.code))[SHARE], "started")
        self.assertIsNone(read_json(self.work / SHARE / "updating/catalog.json")["map"])

    def test_removed_paragraph_never_lends_its_number_to_another_one(self):
        rules = self.docs / "rules.md"
        self.change(rules, "30 days before deletion.", "30 days before deletion.\n\nThe owner can restore one.")
        self.update()
        draft = self.carried()
        [place] = draft["claims"][0]["locator_refs"]
        draft["claims"][0]["locator_refs"].append(place[:-1] + "2")
        self.answer(draft)
        self.publish()
        self.change(rules, "An archived notebook is kept for 30 days before deletion.\n\n", "")
        self.update()
        [claim_] = [row for row in self.carried()["claims"] if row["id"] == "kept"]
        opened = read_json(self.work / ARCHIVE / "updating/open.json")["affected_claims"]
        self.assertEqual((claim_["locator_refs"], opened[0]["changed_locators"]), ([place], [place]))

    def test_failed_update_does_not_hide_later_work(self):
        self.longer()
        self.update()
        self.put(ARCHIVE, "updating/failed.json", {"reason": "No agent finished."})
        shutil.copytree(self.work / ARCHIVE / "updating", self.work / ARCHIVE / "settling")
        (self.work / ARCHIVE / "settling/failed.json").unlink()
        self.assertEqual(self.entry()["reopened"], "settling")

    def test_file_that_changes_again_opens_a_new_pass(self):
        self.longer()
        self.update()
        self.assertEqual(self.update()[ARCHIVE], "kept")
        self.change(self.docs / "rules.md", "kept for 60 days", "kept for 90 days")
        self.assertIn("changed during", self.entry()["update_failed"])
        self.assertEqual(self.update()[ARCHIVE], "started")
        self.assertEqual(self.entry()["next"], "update")

    def test_file_added_by_the_author_keeps_the_pass_open(self):
        self.longer()
        self.update()
        add_sources(self.plan, self.work, ARCHIVE, [], ["guide.txt"])
        self.assertEqual((self.update()[ARCHIVE], self.entry()["next"]), ("kept", "update"))

    def test_publication_that_was_interrupted_is_finished(self):
        self.longer()
        self.update()
        self.answer(self.longer_rule())
        self.publish()
        (self.work / ARCHIVE / "updating/updated.json").unlink()
        after = self.pages()
        self.assertEqual((self.entry()["next"], self.publish()), ("publish", ["published"]))
        self.assertEqual((self.pages(), self.entry()["next"]), (after, "done"))

    def test_progress_counts_the_three_steps_of_an_update_beside_a_new_area(self):
        def shown():
            return progress(build_status(self.plan, self.work, self.kb), self.work)

        self.longer()
        self.update()
        self.assertEqual((shown()["steps_done"], shown()["steps_total"], shown()["stage"]), (0, 3, "areas"))
        self.plan["capabilities"].append({"id": "new-area", "summary": "New.", "vocabulary": ["new"],
                                          "files": ["src/Policy.cs"], "documents": []})
        start_build(self.plan, self.work, "reader_approved", only=["new-area"])
        self.assertEqual((shown()["areas_total"], shown()["steps_total"]), (2, 8))
        self.answer(self.longer_rule())
        self.assertEqual(shown()["steps_done"], 2)
        self.publish()
        self.assertEqual([(row["id"], row["state"]) for row in shown()["areas"]],
                         [(ARCHIVE, "done"), ("new-area", "waiting")])


if __name__ == "__main__":
    unittest.main()
