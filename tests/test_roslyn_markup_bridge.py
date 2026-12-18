import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.adapters.dotnet.csharp.roslyn import extract_roslyn
from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.pipeline.build import build_graph


class RoslynMarkupBridgeTest(unittest.TestCase):
    def run_graph(self, *, context_known=True, unsafe_handler=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = {
                "App/App.csproj": "<Project />",
                "App/Page.aspx": ('<%@ Page CodeBehind="Page.aspx.cs" Inherits="Demo.Page" %>\n'
                                  '<asp:Button runat="server" OnClick="Click" />'),
                "App/Page.aspx.cs": "namespace Demo; public class Page { protected void Click(object s, System.EventArgs e) {} }",
                "App/Index.cshtml": "@page\n@model IndexModel",
                "App/Index.cshtml.cs": "namespace Demo; public class IndexModel {}",
            }
            for path, source in sources.items():
                destination = root / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(source, encoding="utf-8")
            subprocess.run(["git", "-C", directory, "init", "-q"], check=True)
            subprocess.run(["git", "-C", directory, "add", "--", *sources], check=True)
            def transport(payload):
                request = json.loads(payload)
                rows = []
                for file in request["files"]:
                    path = file["path"]
                    cls = "Page" if path.endswith(".aspx.cs") else "IndexModel"
                    declarations = [{"kind": "class", "name": cls, "namespace": "Demo",
                                     "qualified_name": "Demo." + cls, "line": 1, "byte_column": 30}]
                    members = []
                    if cls == "Page":
                        declarations.append({
                            "kind": "method", "name": "Click", "line": 1, "byte_column": 52,
                            "visibility": "protected", "static": False, "explicit_interface": False,
                            "generic_arity": 0, "return_type": "System.Void",
                            "parameters": [
                                {"name": "s", "declared_type": "System.Object", "ref_kind": "none",
                                 "optional": False, "is_params": False},
                                {"name": "e", "declared_type": "System.EventArgs",
                                 "ref_kind": "ref" if unsafe_handler else "none",
                                 "optional": False, "is_params": False},
                            ],
                        })
                        members.append({"owner": 0, "member": 1, "relation": "method"})
                    rows.append({"path": path, "declarations": declarations, "members": members,
                                 "calls": [], "diagnostics": [], "syntax_valid": True,
                                 "configuration_known": context_known})
                return json.dumps({"files": rows}).encode()
            adapter = BatchAdapter("csharp", frozenset({".cs"}),
                                   lambda inputs: extract_roslyn(inputs, transport=transport))
            return build_graph(root, allow=("App",), batch_adapters=(adapter,))

    def test_roslyn_facts_supply_real_framework_targets_without_legacy_csharp(self):
        graph = self.run_graph()
        nodes = {node["id"]: node for node in graph["nodes"]}
        hits = {(edge["relation"], nodes[edge["target"]]["name"]) for edge in graph["edges"]}
        self.assertIn(("code_behind_type", "Page"), hits)
        self.assertIn(("handles_event", "Click"), hits)
        self.assertIn(("view_model", "IndexModel"), hits)

    def test_unknown_configuration_and_unsupported_handler_shape_stay_unresolved(self):
        blocked = self.run_graph(context_known=False)
        self.assertFalse(any(edge["relation"] in {"code_behind_type", "handles_event", "view_model"}
                             for edge in blocked["edges"]))
        by_ref = self.run_graph(unsafe_handler=True)
        self.assertFalse(any(edge["relation"] == "handles_event" for edge in by_ref["edges"]))
