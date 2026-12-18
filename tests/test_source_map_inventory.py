from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.pipeline.inventory import list_source_paths


class SourceInventoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "--quiet")

    def git(self, *args, data=None):
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            input=data,
            capture_output=True,
            check=True,
        ).stdout

    def put(self, path, *, tracked=True):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("fixture content", encoding="utf-8")
        if tracked:
            self.git("add", "--", path)

    def test_includes_only_tracked_paths_inside_the_allowed_directory(self):
        self.put("src/Session Notes.cs")
        self.put("docs/Outside.cs")
        self.put("src-copy/Neighbor.ts")
        self.put("src/Untracked.ts", tracked=False)

        self.assertEqual(
            list_source_paths(self.root, allow=("src",)),
            ["src/Session Notes.cs"],
        )

    def test_file_scope_and_exclusion_take_precedence(self):
        self.put("src/Session.cs")
        self.put("src/generated/Map.cs")
        self.put("docs/Allowed.ts")
        self.put("docs/Other.ts")

        self.assertEqual(
            list_source_paths(
                self.root, allow=("src", "docs/Allowed.ts"), exclude=("src/generated",)
            ),
            ["docs/Allowed.ts", "src/Session.cs"],
        )

    def test_does_not_include_a_tracked_symlink(self):
        self.put("src/Session.cs")
        oid = self.git("hash-object", "-w", "--stdin", data=b"../outside.cs").strip()
        self.git(
            "update-index", "--add", "--cacheinfo",
            "120000," + oid.decode("ascii") + ",src/Linked.cs",
        )

        self.assertEqual(
            list_source_paths(self.root, allow=("src",)), ["src/Session.cs"]
        )

    def test_requires_an_explicit_relative_scope(self):
        for scopes in ((), (".",), ("../other",), ("/src",), ("C:/src",)):
            with self.subTest(scopes=scopes), self.assertRaises(ValueError):
                list_source_paths(self.root, allow=scopes)

    def test_requires_the_actual_repository_root(self):
        (self.root / "subdir").mkdir()

        with self.assertRaisesRegex(ValueError, "repository root"):
            list_source_paths(self.root / "subdir", allow=("src",))
