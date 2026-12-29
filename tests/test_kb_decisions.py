"""What a person settled is kept while its rule stays the same, and readers learn which files changed."""

import contextlib
import io
import json
import shutil
import subprocess
import unittest
from unittest import mock

from test_kb_repository_build import ARCHIVE
import test_kb_update as updates
from tools.knowledge_base.__main__ import main
from tools.knowledge_base.build.repository import points_for_person
from tools.knowledge_base.publish.confirmations import read_confirmations, rule_digest
from tools.knowledge_base.read.points import list_points
from tools.knowledge_base.read.source_age import changed_sources


class DecisionTest(updates.UpdateCase):
    def command(self, name, *arguments):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = main([name, "--work", str(self.work), "--kb-root", str(self.kb), *map(str, arguments)])
        return code, json.loads(printed.getvalue())

    def confirm(self, decision, *rules, statement="The document is right."):
        options = [part for rule in rules for part in ("--rule", rule)]
        return self.command("confirm-rule", *options, "--decision", decision, "--statement", statement, "--role", "product owner")

    def test_settled_conflict_leaves_the_list_and_returns_when_the_rule_changes(self):
        kinds = lambda: [point["kind"] for point in points_for_person(self.work, self.kb)["points"]]
        self.assertEqual(kinds(), ["conflict", "question"])
        self.assertEqual(self.confirm("intended", f"{ARCHIVE}/comments-allowed")[0], 0)
        self.assertEqual((kinds(), points_for_person(self.work, self.kb)["settled"]), (["question"], 1))
        # An update of another rule keeps the decision and binds it to the new page.
        self.longer()
        self.update()
        self.answer(self.longer_rule())
        self.publish()
        [row] = read_confirmations(self.kb)
        self.assertEqual((row["snapshot_id"], row["decision"], kinds()), (self.pages()[ARCHIVE], "intended", ["question"]))
        self.change(self.docs / "rules.md", "even when it has open comments", "only without open comments")
        self.update()
        draft = self.carried()
        draft["claims"][2]["text"] = "Another rule."
        self.answer(draft)
        self.publish()
        self.assertEqual((read_confirmations(self.kb), kinds()), ([], ["conflict", "question"]))

    def test_decision_leaves_another_conflict_of_the_other_rule_open(self):
        catalog = {"sources": [{"id": "doc", "kind": "document"}]}
        links = {"free-day": ["fee"], "fee": ["free-day", "maximum"], "maximum": ["fee"]}
        rows = [{"id": name, "text": name, "kind": "intended_policy", "role": "outcome", "conflicts_with": other,
                 "evidence_ids": ["doc"], "locator_refs": [f"doc#H{number}P1"]}
                for number, (name, other) in enumerate(links.items(), 1)]
        draft = {"capability_id": ARCHIVE, "claims": rows, "gaps": [], "question_coverage": []}
        review = {"approved_claim_ids": list(links), "reviewed_coverage": []}
        settled = [{"area": ARCHIVE, "claim_id": "free-day", "decision": "intended", "rule_digest": rule_digest(rows[0]),
                    "against": {"fee": rule_digest(rows[1])}}]
        before, after = (list_points([(catalog, draft, review, [])], known) for known in ([], settled))
        self.assertEqual(([len(row["statements"]) for row in before["points"]], before["settled"]), ([3], 0))
        self.assertEqual([[row["claim_id"] for row in point["statements"]] for point in after["points"]], [["fee", "maximum"]])
        self.assertEqual(after["settled"], 1)
        # The person never saw a side that was added or reworded later.
        rows[1]["text"] = "Another fee."
        self.assertEqual(list_points([(catalog, draft, review, [])], settled)["settled"], 0)

    def test_other_side_replaces_an_earlier_decision(self):
        self.confirm("intended", f"{ARCHIVE}/comments-allowed")
        self.confirm("intended", f"{ARCHIVE}/comments-block")
        self.assertEqual([row["claim_id"] for row in read_confirmations(self.kb)], ["comments-block"])

    def test_record_needs_a_known_rule_and_the_words_of_a_person(self):
        for decision, rule, statement in (("confirmed", f"{ARCHIVE}/unknown", "Yes."), ("intended", f"{ARCHIVE}/kept", "Yes."),
                                          ("left_out", f"{ARCHIVE}/kept", "Leave it."), ("confirmed", f"{ARCHIVE}/kept", " "),
                                          ("confirmed", "elsewhere/kept", "Yes.")):
            self.assertEqual(self.confirm(decision, rule, statement=statement)[0], 1, (decision, rule))
        self.assertFalse((self.kb / "confirmations.json").exists())

    def test_both_sides_cannot_be_intended(self):
        self.assertEqual(self.confirm("intended", f"{ARCHIVE}/comments-allowed", f"{ARCHIVE}/comments-block")[0], 1)

    def test_words_of_a_person_do_not_share_private_places(self):
        code, result = self.confirm("confirmed", f"{ARCHIVE}/kept", statement=f"See {self.docs / 'rules.md'}")
        self.assertEqual((code, "private path" in json.dumps(result)), (1, True))
        self.assertFalse((self.kb / "confirmations.json").exists())

        # Another area may hold the private document that the person names.
        path = self.work / "share-notebook/published" / self.pages()["share-notebook"] / "catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        for source in catalog["sources"]:
            source["classification"] = "private"
        path.write_text(json.dumps(catalog), encoding="utf-8")
        self.assertEqual(self.confirm("confirmed", f"{ARCHIVE}/kept", statement="See guide.txt")[0], 1)

    def test_decision_is_reported_as_saved_when_the_page_cannot_be_written(self):
        with mock.patch("tools.knowledge_base.__main__.refresh_review_page", side_effect=OSError):
            code, result = self.confirm("confirmed", f"{ARCHIVE}/kept")
        self.assertEqual((code, result["status"], "error" in result["review_page"]), (0, "recorded", True))

    def test_decision_needs_the_private_records(self):
        shutil.rmtree(self.work)
        self.work.mkdir()
        self.assertEqual(self.confirm("confirmed", f"{ARCHIVE}/kept")[0], 1)
        self.assertFalse((self.kb / "confirmations.json").exists())

    def test_decision_ends_when_the_other_side_is_reworded(self):
        self.confirm("intended", f"{ARCHIVE}/comments-allowed")
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        self.update()
        draft = self.carried()
        draft["claims"][1]["text"] = "Comments of guests block archiving."
        self.answer(draft)
        self.assertEqual((self.publish(), read_confirmations(self.kb)), (["published"], []))

    def test_damaged_decisions_stop_a_publication_before_it_starts(self):
        self.longer()
        self.update()
        self.answer(self.longer_rule())
        (self.kb / "confirmations.json").write_text("<<<<<<< ours", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "confirmations.json is damaged"):
            self.publish()
        self.assertEqual(self.pages(), self.first)

    def test_disputed_rule_can_be_left_out_for_good(self):
        self.longer()
        self.update()
        self.answer(self.longer_rule(), rejected=["kept"], coverage=[
            {"question_id": "how-long", "status": "partial", "claim_ids": [], "gap_ids": ["who-deletes"]},
            {"question_id": "comments", "status": "partial", "claim_ids": ["comments-block", "comments-allowed"], "gap_ids": []}])
        self.assertEqual(self.entry()["next"], "correct")
        self.answer(self.longer_rule(), number=3, rejected=["kept"], coverage=[
            {"question_id": "how-long", "status": "partial", "claim_ids": [], "gap_ids": ["who-deletes"]},
            {"question_id": "comments", "status": "partial", "claim_ids": ["comments-block", "comments-allowed"], "gap_ids": []}])
        self.assertEqual(self.publish(), ["published"])
        [point] = [point for point in points_for_person(self.work, self.kb)["points"] if point["kind"] == "disputed"]
        self.assertEqual(self.confirm("left_out", f"{point['area']}/{point['claim_id']}")[0], 0)
        self.assertNotIn("disputed", [row["kind"] for row in points_for_person(self.work, self.kb)["points"]])


