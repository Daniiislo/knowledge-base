"""Assert source-level binding on cases the retired heuristic path could not prove."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from roslyn_test_support import has_roslyn, roslyn_adapters
from tools.source_map.pipeline.build import build_graph


@unittest.skipUnless(has_roslyn(), "Requires a trusted Roslyn helper and references")
class RoslynBindingRegressionTest(unittest.TestCase):
    def test_generic_overloads_inherited_method_and_nullable_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "Declarations.cs").write_text(
                "namespace Demo;\n"
                "public struct Value { public void Ping() {} }\n"
                "public static class Extensions { public static void Ping(this Value? value) {} }\n"
                "public class Base { public void Send(object value) {} }\n"
                "public class Worker : Base {\n"
                "    public void Send(int value) {}\n"
                "    public T Echo<T>(T value) => value;\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "Use.CS").write_text(
                "namespace Demo;\n"
                "public class Caller {\n"
                "    public void Run(Value? item, Worker worker) {\n"
                "        item.Ping();\n"
                '        worker.Send("text");\n'
                "        worker.Send(3);\n"
                "        worker.Echo<int>(4);\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", folder, "init", "-q"], check=True)
            subprocess.run(["git", "-C", folder, "add", "--", "Declarations.cs", "Use.CS"],
                           check=True, capture_output=True)
            graph = build_graph(root, allow=("Declarations.cs", "Use.CS"), batch_adapters=roslyn_adapters())
            nodes = {n["id"]: n for n in graph["nodes"]}
            targets = [(e["line"], nodes[e["target"]]["name"], nodes[e["target"]]["path"],
                        nodes[e["target"]]["line"])
                       for e in graph["edges"] if e["relation"] == "calls"]
            self.assertCountEqual(targets, [
                (4, "Ping", "Declarations.cs", 3),
                (5, "Send", "Declarations.cs", 4),
                (6, "Send", "Declarations.cs", 6),
                (7, "Echo", "Declarations.cs", 7),
            ])
