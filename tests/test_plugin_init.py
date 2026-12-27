"""Acceptance checks for the shared plugin init entry point."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "plugins/kb/skills/init/run.py"


class PluginInitTest(unittest.TestCase):
    def run_launcher(self, launcher, repo, *options):
        # Use the invocation documented by the shared skill, not the library API.
        return subprocess.run(
            [sys.executable, "-I", "-S", str(launcher), "--repo", str(repo), "--allow", "src", *options],
            capture_output=True, text=True, timeout=60,
        )

    def test_unassembled_plugin_explains_missing_payload_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            result = self.run_launcher(LAUNCHER, repo)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("preview engine is missing", result.stderr)
            self.assertFalse((repo / "docs/kb/source-map.json").exists())

    @unittest.skipUnless(os.environ.get("KB_TEST_INIT_PLUGIN"), "Stage the Windows x64 preview")
    def test_staged_plugin_writes_exact_cross_file_edge_without_overwriting(self):
        launcher = Path(os.environ["KB_TEST_INIT_PLUGIN"]) / "skills/init/run.py"
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            (repo / "src").mkdir()
            fixtures = {
                "src/Coach.cs": "public class Coach { public void Hint() {} }",
                "src/Session.cs": (
                    "public class Session {\n"
                    "    public void Run(Coach coach) { coach.Hint(); }\n"
                    "}\n"
                ),
                "Hidden.cs": "public class Hidden {}",
            }
            for name, code in fixtures.items():
                (repo / name).write_text(code, encoding="utf-8")
            subprocess.run(["git", "init", "-q", temp], check=True)
            subprocess.run(["git", "-C", temp, "add", "--", *fixtures], check=True)

            result = self.run_launcher(launcher, repo)
            self.assertEqual(result.returncode, 0, result.stderr)
            output = repo / "docs/kb/source-map.json"
            before = output.read_bytes()
            graph = json.loads(before)
            nodes = {n["id"]: n for n in graph["nodes"]}
            self.assertNotIn("Hidden.cs", {n.get("path") for n in nodes.values()})
            self.assertEqual(
                [(nodes[e["source"]]["name"], e["path"], e["line"],
                  nodes[e["target"]]["name"], nodes[e["target"]]["path"])
                 for e in graph["edges"] if e["relation"] == "calls"],
                [("Run", "src/Session.cs", 2, "Hint", "src/Coach.cs")],
            )
            retry = self.run_launcher(launcher, repo)
            self.assertNotEqual(retry.returncode, 0)
            self.assertIn("already exists", retry.stderr)
            self.assertEqual(output.read_bytes(), before)

            # A code change needs an explicit request. A failed run must keep the last good map.
            (repo / "src/Session.cs").write_text("public class Session { public void Stop() {} }", encoding="utf-8")
            broken = self.run_launcher(launcher, repo, "--replace-map", "--exclude", "src")
            self.assertNotEqual(broken.returncode, 0)
            self.assertEqual(output.read_bytes(), before)
            replaced = self.run_launcher(launcher, repo, "--replace-map")
            self.assertEqual(replaced.returncode, 0, replaced.stderr)
            names = {node.get("name") for node in json.loads(output.read_bytes())["nodes"]}
            self.assertTrue("Stop" in names and "Run" not in names)
            self.assertEqual([path.name for path in output.parent.iterdir()], ["source-map.json"])
