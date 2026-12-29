import copy
import hashlib
import unittest
from unittest import mock

from kb_test_support import KnowledgeWorkspace, draft_for, map_for, review_for
from tools.knowledge_base.build.drafts import validate_draft
from tools.knowledge_base.contracts import canonical_digest
from tools.knowledge_base.sources.ingest import document_blocks
from tools.knowledge_base.sources.maps import record_map
from tools.knowledge_base.update import freshness
from tools.knowledge_base.update.freshness import apply_proposal, detect_changes, make_proposal, update_status
from tools.knowledge_base.publish.snapshots import activate_snapshot, create_snapshot, index_digest, load_snapshot
from tools.knowledge_base.read.retrieval import retrieve_pages


def tree(folder):
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if path.is_file()}


class MaintenanceCase(KnowledgeWorkspace):
    """An active reviewed snapshot plus everything an author is allowed to see."""

    def setUp(self):
        super().setUp()
        self.kb = self.root / "published/docs/kb"
        self.old = self.catalog()
        draft = draft_for(self.old)
        self.dependencies = validate_draft(draft, self.old)["dependencies"]
        self.base = create_snapshot(draft, self.old, review_for(draft), self.kb / "snapshots")["snapshot_id"]
        activate_snapshot(self.kb, self.base, None)

    def edit(self, path, before, after):
        content = path.read_text(encoding="utf-8")
        self.assertIn(before, content)
        path.write_text(content.replace(before, after), encoding="utf-8", newline="\n")

    def revise_document(self):
        self.edit(self.docs / "rules.md", "kept for 30 days", "kept for 60 days")
        return self.catalog(name="current.json")

    def changes(self, current, recheck=()):
        return detect_changes(self.old, current, self.dependencies, document_blocks(current), recheck)

    def mark(self, changes, expected=None, *, snapshot=None, index=None):
        update_status(self.kb, snapshot or self.base, changes, expected, index or index_digest(self.kb),
                      "2026-12-23T00:00:00Z")

    def replacement(self, current, **texts):
        draft = {**draft_for(current)}
        for entry in draft["claims"]:
            entry["text"] = texts.get(entry["id"].replace("-", "_"), entry["text"])
        return draft

    def proposal(self, current, draft):
        return make_proposal(load_snapshot(self.kb, self.base), self.changes(current), draft)


