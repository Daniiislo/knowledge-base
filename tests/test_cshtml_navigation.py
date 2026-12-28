"""Razor view acceptance: real CLI, exact edges, and conservative negatives."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from roslyn_test_support import has_roslyn, roslyn_adapters


PAGE = b'\xef\xbb\xbf@page "{handler?}"\r\n@model IndexModel\r\n' + """@{ Layout = "../Shared/_Layout.cshtml"; }
<partial name="_Local.cshtml" />
<partial name="_Shared" />
<partial name="_Duplicate" />
<partial name="@Model.CurrentPartial" />
<partial name="~/../other/Pages/_Other.cshtml" />
<partial name="secret-looking/path?key=never-disclose" />
<link href="~/css/site.css" rel="stylesheet" />
<script src="~/scripts/site.js"></script>
<img src="~/images/logo.svg"/>
@* <partial name="_Local.cshtml" /> *@
<!-- <partial name="_Local.cshtml" /> -->
@@model Fake
@{ var hidden = "<partial name='_Local.cshtml' />"; }
@Html.Raw("<partial name='_Local.cshtml' />")
@if (Model.Show) {
  <partial name="_Local.cshtml" />
}
else {
  <partial name="_Local.cshtml" />
}
<script>const x = "<partial name='_Local.cshtml' />";</script>
<template><template></template><svg><![CDATA[</template>]]></svg>
  <partial name="_Local.cshtml" />
