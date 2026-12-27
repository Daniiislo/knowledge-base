"""An edited document flags the claims that cite changed text, and keeps moved citations exact."""

import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from kb_test_support import claim, review_for
from tools.knowledge_base.__main__ import main
from tools.knowledge_base.build.drafts import validate_draft
from tools.knowledge_base.contracts import canonical_digest
from tools.knowledge_base.intake.ingest import document_blocks, register_source, start_catalog
from tools.knowledge_base.maintain.freshness import apply_proposal, detect_changes, make_proposal
from tools.knowledge_base.publish.snapshots import activate_snapshot, create_snapshot, index_digest, load_snapshot
from tools.knowledge_base.read.retrieval import retrieve_pages


RULES = """# Rules

Intro.

## Limits

Code: R-01 | Rule: Ten items.

Code: R-02 | Rule: One owner.

Code: R-03 | Rule: No comments.

## Exceptions

The following cases are refused:

Old notebooks.

### Detail

Detail text.

## Notes

Repeated text.
"""
CITED = {"items": "rules#H2P1", "owner": "rules#H2P2", "comments": "rules#H2P3", "old": "rules#H3P2",
         "detail": "rules#H4P1", "note": "rules#H5P1"}


class BlockCase(unittest.TestCase):
    name = "rules.md"
    source = "rules"
    text = RULES
    cited = CITED

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.docs, self.kb = self.root / "docs", self.root / "kb"
        self.docs.mkdir()
        self.file = self.docs / self.name
        self.empty = start_catalog("archive", ["archive"], document_root=self.docs)
        self.old = self.register(self.empty, self.text, "1")
        self.draft = self.draft_for(self.old)
        self.validation = validate_draft(self.draft, self.old)
        self.dependencies = self.validation["dependencies"]

    def register(self, catalog, text, version):
        self.file.write_text(text, encoding="utf-8", newline="\n")
        return register_source(catalog, self.file, self.source, version=version, classification="private",
                               reader_label="Rules")["catalog"]

    def draft_for(self, catalog, **locators):
        cited = {**self.cited, **locators}
        return {"schema": 1, "capability_id": "archive", "source_manifest_digest": canonical_digest(catalog),
                "claims": [claim(name, "intended_policy", "description", [locator]) for name, locator in cited.items()],
                "question_coverage": [{"question_id": "Q1", "status": "verified", "claim_ids": list(cited), "gap_ids": []}],
                "gaps": []}

    def change(self, *edits, recheck=(), dependencies=None):
        """Edit the document, register it, and compare it with the reviewed version."""
        text = self.text
        for before, after in edits:
            self.assertEqual(text.count(before), 1, before)
            text = text.replace(before, after)
        self.new = self.register(self.old, text, "2")
        return detect_changes(self.old, self.new, dependencies or self.dependencies, document_blocks(self.new), recheck)

    def publish(self):
        self.base = create_snapshot(self.draft, self.old, review_for(self.draft), self.kb / "snapshots")["snapshot_id"]
        activate_snapshot(self.kb, self.base, None)
        return load_snapshot(self.kb, self.base)


