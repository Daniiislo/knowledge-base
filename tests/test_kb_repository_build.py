"""Check that one run builds every planned capability and continues after an interruption."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from kb_test_support import KnowledgeWorkspace, claim, inherits_windows_permissions, investigation_for, review_for
from tools.knowledge_base.build.repository import add_sources, build_status, publish_ready, start_build
from tools.knowledge_base.build.settling import shared_claims
from tools.knowledge_base.contracts import canonical_digest, read_json
from tools.knowledge_base.publish.snapshots import (
    create_snapshot, index_digest, linked_snapshots, load_snapshot, plan_capabilities,
)


ARCHIVE, SHARE = "archive-notebook", "share-notebook"


class BuildCase(KnowledgeWorkspace):
    def setUp(self):
        super().setUp()
        self.kb, self.work = self.root / "kb", self.private / "build"
        self.work.mkdir()
        self.plan = {
            "schema": 1, "code_root": str(self.code), "allow": ["src"], "exclude": [], "document_root": str(self.docs),
            "capabilities": [
                {"id": ARCHIVE, "summary": "Archiving.", "vocabulary": ["archive"], "files": ["src"],
                 "documents": ["rules.md"]},
                {"id": SHARE, "summary": "Sharing.", "vocabulary": ["share"], "files": ["src/Policy.cs"],
                 "documents": ["guide.txt"]}],
            "excluded": []}

    def start(self):
        return start_build(self.plan, self.work, "private")

    def catalog_of(self, name):
        return read_json(self.work / name / "catalog.json")

    def source(self, name, stem):
        [found] = [entry["id"] for entry in self.catalog_of(name)["sources"] if Path(entry["relative_path"]).stem == stem]
        return found

    def put(self, name, file, document):
        (self.work / name / file).write_text(json.dumps(document), encoding="utf-8")

    def draft(self, name, number, text="Only the owner can do this."):
        catalog = self.catalog_of(name)
        draft = {"schema": 1, "capability_id": name, "source_manifest_digest": canonical_digest(catalog),
                 "claims": [claim("owner", "observed_implementation", "prerequisite",
                                  [f"{self.source(name, 'Policy')}#L17-L17"], text=text),
                            claim("extra", "observed_implementation", "blocker",
                                  [f"{self.source(name, 'Policy')}#L16-L16"])],
                 "question_coverage": [{"question_id": "who", "status": "verified", "claim_ids": ["owner"],
                                        "gap_ids": []}], "gaps": []}
        self.put(name, f"draft-{number}.json", draft)
        self.put(name, f"investigation-{number}.json", investigation_for(draft, catalog))
        return draft

    def ready(self, name):
        """Write every record that agents would write for one capability."""
        self.draft(name, 1)
        self.put(name, "missing-1.json", [])
        self.put(name, "review-2.json", review_for(self.draft(name, 2)))

    def steps(self):
        return {entry["id"]: entry["next"] for entry in build_status(self.plan, self.work, self.kb)["capabilities"]}

    def step(self, name=ARCHIVE):
        return self.steps()[name]


class StartTest(BuildCase):
    def test_start_registers_exactly_the_assigned_files(self):
        self.assertEqual([entry["status"] for entry in self.start()], ["started", "started"])
        catalog = self.catalog_of(ARCHIVE)
        self.assertEqual({entry["relative_path"] for entry in catalog["sources"]},
                         {path.relative_to(self.code).as_posix() for path in (self.code / "src").rglob("*")
                          if path.is_file()} | {"rules.md"})
        self.assertEqual(self.source(ARCHIVE, "Policy"), self.source(SHARE, "Policy"))
        packet = read_json(self.work / ARCHIVE / "packet.json")
        self.assertEqual(packet["source_manifest_digest"], canonical_digest(catalog))
        extract = read_json(self.work / ARCHIVE / f"extracts/{self.source(ARCHIVE, 'rules')}.json")
        self.assertTrue(extract["blocks"])
        self.assertEqual([entry["status"] for entry in self.start()], ["kept", "kept"])

    def test_version_names_a_revision_only_for_its_own_bytes(self):
        git = ["git", "-C", str(self.code), "-c", "user.name=t", "-c", "user.email=t@example.test"]
        subprocess.run([*git, "commit", "-q", "-m", "x"], check=True)
        head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8") + "// local\n", encoding="utf-8")
        self.start()
        versions = {Path(entry["relative_path"]).stem: entry["version"] for entry in self.catalog_of(ARCHIVE)["sources"]}
        self.assertEqual(versions["Action"], head)
        self.assertIn("local content", versions["Policy"])
        self.assertTrue(versions["rules"].startswith("content "))

    def test_unusable_file_is_reported_and_an_incomplete_plan_is_refused(self):
        (self.code / "src/Empty.cs").write_text("", encoding="utf-8")
        (self.code / "src/Binary.cs").write_bytes(b"\xff\xfe\x00")
        subprocess.run(["git", "-C", str(self.code), "add", "--", "src"], check=True, capture_output=True)
        self.assertEqual([entry["skipped"] for entry in self.start()], [2, 0])
        skipped = read_json(self.work / ARCHIVE / "skipped.json")["skipped"]
        self.assertEqual([entry["path"] for entry in skipped], ["src/Binary.cs", "src/Empty.cs"])
        self.plan["capabilities"][0]["documents"] = []
        with self.assertRaisesRegex(ValueError, "not ready"):
            self.start()

    def test_capability_without_a_usable_file_does_not_stop_the_others(self):
        (self.code / "src/Rates.sql").write_bytes("select 1".encode("utf-16"))
        subprocess.run(["git", "-C", str(self.code), "add", "--", "src"], check=True, capture_output=True)
        self.plan["capabilities"].insert(0, {"id": "rates", "summary": "Rates.", "vocabulary": ["rate"],
                                             "files": ["src/Rates.sql"], "documents": []})
        started = {entry["id"]: entry for entry in self.start()}
        self.assertEqual({name: entry["status"] for name, entry in started.items()},
                         {"rates": "failed", ARCHIVE: "started", SHARE: "started"})
        self.assertEqual([entry["path"] for entry in read_json(self.work / "rates/skipped.json")["skipped"]], ["src/Rates.sql"])
        status = {entry["id"]: entry for entry in build_status(self.plan, self.work, self.kb)["capabilities"]}
        self.assertEqual((status["rates"]["next"], status[ARCHIVE]["next"]), ("failed", "draft"))
        # The reason can reach the user's report, so it does not name a path.
        self.assertNotIn("Rates.sql", status["rates"]["detail"])
        self.assertEqual({entry["status"] for entry in self.start()}, {"kept"})

    @unittest.skipUnless(sys.platform == "win32", "Access rules are inherited on Windows only")
    def test_folder_inherits_the_permissions_of_the_work_folder(self):
        self.start()
        self.assertTrue(inherits_windows_permissions(self.work / ARCHIVE))

    def test_work_folder_inside_the_repository_is_refused(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            start_build(self.plan, self.code / "src", "private")


class ProgressTest(BuildCase):
    def test_each_finished_file_moves_one_capability_forward(self):
        self.assertEqual(self.step(), "start")
        self.start()
        self.assertEqual(self.step(), "draft")
        self.draft(ARCHIVE, 1)
        self.assertEqual(self.step(), "find_missing_rules")
        self.put(ARCHIVE, "missing-1.json", [])
        self.assertEqual(self.step(), "correct")
        second = self.draft(ARCHIVE, 2)
        self.assertEqual(self.step(), "review")
        self.put(ARCHIVE, "review-2.json", review_for(second, rejected=["extra"]))
        # A rejected claim gets one correction; after that it is left out.
        self.assertEqual(self.step(), "correct")
        self.put(ARCHIVE, "review-3.json", review_for(self.draft(ARCHIVE, 3), rejected=["extra"]))
        self.assertEqual(self.steps(), {ARCHIVE: "publish", SHARE: "draft"})
        [result] = publish_ready(self.plan, self.work, self.kb)
        self.assertEqual((result["id"], result["status"]), (ARCHIVE, "published"))
        self.assertEqual(self.steps(), {ARCHIVE: "done", SHARE: "draft"})
        self.assertEqual(publish_ready(self.plan, self.work, self.kb), [])

    def test_author_and_reviewer_cannot_repeat_forever(self):
        """A page that the engine refuses gets one more draft, then the run goes on without it."""
        self.start()
        self.draft(ARCHIVE, 1)
        self.put(ARCHIVE, "missing-1.json", [])
        steps = []
        for number in range(2, 6):
            quoted = self.draft(ARCHIVE, number, text=f"The rule is stored in {self.code}.")
            self.put(ARCHIVE, f"review-{number}.json", review_for(quoted, rejected=["extra"]))
            steps.append(self.step())
        self.assertEqual(steps, ["correct", "correct", "failed", "failed"])
        self.assertEqual(publish_ready(self.plan, self.work, self.kb), [])

    def test_half_written_or_invalid_file_does_not_count(self):
        self.start()
        self.draft(ARCHIVE, 1)
        (self.work / ARCHIVE / "draft-1.json").write_text('{"schema": 1, "cap', encoding="utf-8")
        self.assertEqual(self.step(), "draft")
        draft = self.draft(ARCHIVE, 1)
        draft["claims"][0]["locator_refs"] = [f"{self.source(ARCHIVE, 'Policy')}#L900-L900"]
        self.put(ARCHIVE, "draft-1.json", draft)
        [entry, _] = build_status(self.plan, self.work, self.kb)["capabilities"]
        self.assertEqual(entry["next"], "draft")
        self.assertIn("stale_locator", entry["detail"])

    def test_review_of_an_earlier_draft_does_not_count(self):
        self.start()
        self.ready(ARCHIVE)
        self.draft(ARCHIVE, 2, text="A different statement.")
        self.assertEqual(self.step(), "review")

    def test_changed_source_restarts_only_unfinished_capabilities_that_use_it(self):
        self.start()
        self.ready(SHARE)
        publish_ready(self.plan, self.work, self.kb)
        action = self.code / "src/Policy.cs"
        action.write_text(action.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        self.assertEqual(self.steps(), {ARCHIVE: "restart", SHARE: "done"})

    def test_new_commit_without_a_source_change_keeps_the_work(self):
        self.start()
        self.draft(ARCHIVE, 1)
        subprocess.run(["git", "-C", str(self.code), "-c", "user.name=t", "-c", "user.email=t@example.test",
                        "commit", "-q", "-m", "x"], check=True)
        self.assertEqual(self.step(), "find_missing_rules")

    def test_failed_capability_does_not_block_the_run(self):
        self.start()
        plan_capabilities(self.kb, {"schema": 1, "capabilities": [
            {key: entry[key] for key in ("id", "summary")} for entry in self.plan["capabilities"]]}, None)
        self.ready(ARCHIVE)
        self.put(SHARE, "failed.json", {"reason": "The reviewer rejected every claim."})
        publish_ready(self.plan, self.work, self.kb)
        status = build_status(self.plan, self.work, self.kb)
        self.assertEqual(status["status"], "finished")
        self.assertEqual(status["capabilities"][1]["detail"], "The reviewer rejected every claim.")
        self.assertIn(f"- {SHARE}: Sharing.", (self.kb / "index.md").read_text(encoding="utf-8"))


class PublishTest(BuildCase):
    def test_interrupted_publication_is_finished_later(self):
        self.start()
        for name in (ARCHIVE, SHARE):
            self.ready(name)
        folder = self.work / ARCHIVE
        create_snapshot(read_json(folder / "draft-2.json"), self.catalog_of(ARCHIVE),
                        read_json(folder / "review-2.json"), self.kb / "snapshots")
        self.assertEqual([entry["status"] for entry in publish_ready(self.plan, self.work, self.kb)],
                         ["published", "published"])
        self.assertEqual(len(linked_snapshots(self.kb / "index.md")), 2)
        for name in linked_snapshots(self.kb / "index.md"):
            load_snapshot(self.kb, name)
        validation = read_json(folder / "published" / build_status(self.plan, self.work, self.kb)["capabilities"][0]["snapshot_id"] / "validation.json")
        self.assertEqual(validation["dependencies"]["capability_id"], ARCHIVE)

    def test_claims_about_the_same_lines_are_listed_for_comparison(self):
        self.start()
        for name, text in ((ARCHIVE, "Only the owner can do this."), (SHARE, "Every member can do this.")):
            self.draft(name, 1)
            self.put(name, "missing-1.json", [])
            self.put(name, "review-2.json", review_for(self.draft(name, 2, text=text), rejected=["extra"]))
        shared = shared_claims(self.plan, self.work, self.kb)
        self.assertEqual(shared, {"groups": [[f"{ARCHIVE}/owner", f"{SHARE}/owner"]], "statements": {
            f"{ARCHIVE}/owner": {"text": "Only the owner can do this."},
            f"{SHARE}/owner": {"text": "Every member can do this."}}})

    def test_conflict_known_to_one_page_is_shown(self):
        self.start()
        for name in (ARCHIVE, SHARE):
            draft = self.draft(name, 2)
            if name == ARCHIVE:
                draft["claims"][0]["conflicts_with"], draft["claims"][1]["conflicts_with"] = ["extra"], ["owner"]
                self.put(name, "draft-2.json", draft)
            self.put(name, "review-2.json", review_for(draft))
        statements = shared_claims(self.plan, self.work, self.kb)["statements"]
        self.assertEqual(statements[f"{ARCHIVE}/owner"]["conflicts_with"], [f"{ARCHIVE}/extra"])
        self.assertNotIn("conflicts_with", statements[f"{SHARE}/owner"])

    def test_commands_run_the_same_steps(self):
        plan = self.write("plan.json", self.plan)

        def run(command, *extra):
            result = subprocess.run([sys.executable, "-B", "-m", "tools.knowledge_base", command, "--plan", str(plan),
                                     "--work", str(self.work), *map(str, extra)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)
            return json.loads(result.stdout)

        self.assertEqual(len(run("start-build", "--classification", "private")["capabilities"]), 2)
        self.ready(ARCHIVE)
        self.assertEqual(run("publish-ready", "--kb-root", self.kb)["index_digest"], index_digest(self.kb))
        output = self.private / "status.json"
        status = run("build-status", "--kb-root", self.kb, "--output", output)
        self.assertEqual([entry["next"] for entry in status["capabilities"]], ["done", "draft"])
        self.assertEqual((read_json(output)["shared_claims"], read_json(output)["open_gaps"]),
                         ({"statements": {}, "groups": []}, []))
        empty = self.write("none.json", [])
        settled = run("start-settling", "--kb-root", self.kb, "--conflicts", empty, "--gaps", empty)
        self.assertEqual([entry["status"] for entry in settled["capabilities"]], ["nothing_to_settle", "not_published"])


class HiddenNamesTest(BuildCase):
    def test_names_stay_hidden_in_every_area_once_the_user_wants_it(self):
        start_build(self.plan, self.work, "private", only=[ARCHIVE])
        start_build(self.plan, self.work, "reader_approved", only=[SHARE])
        for name in (ARCHIVE, SHARE):
            sources = read_json(self.work / name / "catalog.json")["sources"]
            self.assertEqual({row["classification"] for row in sources}, {"private"})
            self.assertTrue(all(row["reader_label"].startswith("Private ") for row in sources), name)


if __name__ == "__main__":
    unittest.main()