class DetectTest(MaintenanceCase):
    def test_no_change_needs_no_synthesis(self):
        result = self.changes(self.catalog(name="same.json"))
        self.assertEqual((result["status"], result["synthesis_required"], result["affected_claim_ids"]),
                         ("no_change", False, []))
        proposal = make_proposal(load_snapshot(self.kb, self.base), result, None)
        self.assertEqual((proposal["status"], proposal["draft"]), ("no_change", None))

    def test_document_only_change_affects_only_the_claim_that_cites_it(self):
        current = self.revise_document()
        self.assertEqual([s["sha256"] for s in current["sources"][:2]], [s["sha256"] for s in self.old["sources"][:2]])
        result = self.changes(current)
        self.assertEqual((result["changed"], result["affected_claim_ids"]),
                         (["doc-rule"], ["retention"]))
        self.assertEqual(result["nearby_claim_ids"], ["undo-window"])
        self.assertEqual(result["affected_pages"], ["archive-notebook"])

    def test_shared_source_affects_every_dependent_claim(self):
        self.edit(self.code / "src/Policy.cs", "return isOwner;", "return !isOwner;")
        result = self.changes(self.catalog(name="current.json"))
        self.assertEqual(result["affected_claim_ids"], ["comments-block", "owner-required"])

    def test_removed_source_affects_claims_and_registered_rename_does_not(self):
        (self.docs / "rules.md").rename(self.docs / "archive-rules.md")
        moved = copy.deepcopy(self.old)
        entry = next(source for source in moved["sources"] if source["id"] == "doc-rule")
        entry["relative_path"] = "archive-rules.md"
        result = self.changes(self.catalog(moved, "moved.json"))
        self.assertEqual((result["renamed"], result["affected_claim_ids"], result["status"]),
                         (["doc-rule"], [], "changed"))

        entry["id"] = "doc-rule-new"
        result = self.changes(self.catalog(moved, "unregistered.json"))
        self.assertEqual((result["removed"], result["added"]), (["doc-rule"], ["doc-rule-new"]))
        self.assertEqual(result["possible_renames"], [{"from": "doc-rule", "to": "doc-rule-new"}])
        self.assertIn("retention", result["affected_claim_ids"])

    def test_unused_evidence_does_not_invalidate_claims(self):
        extra = {**self.old["sources"][2], "id": "doc-extra", "relative_path": "extra.md"}
        (self.docs / "extra.md").write_text("# Extra\n", encoding="utf-8")
        added = copy.deepcopy(self.old)
        added["sources"].append({**extra, "sha256": hashlib.sha256((self.docs / "extra.md").read_bytes()).hexdigest()})
        result = self.changes(self.catalog(added, "added.json"))
        self.assertEqual((result["added"], result["synthesis_required"]), (["doc-extra"], False))

    def test_changed_compilation_context_affects_code_claims(self):
        current = copy.deepcopy(self.old)
        current["context"] = {"language": "csharp", "defines": ["TRIAL"]}
        result = self.changes(self.catalog(current, "context.json"))
        self.assertTrue(result["context_changed"])
        self.assertEqual(result["affected_claim_ids"], ["comments-block", "no-delegation", "owner-required"])

    def test_restricted_source_needs_review_of_its_published_claims(self):
        current = copy.deepcopy(self.old)
        current["sources"][3]["classification"] = "private"
        self.assertEqual(self.changes(self.catalog(current, "private.json"))["affected_claim_ids"], ["no-delegation"])

    def test_dependencies_from_another_version_are_rejected(self):
        with self.assertRaises(ValueError):
            detect_changes(self.revise_document(), self.old, self.dependencies, {})


class StatusTest(MaintenanceCase):
    def test_overlay_marks_stale_claims_without_touching_pages(self):
        before = tree(self.kb)
        self.mark(self.changes(self.revise_document()))
        after = tree(self.kb)
        self.assertEqual({k: v for k, v in after.items() if k != "status.json"}, before)
        page = retrieve_pages(self.kb / "index.md", "archive retention")["matches"][0]
        self.assertEqual({c["id"] for c in page["claims"] if c["stale"]}, {"retention"})
        self.assertNotIn("doc-rule", (self.kb / "status.json").read_text(encoding="utf-8"))

    def test_overlay_needs_the_expected_version_and_matching_snapshot(self):
        changes = self.changes(self.revise_document())
        self.mark(changes)
        saved = (self.kb / "status.json").read_bytes()
        for expected in (None, "f" * 64):
            with self.assertRaisesRegex(ValueError, "status"):
                self.mark(changes, expected)
        with self.assertRaises(ValueError):
            self.mark({**changes, "draft_digest": "0" * 64}, hashlib.sha256(saved).hexdigest())
        self.assertEqual((self.kb / "status.json").read_bytes(), saved)


    def test_overlay_needs_the_active_snapshot_and_the_expected_index(self):
        draft = draft_for(self.old)
        draft["claims"][0]["text"] = "Another reviewed statement."
        second = create_snapshot(draft, self.old, review_for(draft), self.kb / "snapshots")["snapshot_id"]
        changes = self.changes(self.revise_document())
        self.mark(changes)
        saved = (self.kb / "status.json").read_bytes()
        current = hashlib.sha256(saved).hexdigest()
        with self.assertRaisesRegex(ValueError, "index"):
            self.mark(changes, current, index="f" * 64)
        with self.assertRaises(ValueError):
            self.mark(changes, current, snapshot=second)
        activate_snapshot(self.kb, second, index_digest(self.kb))
        with self.assertRaisesRegex(ValueError, "active"):
            self.mark(changes, current)
        self.assertEqual((self.kb / "status.json").read_bytes(), saved)

    def test_overlay_is_refused_when_the_index_changes_during_the_write(self):
        changes, load = self.changes(self.revise_document()), freshness.load_snapshot

        def replace_index(*args):
            result = load(*args)
            (self.kb / "index.md").write_bytes((self.kb / "index.md").read_bytes() + b"\nOwner note\n")
            return result

        with mock.patch.object(freshness, "load_snapshot", replace_index), self.assertRaisesRegex(ValueError, "index"):
            self.mark(changes)
        self.assertEqual({path.name for path in self.kb.iterdir()}, {"index.md", "snapshots"})