class ChangedSourcesTest(updates.UpdateCase):
    def test_reader_learns_how_many_files_changed(self):
        result = changed_sources(self.kb, self.code)
        # The documents of this project live outside the repository, so their state is unknown here.
        self.assertEqual((result["status"], result["files"], result["not_checked"]), ("unchanged", 1, 2))
        policy = self.code / "src/Policy.cs"
        original = policy.read_bytes().replace(b"\r\n", b"\n")
        policy.write_bytes(original.replace(b"\n", b"\r\n"))
        self.assertEqual(changed_sources(self.kb, self.code)["status"], "unchanged")
        policy.write_bytes(original + b"// changed\n")
        result = changed_sources(self.kb, self.code)
        self.assertEqual((result["status"], result["changed_files"], result["areas"]), ("changed", 1, {ARCHIVE: ["comments-block"]}))
        # An unchanged copy does not hide the edit, but a moved file is still current.
        (self.code / "src/Copy.cs").write_bytes(original)
        subprocess.run(["git", "-C", str(self.code), "add", "."], check=True, capture_output=True)
        self.assertEqual(changed_sources(self.kb, self.code)["changed_files"], 1)
        policy.unlink()
        self.assertEqual(changed_sources(self.kb, self.code)["status"], "unchanged")
        self.assertEqual(changed_sources(self.kb, None)["status"], "project_not_available")
        self.assertTrue(changed_sources(self.kb, None)["reviewed_at"])


if __name__ == "__main__":
    unittest.main()