class DetectBlockTest(BlockCase):
    def test_edited_row_affects_only_the_claim_that_cites_it(self):
        result = self.change(("One owner.", "Two owners."))
        self.assertEqual((result["changed"], result["affected_claim_ids"]), (["rules"], ["owner"]))
        self.assertEqual(result["document_blocks"], {"rules": {"added": ["rules#H2P2"], "removed": ["rules#H2P2"]}})
        self.assertEqual((result["relocated"], result["nearby_claim_ids"]), ({}, ["comments", "items"]))

    def test_inserted_row_moves_citations_without_making_them_stale(self):
        result = self.change(("Code: R-01 |", "Code: R-00 | Rule: New rule.\n\nCode: R-01 |"))
        self.assertEqual((result["affected_claim_ids"], result["synthesis_required"], result["status"]),
                         ([], False, "changed"))
        self.assertEqual(result["relocated"], {"rules#H2P1": "rules#H2P2", "rules#H2P2": "rules#H2P3",
                                               "rules#H2P3": "rules#H2P4"})
        self.assertEqual(result["document_blocks"]["rules"], {"added": ["rules#H2P1"], "removed": []})
        self.assertEqual(result["nearby_claim_ids"], ["comments", "items", "owner"])

    def test_deleted_row_affects_its_claim_and_moves_the_next(self):
        result = self.change(("Code: R-02 | Rule: One owner.\n\n", ""))
        self.assertEqual((result["affected_claim_ids"], result["relocated"], result["nearby_claim_ids"]),
                         (["owner"], {"rules#H2P3": "rules#H2P2"}, ["comments", "items"]))

    def test_new_section_shifts_every_later_citation(self):
        result = self.change(("## Limits", "## Scope\n\nNew scope.\n\n## Limits"))
        self.assertEqual((result["affected_claim_ids"], result["nearby_claim_ids"]), ([], []))
        self.assertEqual(len(result["relocated"]), 6)
        self.assertEqual(result["relocated"]["rules#H5P1"], "rules#H6P1")

    def test_edited_heading_affects_everything_below_it(self):
        result = self.change(("## Exceptions", "## Former exceptions"))
        self.assertEqual(result["affected_claim_ids"], ["detail", "old"])

    def test_edited_lead_in_affects_the_blocks_that_it_introduces(self):
        result = self.change(("cases are refused:", "cases are accepted:"))
        self.assertEqual((result["affected_claim_ids"], result["nearby_claim_ids"]), (["old"], []))

    def test_repeated_text_is_ambiguous_when_its_count_changes(self):
        self.assertEqual(self.change(("Repeated text.", "Repeated text.\n\nRepeated text."))["affected_claim_ids"], ["note"])

    def test_repeated_text_keeps_its_order_when_its_count_is_the_same(self):
        self.text = RULES.replace("Repeated text.", "Repeated text.\n\nBetween.\n\nRepeated text.")
        self.cited = {**CITED, "last": "rules#H5P3"}
        self.old = self.register(self.empty, self.text, "1")
        self.dependencies = validate_draft(self.draft_for(self.old), self.old)["dependencies"]
        result = self.change(("## Notes\n", "## Notes\n\nFirst.\n"))
        self.assertEqual((result["affected_claim_ids"], result["relocated"]),
                         ([], {"rules#H5P1": "rules#H5P2", "rules#H5P3": "rules#H5P4"}))

    def test_curator_can_widen_the_result_but_not_invent_a_claim(self):
        result = self.change(("One owner.", "Two owners."), recheck=("items",))
        self.assertEqual((result["affected_claim_ids"], result["nearby_claim_ids"]), (["items", "owner"], ["comments"]))
        with self.assertRaisesRegex(ValueError, "recheck"):
            detect_changes(self.old, self.new, self.dependencies, document_blocks(self.new), ("missing",))

    def test_record_without_block_identities_keeps_the_whole_document_rule(self):
        legacy = {key: value for key, value in self.dependencies.items() if key not in ("blocks", "locators")}
        result = self.change(("One owner.", "Two owners."), dependencies=legacy)
        self.assertEqual((result["affected_claim_ids"], result["document_blocks"]), (sorted(CITED), {}))

    def test_new_classification_affects_every_claim_of_the_document(self):
        self.change(("One owner.", "Two owners."))
        self.new["sources"][0]["classification"] = "reader_approved"
        result = detect_changes(self.old, self.new, self.dependencies, document_blocks(self.new))
        self.assertEqual(result["affected_claim_ids"], sorted(CITED))


class PlainTextTest(BlockCase):
    name = "rules.txt"
    text = "First rule.\n\nSecond rule.\n"
    cited = {"first": "rules#H0P1", "second": "rules#H0P2"}

    def test_text_without_headings_is_compared_by_paragraph(self):
        result = self.change(("First rule.", "Changed rule."))
        self.assertEqual((result["affected_claim_ids"], result["nearby_claim_ids"]), (["first"], ["second"]))


class SourceNameTest(BlockCase):
    source = "SPEC-P1"
    cited = {name: locator.replace("rules", "SPEC-P1") for name, locator in CITED.items()}

    def test_source_id_does_not_confuse_the_section(self):
        result = self.change(("One owner.", "Two owners."))
        self.assertEqual((result["affected_claim_ids"], result["nearby_claim_ids"]), (["owner"], ["comments", "items"]))


