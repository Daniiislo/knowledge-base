"""Tell a user which documents a build can read, and why it cannot read the others."""

import contextlib
import io
import json
import subprocess
import unittest
from unittest import mock

from kb_test_support import KnowledgeWorkspace
from tools.knowledge_base.__main__ import main
from tools.knowledge_base.sources import documents


class DocumentsTest(KnowledgeWorkspace):
    def put(self, path, body="A rule.\n", root=None):
        path = (root or self.code) / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
        return path

    def track(self, *paths):
        subprocess.run(["git", "-C", str(self.code), "add", "-f", "--", *paths], check=True, capture_output=True)

    def reasons(self, result):
        return {row["path"]: row["reason"] for row in result["unread"]}

    def test_folders_are_offered_by_size_without_the_finished_knowledge_base(self):
        for path in ("docs/specs/a.md", "docs/specs/b.docx", "docs/guide/c.md", "docs/kb/index.md", "manual/c.pdf", "build/ignored.md", "handbook/en/d.md"):
            self.put(path)
        self.put(".gitignore", "build/\n")
        rows = {row["folder"]: (row["readable"], row["other_formats"]) for row in documents.find_folders(self.code)}
        self.assertEqual((rows["docs"], rows["docs/specs"], rows["manual"]), ((2, 1), (1, 1), (0, 1)))
        # Everything below "handbook" sits in one folder, so only that folder is offered.
        self.assertEqual((rows["handbook/en"], "handbook" in rows), ((1, 0), False))
        self.assertFalse({"docs/kb", "build"} & rows.keys())

    def test_every_file_of_a_project_folder_is_read_or_has_a_reason(self):
        folder = "docs/references"
        for name, body in (("good.md", "# Rules\n\nOnly owners archive.\n"), ("copy.txt", "# Rules\n\nOnly owners archive.\n"),
                           ("empty.md", " \n"), ("latin.txt", b"caf\xe9"), ("large.md", "a" * (2 * 1024 * 1024 + 1)),
                           ("plan.docx", b"PK"), ("scan.pdf", b"%PDF-1.7"), ("logo.png", b"png")):
            self.put(f"{folder}/{name}", body)
        self.track(folder)
        self.put(f"{folder}/new.md", "Not added yet.\n")
        result = documents.check_folder(self.code, self.code / folder)
        self.assertEqual(result["readable"], ["copy.txt"])
        self.assertEqual((result["not_in_git"], result["other_files"], result["shared_with_project"]), (["new.md"], 1, True))
        self.assertEqual(set(self.reasons(result)),
                         {"good.md", "empty.md", "latin.txt", "large.md", "plan.docx", "scan.pdf"})
        self.assertIn("copy.txt", self.reasons(result)["good.md"])
        self.assertTrue(all(row["action"] for row in result["unread"]))

    def test_files_that_git_ignores_are_not_offered_for_git(self):
        self.put(".gitignore", "packages/\ndraft.md\n")
        for name in ("rules.md", "draft.md", "packages/tool/README.md"):
            self.put(name)
        self.track("rules.md", ".gitignore")
        result = documents.check_folder(self.code, self.code)
        self.assertEqual((result["readable"], result["not_in_git"], result["ignored_by_git"]),
                         (["rules.md"], [], ["draft.md", "packages"]))
        self.assertEqual(documents.check_folder(self.code, self.code / "packages/tool")["ignored_by_git"], ["."])

    def test_private_folder_needs_no_git(self):
        private = self.root / "private"
        self.put("rules.md", root=private)
        result = documents.check_folder(self.code, private)
        self.assertEqual((result["readable"], result["not_in_git"], result["shared_with_project"]), (["rules.md"], [], False))

    def test_pdf_is_converted_once_beside_the_original(self):
        private = self.root / "private"
        self.put("rules.pdf", b"%PDF-1.7", private)
        self.put("bad.pdf", b"%PDF-1.7", private)

        def convert(source, _, target):
            if source.name == "bad.pdf":
                raise ValueError("The PDF has no tagged structure")
            target.write_text("Converted rule.\n", encoding="utf-8")
            return dict.fromkeys(("figures", "filled_cells", "joined_rows", "empty_tables", "missing_word_count"), 0)

        with mock.patch.object(documents, "convert_pdf", side_effect=convert) as converter:
            first = documents.check_folder(self.code, private, self.root)
            second = documents.check_folder(self.code, private, self.root)
        self.assertEqual((first["readable"], [row["path"] for row in first["converted"]]), (["rules.md"], ["rules.md"]))
        self.assertIn("tagged", self.reasons(first)["bad.pdf"])
        self.assertEqual((second["readable"], second["converted"], converter.call_count), (["rules.md"], [], 3))

    def test_finished_knowledge_base_is_refused_and_skipped_in_a_parent_folder(self):
        self.put("docs/kb/index.md")
        self.put("docs/rules.md")
        self.track("docs")
        with self.assertRaisesRegex(ValueError, "cannot be its source"):
            documents.check_folder(self.code, self.code / "docs/kb")
        self.assertEqual(documents.check_folder(self.code, self.code / "docs")["readable"], ["rules.md"])

    def test_command_prints_the_result(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["check-documents", "--repo", str(self.code)])
        self.assertEqual((code, json.loads(output.getvalue())["status"]), (0, "found"))


if __name__ == "__main__":
    unittest.main()
