"""An update finds what changed by itself."""

import os
import shutil
import subprocess
import unittest

import test_kb_repository_build as builds
from kb_test_support import claim, investigation_for, review_for
from tools.knowledge_base.build.repository import build_status, publish_ready, start_build
from tools.knowledge_base.contracts import canonical_digest, read_json
from tools.knowledge_base.publish.snapshots import linked_snapshots, load_snapshot
from tools.knowledge_base.update.pages import find_changes, start_update


ARCHIVE, SHARE = builds.ARCHIVE, builds.SHARE


class UpdateCase(builds.BuildCase):
    """The archive page cites the rules document and one code file; the share page cites the same code file only."""

    def setUp(self):
        super().setUp()
        self.publish_both()

    def publish_both(self, graph=None):
        start_build(self.plan, self.work, "reader_approved", None, graph)
        rules, policy = self.source(ARCHIVE, "rules"), self.source(ARCHIVE, "Policy")
        self.write_area(ARCHIVE, [
            claim("kept", "intended_policy", "outcome", [f"{rules}#H2P1"], text="Archived notebooks are kept for 30 days."),
            claim("comments-block", "observed_implementation", "blocker", [f"{policy}#L16-L16"], ["comments-allowed"]),
            claim("comments-allowed", "intended_policy", "exception", [f"{rules}#H3P1"], ["comments-block"])],
            {"how-long": (["kept"], ["who-deletes"]), "comments": (["comments-block", "comments-allowed"], [])},
            {"who-deletes": "The rules do not say who deletes a notebook."})
        guide = self.source(SHARE, "guide")
        self.write_area(SHARE, [claim("hidden", "intended_policy", "outcome", [f"{guide}#H0P1"])], {"what": (["hidden"], [])})
        self.assertEqual({row["status"] for row in publish_ready(self.plan, self.work, self.kb)}, {"published"})
        self.first = self.pages()

    def write_area(self, name, claims, questions, gaps=None):
        catalog = self.catalog_of(name)
        linked = {row["id"] for row in claims if row["conflicts_with"]}
        draft = {"schema": 1, "capability_id": name, "source_manifest_digest": canonical_digest(catalog), "claims": claims,
                 "gaps": [{"id": key, "text": value, "settled_by": "person"} for key, value in (gaps or {}).items()],
                 "question_coverage": [{"question_id": key, "status": "partial" if open_ or linked & set(ids) else "verified",
                                        "claim_ids": ids, "gap_ids": open_} for key, (ids, open_) in questions.items()]}
        self.put(name, "missing-1.json", [])
        for number in (1, 2):
            self.put(name, f"draft-{number}.json", draft)
            self.put(name, f"investigation-{number}.json", investigation_for(draft, catalog))
        self.put(name, "review-2.json", review_for(draft))

    def pages(self):
        return {manifest["capability_id"]: name for name in linked_snapshots(self.kb / "index.md")
                for manifest in [load_snapshot(self.kb, name)["manifest"]]}

    def change(self, path, before, after):
        body = path.read_text(encoding="utf-8")
        self.assertIn(before, body)
        path.write_text(body.replace(before, after), encoding="utf-8", newline="\n")

    def longer(self):
        self.change(self.docs / "rules.md", "kept for 30 days", "kept for 60 days")

    def carried(self, name=ARCHIVE):
        return read_json(self.work / name / "updating/draft-1.json")

    def answer(self, draft, number=2, review=True, **review_changes):
        """Write the corrected draft of an update and its review."""
        catalog = read_json(self.work / draft["capability_id"] / "updating/catalog.json")
        draft = {**draft, "source_manifest_digest": canonical_digest(catalog)}
        self.put(draft["capability_id"], f"updating/draft-{number}.json", draft)
        self.put(draft["capability_id"], f"updating/investigation-{number}.json", investigation_for(draft, catalog))
        if review:
            self.put(draft["capability_id"], f"updating/review-{number}.json", review_for(draft, **review_changes))
        return draft

    def entry(self, name=ARCHIVE):
        return next(row for row in build_status(self.plan, self.work, self.kb)["capabilities"] if row["id"] == name)

    def find(self):
        return find_changes(self.plan, self.work, self.kb)

    def update(self, **options):
        return {row["id"]: row["status"] for row in start_update(self.plan, self.work, self.kb, **options)}

    def publish(self):
        return [row["status"] for row in publish_ready(self.plan, self.work, self.kb)]

    def longer_rule(self, text="Archived notebooks are kept for 60 days."):
        draft = self.carried()
        draft["claims"][0]["text"] = text
        return draft