class BindingTest(MaintenanceCase):
    """An edited private record must not hide an affected claim."""

    def test_edited_dependencies_are_refused(self):
        current, snapshot = self.revise_document(), load_snapshot(self.kb, self.base)

        def drop_claim(record):
            del record["claims"]["retention"], record["claim_digests"]["retention"], record["locators"]["retention"]

        def drop_source(record):
            record["claims"]["retention"], record["locators"]["retention"] = ["doc-guide"], ["doc-guide#H0P2"]

        for edit in (drop_claim, drop_source):
            record = copy.deepcopy(self.dependencies)
            edit(record)
            changes = detect_changes(self.old, current, record, document_blocks(current))
            with self.subTest(edit.__name__):
                with self.assertRaisesRegex(ValueError, "snapshot"):
                    make_proposal(snapshot, changes, None)
                with self.assertRaisesRegex(ValueError, "snapshot"):
                    self.mark(changes)
        self.assertFalse((self.kb / "status.json").exists())

    def test_edited_change_record_is_refused(self):
        current, snapshot = self.revise_document(), load_snapshot(self.kb, self.base)
        for edit in ({"affected_claim_ids": ["undo-window"]}, {"changed": []}, {"status": "no_change"},
                     {"affected_claim_ids": [], "affected_pages": [], "synthesis_required": False}):
            changes = {**self.changes(current), **edit}
            with self.subTest(edit):
                with self.assertRaisesRegex(ValueError, "record"):
                    make_proposal(snapshot, changes, None)
                with self.assertRaisesRegex(ValueError, "record"):
                    self.mark(changes)
        changes = self.changes(current)
        changes["inputs"]["current"] = self.old
        with self.assertRaisesRegex(ValueError, "record"):
            make_proposal(snapshot, changes, None)
        self.assertFalse((self.kb / "status.json").exists())


class MapChangeTest(MaintenanceCase):
    CODE_CLAIMS = ["comments-block", "no-delegation", "owner-required"]

    def affected(self, before, after):
        old = record_map(self.old, map_for(self.code, **before))
        new = record_map(self.old, map_for(self.code, **after)) if after is not None else self.old
        dependencies = validate_draft(draft_for(old), old)["dependencies"]
        return detect_changes(old, new, dependencies, document_blocks(new))["affected_claim_ids"]

    def test_only_a_compiler_change_affects_code_claims(self):
        other = {"adapters": [{"language": "csharp", "identity": "compiler-2"}], "digest": "f" * 64}
        self.assertEqual(self.affected({}, {"context": other}), self.CODE_CLAIMS)
        # Rules cite the code, not the map. A new version of the plugin alone must not reopen all of them.
        self.assertEqual(self.affected({}, {"tool": {"name": "source_map", "digest": "f" * 64}}), [])
        # A known context that is no longer recorded cannot be assumed to be the same.
        self.assertEqual(self.affected({}, None), self.CODE_CLAIMS)
        self.assertEqual(self.affected({}, {"code_revision": "f" * 40}), [])


