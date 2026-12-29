"""A computer that cannot build a Knowledge Base must be told so before the first question."""

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/kb"))
from runtime import computer  # noqa: E402


class ComputerCheckTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for part in ("source_map", "knowledge_base"):
            path = self.root / "plugin/engine/tools" / part / "__main__.py"
            path.parent.mkdir(parents=True)
            path.write_text("", encoding="utf-8")
        (self.root / "project/.git").mkdir(parents=True)

    def check(self, *, plugin="plugin", repo="project", system="win32", version=(3, 14, 0), bits=8, git=True):
        with (mock.patch.object(computer.sys, "platform", system),
              mock.patch.object(computer.sys, "version_info", version),
              mock.patch.object(computer.platform, "machine", return_value="AMD64"),
              mock.patch.object(computer.struct, "calcsize", return_value=bits),
              mock.patch.object(computer, "_git_is_installed", return_value=git)):
            return [row["need"] for row in computer.missing(str(self.root / plugin), str(self.root / repo))]

    def test_ready_computer_misses_nothing(self):
        self.assertEqual(self.check(), [])

    def test_everything_missing_is_reported_at_once(self):
        needs = self.check(plugin="other", repo="other", version=(3, 9, 1), bits=4, git=False)
        self.assertEqual(len(needs), 4)
        for word in ("Python", "Git for Windows", "engine", "Git project"):
            self.assertTrue(any(word in need for need in needs), word)

    def test_another_system_is_not_asked_for_git_for_windows(self):
        self.assertEqual(self.check(system="darwin"), ["Windows x64"])

    def test_installed_runner_answers_as_one_json_line_with_an_action_for_each_row(self):
        result = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "plugins/kb/skills/init/run.py"),
                                 "check-computer", "--repo", str(self.root / "project")], capture_output=True, text=True)
        answer = json.loads(result.stdout)
        # The source folder has no engine, so it is never ready.
        self.assertEqual((result.returncode, answer["status"]), (1, "not_ready"))
        self.assertTrue(all(row["need"] and row["found"] and row["action"] for row in answer["missing"]))

    def test_check_and_runner_load_on_an_old_python(self):
        for path in ("runtime/computer.py", "skills/init/run.py"):
            source = (ROOT / "plugins/kb" / path).read_text(encoding="utf-8")
            ast.parse(source, feature_version=(3, 7))
            self.assertNotRegex(source, r"\bf[\"']")


if __name__ == "__main__":
    unittest.main()
