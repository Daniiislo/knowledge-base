from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory
import unittest

from roslyn_test_support import has_roslyn, roslyn_adapters


PAGE = b'\xef\xbb\xbf<%@ Page CodeBehind="View.aspx.CS" Inherits="Demo.View" MasterPageFile="~/Site.master" %>\r\n' + """<%@ Register Src="~/Widgets/Badge.ascx" TagName="Badge" TagPrefix="demo" %>
<%@ Register Src="~/Widgets/Badge.ascx" TagName="Conflicting" TagPrefix="demo" %>
<%@ Register Src="~/Widgets/Other.ascx" TagName="Conflicting" TagPrefix="demo" %>
<asp:Button runat="server" OnClick="Save" OnClientClick="Never" />
<demo:Badge runat="server" />
<demo:Conflicting runat="server" />
<asp:Button runat="server" OnClick="Overload" />
<asp:Button runat="server" OnClick="save" />
<asp:Button OnClick="Never" />
<asp:Button runat="server" OnClick="<%# Eval('pending') %>" />
<!-- <asp:Button runat="server" OnClick="Never" /> -->
<%-- <asp:Button runat="server" OnClick="Never" /> --%>
<script src="../Scripts/ui.js">var hidden = '<asp:Button runat="server" OnClick="Never" />';</script>
<style>.a { content: '<asp:Button runat="server" OnClick="Never" />'; }</style>
<link rel="stylesheet" href="../Styles/site.css" />
<link rel="stylesheet" href="/Styles/site.css" />
<link rel="stylesheet" href="../../../outside/private.css" />
<script src="https://example.invalid/fake?secret=never-publish"></script>
<asp:Button runat="server" OnClick="Save" OnClick="Never" />
<asp:Button runat="server" OnClick="FromBase" />
<asp:Button runat="server" OnClick="Static" />
<asp:Button runat="server" OnClick="WrongReturn" />
<asp:Button runat="server" OnClick="WrongArgs" />
<asp:Button runat="server" OnClick="WrongModifier" />
<asp:ImageButton runat="server" OnClick="Image" />
<input type="text" runat="server" OnServerClick="Save" />
<script runat="server" runat="client" src="../Scripts/ui.js"></script>
<link rel="stylesheet" runat="<%# CurrentMode %>" href="../Styles/site.css" />
<template><!-- </template> --><template></template><script>var s = "</template>";</script><svg><![CDATA[</template>]]></svg>
<asp:Button runat="server" OnClick="Save" />
</template>
""".encode("utf-8")
CODE = """namespace Demo {
    class Base { protected void FromBase(object sender, System.EventArgs e) {} }
    partial class View : Base {
        protected void Save(object sender, System.EventArgs e) {}
        protected void Overload(object sender, System.EventArgs e) {}
        protected void Overload() {}
        protected static void Static(object sender, System.EventArgs e) {}
        protected void Never() {}
        protected int WrongReturn(object sender, System.EventArgs e) { return 0; }
        protected void WrongArgs(int sender, int e) {}
        protected void WrongModifier(object sender, ref System.EventArgs e) {}
        protected void Image(object sender, System.Web.UI.ImageClickEventArgs e) {}
    }
}
"""

FIXTURES = {
    "app/app.csproj": "<Project><Secret>never-publish</Secret></Project>",
    "app/Site.master": '<%@ Master CodeFile="Site.master.cs" Inherits="Demo.Master" %>',
    "app/Site.master.cs": "namespace Demo { partial class Master {} }",
    "app/Pages/View.aspx": PAGE,
    "app/Pages/View.aspx.cs": CODE,
    "app/FrameworkTypes.cs": "namespace System.Web.UI { public class ImageClickEventArgs {} }",
    "app/Pages/Standalone.aspx": '<%@ Page Inherits="Demo.View" %>\n<asp:Button runat="server" OnClick="Save" />',
    "app/Pages/TypeMismatch.aspx": '<%@ Page CodeBehind="View.aspx.cs" Inherits="Demo.view" %>',
    "app/Pages/WrongLanguage.aspx": '<%@ Page Language="VB" CodeBehind="View.aspx.cs" Inherits="Demo.View" %>',
    "app/Pages/Truncated.aspx": '<%@ Page Inherits="Demo.View" CodeBehind="View.aspx.cs"',
    "app/Widgets/Badge.ascx": '<%@ Control CodeFile="Badge.ascx.cs" Inherits="Demo.Badge" %>',
    "app/Widgets/Badge.ascx.cs": "namespace Demo { partial class Badge {} }",
    "app/Widgets/Other.ascx": "<%@ Control %>",
    "app/Scripts/ui.js": "function boot() {}",
    "app/Styles/site.css": "body { color: #234; }",
    "app/nested/nested.csproj": "<Project />",
    "app/nested/Site.master": "<%@ Master %>",
    "app/nested/Pages/Sub.aspx": '<%@ Page MasterPageFile="~/Site.master" %>',
    "app/nested/duplicate/duplicate1.csproj": "<Project />",
    "app/nested/duplicate/duplicate2.csproj": "<Project />",
    "app/nested/duplicate/Sub.aspx": '<%@ Page MasterPageFile="~/Site.master" %>',
    "separate/NoMarker.aspx": '<%@ Page MasterPageFile="~/Site.master" %>',
    "outside/private.css": "h1 { margin: 0; }",
}