class CarryTest(BlockCase):
    EDITS = (("Code: R-01 |", "Code: R-00 | Rule: New rule.\n\nCode: R-01 |"), ("One owner.", "Two owners."))
    MOVED = {"items": "rules#H2P2", "owner": "rules#H2P3", "comments": "rules#H2P4"}

    def test_unaffected_claim_accepts_only_its_mapped_locator(self):
        snapshot, changes = self.publish(), self.change(*self.EDITS)
        accepted = make_proposal(snapshot, changes, self.draft_for(self.new, **self.MOVED))
        self.assertEqual([row["claim_id"] for row in accepted["changed_claims"]], ["owner"])
        # The old locator still exists, but it now names another rule.
        for wrong in ("rules#H2P1", "rules#H2P4"):
            draft = self.draft_for(self.new, **{**self.MOVED, "items": wrong})
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "unaffected"):
                make_proposal(snapshot, changes, draft)

    def test_edited_block_identities_are_refused_before_activation(self):
        snapshot = self.publish()
        honest = self.change(*self.EDITS)
        draft = self.draft_for(self.new, **self.MOVED)
        blocks = copy.deepcopy(honest["inputs"]["current_blocks"])
        # Pretend that the edited row still has its reviewed text.
        reviewed = dict(self.dependencies["blocks"]["rules"])["H2P2"]
        blocks["rules"] = [[label, reviewed if label == "H2P3" else digest] for label, digest in blocks["rules"]]
        hidden = detect_changes(self.old, self.new, self.dependencies, blocks, ("items",))
        self.assertNotIn("owner", hidden["affected_claim_ids"])
        proposal = make_proposal(snapshot, hidden, draft)
        with self.assertRaisesRegex(ValueError, "current documents"):
            apply_proposal(proposal, review_for(draft), self.new, self.kb, index_digest(self.kb))

    def command(self, *arguments):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = main([str(argument) for argument in arguments])
        return code, json.loads(printed.getvalue())

    def save(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_commands_carry_a_draft_to_a_reviewed_update(self):
        self.publish()
        self.change(*self.EDITS)
        old, new = self.save("old.json", self.old), self.save("new.json", self.new)
        draft, changes = self.save("draft.json", self.draft), self.root / "changes.json"
        validation = self.save("validation.json", self.validation)
        check = ("check-changes", "--previous-catalog", old, "--current-catalog", new, "--dependencies", validation,
                 "--snapshot", self.kb / "snapshots" / self.base)
        code, result = self.command(*check, "--output", changes)
        self.assertEqual((code, result["affected_claims"], result["added_blocks"], result["moved_locators"],
                          result["nearby_claims"]), (0, 1, 2, 2, 2))
        code, wider = self.command(*check, "--recheck", "note", "--output", self.root / "wider.json")
        self.assertEqual((code, wider["affected_claims"]), (0, 2))

        carried = self.root / "carried.json"
        code, result = self.command("carry-draft", "--draft", draft, "--changes", changes, "--output", carried)
        self.assertEqual((code, result["status"], result["claims_to_update"]), (0, "carried", {"owner": ["rules#H2P2"]}))
        self.assertEqual(self.command("carry-draft", "--draft", draft, "--changes", changes, "--output", carried)[0], 1)
        other = self.save("other.json", {**self.draft, "gaps": [{"id": "extra", "text": "Another draft."}]})
        code, result = self.command("carry-draft", "--draft", other, "--changes", changes, "--output", self.root / "no.json")
        self.assertEqual((code, (self.root / "no.json").exists()), (1, False))
        self.assertIn("draft", result["detail"])

        update = json.loads(carried.read_text(encoding="utf-8"))
        self.assertEqual({entry["id"]: entry["locator_refs"][0] for entry in update["claims"]},
                         {**CITED, **self.MOVED, "owner": "rules#H2P2"})
        for entry in update["claims"]:
            if entry["id"] == "owner":
                entry.update(text="A notebook has two owners.", locator_refs=["rules#H2P3"])
        proposal = self.root / "proposal.json"
        self.assertEqual(self.command("propose-update", "--snapshot", self.kb / "snapshots" / self.base, "--changes",
                                      changes, "--replacement-draft", self.save("update.json", update), "--output",
                                      proposal)[1]["status"], "needs_review")
        code, result = self.command("apply-update", "--proposal", proposal, "--review",
                                    self.save("review.json", review_for(update)), "--catalog", new, "--kb-root", self.kb,
                                    "--expected-index-digest", index_digest(self.kb), "--output", self.root / "applied.json")
        self.assertEqual((code, result["status"]), (0, "applied"))
        page = retrieve_pages(self.kb / "index.md", "archive")["matches"][0]
        self.assertIn("A notebook has two owners.", [entry["text"] for entry in page["claims"]])


if __name__ == "__main__":
    unittest.main()