</template>
""".encode("utf-8")

SOURCES = {
    "app/Main.csproj": "<Project />",
    "app/Pages/Catalog/Index.cshtml": PAGE,
    "app/Pages/Catalog/Index.cshtml.cs": "namespace Demo.Catalog; public class IndexModel {}",
    "app/Pages/Other/Index.cshtml.cs": "namespace Demo.Other; public class IndexModel {}",
    "app/Pages/Catalog/_Local.cshtml": "<p>Example</p>",
    "app/Pages/Catalog/_Duplicate.cshtml": "<p>One</p>",
    "app/Pages/Shared/_Duplicate.cshtml": "<p>Two</p>",
    "app/Pages/Shared/_Shared.cshtml": "<p>Shared</p>",
    "app/Pages/Shared/_Layout.cshtml": "<p>Layout</p>",
    "app/Views/Orders/Details.cshtml": '''@using Demo.Orders
@model Receipt
<partial name="_Detail.cshtml" />
''',
    "app/Views/Orders/_Detail.cshtml": "<p>Item</p>",
    "app/Views/Shared/_Detail.cshtml": "<p>Not an explicit candidate</p>",
    "app/Views/Orders/Qualified.cshtml": "@model Demo.Orders.Receipt",
    "app/Views/Orders/NoUsing.cshtml": "@model Receipt",
    "app/Views/Orders/Ambiguous.cshtml": "@using Demo.Orders\n@using Demo.Archive\n@model Receipt",
    "app/Views/Orders/Alias.cshtml": "@using Demo.Orders\n@using Receipt = Demo.Archive.Receipt\n@model Receipt",
    "app/Views/Orders/Conditional.cshtml": '''@{ Layout = "../Shared/_Layout.cshtml"; }
@{ if (Model.Show) { Layout = "../Shared/_Other.cshtml"; } }
''',
    "app/Views/Shared/_Layout.cshtml": "<p>Layout</p>",
    "app/Views/Shared/_Other.cshtml": "<p>Alternate</p>",
    "app/Domain/Receipts.cs": "namespace Demo.Orders { public class Receipt {} } namespace Demo.Archive { public class Receipt {} }",
    "app/wwwroot/css/site.css": "body { color: #234; }",
    "app/wwwroot/scripts/site.js": "function boot() {}",
    "app/wwwroot/images/logo.svg": "<svg />",
    "app/css/legacy.css": "body {}",
    "app/Views/Orders/Resources.cshtml": '<link href="~/css/legacy.css" rel="stylesheet" /><link href="../css/site.css" rel="stylesheet" />',
    "app/Components/Unchanged.razor": "@code { string Value; }",
    "other/Other.csproj": "<Project />",
    "other/Pages/_Other.cshtml": "<p>Foreign</p>",
}


class RazorViewNavigationTest(unittest.TestCase):
    def test_embedded_code_fences_are_not_markup(self) -> None:
        from tools.source_map.adapters.dotnet.razor.cshtml.extract import read_file_facts

        cases = (
            b"""@Model?["<partial name='_Fake' />"]""",
            b"""@await Html.Raw ("<partial name='_Fake' />")""",
            b"""@if (show) { <div>don't balance } text</div><partial name="_Fake" /> }""",
            b"""@if (show) { <p>Shown</p> } /* trivia */ else { <partial name="_Fake" /> }""",
            b"""@do { <p>Shown</p> } while (Loop("<partial name='_Fake' />"));""",
            b"""@if (show) {
@:one-line markup }
<partial name="_Fake" />
}""",
            b"""@if (show) { <div><![CDATA[} </div>]]>@Foo("</div>")</div><partial name="_Fake"/> }""",
            b"""@if (show) { <p>@await DoAsync("</p>}")</p><partial name="_Fake" /> }""",
            b"""@if (show) { <p>@await Html.DoAsync("</p>}")</p><partial name="_Fake" /> }""",
            b"""<script><!-- </script> --><partial name="_Fake" /></script>""",
            b"""<template>@* </template> *@<partial name="_Fake" /></template>""",
            b"""<div title="@Make("q > <partial name='_Fake' />")"></div>""",
            b"""@{ var text = "@*"; }""",
        )
        for source in cases:
            with self.subTest(source=source):
                valid = b'\n<partial name="_Real.cshtml" />'
                facts = read_file_facts(source + valid)
                self.assertFalse(facts.diagnostics)
                self.assertEqual([ref.value for ref in facts.resolver_data.references], ["_Real.cshtml"])

        # Never normalize text inside a C# string to a different literal path.
        layout = read_file_facts(b'@{ Layout = "~/Views/Shared/A@*hidden*@.cshtml"; }')
        self.assertIsNone(layout.resolver_data.references[0].value)
        malformed = read_file_facts(b'@if (x) { <!DOCTYPE unknown><partial name="_Fake" /> }')
        self.assertTrue(malformed.diagnostics)
        self.assertFalse(malformed.resolver_data.references)

    def test_imports_file_names_the_models_of_the_views_below_it(self) -> None:
        from tools.source_map.models import BatchFileFacts, CsharpMarkupFacts, FileFacts
        from tools.source_map.pipeline.batch import BatchAdapter
        from tools.source_map.pipeline.build import build_graph

        def extract(sources):
            # The compiler helper is not available everywhere, so state what it reports for these two files.
            return {path: BatchFileFacts(FileFacts(
                "csharp", [("class", "Bill", 1)], metadata={0: {"qualified_name": f"{Path(path).stem}.Bill"}},
                csharp_markup=CsharpMarkupFacts(True))) for path in sources}

        files = {"app/App.csproj": "<Project />", "app/Shop.Orders.cs": "", "app/Shop.Archive.cs": "",
                 "app/Views/_ViewImports.cshtml": "@using Shop.Orders\n@addTagHelper *, Some.Helpers\n",
                 "app/Views/Pay/Index.cshtml": "@model Bill\n<p></p>", "app/Other/Index.cshtml": "@model Bill\n<p></p>",
                 "app/Views/Old/_ViewImports.cshtml": "@using Shop.Archive\n", "app/Views/Old/Index.cshtml": "@model Bill\n<p></p>"}
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            for name, body in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(body, encoding="utf-8")
            for args in (("init", "-q"), ("add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            graph = build_graph(root, allow=("app",), batch_adapters=(BatchAdapter("csharp", frozenset({".cs"}), extract),))
        nodes = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual([(edge["path"], nodes[edge["target"]]["path"]) for edge in graph["edges"]
                          if edge["relation"] == "view_model"], [("app/Views/Pay/Index.cshtml", "app/Shop.Orders.cs")])
        # A folder outside Views does not inherit the line, and two imported classes of one name stay ambiguous.
        self.assertEqual({node["path"]: node["markup_references"][0].get("reason") for node in nodes.values()
                          if "markup_references" in node},
                         {"app/Views/Pay/Index.cshtml": None, "app/Other/Index.cshtml": "model_not_verified",
                          "app/Views/Old/Index.cshtml": "ambiguous_model"})

    @unittest.skipUnless(has_roslyn(), "Requires a trusted Roslyn helper and references")
    def test_cshtml_contract(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, text in SOURCES.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            # Exercise markup links against facts from the actual compiler.
            from tools.source_map.pipeline.build import build_graph
            graph = build_graph(root, allow=("app", "other"), batch_adapters=roslyn_adapters())
            raw = json.dumps(graph, sort_keys=True).encode("utf-8")
            repeated = build_graph(root, allow=("app", "other"), batch_adapters=roslyn_adapters())
            self.assertEqual(raw, json.dumps(repeated, sort_keys=True).encode("utf-8"))
        self.assertNotIn(b"never-disclose", raw)
        nodes = {node["id"]: node for node in graph["nodes"]}
        views = {node["path"]: node for node in nodes.values() if node.get("language") == "razor_view" and node["kind"] == "file"}
        self.assertEqual(len(views), 18)
        view_ids = {node["id"] for node in views.values()}
        edges = [
            (edge["path"], edge["line"], edge["relation"], nodes[edge["target"]]["path"],
             nodes[edge["target"]]["name"])
            for edge in graph["edges"] if edge["source"] in view_ids
        ]
        index = "app/Pages/Catalog/Index.cshtml"
        self.assertCountEqual(edges, [
            (index, 1, "contains", index, "ANY /Catalog/{handler?}"),
            (index, 1, "contains", index, "ANY /Catalog/Index/{handler?}"),
            (index, 2, "view_model", f"{index}.cs", "IndexModel"),
            (index, 3, "view_layout", "app/Pages/Shared/_Layout.cshtml", "_Layout.cshtml"),
            (index, 4, "view_partial", "app/Pages/Catalog/_Local.cshtml", "_Local.cshtml"),
            (index, 5, "view_partial", "app/Pages/Shared/_Shared.cshtml", "_Shared.cshtml"),
            (index, 10, "stylesheet", "app/wwwroot/css/site.css", "site.css"),
            (index, 11, "script", "app/wwwroot/scripts/site.js", "site.js"),
            (index, 12, "image", "app/wwwroot/images/logo.svg", "logo.svg"),
            ("app/Views/Orders/Details.cshtml", 2, "view_model", "app/Domain/Receipts.cs", "Receipt"),
            ("app/Views/Orders/Details.cshtml", 3, "view_partial", "app/Views/Orders/_Detail.cshtml", "_Detail.cshtml"),
            ("app/Views/Orders/Qualified.cshtml", 1, "view_model", "app/Domain/Receipts.cs", "Receipt"),
        ])
        refs = {(item["line"], item["kind"]): item for item in views[index]["markup_references"]}
        self.assertEqual(refs[2, "view_model"]["byte_column"], 1)
        self.assertEqual(refs[6, "view_partial"]["reason"], "ambiguous_view_target")
        self.assertEqual(refs[7, "view_partial"]["reason"], "non_literal_reference")
        self.assertEqual(refs[8, "view_partial"]["reason"], "outside_application_root")
        self.assertEqual(views["app/Views/Orders/Alias.cshtml"]["markup_references"][0]["reason"], "model_context_not_verified")
        self.assertEqual(views["app/Views/Orders/NoUsing.cshtml"]["markup_references"][0]["reason"], "model_not_verified")
        self.assertEqual(views["app/Views/Orders/Ambiguous.cshtml"]["markup_references"][0]["reason"], "ambiguous_model")
        self.assertEqual(views["app/Views/Orders/Conditional.cshtml"]["markup_references"][0]["reason"], "layout_not_verified")
        blazor = [node for node in nodes.values() if node.get("language") == "blazor"]
        self.assertEqual([node["path"] for node in blazor], ["app/Components/Unchanged.razor"])
        self.assertFalse(any(edge["source"] == blazor[0]["id"] for edge in graph["edges"]))
