"""Text that a user or an agent reads must name only commands that exist."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
# A removed command keeps its place here, so that no later text brings it back.
REMOVED = ("setup", "build-knowledge", "curate")
CURRENT_TEXT = ("tools/knowledge_base/**/*.py", "tools/source_map/**/*.py", "plugins/kb/runtime/*.py",
                "plugins/kb/skills/**/*.py", "plugins/kb/skills/**/*.md")


def named(text: str, command: str) -> bool:
    return re.search(rf"kb[: ]{command}\b|[`/]{command}`|\b{command}`? skill\b", text) is not None


class CommandNamesTest(unittest.TestCase):
    def test_no_current_text_names_a_removed_command(self):
        wrong = [f"{path.relative_to(ROOT).as_posix()}: {command}" for pattern in CURRENT_TEXT
                 for path in ROOT.glob(pattern) for command in REMOVED
                 if path.parent.name != command and named(path.read_text(encoding="utf-8"), command)]
        self.assertEqual(wrong, [])

    def test_the_check_recognizes_the_usual_spellings(self):
        for text in ("Run kb:setup first", "use the `setup` skill", "see the setup skill", "kb setup: failed"):
            self.assertTrue(named(text, "setup"), text)
        self.assertFalse(named("a test setup and the setup of a compiler", "setup"))


if __name__ == "__main__":
    unittest.main()
