"""Blazor CLI acceptance: exact scope, evidence and positions."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


APP = b"\xef\xbb\xbf@using Manual.Area.Nested\r\n" + b"""<Panel />
<div><Toast></Toast></div>
<Explicit.UI.Badge />
<Chip />
<NeverVisible />
<toast />
<Panel><Toast></Toast><Custom.Root.Shared.Toast /></Panel>
<Panel><Badge></Badge></Panel>
@* <Toast /> *@
<!-- <Toast /> -->
<script>const fake = "<Toast />";</script>
@{ var sample = "<Toast />"; }
@if (show) { <div>}<Toast /></div> }
<Other.TooFar />
<Shared.Toast />
<Unknown Number="@counter" />
"""

SOURCES = {
    "app/CustomProject.csproj": ('<Project Sdk="Microsoft.NET.Sdk.BlazorWebAssembly"><PropertyGroup>'
                                '<RootNamespace>Custom.Root</RootNamespace><Password>never-disclose</Password>'
                                '</PropertyGroup></Project>'),
    "app/_Imports.razor": "@using Custom.Root.Shared;\n@using Explicit.UI",
    "app/App.razor": APP,
    "app/Panel.razor": "<div>@ChildContent</div>",
    "app/Shared/Toast.razor": "<span>Toast</span>",
    "app/Shared/Badge.razor": "@namespace Explicit.UI\n<span>Badge</span>",
    "app/Elsewhere/_Imports.razor": "@using Sibling.Namespace",
    "app/Elsewhere/NeverVisible.razor": "@namespace Sibling.Namespace\n<p>Not visible</p>",
    "app/Area/_Imports.razor": "@namespace Manual.Area",
    "app/Area/Nested/Chip.razor": "<p>Nearest import namespace and subdirectory</p>",
    "app/Area/Nested/Case.razor": "<Chip/><chip/>",
    "app/Alias.razor": "@using Panel = Imported.NotPanel\n<Panel />",
    "app/Ambiguous.razor": "@using Another.Source\n<Toast />",
    "app/Alternate/Toast.razor": "@namespace Another.Source\n<p>Other choice</p>",
    "app/Nested/Nested.csproj": '<Project Sdk="Microsoft.NET.Sdk.Razor"/>',
    "app/Nested/TooFar.razor": "@namespace Other\n<p>Not same project</p>",
    "app/Nested/Another.razor": "<Another />",
    "unsafe/App.csproj": ('<Project Sdk="Microsoft.NET.Sdk.BlazorWebAssembly"><PropertyGroup Condition="p">'
                          '<RootNamespace>Ignored</RootNamespace></PropertyGroup></Project>'),
    "unsafe/App.razor": "<Unsafe /> <Exact />",
    "unsafe/Unsafe.razor": "<span>Not verified</span>",
    "unsafe/Exact.razor": "@namespace Exact.Space\n<p>Explicit</p>",
    "unknown/NoMarker.razor": "@namespace Other\n<Other.TooFar />",
    "default/Default.csproj": '<Project Sdk="Microsoft.NET.Sdk.Web" />',
    "default/Index.razor": "<Nav />",
    "default/Nav.razor": "<p>Default root</p>",
    "skipped/Opaque.razor": "<p>Outside allow</p>",
    "other/Unaffected.cshtml": "@model Sample.Model",
}


class BlazorNavigationTest(unittest.TestCase):
    def test_markup_inside_a_code_block_keeps_its_component_tags(self) -> None:
        from tools.source_map.adapters.dotnet.razor.blazor.extract import read_file_facts

        source = b"""@if (show && 1 < Count)
{
    <p>{ not code</p>
    <First Item="@(a < b ? 1 : 2)" />
}
else if (other) { foreach (var x in Items) { <div><Second /></div> } }
@{ var text = "<Never />"; }
@foreach (var x in Items) { <Panel><Third /></Panel> @* <Never /> *@ }
<Outer>@if (show) { <Fourth /> }</Outer>
@using (Resource()) { <Fifth/> }
"""
        facts = read_file_facts(source)
        self.assertFalse(facts.diagnostics)
        self.assertEqual([(tag.name, *tag.location, tag.reason) for tag in facts.resolver_data.tags], [
            ("First", 4, 5, None), ("Second", 6, 51, None), ("Panel", 8, 29, None),
            ("Third", 8, 36, "possible_named_child_content"), ("Outer", 9, 1, None),
            ("Fourth", 9, 21, "possible_named_child_content"), ("Fifth", 10, 23, None)])

    def test_embedded_code_does_not_create_component_tags(self) -> None:
        from tools.source_map.adapters.dotnet.razor.blazor.extract import read_file_facts

        for source in (
            b'<div title="@Make("q > <Fake />")"><Real /></div>',
            b'<div title="@(Make("q > <Fake />"))"><Real /></div>',
        ):
            with self.subTest(source=source):
                facts = read_file_facts(source)
                self.assertFalse(facts.diagnostics)
                self.assertFalse(facts.resolver_data.directives)
                self.assertEqual([tag.name for tag in facts.resolver_data.tags], ["Real"])

    def test_blazor_code_closer_uses_csharp_lexical_boundaries(self) -> None:
        from tools.source_map.adapters.dotnet.razor.blazor.extract import read_file_facts

        for code in (
            b'@code { string Make() => $"start {F("<Fake />")} end"; }',
            b'@code { string Make() => $$""" { <Fake/> } {{F("end")}} """; }',
            b'@code { string Make() => """ } <Fake /> @* """; }',
        ):
            with self.subTest(code=code):
                facts = read_file_facts(code + b"\r\n<Real />")
                self.assertFalse(facts.diagnostics)
                self.assertEqual([(tag.name, tag.location) for tag in facts.resolver_data.tags],
                                 [("Real", (2, 1))])
        invalid = read_file_facts(b'@code { public void Broken( } <Fake />')
        self.assertTrue(invalid.diagnostics)
        self.assertFalse(invalid.resolver_data.tags)

    def test_uppercase_component_parent_is_not_an_html_void_or_raw_tag(self) -> None:
        from tools.source_map.adapters.dotnet.razor.blazor.extract import read_file_facts

        for parent, html_element in (("Img", "img"), ("Input", "input"), ("Script", "script")):
            source = f"<{parent}><Header /></{parent}><{html_element}/><Real />"
            if html_element == "script":
                source = source.replace("<script/>", "<script></script>")
            facts = read_file_facts(source.encode())
            self.assertFalse(facts.diagnostics)
            self.assertEqual([(tag.name, tag.reason) for tag in facts.resolver_data.tags],
                             [(parent, None), ("Header", "possible_named_child_content"), ("Real", None)])

    def test_bounded_project_namespace_metadata(self) -> None:
        from tools.source_map.adapters.dotnet.razor.blazor.resolve import _read_namespace

        cases = (
            ('<PropertyGroup><rootnamespace>Override.Root</rootnamespace></PropertyGroup>',
             ("Override.Root", "project_root_namespace")),
            ('<PropertyGroup Condition="x"><rootnamespace>Override</rootnamespace></PropertyGroup>',
             (None, None)),
            ('<PropertyGroup condition="x"><rootnamespace>Override</rootnamespace></PropertyGroup>',
             (None, None)),
            ('<PropertyGroup><ROOTNAMESPACE>$(SomeSetting)</ROOTNAMESPACE></PropertyGroup>',
             (None, None)),
            ('<ItemGroup><razorcomponent Remove="**/*.razor" /></ItemGroup>', (None, None)),
            ('<ItemGroup><Content Remove="**/*" /></ItemGroup>', (None, None)),
            ('<PropertyGroup><OtherSetting>unused</OtherSetting></PropertyGroup>',
             ("Fixture", "project_name_convention")),
        )
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            project = root / "Fixture.csproj"
            for content, expected in cases:
                with self.subTest(content=content):
                    xml = f'<Project Sdk="Microsoft.NET.Sdk.Web">{content}</Project>'
                    project.write_bytes(xml.encode("utf-8"))
                    self.assertEqual(_read_namespace(root, project.name), expected)
            for raw in (b'<Project Sdk="Microsoft.NET.Sdk.Web">', b" " * (256 * 1024 + 1),
                        b'<!DOCTYPE Project [<!ENTITY name "Fake">]><Project Sdk="Microsoft.NET.Sdk.Web" />'):
                project.write_bytes(raw)
                self.assertEqual(_read_namespace(root, project.name), (None, None))

    def links(self, files: dict[str, str]) -> tuple[list, dict]:
        """Map the files and return the component links with every reason that kept a tag from one."""
        with TemporaryDirectory() as folder:
            root, output = Path(folder).resolve() / "repo", Path(folder).resolve() / "map.json"
            for name, value in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(value, encoding="utf-8")
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            allowed = [part for name in sorted({name.split("/")[0] for name in files}) for part in ("--allow", name)]
            subprocess.run((sys.executable, "-B", "-m", "tools.source_map", "build", "--repo", str(root), *allowed,
                            "--output", str(output)), check=True, capture_output=True)
            graph = json.loads(output.read_text(encoding="utf-8"))
        paths = {node["id"]: node.get("path") for node in graph["nodes"]}
        return (sorted((edge["path"], paths[edge["target"]]) for edge in graph["edges"] if edge["relation"] == "uses_component"),
                {(node["path"], entry["name"]): entry["reason"] for node in graph["nodes"]
                 for entry in node.get("component_references", ()) if entry["resolution"] == "unresolved"})

    def test_a_page_has_the_address_of_its_directive(self) -> None:
        from tools.source_map.pipeline.build import build_graph
        files = {
            "app/Site.csproj": "<Project />",
            "app/Item.razor": '@page "/items/{id:int}"\n@page "/items/{Name?}/{*rest}/"\n<h1>x</h1>\n@* @page "/no" *@',
            "app/Other.razor": '@page Route\n<p>@page "/no"</p>',
            "app/Pages/Index.cshtml": "@page\n@model IndexModel",
            "app/Pages/Orders/Index.cshtml": '@page "{id:guid?}"',
            "app/Pages/Orders/Edit.cshtml": '@page "{id=1}"',
            "app/Pages/About.cshtml": '@page "/about-us"',
            "app/Areas/Admin/Pages/Users.cshtml": "@page",
            "app/Pages/_Layout.cshtml": "<p></p>",
            "app/Pages/Bad.cshtml": "@page Named",
            "app/Views/Home/Index.cshtml": "@model string",
        }
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for name, value in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(value, encoding="utf-8")
            for args in (("init", "-q"), ("add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            graph = build_graph(root, allow=("app",))
        routes = [node for node in graph["nodes"] if node["kind"] == "route"]
        self.assertCountEqual([(node["path"].removeprefix("app/"), node["line"], node["name"]) for node in routes], [
            ("Item.razor", 1, "ANY /items/{id}"), ("Item.razor", 2, "ANY /items/{Name?}/{*rest}"),
            ("Pages/Index.cshtml", 1, "ANY /"), ("Pages/Index.cshtml", 1, "ANY /Index"),
            ("Pages/Orders/Index.cshtml", 1, "ANY /Orders/{id?}"), ("Pages/Orders/Index.cshtml", 1, "ANY /Orders/Index/{id?}"),
            ("Pages/Orders/Edit.cshtml", 1, "ANY /Orders/Edit/{id?}"), ("Pages/About.cshtml", 1, "ANY /about-us"),
            ("Areas/Admin/Pages/Users.cshtml", 1, "ANY /Admin/Users")])
        self.assertEqual({node["name"]: node["accepts"] for node in routes if "accepts" in node},
                         {"ANY /items/{id}": {"id": "integer"}, "ANY /Orders/{id?}": {"id": "guid"}, "ANY /Orders/Index/{id?}": {"id": "guid"}})
        self.assertTrue(all(node["ignore_case"] for node in routes))
        self.assertEqual([entry["path"] for entry in graph["diagnostics"] if entry["reason"] == "dynamic_route"],
                         ["app/Other.razor", "app/Pages/Bad.cshtml"])
        # Each page belongs to its file, and every ID is used once.
        held = {edge["target"] for edge in graph["edges"] if edge["relation"] == "contains"}
        self.assertTrue(all(node["id"] in held for node in routes))
        self.assertEqual(len({node["id"] for node in graph["nodes"]}), len(graph["nodes"]))

    def test_shared_build_file_blocks_names_only_when_it_can_change_them(self) -> None:
        site = {"web/Shop.Web.csproj": '<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><RootNamespace>Shop.Web</RootNamespace>'
                                       '</PropertyGroup></Project>',
                "web/_Imports.razor": "@using static System.Math\n@using Shop.Web.Parts\n",
                "web/Home.razor": "<Menu />", "web/Parts/Menu.razor": "<nav></nav>"}
        linked = [("web/Home.razor", "web/Parts/Menu.razor")]
        harmless = "<Project><PropertyGroup><Nullable>enable</Nullable></PropertyGroup></Project>"
        self.assertEqual(self.links({**site, "Directory.Build.props": harmless})[0], linked)
        for risky in ("<Project><PropertyGroup><RootNamespace>Other</RootNamespace></PropertyGroup></Project>",
                      '<Project><Import Project="more.props" /></Project>', "<Project>"):
            with self.subTest(risky):
                self.assertEqual(self.links({**site, "Directory.Build.props": risky}),
                                 ([], {("web/Home.razor", "Menu"): "component_not_in_scope"}))

    def test_component_of_a_referenced_project_is_reached(self) -> None:
        def project(*links: str) -> str:
            return ('<Project Sdk="Microsoft.NET.Sdk.Razor"><ItemGroup>'
                    + "".join(f'<ProjectReference Include="{link}" />' for link in links) + "</ItemGroup></Project>")

        files = {"App/App.csproj": project("../Kit/Kit.csproj"), "App/Page.razor": "@using Base\n@using Kit\n<Card /><Icon /><Far />",
                 "Kit/Kit.csproj": project("..\\Base\\Base.csproj"), "Kit/Card.razor": "<Icon />",
                 "Base/Base.csproj": project(), "Base/Icon.razor": "<i></i>",
                 "Far/Far.csproj": project(), "Far/Far.razor": "@namespace Kit\n<b></b>"}
        self.assertEqual(self.links(files), (
            [("App/Page.razor", "Base/Icon.razor"), ("App/Page.razor", "Kit/Card.razor")],
            # A project that is not referenced stays out of reach, and Kit does not import the namespace of Base.
            {("App/Page.razor", "Far"): "component_not_in_scope", ("Kit/Card.razor", "Icon"): "component_not_in_scope"}))

    def test_blazor_exact_graph(self) -> None:
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name, value in SOURCES.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(value.encode("utf-8") if isinstance(value, str) else value)
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            outputs = tuple(root / name for name in ("first.json", "second.json"))
            for output in outputs:
                subprocess.run(
                    (sys.executable, "-B", "-m", "tools.source_map", "build",
                     "--repo", str(root), "--allow", "app", "--allow", "unsafe",
                     "--allow", "unknown", "--allow", "default", "--allow", "other",
                     "--output", str(output)),
                    check=True, capture_output=True,
                )
            raw = outputs[0].read_bytes()
            self.assertEqual(raw, outputs[1].read_bytes())
            graph = json.loads(raw)
        self.assertNotIn(b"never-disclose", raw)
        by_id = {node["id"]: node for node in graph["nodes"]}
        components = {node["path"]: node for node in by_id.values() if node.get("language") == "blazor"}
        self.assertNotIn("skipped/Opaque.razor", components)
        edges = [
            (edge["path"], edge["line"], edge["byte_column"], by_id[edge["target"]]["path"])
            for edge in graph["edges"] if edge["relation"] == "uses_component"
        ]
        self.assertCountEqual(edges, [
            ("app/App.razor", 2, 1, "app/Panel.razor"),
            ("app/App.razor", 3, 6, "app/Shared/Toast.razor"),
            ("app/App.razor", 4, 1, "app/Shared/Badge.razor"),
            ("app/App.razor", 5, 1, "app/Area/Nested/Chip.razor"),
            ("app/App.razor", 8, 1, "app/Panel.razor"),
            ("app/App.razor", 8, 23, "app/Shared/Toast.razor"),
            ("app/App.razor", 9, 1, "app/Panel.razor"),
            ("app/App.razor", 14, 20, "app/Shared/Toast.razor"),
            ("app/Nested/Another.razor", 1, 1, "app/Nested/Another.razor"),
            ("app/Area/Nested/Case.razor", 1, 1, "app/Area/Nested/Chip.razor"),
            ("default/Index.razor", 1, 1, "default/Nav.razor"),
        ])
        app = components["app/App.razor"]
        self.assertEqual(app["component_directives"][0]["byte_column"], 4)
        self.assertEqual(components["app/Shared/Badge.razor"]["component_identity"]["namespace_evidence"], "explicit_namespace")
        self.assertEqual(components["app/Shared/Toast.razor"]["component_identity"]["namespace_evidence"], "project_root_namespace")
        self.assertEqual(components["default/Nav.razor"]["component_identity"]["namespace_evidence"], "project_name_convention")
        self.assertEqual(components["app/Area/Nested/Chip.razor"]["component_identity"]["qualified_name"], "Manual.Area.Nested.Chip")
        refs = {(ref["line"], ref["byte_column"]): ref for ref in app["component_references"]}
        self.assertEqual(refs[8, 8]["reason"], "possible_named_child_content")
        self.assertEqual(refs[15, 1]["reason"], "component_not_in_scope")
        self.assertEqual(components["app/Ambiguous.razor"]["component_references"][0]["reason"], "ambiguous_component")
        self.assertEqual(components["app/Alias.razor"]["component_references"][0]["reason"], "component_scope_not_verified")
        self.assertEqual(components["unsafe/App.razor"]["component_references"][0]["reason"], "component_not_in_scope")
        self.assertEqual(components["unknown/NoMarker.razor"]["component_references"][0]["reason"], "unknown_application_root")
