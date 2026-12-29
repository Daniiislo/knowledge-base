"""Installed-runner acceptance for setup's approval, scope, and graph contracts."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


OUTPUT = "docs/kb/source-map.json"
ROOT = Path(__file__).resolve().parents[1]
PLUGIN = os.environ.get("KB_TEST_SETUP_PLUGIN")
OFFLINE = os.environ.get("KB_TEST_SETUP_OFFLINE") == "1"


def _fixture(repo):
    # Keep independently navigable language scopes and an explicitly unapproved decoy.
    fixtures = {
        "src/cs/Coach.cs": "public class Coach { public void Hint() {} }\n",
        "src/cs/Session.cs": (
            "public class Session {\n"
            "    public void Run(Coach coach) { coach.Hint(); }\n"
            "}\n"
        ),
        "src/ui/Card.tsx": "export function Card() { return null; }\n",
        "src/ui/View.tsx": (
            'import { Card as Tile } from "./Card";\n'
            "export function View() { return <Tile />; }\n"
        ),
        "src/ignored/Ignore.tsx": "export function Ignored() { return null; }\n",
        "outside/Hidden.cs": "public class Hidden {}\n",
        "vite.config.js": "throw new Error('do not load project configuration');\n",
    }
    for relative, code in fixtures.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8")
    subprocess.run(("git", "-C", str(repo), "init", "-q"), check=True, capture_output=True)
    subprocess.run(("git", "-C", str(repo), "-c", "core.autocrlf=false", "add", "--", *fixtures),
                   check=True, capture_output=True)


def _status(repo):
    return subprocess.check_output(("git", "-C", str(repo), "status", "--short"), text=True)


def _setup(plugin, repo, cache, *, allow=("src",), exclude=("src/ignored",), approve=None):
    command = [sys.executable, "-I", "-S", str(plugin / "skills/init/run.py"), "map",
               "--repo", str(repo), "--cache", str(cache)]
    for argument, paths in (("--allow", allow), ("--exclude", exclude)):
        for path in paths:
            command.extend((argument, path))
    if approve is not None:
        command.extend(("--approve", approve))
    # Do not accidentally fulfill the cold plan from the actual user's home cache.
    env = os.environ.copy()
    home = str(repo.parent / "isolated-home")
    env.update(USERPROFILE=home, HOME=home, LOCALAPPDATA=home, APPDATA=home)
    return subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=240)


def _plan(test, result):
    test.assertEqual(result.returncode, 3, f"{result.stdout}\n{result.stderr}")
    plan = json.loads(result.stdout)
    test.assertEqual(plan["status"], "approval_required")
    test.assertRegex(plan["approval_id"], r"^[0-9a-f]{64}$")
    packages = plan["packages"]
    test.assertTrue(packages)
    test.assertEqual(len({item["id"] for item in packages}), len(packages))
    for item in packages:
        test.assertTrue(item["id"])
        test.assertTrue(item["version"])
        test.assertTrue(item["source"])
        test.assertGreater(item["size"], 0)
        test.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
    return plan


def _graph(test, repo, *, csharp_only=False):
    output = repo / OUTPUT
    original = output.read_bytes()
    graph = json.loads(original)
    nodes = {node["id"]: node for node in graph["nodes"]}
    paths = {node.get("path") for node in nodes.values()}
    test.assertNotIn("outside/Hidden.cs", paths)
    test.assertNotIn("src/ignored/Ignore.tsx", paths)
    test.assertNotIn("vite.config.js", paths)
    if csharp_only:
        test.assertNotIn("src/ui/View.tsx", paths)
    calls = [
        (nodes[edge["source"]]["name"], edge["path"], edge["line"],
         nodes[edge["target"]]["name"], nodes[edge["target"]]["path"])
        for edge in graph["edges"] if edge["relation"] == "calls"
    ]
    expected = [("Run", "src/cs/Session.cs", 2, "Hint", "src/cs/Coach.cs")]
    if not csharp_only:
        expected.append(("View", "src/ui/View.tsx", 2, "Card", "src/ui/Card.tsx"))
    test.assertCountEqual(calls, expected)

    # Check the public graph query, not a duplicate test implementation of query semantics.
    query = subprocess.run(
        [sys.executable, "-B", "-m", "tools.source_map", "query", "--graph", str(output),
         "--symbol", "Hint", "--direction", "in", "--relation", "calls"],
        cwd=ROOT, text=True, capture_output=True, timeout=60,
    )
    test.assertEqual(query.returncode, 0, query.stderr)
    matches = json.loads(query.stdout)["matches"]
    test.assertEqual([entry["neighbor"]["name"] for match in matches for entry in match["incoming"]], ["Run"])
    return original


@unittest.skipUnless(PLUGIN, "Stage the slim setup preview and supply KB_TEST_SETUP_PLUGIN")
class SetupWorkflowAcceptanceTest(unittest.TestCase):
    def test_cold_plan_no_write_csharp_only_and_changed_approval(self):
        plugin = Path(PLUGIN).resolve()
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo, cache = root / "repo", root / "absent-cache"
            _fixture(repo)
            baseline = _status(repo)
            mixed = _plan(self, _setup(plugin, repo, cache))
            repeated = _plan(self, _setup(plugin, repo, cache))
            self.assertEqual(mixed, repeated)
            csharp = _plan(self, _setup(plugin, repo, cache, allow=("src/cs",), exclude=()))
            mixed_ids = {item["id"] for item in mixed["packages"]}
            csharp_ids = {item["id"] for item in csharp["packages"]}
            self.assertEqual(csharp_ids, {"roslyn"})
            self.assertTrue({"roslyn", "typescript"} <= mixed_ids <= {"roslyn", "node", "typescript"})
            self.assertNotEqual(mixed["approval_id"], csharp["approval_id"])

            # A widening with the same requested packages still changes approved paths.
            widened = _plan(self, _setup(plugin, repo, cache, exclude=()))
            self.assertEqual(widened["packages"], mixed["packages"])
            self.assertNotEqual(widened["approval_id"], mixed["approval_id"])
            for token in (csharp["approval_id"], widened["approval_id"], "0" * 64):
                result = _setup(plugin, repo, cache, approve=token)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(cache.exists())
                self.assertFalse((repo / OUTPUT).exists())
            self.assertEqual(_status(repo), baseline)

    @unittest.skipUnless(OFFLINE, "Run only with a staged offline catalog explicitly approved for redemption")
    def test_approved_offline_catalog_initializes_and_reuses_verified_cache(self):
        plugin = Path(PLUGIN).resolve()
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo, cache, second = root / "first", root / "new-cache", root / "second"
            _fixture(repo)
            _fixture(second)
            plan = _plan(self, _setup(plugin, repo, cache))
            self.assertFalse(cache.exists())
            # Never redeem an HTTPS plan from this offline acceptance test.
            self.assertTrue(all(item["source"].startswith("assets/") for item in plan["packages"]))
            result = _setup(plugin, repo, cache, approve=plan["approval_id"])
            self.assertEqual(result.returncode, 0, f"{result.stdout}\n{result.stderr}")
            initial = _graph(self, repo)
            self.assertTrue(cache.is_dir())
            result = _setup(plugin, second, cache)
            self.assertEqual(result.returncode, 0, f"{result.stdout}\n{result.stderr}")
            self.assertEqual(_graph(self, second), initial)
            result = _setup(plugin, repo, cache)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((repo / OUTPUT).read_bytes(), initial)

            # A verified receipt must not authorize execution after a cached file changes.
            compiler = next(path for path in cache.rglob("typescript.js") if path.is_file())
            marker = b"tampered bytes that must never be executed"
            compiler.write_bytes(marker)
            third = root / "third"
            _fixture(third)
            result = _setup(plugin, third, cache)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((third / OUTPUT).exists())
            self.assertEqual(compiler.read_bytes(), marker)


            # A broken TS cache cannot block a C#-only graph or prompt for TS packages.
            result = _setup(plugin, third, cache, allow=("src/cs",), exclude=())
            self.assertEqual(result.returncode, 0, f"{result.stdout}\n{result.stderr}")
            _graph(self, third, csharp_only=True)
