"""JavaScript navigation acceptance from syntax through the CLI graph."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


FIXTURE = Path(__file__).parent / "fixtures" / "javascript_navigation"


class JavaScriptNavigationTest(unittest.TestCase):
    def test_mixed_javascript_navigation_graph(self) -> None:
        with TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(FIXTURE, root, dirs_exist_ok=True)
            (root / "src/view.jsx").rename(root / "src/view.js")
            (root / "src/duplicate.jsx").rename(root / "src/duplicate.mjs")
            for git_args in (("init", "-q"), ("add", ".")):
                subprocess.run(("git", "-C", str(root), *git_args), check=True, capture_output=True)
            graph_file = root / "graph.json"
            for output in (graph_file, root / "second.json"):
                subprocess.run(
                    (sys.executable, "-B", "-m", "tools.source_map", "build",
                     "--repo", str(root), "--allow", "src", "--output", str(output)),
                    check=True,
                    capture_output=True,
                )
            self.assertEqual(graph_file.read_bytes(), (root / "second.json").read_bytes())
            graph = json.loads(graph_file.read_bytes())

        nodes = {node["id"]: node for node in graph["nodes"]}
        files = {node["path"]: node for node in nodes.values() if node["kind"] == "file"}
        self.assertEqual(len(files), 25)
        self.assertEqual(graph["skipped"], [])
        self.assertEqual({path for path, entry in files.items() if entry["language"] == "javascript"},
                         {path for path in files if not path.endswith(".ts")})
        self.assertEqual(
            {(d["path"], d["reason"]) for d in graph["diagnostics"]},
            {("src/trap.js", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/damaged.js", "syntax_error"),
             ("src/assertions.js", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/eval.js", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/with.js", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/import-equals.js", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/export-equals.js", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/import-attributes.mjs", "unsupported_or_ambiguous_javascript_syntax"),
             ("src/esm-in-cjs.cjs", "unsupported_or_ambiguous_javascript_syntax")},
        )

        # Match exact call-site coordinates and target identity, not just method names.
        calls = [
            (edge["path"], edge["line"], edge["byte_column"], nodes[edge["target"]]["path"],
             nodes[edge["target"]]["name"])
            for edge in graph["edges"] if edge["relation"] == "calls"
        ]
        expected = [
            ("src/classes.js", 5, 19, "src/classes.js", "save"),
            ("src/classes.js", 8, 15, "src/classes.js", "constructor"),
            ("src/classes.js", 9, 1, "src/classes.js", "go"),
            ("src/classes.js", 10, 20, "src/classes.js", "go"),
            ("src/browser.js", 3, 5, "src/browser.js", "render"),
            ("src/browser.js", 5, 20, "src/browser.js", "start"),
            ("src/consumer.ts", 2, 36, "src/service.js", "ping"),
            ("src/legacy.cjs", 2, 22, "src/legacy.cjs", "fallback"),
            ("src/main.mjs", 8, 5, "src/service.js", "ping"),
            ("src/main.mjs", 9, 5, "src/service.js", "service"),
            ("src/main.mjs", 10, 5, "src/service.js", "ping"),
            ("src/main.mjs", 11, 5, "src/service.js", "ping"),
            ("src/only-from-ts.ts", 2, 25, "src/contracts.ts", "typescriptOnly"),
            ("src/service.js", 2, 44, "src/service.js", "ping"),
            ("src/view.js", 2, 50, "src/service.js", "ping"),
        ]
        self.assertCountEqual(calls, expected)
        self.assertEqual(
            {(nodes[edge["source"]]["name"], nodes[edge["target"]]["name"])
             for edge in graph["edges"] if edge["relation"] == "inherits"},
            {("Child", "Base")},
        )
        self.assertEqual(
            {(edge["line"], edge["byte_column"]) for edge in graph["edges"]
             if edge["relation"] == "calls" and edge["path"] == "src/classes.js"
             and edge.get("conditional")},
            {(5, 19), (9, 1), (10, 20)},
        )
        for path, spelling, reason in (
            ("src/main.mjs", "./duplicate", "ambiguous_module"),
            ("src/runtime-check.js", "./contracts.js", "module_not_in_scanned_javascript"),
            ("src/asset-check.js", "./styles.css", "module_not_in_scanned_javascript"),
            ("src/outside-check.js", "../outside/target.js", "module_not_in_scanned_javascript"),
        ):
            ref = next(r for r in files[path]["module_references"] if r["specifier"] == spelling)
            self.assertEqual((ref["resolution"], ref["reason"]), ("unresolved", reason))
        sites = {(entry["path"], entry["line"], entry["name"]): entry for entry in graph["call_sites"]}
        self.assertNotIn(("src/trap.js", 2, "f"), sites)
        self.assertNotIn(("src/assertions.js", 2, "work!"), sites)
        self.assertEqual(sites["src/eval.js", 2, "save"]["reason"], "javascript_syntax_not_verified")
        for path in ("src/import-equals.js", "src/import-attributes.mjs", "src/esm-in-cjs.cjs"):
            self.assertNotIn("module_references", files[path])
        self.assertEqual(sites["src/classes.js", 11, "run"]["resolution"], "unresolved")
        self.assertEqual(sites["src/main.mjs", 17, "exact"]["resolution"], "unresolved")
        self.assertEqual(sites["src/legacy.cjs", 2, "require"]["resolution"], "unresolved")


if __name__ == "__main__":
    unittest.main()