class FindTest(UpdateCase):
    def test_nothing_changed(self):
        result = self.find()
        self.assertEqual((result["status"], result["areas"], result["unchanged_areas"]), ("unchanged", [], [ARCHIVE, SHARE]))
        self.assertEqual(self.update(), {ARCHIVE: "unchanged", SHARE: "unchanged"})
        self.assertFalse((self.work / ARCHIVE / "updating").exists() or (self.kb / "status.json").exists())

    def test_changed_file_and_new_document_are_found_without_being_named(self):
        self.longer()
        (self.docs / "fees.md").write_text("# Fees\n\nArchiving is free.\n", encoding="utf-8")
        result = self.find()
        [area] = result["areas"]
        self.assertEqual((area["id"], area["changed"], area["affected_rules"]), (ARCHIVE, ["rules.md"], ["kept"]))
        self.assertEqual((result["new_files"]["documents"], result["unchanged_areas"]), ({".": ["fees.md"]}, [SHARE]))
        self.assertFalse(result["code_changed"])
        self.assertGreater(result["estimate"]["tokens"], 0)
        with self.assertRaisesRegex(ValueError, "assign new files"):
            self.update()

    def test_removed_file_is_named(self):
        (self.docs / "guide.txt").unlink()
        self.assertEqual(self.find()["missing_paths"], [{"owner": SHARE, "path": "guide.txt"}])
        self.plan["capabilities"][1]["documents"] = []
        [area] = self.find()["areas"]
        self.assertEqual((area["id"], area["removed"], area["affected_rules"]), (SHARE, ["guide.txt"], ["hidden"]))

    def test_new_document_inside_the_project_counts_once_git_knows_it(self):
        folder = self.code / "docs/references"
        shutil.copytree(self.docs, folder)
        subprocess.run(["git", "-C", str(self.code), "add", "."], check=True, capture_output=True)
        self.plan["document_root"] = str(folder)
        self.assertEqual(self.find()["status"], "unchanged")
        (folder / "fees.md").write_text("Archiving is free.\n", encoding="utf-8")
        result = self.find()
        self.assertEqual((result["status"], result["documents_not_in_git"]), ("changed", ["fees.md"]))

    def test_document_that_cannot_be_read_is_named_but_is_no_change(self):
        (self.docs / "terms.docx").write_bytes(b"word")
        result = self.find()
        self.assertEqual((result["status"], [row["path"] for row in result["unread_documents"]]), ("unchanged", ["terms.docx"]))
        (self.docs / "guide.pdf").write_bytes(b"new version")
        (self.docs / "guide.md").write_text("Converted.\n", encoding="utf-8")
        os.utime(self.docs / "guide.md", (1, 1))
        self.assertIn("guide.pdf", [row["path"] for row in self.find()["unread_documents"]])

    def test_other_line_endings_are_no_change(self):
        policy = self.code / "src/Policy.cs"
        policy.write_bytes(policy.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.find()["status"], "unchanged")

    def test_file_deleted_without_a_commit_counts_as_removed(self):
        subprocess.run(["git", "-C", str(self.code), "add", "."], check=True, capture_output=True)
        (self.code / "src/Policy.cs").unlink()
        result = self.find()
        self.assertEqual((result["missing_paths"], result["unreadable_files"]), ([{"owner": SHARE, "path": "src/Policy.cs"}], []))
        self.plan["capabilities"][1]["files"] = []
        self.assertEqual(self.update()[ARCHIVE], "started")

    def test_copy_of_a_document_does_not_replace_the_registered_one(self):
        shutil.copyfile(self.docs / "rules.md", self.docs / "a copy.md")
        self.plan["capabilities"][0]["documents"].append("a copy.md")
        self.assertEqual(self.find()["areas"], [])

    def test_file_too_large_to_read_is_named(self):
        (self.docs / "rules.md").write_text("a" * (2 * 1024 * 1024 + 1), encoding="utf-8")
        self.assertEqual((self.find()["status"], self.find()["unreadable_files"]), ("changed", ["rules.md"]))
        with self.assertRaisesRegex(ValueError, "too large to read: rules.md"):
            self.update()

    def test_document_that_git_ignores_is_named(self):
        folder = self.code / "docs/references"
        shutil.copytree(self.docs, folder)
        (self.code / ".gitignore").write_text("fees.md\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.code), "add", "."], check=True, capture_output=True)
        (folder / "fees.md").write_text("Archiving is free.\n", encoding="utf-8")
        self.plan["document_root"] = str(folder)
        self.assertEqual(self.find()["documents_ignored_by_git"], ["fees.md"])

    def test_unknown_rule_is_refused_before_a_cost_is_shown(self):
        for recheck in ({ARCHIVE: ["unknown"]}, {"elsewhere": ["kept"]}):
            with self.assertRaises(ValueError):
                find_changes(self.plan, self.work, self.kb, recheck)

    def test_rebuild_after_a_loss_starts_again_when_a_source_changes(self):
        shutil.rmtree(self.work)
        self.work.mkdir()
        start_build(self.plan, self.work, "reader_approved")
        self.longer()
        self.assertEqual(self.entry()["next"], "restart")

    def test_estimate_covers_new_files_and_rules_that_a_person_calls_wrong(self):
        (self.docs / "fees.md").write_text("# Fees\n\nArchiving is free.\n", encoding="utf-8")
        self.assertEqual(self.find()["estimate"]["areas"], 0)
        self.plan["capabilities"][0]["documents"].append("fees.md")
        self.assertEqual(self.find()["estimate"]["areas"], 1)
        result = find_changes(self.plan, self.work, self.kb, {SHARE: ["hidden"]})
        self.assertEqual((result["estimate"]["areas"], result["areas"][1]["affected_rules"]), (2, ["hidden"]))

    def test_area_that_left_the_plan_is_named(self):
        del self.plan["capabilities"][1]
        self.assertEqual(self.find()["pages_outside_plan"], [SHARE])

    def test_lost_work_folder_leads_to_a_new_build_of_the_same_area(self):
        shutil.rmtree(self.work)
        self.work.mkdir()
        self.assertEqual(self.entry()["next"], "done")
        start_build(self.plan, self.work, "reader_approved")
        self.assertEqual((self.entry()["next"], self.entry()["snapshot_id"]), ("draft", self.first[ARCHIVE]))
        self.longer()
        shutil.rmtree(self.work)
        self.work.mkdir()
        self.publish_both()
        self.assertEqual((self.entry()["next"], len(linked_snapshots(self.kb / "index.md"))), ("done", 2))

    def test_page_without_records_is_reported(self):
        shutil.rmtree(self.work / SHARE / "published" / self.first[SHARE])
        self.assertEqual(self.find()["without_records"], [SHARE])


if __name__ == "__main__":
    unittest.main()