class WebFormsNavigationTest(unittest.TestCase):
    def test_unknown_declaration_cannot_end_an_inert_template(self) -> None:
        from tools.source_map.adapters.dotnet.webforms.extract import read_file_facts

        source = b"""<template><?instruction "</template>">
<asp:Button runat="server" OnClick="Save" />
</template>"""
        facts = read_file_facts(source)
        self.assertEqual(facts.resolver_data.references, [])
        self.assertEqual([item.reason for item in facts.diagnostics], ["unterminated_markup"])

    @unittest.skipUnless(has_roslyn(), "Requires a trusted Roslyn helper and references")
    def test_webforms_exact_evidence(self) -> None:
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for relative, value in FIXTURES.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value.encode("utf-8") if isinstance(value, str) else value)
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            # Exercise markup links against facts from the actual compiler.
            from tools.source_map.pipeline.build import build_graph
            graph = build_graph(root, allow=("app", "separate"), batch_adapters=roslyn_adapters())
            raw = json.dumps(graph, sort_keys=True).encode("utf-8")
            repeated = build_graph(root, allow=("app", "separate"), batch_adapters=roslyn_adapters())
            self.assertEqual(raw, json.dumps(repeated, sort_keys=True).encode("utf-8"))

        self.assertNotIn(b"never-publish", raw)
        self.assertNotIn(b"Eval(", raw)
        nodes = {node["id"]: node for node in graph["nodes"]}
        files = {node["path"]: node for node in nodes.values() if node["kind"] == "file"}
        self.assertNotIn("outside/private.css", files)
        markup = {path: node for path, node in files.items() if node.get("language") == "webforms"}
        self.assertEqual(len(markup), 12)
        edges = [
            (edge["path"], edge["line"], edge["relation"], nodes[edge["target"]]["path"],
             nodes[edge["target"]]["name"])
            for edge in graph["edges"] if edge["source"] in {node["id"] for node in markup.values()}
        ]
        self.assertCountEqual(edges, [
            ("app/Pages/TypeMismatch.aspx", 1, "code_behind", "app/Pages/View.aspx.cs", "View.aspx.cs"),
            ("app/Pages/View.aspx", 1, "code_behind", "app/Pages/View.aspx.cs", "View.aspx.cs"),
            ("app/Pages/View.aspx", 1, "code_behind_type", "app/Pages/View.aspx.cs", "View"),
            ("app/Pages/View.aspx", 1, "master_page", "app/Site.master", "Site.master"),
            ("app/Pages/View.aspx", 2, "registers_control", "app/Widgets/Badge.ascx", "Badge.ascx"),
            ("app/Pages/View.aspx", 5, "handles_event", "app/Pages/View.aspx.cs", "Save"),
            ("app/Pages/View.aspx", 6, "uses_control", "app/Widgets/Badge.ascx", "Badge.ascx"),
            ("app/Pages/View.aspx", 14, "script", "app/Scripts/ui.js", "ui.js"),
            ("app/Pages/View.aspx", 16, "stylesheet", "app/Styles/site.css", "site.css"),
            ("app/Pages/View.aspx", 26, "handles_event", "app/Pages/View.aspx.cs", "Image"),
            ("app/Site.master", 1, "code_behind", "app/Site.master.cs", "Site.master.cs"),
            ("app/Site.master", 1, "code_behind_type", "app/Site.master.cs", "Master"),
            ("app/Widgets/Badge.ascx", 1, "code_behind", "app/Widgets/Badge.ascx.cs", "Badge.ascx.cs"),
            ("app/Widgets/Badge.ascx", 1, "code_behind_type", "app/Widgets/Badge.ascx.cs", "Badge"),
            ("app/nested/Pages/Sub.aspx", 1, "master_page", "app/nested/Site.master", "Site.master"),
        ])
        view = markup["app/Pages/View.aspx"]
        refs = {(item["line"], item["kind"]): item for item in view["markup_references"]}
        self.assertEqual(refs[1, "code_behind"]["byte_column"], 13)
        self.assertEqual(refs[7, "uses_control"]["reason"], "ambiguous_control_registration")
        self.assertEqual(refs[8, "handles_event"]["reason"], "ambiguous_event_handler")
        self.assertEqual(refs[9, "handles_event"]["reason"], "no_declared_event_handler")
        self.assertNotIn((10, "handles_event"), refs)
        self.assertEqual(refs[11, "handles_event"]["reason"], "non_literal_reference")
        self.assertEqual(refs[17, "stylesheet"]["reason"], "non_literal_reference")
        self.assertEqual(refs[18, "stylesheet"]["reason"], "non_literal_reference")
        self.assertEqual(refs[20, "handles_event"]["reason"], "ambiguous_attribute")
        self.assertEqual(refs[21, "handles_event"]["reason"], "no_declared_event_handler")
        for line in (22, 23, 24, 25):
            self.assertEqual(refs[line, "handles_event"]["reason"], "no_declared_event_handler")
        self.assertNotIn((27, "handles_event"), refs)
        self.assertNotIn((28, "script"), refs)
        self.assertNotIn((29, "stylesheet"), refs)
        self.assertNotIn((31, "handles_event"), refs)
        for path, reason in (
            ("app/nested/duplicate/Sub.aspx", "ambiguous_application_root"),
            ("separate/NoMarker.aspx", "unknown_application_root"),
        ):
            self.assertEqual(markup[path]["markup_references"][0]["reason"], reason)
        mismatch = markup["app/Pages/TypeMismatch.aspx"]["markup_references"]
        self.assertEqual(mismatch[1]["reason"], "no_declared_code_behind_type")
        self.assertTrue(any(d["path"] == "app/Pages/Truncated.aspx"
                            and d["reason"] == "unterminated_markup" for d in graph["diagnostics"]))
