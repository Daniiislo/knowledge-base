"""Optional end-to-end test using an explicitly selected local Roslyn helper."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class RoslynCliTest(unittest.TestCase):
    @unittest.skipUnless(all(os.environ.get(name) for name in (
        "KB_TEST_ROSLYN_HELPER", "KB_TEST_ROSLYN_REFERENCES",
    )) and (not os.environ.get("KB_TEST_ROSLYN_HELPER", "").lower().endswith(".dll")
            or os.environ.get("KB_TEST_DOTNET")),
                        "Provide a trusted Roslyn helper and matching reference assemblies")
    def test_static_cross_file_overload_and_scope(self):
        with tempfile.TemporaryDirectory(prefix="kb-roslyn-cli-") as temp:
            root = Path(temp)
            subprocess.run(["git", "-C", temp, "init", "-q"], check=True)
            sources = {
                "Service.cs": (
                    "public class Service {\n"
                    "    public void Save(int count) { }\n"
                    "    public void Save(string text) { }\n}\n"
                ),
                "Use.cs": (
                    "public class Use {\n"
                    "    public void Run(Service service) {\n"
                    "        service.Save(1);\n"
                    "        service.Save(\"hello\");\n"
                    "        System.Console.WriteLine(1);\n"
                    "        Hidden.Do();\n"
                    "    }\n}\n"
                ),
                "Hidden.cs": "public static class Hidden { public static void Do() { } }\n",
                "App.csproj": "<Project />",
                "Page.aspx": ('<%@ Page CodeBehind="Page.aspx.cs" Inherits="Demo.Page" %>\n'
                              '<asp:Button runat="server" OnClick="Click" />'),
                "Page.aspx.cs": ("namespace Demo; public class Page { "
                                 "protected void Click(object s, System.EventArgs e) {} }"),
                "Index.cshtml": "@page\n@model IndexModel",
                "Index.cshtml.cs": "namespace Demo; public class IndexModel {}",

            }
            for path, source in sources.items():
                (root / path).write_text(source, encoding="utf-8")
            subprocess.run(["git", "-C", temp, "add", "--", *[name for name in sources if name != "Hidden.cs"]],
                           check=True)

            output = root / "graph.json"
            command = [sys.executable, "-B", "-m", "tools.source_map", "build",
                       "--repo", temp, "--output", str(output),
                       "--adapter", "csharp-roslyn"]
            for filename in sources:
                command += ["--allow", filename]
            for key, name in (("helper", "KB_TEST_ROSLYN_HELPER"), ("references", "KB_TEST_ROSLYN_REFERENCES")):
                command += ["--adapter-option", f"{key}={os.environ[name]}"]
            if os.environ["KB_TEST_ROSLYN_HELPER"].lower().endswith(".dll"):
                command += ["--adapter-option", f"dotnet={os.environ['KB_TEST_DOTNET']}"]
            completed = subprocess.run(command, capture_output=True, text=True, timeout=45)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            graph = json.loads(output.read_text(encoding="utf-8"))
            nodes = {n["id"]: n for n in graph["nodes"]}
            edges = {e["line"]: (nodes[e["target"]]["path"], nodes[e["target"]]["line"])
                     for e in graph["edges"] if e["relation"] == "calls" and e["path"] == "Use.cs"}
            self.assertEqual(edges, {3: ("Service.cs", 2), 4: ("Service.cs", 3)})
            self.assertNotIn("Hidden.cs", {node.get("path") for node in nodes.values()})
            observed = {c["line"]: c["resolution"] for c in graph["call_sites"] if c["path"] == "Use.cs"}
            self.assertEqual(observed, {3: "resolved", 4: "resolved", 5: "unresolved", 6: "unresolved"})
            framework = {(e["relation"], nodes[e["target"]]["name"]) for e in graph["edges"]}
            self.assertIn(("handles_event", "Click"), framework)
            self.assertIn(("view_model", "IndexModel"), framework)
