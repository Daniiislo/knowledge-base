"""One folder holds the knowledge base. Git shares its pages and ignores the private work folder."""

import contextlib
import io
import json
from pathlib import Path
import subprocess

from kb_test_support import review_for
from test_kb_repository_build import ARCHIVE, SHARE, BuildCase
from tools.knowledge_base.__main__ import main
from tools.knowledge_base.build.repository import publish_ready, refresh_review_page
from tools.knowledge_base.sources.plan import check_plan
from tools.knowledge_base.layout import prepare_folder
from tools.knowledge_base.read.retrieval import retrieve_pages


class LayoutTest(BuildCase):
    def setUp(self):
        super().setUp()
        self.folder = prepare_folder(self.code)
        self.kb, self.work = Path(self.folder["kb_root"]), Path(self.folder["work"])

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.code), *arguments], capture_output=True, text=True, check=True).stdout

    def publish(self):
        self.start()
        self.ready(ARCHIVE)
        [result] = publish_ready(self.plan, self.work, self.kb)
        self.assertEqual(result["status"], "published")

    def test_git_ignores_only_the_work_folder(self):
        self.assertEqual(prepare_folder(self.code), self.folder)
        # Rules of the project itself must not remove files from a shared snapshot.
        (self.code / ".gitignore").write_text("*.json\n*.html\n", encoding="utf-8")
        for name in ("index.md", "source-map.json", "review.html", "work/draft.json"):
            (self.kb / name).write_text("x", encoding="utf-8")
        listed = self.git("ls-files", "--others", "--exclude-standard", "docs/kb").split()
        self.assertEqual(listed, [f"docs/kb/{name}" for name in (".gitattributes", ".gitignore", "index.md",
                                                                "review.html", "source-map.json")])

    def test_colleague_with_windows_line_endings_can_verify_the_pages(self):
        self.publish()
        self.git("add", "docs/kb")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Add pages")
        copy = self.root / "colleague"
        subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=true", str(self.code), str(copy)], check=True)
        kb = copy / "docs/kb"
        self.assertFalse((kb / "work").exists())
        [page] = retrieve_pages(kb / "index.md", "archive")["matches"]
        self.assertEqual(page["capability_id"], ARCHIVE)

    def test_knowledge_base_is_not_a_source_for_itself(self):
        (self.code / "docs/guide.md").write_text("# Guide\n\nText.\n", encoding="utf-8")
        (self.kb / "index.md").write_text("# Index\n", encoding="utf-8")
        (self.kb / "Copy.cs").write_text("class Copy {}\n", encoding="utf-8")
        self.git("add", "docs")
        result = check_plan({**self.plan, "allow": ["src", "docs"], "document_root": str(self.code),
                             "capabilities": [{**self.plan["capabilities"][0], "documents": ["docs/guide.md"]}]})
        self.assertNotIn("docs/kb", json.dumps(result))

    def test_work_folder_without_its_ignore_rule_is_refused(self):
        for rules in ("", "/work/\n!/work/\n"):
            (self.kb / ".gitignore").write_text(rules, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "prepare-folder"):
                self.start()
            with self.assertRaisesRegex(ValueError, "gitignore"):
                prepare_folder(self.code)

    def test_page_is_shared_only_when_git_already_shares_every_source(self):
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Add sources")
        self.publish()
        # The documents of this project are outside the repository.
        result = refresh_review_page(self.work, self.kb, "vi")
        self.assertEqual((result["shared"], result["path"]), (False, str(self.work / "review.html")))
        records = next((self.work / ARCHIVE / "published").iterdir())
        catalog = json.loads((records / "catalog.json").read_text(encoding="utf-8"))
        catalog["sources"] = [source for source in catalog["sources"] if source["kind"] != "document"]
        (records / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        result = refresh_review_page(self.work, self.kb)
        self.assertEqual((result["shared"], result["path"]), (True, str(self.kb / "review.html")))
        self.assertFalse((self.work / "review.html").exists())
        # The language that the owner chose stays.
        self.assertIn('<html lang="vi">', (self.kb / "review.html").read_text(encoding="utf-8"))

    def test_build_status_reports_stay_private(self):
        self.start()
        for name in (ARCHIVE, SHARE):
            self.ready(name)
        plan = self.work / "plan.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        arguments = ["build-status", "--plan", str(plan), "--work", str(self.work), "--kb-root", str(self.kb)]
        for output in (self.kb / "status-report.json", self.code / "src/status-report.json",
                       self.docs / "status-report.json"):
            with self.subTest(output=output), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([*arguments, "--output", str(output)]), 1)
                self.assertFalse(output.exists())
        for output in (self.work / "status-report.json", self.private / "status-report.json"):
            with self.subTest(output=output), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([*arguments, "--output", str(output)]), 0)
                report = json.loads(output.read_text(encoding="utf-8"))
                self.assertTrue(report["shared_claims"]["statements"])

    def local_source_page(self, *, staged=False, committed=True, crlf=False):
        """Build from local bytes to distinguish a tracked path from committed evidence."""
        self.plan["document_root"] = None
        for entry in self.plan["capabilities"]:
            entry["documents"] = []
        if committed:
            self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Add sources")
        policy = self.code / "src/Policy.cs"
        data = policy.read_bytes()
        if crlf:
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        else:
            lines = data.splitlines(keepends=True)
            lines[16] = lines[16].rstrip(b"\r\n") + b" // SYNTHETIC_LOCAL_EVIDENCE\n"
            data = b"".join(lines)
        policy.write_bytes(data)
        if staged:
            self.git("add", "src/Policy.cs")
        self.publish()
        return refresh_review_page(self.work, self.kb)

    def test_unstaged_source_text_stays_in_the_private_review_page(self):
        result = self.local_source_page()
        self.assertFalse(result["shared"])
        self.assertFalse((self.kb / "review.html").exists())
        self.assertIn("SYNTHETIC_LOCAL_EVIDENCE", (self.work / "review.html").read_text(encoding="utf-8"))

    def test_staged_source_text_stays_in_the_private_review_page(self):
        self.assertFalse(self.local_source_page(staged=True)["shared"])

    def test_source_without_a_commit_stays_in_the_private_review_page(self):
        self.assertFalse(self.local_source_page(committed=False)["shared"])

    def test_crlf_checkout_can_share_committed_evidence(self):
        self.assertTrue(self.local_source_page(crlf=True)["shared"])

    def test_page_shows_only_published_rules_and_names_missing_records(self):
        self.start()
        for name in (ARCHIVE, SHARE):
            self.ready(name)
        for number in (2, 3):
            self.put(ARCHIVE, f"review-{number}.json", review_for(self.draft(ARCHIVE, number), rejected=["extra"]))
        publish_ready(self.plan, self.work, self.kb)
        self.assertEqual(refresh_review_page(self.work, self.kb)["claims"], 3)
        for path in next((self.work / SHARE / "published").iterdir()).iterdir():
            path.unlink()
        result = refresh_review_page(self.work, self.kb)
        self.assertEqual((result["claims"], result["without_records"]), (1, [SHARE]))

    def test_publishing_writes_the_page_without_being_asked(self):
        self.start()
        self.ready(ARCHIVE)
        plan = self.work / "plan.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        self.assertEqual(main(["publish-ready", "--plan", str(plan), "--work", str(self.work),
                               "--kb-root", str(self.kb), "--language", "vi"]), 0)
        self.assertIn('<html lang="vi">', (self.work / "review.html").read_text(encoding="utf-8"))
