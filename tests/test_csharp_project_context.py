"""Validation tests for the reviewed compiler context boundary."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.dotnet.csharp.profile import _identity
from tools.source_map.adapters.dotnet.csharp.project_context import load_project_context
from tools.source_map.adapters.dotnet.csharp.roslyn import _decode, RoslynAdapterError


class ProjectContextTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.path = self.root / "context.json"

    def manifest(self, projects):
        self.path.write_text(json.dumps({"schema": 1, "projects": projects}), encoding="utf-8")
        return load_project_context(self.path, self.repo)

    def test_linked_source_preserves_scope_and_manifest_digest(self):
        first = {"name": "A", "paths": ["a/Target.cs"], "dependencies": []}
        second = {"name": "B", "paths": ["b/Caller.cs"], "dependencies": [],
                  "linked_paths": ["a/Target.cs"]}
        result = self.manifest([first, second])
        self.assertEqual(result.projects, (first, second))
        self.assertEqual(len(result.digest), 64)
        second["linked_paths"] = ["private/Secret.cs"]
        with self.assertRaisesRegex(ValueError, "Linked"):
            self.manifest([first, second])

    def test_rejects_duplicate_ownership_and_repository_metadata(self):
        first = {"name": "A", "paths": ["a/Target.cs"], "dependencies": []}
        second = {"name": "B", "paths": ["A/target.cs"], "dependencies": []}
        with self.assertRaisesRegex(ValueError, "ownership"):
            self.manifest([first, second])
        first["references"] = [str(self.repo / "Unreviewed.dll")]
        with self.assertRaisesRegex(ValueError, "regular DLLs"):
            self.manifest([first])

    def test_old_helper_cannot_silently_ignore_project_context(self):
        with self.assertRaisesRegex(RoslynAdapterError, "does not support"):
            _decode(b'{"files":[]}', {}, 2)


class CompilerIdentityTest(unittest.TestCase):
    def test_new_file_keeps_the_identity_and_a_new_define_changes_it(self):
        with TemporaryDirectory() as folder:
            settings = {"helper": str(Path(folder) / "RoslynHelper.exe"), "references": folder}

            def identity(**row):
                return _identity(settings, {}, [{"name": "App", "paths": ["a.cs"], "defines": [], **row}])

            self.assertEqual(identity(), identity(paths=["a.cs", "b.cs"]))
            self.assertNotEqual(identity(), identity(defines=["DEBUG"]))
