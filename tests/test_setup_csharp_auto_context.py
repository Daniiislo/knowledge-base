"""Exercise a clean staged setup for automatic project context review."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


_PLUGIN = os.environ.get("KB_TEST_AUTO_CONTEXT_PLUGIN")


@unittest.skipUnless(_PLUGIN and sys.platform == "win32", "Provide the staged project-aware plugin")
class SetupCsharpAutoContextTest(unittest.TestCase):
    def test_context_assumptions_need_review_and_metadata_edits_invalidate_it(self):
        with TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            source = repo / "src"
            source.mkdir()
            project = source / "A.csproj"
            body = '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFrameworks>net8.0;net7.0</TargetFrameworks><ImplicitUsings>enable</ImplicitUsings>{}</PropertyGroup></Project>'
            project.write_text(body.format(""), encoding="utf-8")
            (source / "A.cs").write_text(
                "public class A { public static void Hit() {} public static void Go() => Hit(); }",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(repo), "add", "src"], check=True)
            runner = Path(_PLUGIN) / "skills/init/run.py"
            args = [sys.executable, "-I", "-S", str(runner), "map", "--repo", str(repo), "--allow", "src"]

            def run(*extra):
                return subprocess.run([*args, *extra], text=True, capture_output=True, timeout=90)

            output = repo / "docs/kb/source-map.json"
            result = run()
            self.assertEqual(result.returncode, 3, result.stderr)
            plan = json.loads(result.stdout)
            self.assertEqual(plan["packages"], [])
            self.assertEqual(plan["csharp_context"]["mode"], "partial")
            self.assertFalse(output.exists())
            project.write_text(body.format("<DefineConstants>CHANGED</DefineConstants>"), encoding="utf-8")
            stale = run("--approve", plan["approval_id"])
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn("approved runtime plan changed", stale.stderr)
            self.assertFalse(output.exists())
            current = json.loads(run().stdout)
            approved = run("--approve", current["approval_id"])
            self.assertEqual(approved.returncode, 0, approved.stderr)
            data = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(any(edge["relation"] == "calls" for edge in data["edges"]))
