"""XML CLI acceptance: exact project references, structural Web.config and privacy fences."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SDK = """<Project Sdk="Microsoft.NET.Sdk.Web">\r\n<ItemGroup>\r\n<!-- Tiếng Việt --><ProjectReference Include="..\\Library One\\Lib.csproj" />\r\n""".encode("utf-8-sig") + br"""
<ProjectReference Include="../Library One/Lib.csproj" Condition="'$(ConditionSecret)'=='do-not-export'" />
<ProjectReference Include="../LibTwo/LibTwo.csproj" Exclude="exclude-secret" />
<ProjectReference Include="$(Env)\Hidden.csproj" />
<ProjectReference Include="./Hidden/*.csproj" />
<ProjectReference Include="../A.csproj;../B.csproj" />
<ProjectReference Include="..//Library One/Lib.csproj" />
<ProjectReference Include="C:\secret\file.csproj" />
<ProjectReference Include="\\server\share\secret.csproj" />
<ProjectReference Include="../../outside-workspace.csproj" />
<ProjectReference Include="../NotAllowed/Other.csproj" />
<ProjectReference Include="../Library One/Lib.csproj?secret" />
<ProjectReference Include="../Library One/Lib.csproj%3B" />
<ProjectReference Update="../Library One/Lib.csproj" />
<ProjectReference Remove="../Library One/Lib.csproj" />
</ItemGroup>
<ItemGroup Condition="'$(ConditionSecret)'=='do-not-export'">
  <ProjectReference Include="../LibTwo/LibTwo.csproj" />
</ItemGroup>
<Target Name="Build"><ItemGroup><ProjectReference Include="../LibTwo/LibTwo.csproj" /></ItemGroup></Target>
<Choose><When Condition="true"><ItemGroup><ProjectReference Include="../LibTwo/LibTwo.csproj"/></ItemGroup></When></Choose>
</Project>
"""

CONFIG = """<configuration>
  <configSections><section name="do-not-export" type="Private.Type" /></configSections>
  <connectionStrings configSource="private/never-open.config" />
  <appSettings><add key="secret" value="do-not-export" /></appSettings>
  <location path="private/path"><system.webServer secret="do-not-export" /></location>
  <system.webServer someAttribute="do-not-export" />
  <privateSecretName hidden="do-not-export" />
</configuration>
""".encode("utf-8")

FIXTURE = {
    "Sdk/App.csproj": SDK,
    "Sdk/Web.config": CONFIG,
    "Sdk/Lower/web.config": b"<configuration><system.web /></configuration>",
    "Sdk/Not.Web.config": b"<configuration><system.web /></configuration>",
    "Sdk/other.xml": b"<Project><ItemGroup><ProjectReference Include='foo.csproj'/></ItemGroup></Project>",
    "Library One/Lib.csproj": b"<Project />",
    "LibTwo/LibTwo.csproj": b"<Project />",
    "Legacy/Legacy.csproj": b"""<p:Project xmlns:p="http://schemas.microsoft.com/developer/msbuild/2003" xmlns:q="urn:fake">
  <p:ItemGroup>
    <p:ProjectReference Include="../Library One/Lib.csproj"/>
    <q:ProjectReference Include="../LibTwo/LibTwo.csproj"/>
    <p:projectreference Include="../LibTwo/LibTwo.csproj"/>
  </p:ItemGroup>