class ProposalTest(MaintenanceCase):
    def test_affected_claims_without_a_draft_stay_unresolved(self):
        proposal = self.proposal(self.revise_document(), None)
        self.assertEqual((proposal["status"], proposal["unresolved_claim_ids"]),
                         ("unresolved", ["retention"]))

    def test_replacement_shows_a_bounded_difference(self):
        current = self.revise_document()
        # The author saw that a neighbouring claim depends on the edited rule and asked for it as well.
        proposal = make_proposal(load_snapshot(self.kb, self.base), self.changes(current, ["undo-window"]),
                                 self.replacement(current, retention="Kept for 60 days."))
        self.assertEqual(proposal["status"], "needs_review")
        rows = {row["claim_id"]: row for row in proposal["changed_claims"]}
        self.assertEqual((rows["retention"]["change"], rows["retention"]["after"]), ("modified", "Kept for 60 days."))
        self.assertEqual(rows["undo-window"]["change"], "reconfirmed")
        self.assertNotIn("owner-required", rows)
        self.assertEqual(proposal["changed_coverage"], [])

    def test_replacement_cannot_move_evidence_or_coverage_of_unaffected_claims(self):
        current = self.revise_document()
        moved = self.replacement(current)
        next(c for c in moved["claims"] if c["id"] == "owner-required")["locator_refs"] = ["code-policy#L1-L1"]
        settled = self.replacement(current)
        settled["question_coverage"][2].update(status="verified", claim_ids=["owner-required"], gap_ids=[])
        lowered = self.replacement(current)
        lowered["question_coverage"][0].update(status="not_covered", claim_ids=[])
        dropped = self.replacement(current)
        del dropped["question_coverage"][0]
        for name, draft in (("moved", moved), ("settled", settled), ("lowered", lowered), ("dropped", dropped)):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "unaffected"):
                self.proposal(current, draft)

    def test_added_claim_cannot_upgrade_an_unaffected_question(self):
        current = self.revise_document()

        def attach(question, **changes):
            draft = self.replacement(current)
            extra = next(c for c in draft["claims"] if c["id"] == "no-delegation")
            draft["claims"].append({**copy.deepcopy(extra), "id": "new-claim"})
            entry = draft["question_coverage"][question]
            entry.update(claim_ids=[*entry["claim_ids"], "new-claim"], **changes)
            linked = {name for row in draft["question_coverage"] for name in row["gap_ids"]}
            draft["gaps"] = [gap for gap in draft["gaps"] if gap["id"] in linked]
            return draft

        for name, draft in (("verified", attach(2, status="verified", gap_ids=[])),
                            ("lost gap", attach(2, gap_ids=[])), ("better status", attach(2, status="partial"))):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "unaffected"):
                self.proposal(current, draft)
        # The addition itself is allowed and listed, because it claims no better coverage.
        rows = self.proposal(current, attach(2))["changed_coverage"]
        self.assertEqual([(row["question_id"], row["after"]["status"]) for row in rows], [("Q6", "not_covered")])

    def test_coverage_change_for_an_affected_claim_is_listed(self):
        current = self.revise_document()
        draft = self.replacement(current)
        draft["question_coverage"].append({"question_id": "Q2", "status": "verified", "claim_ids": ["retention"],
                                           "gap_ids": []})
        rows = self.proposal(current, draft)["changed_coverage"]
        self.assertEqual([(row["question_id"], row["before"]) for row in rows], [("Q2", None)])

    def test_replacement_cannot_change_unrelated_reviewed_claims(self):
        current = self.revise_document()
        edited = self.replacement(current, owner_required="Anyone can archive.")
        dropped = self.replacement(current)
        dropped["claims"] = [c for c in dropped["claims"] if c["id"] != "no-delegation"]
        for draft in (edited, dropped):
            with self.assertRaisesRegex(ValueError, "unaffected"):
                self.proposal(current, draft)

    def test_replacement_for_older_sources_is_rejected(self):
        current = self.revise_document()
        with self.assertRaisesRegex(ValueError, "current"):
            self.proposal(current, draft_for(self.old))


