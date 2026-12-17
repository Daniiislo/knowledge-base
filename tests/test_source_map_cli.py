import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class SourceMapCliTest(unittest.TestCase):
    def test_build_is_repeatable_and_query_follows_direction_from_saved_graph(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src"
            source.mkdir()
            (source / "Demo.cs").write_text(
                "namespace Demo; class Worker { public void Hint() {} } "
                "class Runner { public void Run(Demo.Worker worker) { worker.Hint(); } }",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(root), "init", "--quiet"], check=True)
            subprocess.run(["git", "-C", str(root), "add", "--", "src"], check=True)
            cli = [sys.executable, "-B", "-m", "tools.source_map"]
            graph_file = root / "graph.json"
            second = root / "graph-copy.json"

            def build(destination, *, check=True):
                return subprocess.run(
                    [*cli, "build", "--repo", str(root), "--allow", "src",
                     "--output", str(destination)],
                    check=check, capture_output=True, text=True,
                )

            build(graph_file)
            build(second)
            original = graph_file.read_bytes()
            self.assertEqual(original, second.read_bytes())
            self.assertEqual(json.loads(original)["skipped"], [])
            self.assertNotEqual(build(graph_file, check=False).returncode, 0)
            self.assertEqual(graph_file.read_bytes(), original)

            read = subprocess.run(
                [*cli, "query", "--graph", str(graph_file), "--symbol", "Hint",
                 "--direction", "in", "--relation", "calls"],
                check=True, capture_output=True, text=True,
            )
            matches = json.loads(read.stdout)["matches"]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["node"]["name"], "Hint")
            self.assertEqual(
                [entry["neighbor"]["name"] for entry in matches[0]["incoming"]], ["Run"]
            )
            self.assertEqual(matches[0]["outgoing"], [])

    def test_partial_csharp_coverage_is_visible_in_saved_graph_and_query(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Broken.cs").write_text(
                "class Broken {\n  void Run() { int n = ; }\n}\n", encoding="utf-8"
            )
            (root / "Worker.cs").write_text(
                "class Worker {\n"
                "  void Done() {}\n"
                "  void Run() {\n"
                "    Done();\n"
                "    System.Action action = () => Done();\n"
                "  }\n"
                "}\n", encoding="utf-8"
            )
            subprocess.run(["git", "-C", str(root), "init", "--quiet"], check=True)
            subprocess.run(["git", "-C", str(root), "add", "--", "Broken.cs", "Worker.cs"],
                           check=True, capture_output=True)
            cli = [sys.executable, "-B", "-m", "tools.source_map"]
            path = root / "graph.json"
            subprocess.run([*cli, "build", "--repo", str(root), "--allow", "Broken.cs", "--allow", "Worker.cs",
                            "--output", str(path)], check=True, capture_output=True)
            graph = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([(d["path"], d["line"], d["reason"]) for d in graph.get("diagnostics", [])],
                             [("Broken.cs", 2, "syntax_error"),
                              ("Worker.cs", 5, "unsupported_anonymous_callable")])
            self.assertTrue(all(d["byte_column"] > 0 for d in graph["diagnostics"]))
            self.assertEqual(graph["skipped"], [])
            read = subprocess.run(
                [*cli, "query", "--graph", str(path), "--symbol", "Done", "--direction", "in",
                 "--relation", "calls"], check=True, capture_output=True, text=True
            )
            result = json.loads(read.stdout)
            incoming = result["matches"][0]["incoming"]
            self.assertEqual([(i["neighbor"]["name"], i["edge"]["line"]) for i in incoming],
                             [("Run", 4)])
            self.assertEqual(result["coverage"]["diagnostics"], graph["diagnostics"])