</p:Project>""",
    "Unsafe/Unsafe.csproj": b'<!DOCTYPE Project [<!ENTITY data SYSTEM "file:///do-not-open">]><Project>&data;</Project>',
    "Unsafe/Web.config": b'<!DOCTYPE configuration [<!ENTITY data "not-processed">]><configuration>&data;</configuration>',
    "Malformed/Malformed.csproj": b"<Project><ItemGroup><ProjectReference Include='../LibTwo/LibTwo.csproj'/></ItemGroup>",
    "Malformed/web.config": b"<configuration><system.web /></configuration>trailing",
    "Wrong/Wrong.csproj": b"<Project xmlns='urn:fake'><ItemGroup><ProjectReference Include='../LibTwo/LibTwo.csproj'/></ItemGroup></Project>",
    "Wrong/web.config": b'<?xml version="1.0" encoding="ISO-8859-1"?><configuration><system.web /></configuration>',
    "Huge/Huge.csproj": b" " * (256 * 1024 + 1),
    "NotAllowed/Other.csproj": b"<Project />",
}


def coordinates(source: bytes, token: bytes) -> tuple[int, int]:
    offset = source.index(token)
    return source.count(b"\n", 0, offset) + 1, offset - source.rfind(b"\n", 0, offset)


class XmlNavigationTest(unittest.TestCase):
    def test_arbitrary_xml_or_config_is_never_opened(self) -> None:
        from tools.source_map.pipeline.read import UnsupportedSourceError, read_file_facts

        with patch.object(Path, "open", side_effect=AssertionError("unexpected file read")), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("unexpected file read")):
            for name in ("vars.xml", "app.config", "private.config", "Foo.Web.config", "Web.Config"):
                with self.subTest(name=name), self.assertRaises(UnsupportedSourceError):
                    read_file_facts(Path(name))

    def test_xml_cli_references_and_private_sections(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, content in FIXTURE.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            outputs = tuple(root / name for name in ("first.json", "second.json"))
            for output in outputs:
                subprocess.run(
                    (sys.executable, "-B", "-m", "tools.source_map", "build",
                     "--repo", str(root), "--allow", "Sdk", "--allow", "Legacy", "--allow", "Library One",
                     "--allow", "LibTwo", "--allow", "Unsafe", "--allow", "Malformed", "--allow", "Wrong",
                     "--allow", "Huge", "--output", str(output)), check=True, capture_output=True,
                )
            raw = outputs[0].read_bytes()
            self.assertEqual(raw, outputs[1].read_bytes())
            graph = json.loads(raw)
        for private in (b"do-not-export", b"privateSecretName", b"private/path", b"never-open.config",
                        b"ConditionSecret", b"exclude-secret", b"not-processed"):
            self.assertNotIn(private, raw)
        nodes = {node["id"]: node for node in graph["nodes"]}
        project_edges = [
            (edge["path"], edge["line"], edge["byte_column"], nodes[edge["target"]]["path"],
             edge.get("condition_scopes", []))
            for edge in graph["edges"] if edge["relation"] == "project_reference"
        ]
        self.assertCountEqual(project_edges, [
            ("Sdk/App.csproj", *coordinates(SDK, br'<ProjectReference Include="..\Library One'), "Library One/Lib.csproj", []),
            ("Sdk/App.csproj", *coordinates(SDK, b'<ProjectReference Include="../Library One/Lib.csproj" Condition='),
             "Library One/Lib.csproj", ["project_reference"]),
            ("Sdk/App.csproj", *coordinates(SDK, b'  <ProjectReference Include="../LibTwo/LibTwo.csproj" />')[:1], 3,
             "LibTwo/LibTwo.csproj", ["item_group"]),
            ("Legacy/Legacy.csproj", 3, 5, "Library One/Lib.csproj", []),
            ("Legacy/Legacy.csproj", 5, 5, "LibTwo/LibTwo.csproj", []),
        ])
        sections = {(node["path"], node["name"], node["line"], node["byte_column"])
                    for node in nodes.values() if node["kind"] == "web_config_section"}
        self.assertEqual(sections, {
            ("Sdk/Web.config", "configSections", 2, 3),
            ("Sdk/Web.config", "connectionStrings", 3, 3),
            ("Sdk/Web.config", "appSettings", 4, 3),
            ("Sdk/Web.config", "location", 5, 3),
            ("Sdk/Web.config", "system.webServer", 6, 3),
            ("Sdk/Lower/web.config", "system.web", 1, 16),
        })
        app = next(n for n in nodes.values() if n["kind"] == "file" and n["path"] == "Sdk/App.csproj")
        refs = {(ref["line"], ref["byte_column"]): ref for ref in app["project_references"]}
        self.assertEqual(refs[coordinates(SDK, b'<ProjectReference Include="../LibTwo/LibTwo.csproj" Exclude=')]["reason"],
                         "unsupported_reference_operation")
        self.assertEqual(refs[coordinates(SDK, b'<ProjectReference Include="../NotAllowed/Other.csproj"')]["reason"],
                         "project_not_in_scan")
        self.assertEqual({(item["path"], item["reason"]) for item in graph["diagnostics"]}, {
            ("Unsafe/Unsafe.csproj", "unsafe_xml_declaration"),
            ("Unsafe/Web.config", "unsafe_xml_declaration"),
            ("Malformed/Malformed.csproj", "invalid_xml"),
            ("Malformed/web.config", "invalid_xml"),
            ("Wrong/Wrong.csproj", "unsupported_xml_root"),
            ("Wrong/web.config", "unsupported_xml_encoding"),
            ("Huge/Huge.csproj", "source_too_large"),
        })


    def test_graphify_framework_and_sdk_slice_is_positioned_and_bounded(self) -> None:
        from tools.source_map.pipeline.build import build_graph

        content = b"\xef\xbb\xbf" + br"""<Project Sdk="Microsoft.NET.Sdk.Web">
  <PropertyGroup>
    <TargetFramework> net8.0 </TargetFramework>
    <DoNotRead>private-inline-value</DoNotRead>
  </PropertyGroup>
  <PropertyGroup Condition="secret-group-condition">
    <TargetFrameworks Condition="private-property-condition"> net48; net8.0-windows10.0.19041.0; net10.0 </TargetFrameworks>
    <TargetFramework>net9.0;net8.0</TargetFramework>
    <TargetFrameworks>net7.0;$(PrivateFramework)</TargetFrameworks>
    <TargetFramework><Child>net6.0</Child></TargetFramework>
    <TargetFramework xmlns="urn:private">net5.0</TargetFramework>
    <TargetFramework Unknown="private-property-attribute">net7.0</TargetFramework>
    <TargetFramework>net<?custom secret-instruction?>6.0</TargetFramework>
    <TargetFramework>net499</TargetFramework>
    <TargetFramework>net8.12</TargetFramework>
  </PropertyGroup>
  <Target Name="Unexpected"><PropertyGroup><TargetFramework>net6.0</TargetFramework></PropertyGroup></Target>
  <ItemGroup><ProjectReference Include="Another.csproj" /><PackageReference Include="private-package" /></ItemGroup>