class ApplyTest(MaintenanceCase):
    def setUp(self):
        super().setUp()
        self.current = self.revise_document()
        self.draft = self.replacement(self.current, retention="Kept for 60 days.")
        self.pending = self.proposal(self.current, self.draft)
        self.review = review_for(self.draft)
        self.before = tree(self.kb)

    def apply(self, **changes):
        arguments = {"proposal": self.pending, "review": self.review, "current_catalog": self.current,
                     "kb_root": self.kb, "expected_index_digest": index_digest(self.kb), **changes}
        return apply_proposal(**arguments)

    def refused(self, pattern, **changes):
        state = tree(self.kb)
        with self.assertRaisesRegex(ValueError, pattern):
            self.apply(**changes)
        self.assertEqual(tree(self.kb), state)

    def test_reviewed_update_activates_a_successor_and_keeps_the_old_snapshot(self):
        self.mark(self.changes(self.current))
        result = self.apply()
        self.assertNotEqual(result["snapshot_id"], self.base)
        after = tree(self.kb)
        self.assertLessEqual({k: v for k, v in self.before.items() if k != "index.md"}.items(), after.items())
        page = retrieve_pages(self.kb / "index.md", "archive")["matches"][0]
        self.assertEqual(page["snapshot_id"], result["snapshot_id"])
        self.assertIn("Kept for 60 days.", [claim["text"] for claim in page["claims"]])
        # Applying just checked the successor against its sources, so the old warning is replaced by that check.
        self.assertEqual((page["freshness"]["status"], page["stale_claim_ids"]), ("checked", []))

    def test_code_correction_follows_the_same_reviewed_path(self):
        self.edit(self.code / "src/Policy.cs", "return isOwner;", "return !isOwner;")
        current = self.catalog(name="code.json")
        draft = self.replacement(current, owner_required="The owner is denied.", retention="Kept for 60 days.")
        proposal = make_proposal(load_snapshot(self.kb, self.base), self.changes(current), draft)
        result = self.apply(proposal=proposal, review=review_for(draft), current_catalog=current)
        self.assertEqual(result["status"], "applied")

    def test_stale_source_review_and_index_are_rejected(self):
        self.refused("index", expected_index_digest="f" * 64)
        self.refused("review", review=review_for(self.draft, draft_digest="0" * 64))
        self.refused("source", current_catalog=self.old)
        self.edit(self.docs / "rules.md", "60 days", "90 days")
        self.refused("changed")
        self.refused("source", current_catalog=self.catalog(name="newer.json"))

    def test_edited_page_or_replaced_base_is_rejected(self):
        page = self.kb / "snapshots" / self.base / "pages/archive-notebook.md"
        original = page.read_bytes()
        page.write_bytes(original + b"\nmanual note\n")
        self.refused("changed after review")
        page.write_bytes(original)
        self.apply()
        self.refused("base")

    def test_failed_activation_leaves_the_last_good_snapshot(self):
        with mock.patch.object(freshness, "activate_snapshot", side_effect=ValueError("index changed")):
            self.refused("index")

    def test_identical_snapshot_left_by_an_interrupted_run_is_reused(self):
        left = create_snapshot(self.draft, self.current, self.review, self.kb / "snapshots")["snapshot_id"]
        stored = tree(self.kb / "snapshots" / left)
        # A failed retry must not delete a snapshot that this run did not create.
        with mock.patch.object(freshness, "activate_snapshot", side_effect=ValueError("index changed")):
            self.refused("index")
        result = self.apply(review={**self.review, "reviewed_at": "2026-12-24T00:00:00Z"})
        self.assertEqual((result["snapshot_id"], tree(self.kb / "snapshots" / left)), (left, stored))
        self.assertEqual(retrieve_pages(self.kb / "index.md", "archive")["matches"][0]["snapshot_id"], left)

    def test_failed_reactivation_restores_the_last_status(self):
        self.mark(self.changes(self.current))
        second = self.apply()["snapshot_id"]
        dependencies = validate_draft(self.draft, self.current)["dependencies"]
        self.edit(self.docs / "rules.md", "kept for 60 days", "kept for 30 days")
        restored = self.catalog(name="restored.json")
        draft = draft_for(restored)
        proposal = make_proposal(load_snapshot(self.kb, second),
                                 detect_changes(self.current, restored, dependencies, document_blocks(restored)), draft)
        with mock.patch.object(freshness, "activate_snapshot", side_effect=ValueError("index changed")):
            self.refused("index", proposal=proposal, review=review_for(draft), current_catalog=restored)

    def test_altered_leftover_snapshot_is_not_reused(self):
        left = create_snapshot(self.draft, self.current, self.review, self.kb / "snapshots")["snapshot_id"]
        page = self.kb / "snapshots" / left / "pages/archive-notebook.md"
        page.write_bytes(page.read_bytes() + b"edited")
        self.refused("changed after review")

    def test_reused_snapshot_does_not_inherit_an_old_stale_mark(self):
        """Sources go from the first version to a second and back to the first."""
        self.mark(self.changes(self.current))
        second = self.apply()["snapshot_id"]
        dependencies = validate_draft(self.draft, self.current)["dependencies"]
        self.edit(self.docs / "rules.md", "kept for 60 days", "kept for 30 days")
        restored = self.catalog(name="restored.json")
        draft = draft_for(restored)
        proposal = make_proposal(load_snapshot(self.kb, second),
                                 detect_changes(self.current, restored, dependencies, document_blocks(restored)), draft)
        result = self.apply(proposal=proposal, review=review_for(draft), current_catalog=restored)
        self.assertEqual(result["snapshot_id"], self.base)
        page = retrieve_pages(self.kb / "index.md", "archive")["matches"][0]
        self.assertEqual((page["snapshot_id"], page["freshness"]["status"]), (self.base, "checked"))
        self.assertFalse(any(claim["stale"] for claim in page["claims"]))

    def test_unresolved_or_altered_proposal_cannot_be_applied(self):
        self.refused("review", proposal=self.proposal(self.current, None))
        altered = copy.deepcopy(self.pending)
        altered["draft"]["claims"][0]["text"] = "Slipped in later."
        self.refused("draft", proposal=altered)

    def test_altered_proposal_with_a_recomputed_digest_is_refused(self):
        altered = copy.deepcopy(self.pending)
        next(c for c in altered["draft"]["claims"] if c["id"] == "owner-required")["text"] = "Anyone may archive."
        altered["draft_digest"] = canonical_digest(altered["draft"])
        self.refused("unaffected", proposal=altered, review=review_for(altered["draft"]))
        hidden = copy.deepcopy(self.pending)
        hidden["changed_claims"] = [row for row in hidden["changed_claims"] if row["claim_id"] != "retention"]
        self.refused("does not match", proposal=hidden)

    def test_review_cannot_silently_drop_unaffected_content(self):
        coverage = copy.deepcopy(self.draft["question_coverage"])
        self.refused("unaffected", review=review_for(self.draft, rejected=["no-delegation"]))
        coverage[0].update(status="partial")
        self.refused("unaffected", review=review_for(self.draft, coverage=coverage))

    def test_failure_after_activation_keeps_the_active_snapshot(self):
        activate = freshness.activate_snapshot

        def interrupted(*args):
            activate(*args)
            raise KeyboardInterrupt

        with mock.patch.object(freshness, "activate_snapshot", interrupted), self.assertRaises(KeyboardInterrupt):
            self.apply()
        page = retrieve_pages(self.kb / "index.md", "archive")["matches"][0]
        self.assertNotEqual(page["snapshot_id"], self.base)


if __name__ == "__main__":
    unittest.main()