</Project>""".replace(b"\n", b"\r\n")
        legacy = b'''<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003" Sdk="Custom.Private.Sdk/1.0">
  <PropertyGroup><targetframework>netstandard2.0</targetframework></PropertyGroup>
</Project>'''
        src = {
            "App.csproj": content, "Another.csproj": legacy,
            "Conditional.csproj": (b"<Project Sdk='Microsoft.NET.Sdk' Condition='hidden-root-condition'>"
                                  b"<PropertyGroup><TargetFramework><![CDATA[net7]]><!--opaque-->.0</TargetFramework>"
                                  b"</PropertyGroup></Project>"),
            "Broken.csproj": b"<Project Sdk='Microsoft.NET.Sdk'><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup>",
            "Oversize.csproj": b"<Project><PropertyGroup><TargetFramework>" + b" " * 5000 +
                               b"net8.0</TargetFramework></PropertyGroup></Project>",
        }
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for path, text in src.items():
                (root / path).write_bytes(text)
            for git_args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", temporary, *git_args), check=True, capture_output=True)
            graph = build_graph(root, allow=tuple(src))
        by_path = {n["path"]: n for n in graph["nodes"] if n["kind"] == "file"}
        app = by_path["App.csproj"]
        self.assertEqual(app["project_sdk"], {"value": "Microsoft.NET.Sdk.Web", "line": 1, "byte_column": 4})
        expected = [{"value": "net8.0", "line": 3, "byte_column": 5}]
        expected += [{"value": value, "line": 7, "byte_column": 5, "conditional": True,
                      "condition_scopes": ["property_group", "target_framework"]}
                     for value in ("net48", "net8.0-windows10.0.19041.0", "net10.0")]
        self.assertEqual(app["target_frameworks"], expected)
        self.assertEqual(by_path["Another.csproj"]["target_frameworks"],
                         [{"value": "netstandard2.0", "line": 2, "byte_column": 18}])
        self.assertNotIn("project_sdk", by_path["Another.csproj"])
        conditional = by_path["Conditional.csproj"]
        self.assertEqual(conditional["project_sdk"],
                         {"value": "Microsoft.NET.Sdk", "line": 1, "byte_column": 1, "conditional": True,
                          "condition_scopes": ["project"]})
        position = coordinates(src["Conditional.csproj"], b"<TargetFramework>")
        self.assertEqual(conditional["target_frameworks"],
                         [{"value": "net7.0", "line": position[0], "byte_column": position[1], "conditional": True,
                           "condition_scopes": ["project"]}])
        for name in ("Broken.csproj", "Oversize.csproj"):
            self.assertNotIn("project_sdk", by_path[name])
            self.assertNotIn("target_frameworks", by_path[name])
        self.assertEqual(sum(e["relation"] == "project_reference" for e in graph["edges"]), 1)
        for private in ("private-inline-value", "secret-group-condition", "private-property-condition",
                        "private-property-attribute", "private-package", "Custom.Private.Sdk", "PrivateFramework",
                        "secret-instruction", "hidden-root-condition", "net499", "net8.12"):
            self.assertNotIn(private, json.dumps(graph))
