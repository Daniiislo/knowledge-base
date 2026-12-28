"""Regression coverage for safe project manifest discovery."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.dotnet.csharp.context_discovery import discover_project_context


class ContextDiscoveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.packs = self.home / "packs"
        self.cache = self.home / "nuget"
        self.tracked = []
        d = self.packs / "Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        d.mkdir(parents=True)
        (d / "System.Runtime.dll").write_bytes(b"metadata fixture")

    def put(self, path, text, *, tracked=True):
        dest = self.repo / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        if tracked:
            self.tracked.append(path)

    def discover(self, *sources, protos=()):
        for source in sources:
            self.put(source, "class Placeholder {}")
        return discover_project_context(self.repo, sources, self.tracked, self.packs, self.cache, protos=protos)

    def test_reviewed_root_import_context_and_shared_source(self):
        self.put("Directory.Build.targets", '<Project><Import Project="$(MSBuildThisFileDirectory)eng/Common.targets" /><ItemGroup><Using Include="System.Reflection" /></ItemGroup></Project>')
        self.put("eng/Common.targets", "<Project><PropertyGroup><ImplicitUsings>enable</ImplicitUsings></PropertyGroup><Target Name='SideEffect'><Exec Command='never-run'/></Target></Project>")
        self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><ProjectReference Include="../b/B.csproj"/><Compile Include="../common/Shared.cs"/></ItemGroup></Project>')
        self.put("b/B.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><Compile Include="../common/Shared.cs"/></ItemGroup></Project>')
        result = self.discover("a/Call.cs", "b/Target.cs", "common/Shared.cs")
        projects = {row["name"]: row for row in result.projects}
        self.assertEqual(projects["A"]["dependencies"], ["B"])
        self.assertIn("System.Threading.Tasks", projects["A"]["global_usings"])
        self.assertIn("System.Reflection", projects["B"]["global_usings"])
        self.assertIn("common/Shared.cs", projects["A"]["paths"])
        self.assertEqual(projects["B"]["linked_paths"], ["common/Shared.cs"])
        self.assertIn("NET8_0", projects["A"]["defines"])
        self.assertFalse(result.warnings)

    def test_never_expands_scope_or_reads_untracked_project(self):
        self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><Compile Include="../out/Secret.cs"/></ItemGroup></Project>')
        self.put("out/Secret.cs", "class Secret {}")
        self.put("b/B.csproj", "<Project />", tracked=False)
        plan = self.discover("a/Call.cs")
        self.assertEqual(plan.projects[0]["paths"], ["a/Call.cs"])
        self.assertTrue(any("outside" in x for x in plan.warnings))

    def test_target_scoped_compiler_inputs_are_explicit_omissions(self):
        self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><Import Project="../build/Generated.targets" /></Project>')
        self.put("build/Generated.targets", '<Project><Target Name="GenerateMetadata"><ItemGroup><AssemblyAttribute Include="Example.Attribute"/><Compile Include="Generated.cs"/><Using Include="Example.Namespace"/></ItemGroup><Exec Command="never-run"/></Target></Project>')
        plan = self.discover("a/Call.cs")
        self.assertIn({"project": "a/A.csproj", "kind": "build_target", "reason": "unevaluated_target_items"}, plan.omitted_metadata)
        self.assertTrue(any("target-scoped compiler metadata" in warning for warning in plan.warnings))
        self.assertEqual(plan.projects[0]["paths"], ["a/Call.cs"])
        self.assertNotIn("Example.Namespace", plan.projects[0]["global_usings"])

    def test_target_compiler_omissions_respect_false_but_not_unknown_conditions(self):
        for condition, expected in (("'a' == 'b'", False), ("$(UnknownProperty)", True)):
            with self.subTest(condition=condition):
                self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><Target Name="Generate" Condition="' + condition + '"><ItemGroup><AssemblyAttribute Include="Example.Attribute"/></ItemGroup></Target></Project>', tracked=not self.tracked)
                plan = self.discover("a/Call.cs")
                omissions = [row for row in plan.omitted_metadata if row["kind"] == "build_target"]
                self.assertEqual(bool(omissions), expected)

    def test_compatible_framework_metadata_keeps_transitive_dependencies(self):
        pack = self.packs / "Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        for name in ("Microsoft.Extensions.Options.dll", "Microsoft.Extensions.DependencyInjection.Abstractions.dll"):
            (pack / name).write_bytes(b"metadata fixture")
        self.put("src/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><PackageReference Include="Microsoft.Extensions.Options" Version="8.0.0"/></ItemGroup></Project>')
        plan = self.discover("src/A.cs")
        self.assertIn(str(pack / "Microsoft.Extensions.DependencyInjection.Abstractions.dll"), plan.projects[0]["references"])
        self.assertTrue(any("instead of the exact" in item for item in plan.warnings))

    def project(self, folder, framework, *, sdk="Microsoft.NET.Sdk", tag="TargetFramework"):
        self.put(f"{folder}/{folder}.csproj", f'<Project Sdk="{sdk}"><PropertyGroup><{tag}>{framework}</{tag}></PropertyGroup></Project>')

    def test_unavailable_framework_is_disclosed_and_keeps_its_own_defines(self):
        """Borrowed references are named in the plan; conditions still follow the real framework."""
        for framework in ("net7.0", "net9.0"):
            with self.subTest(framework):
                self.tracked.clear()
                self.project("a", framework)
                plan = self.discover("a/Call.cs")
                self.assertEqual(plan.targets, (("a/a.csproj", "net8.0"),))
                self.assertTrue(any(f"{framework} references are not installed; proposed net8.0" in item
                                    for item in plan.warnings))
                self.assertIn(framework.upper().replace(".", "_"), plan.projects[0]["defines"])
                self.assertNotIn("NET8_0", plan.projects[0]["defines"])

    def test_newer_references_are_preferred_over_older_ones(self):
        folder = self.packs / "Microsoft.NETCore.App.Ref/10.0.1/ref/net10.0"
        folder.mkdir(parents=True)
        (folder / "System.Runtime.dll").write_bytes(b"metadata fixture")
        self.project("a", "net9.0")
        self.assertEqual(self.discover("a/Call.cs").targets, (("a/a.csproj", "net10.0"),))

    def test_platform_framework_conditions_keep_the_declared_suffix(self):
        for framework in ("net8.0-android", "net9.0-ios18.0", "net8.0-android;net9.0-ios18.0"):
            with self.subTest(framework=framework):
                self.tracked.clear()
                chosen = framework.split(";")[-1]
                self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
                         f'<TargetFrameworks>{framework}</TargetFrameworks></PropertyGroup>'
                         f'<PropertyGroup Condition="\'$(TargetFramework)\' == \'{chosen}\'">'
                         '<DefineConstants>EXACT_PLATFORM</DefineConstants></PropertyGroup>'
                         f'<ItemGroup Condition="\'$(TargetFramework)\' == \'{chosen}\'">'
                         '<Using Include="Synthetic.Platform"/></ItemGroup></Project>')
                plan = self.discover("a/Call.cs")
                self.assertEqual(plan.targets, (("a/A.csproj", "net8.0"),))
                self.assertIn("EXACT_PLATFORM", plan.projects[0]["defines"])
                self.assertIn("Synthetic.Platform", plan.projects[0]["global_usings"])
                self.assertIn(chosen.split("-")[0].upper().replace(".", "_"), plan.projects[0]["defines"])
                self.assertTrue(any("without the platform references" in warning for warning in plan.warnings))

    def test_platform_framework_is_compatible_with_its_plain_versions(self):
        for framework, expected in (("net8.0-windows", ["AT_LEAST_8"]), ("net9.0-android", ["AT_LEAST_8", "AT_LEAST_9"]),
                                    ("net8.0", ["AT_LEAST_8"])):
            with self.subTest(framework):
                self.tracked.clear()
                flags = "".join(
                    f"""<PropertyGroup Condition="$([MSBuild]::IsTargetFrameworkCompatible('$(TargetFramework)', '{tested}'))">"""
                    f"<DefineConstants>$(DefineConstants);{name}</DefineConstants></PropertyGroup>"
                    for tested, name in (("net8.0", "AT_LEAST_8"), ("net9.0", "AT_LEAST_9"), ("net8.0-windows", "WINDOWS_ONLY")))
                self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
                         f"<TargetFramework>{framework}</TargetFramework></PropertyGroup>{flags}</Project>")
                plan = self.discover("a/Call.cs")
                self.assertEqual([flag for flag in plan.projects[0]["defines"] if flag.startswith(("AT_", "WIN"))], expected)

    def test_types_of_an_approved_proto_file_are_named_without_running_its_tool(self):
        self.put("proto/basket.proto", """syntax = "proto3";
/* message Ignored { } */
option csharp_namespace = "Shop.Grpc"; // message Ignored { }
package shop.v1;
service Basket { rpc Get(Item) returns (Item) {} rpc Watch (stream Item) returns (stream Item); }
message Item { string note = 1; message Part { int32 id = 1; } oneof kind { string a = 2; } }
enum State { NONE = 0; }
""")
        self.put("proto/plain.proto", 'syntax = "proto3";\npackage shop.order_list;\nmessage Order { string text = 1; }\n')
        self.put("proto/hidden.proto", "message Hidden { }")
        item = '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup>{}</ItemGroup></Project>'
        rows = {"server": r'<Protobuf Include="..\proto\basket.proto" GrpcServices="Server" />',
                "client": '<Protobuf Include="../proto/basket.proto" GrpcServices="Client" /><Protobuf Include="../proto/plain.proto" />',
                "checked": '<Protobuf Include="../proto/basket.proto" CompileOutputs="false" />',
                "outside": '<Protobuf Include="../proto/hidden.proto" /><Protobuf Include="../proto/*.proto" />'}
        for name, body in rows.items():
            self.put(f"{name}/{name}.csproj", item.format(body))
        plan = self.discover(*(f"{name}/Call.cs" for name in rows), protos=("proto/basket.proto", "proto/plain.proto"))
        shared = ["Shop.Grpc.Basket", "Shop.Grpc.Item", "Shop.Grpc.Item.Types", "Shop.Grpc.Item.Types.Part", "Shop.Grpc.State"]
        self.assertEqual({row["name"]: row.get("generated_types") for row in plan.projects}, {
            "server": sorted([*shared, "Shop.Grpc.Basket.BasketBase"]),
            "client": sorted([*shared, "Shop.Grpc.Basket.BasketClient", "Shop.OrderList.Order"]),
            "checked": None, "outside": None})
        # The address of a service comes from the package of the file, not from its C# namespace.
        service = [{"name": "Shop.Grpc.Basket", "path": "shop.v1.Basket", "methods": ["Get", "Watch"]}]
        self.assertEqual({row["name"]: row.get("grpc_services") for row in plan.projects},
                         {"server": service, "client": service, "checked": None, "outside": None})
        self.assertEqual([entry for entry in plan.warnings if "proto" in entry], [
            "outside/outside.csproj: generated types of a .proto file outside the approved scope are not known"])

    def test_mobile_and_test_projects_do_not_stop_the_other_projects(self):
        self.project("a", "net8.0")
        self.project("m", "net8.0-android;net8.0-ios", tag="TargetFrameworks")
        self.project("t", "net8.0", sdk="MSTest.Sdk")
        plan = self.discover("a/Call.cs", "m/View.cs", "t/Test.cs")
        self.assertEqual({project["name"] for project in plan.projects}, {"a", "m", "t"})
        self.assertTrue(any("m/m.csproj: platform-specific" in item for item in plan.warnings))
        self.assertTrue(any("t/t.csproj: SDK MSTest.Sdk was not evaluated" in item for item in plan.warnings))
        self.assertFalse(any(item.startswith("a/a.csproj") for item in plan.warnings))

    def test_mobile_project_with_an_operating_system_condition_keeps_its_plain_framework(self):
        self.put("m/m.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
                 '<TargetFrameworks>net8.0-android;net8.0</TargetFrameworks>'
                 """<TargetFrameworks Condition="$([MSBuild]::IsOSPlatform('windows'))">$(TargetFrameworks);net8.0-windows10.0.19041.0</TargetFrameworks>"""
                 """<TargetFrameworks Condition="$([MSBuild]::IsOSPlatform('linux'))">net9.0</TargetFrameworks>"""
                 '</PropertyGroup></Project>')
        plan = self.discover("m/View.cs")
        self.assertEqual(plan.targets, (("m/m.csproj", "net8.0"),))
        self.assertFalse(any("platform-specific" in item for item in plan.warnings))

    def test_a_project_without_a_modern_framework_or_references_is_refused(self):
        self.project("a", "net48")
        with self.assertRaisesRegex(ValueError, "framework"):
            self.discover("a/Call.cs")
        self.tracked.clear()
        self.project("a", "net8.0")
        self.packs = self.home / "none"
        with self.assertRaisesRegex(ValueError, "framework"):
            self.discover("a/Call.cs")

    def test_existing_assets_only_resolve_metadata_in_trusted_cache(self):
        self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><PackageReference Include="Demo" Version="1.0.0"/></ItemGroup></Project>')
        assembly = self.cache / "demo/1.0.0/ref/net8.0/Demo.dll"
        assembly.parent.mkdir(parents=True)
        assembly.write_bytes(b"metadata fixture")
        self.put("a/obj/project.assets.json", json.dumps({"project": {"restore": {"projectPath": str(self.repo / "a/A.csproj")}}, "libraries": {"Demo/1.0.0": {"path": "demo/1.0.0"}}, "targets": {"net8.0": {"Demo/1.0.0": {"type": "package", "compile": {"ref/net8.0/Demo.dll":{}}}}}}), tracked=False)
        result = self.discover("a/Call.cs")
        self.assertIn(str(assembly), result.projects[0]["references"])
        self.assertFalse(result.warnings)

    def test_razor_sdk_discovers_csharp_context_without_generators_or_implicit_aspnet(self):
        asp = self.packs / "Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        asp.mkdir(parents=True)
        (asp / "Microsoft.AspNetCore.Http.dll").write_bytes(b"metadata fixture")
        self.put("rz/Rz.csproj", '<Project Sdk="Microsoft.NET.Sdk.Razor"><PropertyGroup><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings></PropertyGroup></Project>')
        self.put("web/WebRz.csproj", '<Project Sdk="Microsoft.NET.Sdk.Razor"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><FrameworkReference Include="Microsoft.AspNetCore.App" /></ItemGroup></Project>')
        self.put("app/App.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><ProjectReference Include="../web/WebRz.csproj" /></ItemGroup></Project>')
        self.put("other/Other.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup></Project>')
        result = self.discover("rz/Rz.cs", "web/WebRz.cs", "app/App.cs", "other/Other.cs")
        projects = {row["name"]: row for row in result.projects}
        # Microsoft.NET.Sdk.Razor does not implicitly add Microsoft.AspNetCore.App or Web-only global usings.
        self.assertNotIn(str(asp / "Microsoft.AspNetCore.Http.dll"), projects["Rz"]["references"])
        self.assertNotIn("Microsoft.AspNetCore.Http", projects["Rz"]["global_usings"])
        self.assertIn("System.Threading.Tasks", projects["Rz"]["global_usings"])
        self.assertTrue(any("Razor" in w for w in result.warnings))
        # Explicit FrameworkReference on a Razor project applies to it and flows to direct consumers only.
        self.assertIn(str(asp / "Microsoft.AspNetCore.Http.dll"), projects["WebRz"]["references"])
        self.assertIn(str(asp / "Microsoft.AspNetCore.Http.dll"), projects["App"]["references"])
        self.assertNotIn(str(asp / "Microsoft.AspNetCore.Http.dll"), projects["Other"]["references"])

    def test_imported_props_expand_default_target_frameworks_and_ignore_ide_or_branch(self):
        self.put("Directory.Build.props", '<Project><Import Project="build\\TargetFrameworks.props" /></Project>')
        self.put("build/TargetFrameworks.props", (
            '<Project><PropertyGroup>'
            '<DefaultTargetFramework>net8.0</DefaultTargetFramework>'
            '<CommonTargetFrameworks Condition="\'$(CommonTargetFrameworks)\' == \'\'">net8.0</CommonTargetFrameworks>'
            '</PropertyGroup>'
            '<PropertyGroup Condition="\'$(BuildingInsideVisualStudio)\' == \'true\' or \'$(BuildingByReSharper)\' == \'true\'">'
            '<CommonTargetFrameworks>$(DefaultTargetFramework)</CommonTargetFrameworks>'
            '</PropertyGroup></Project>'
        ))
        self.put("modules/Directory.Build.props", (
            '<Project><Import Project="..\\Directory.Build.props" />'
            '<PropertyGroup><TargetFrameworks>$(CommonTargetFrameworks)</TargetFrameworks></PropertyGroup></Project>'
        ))
        self.put("modules/Mod/Mod.csproj", '<Project Sdk="Microsoft.NET.Sdk"></Project>')
        result = self.discover("modules/Mod/Mod.cs")
        self.assertEqual(result.targets, (("modules/Mod/Mod.csproj", "net8.0"),))
        self.assertEqual(result.warnings, ())
        # Uncertain conditional override of TargetFramework must not be guessed.
        self.put("bad/Bad.csproj", (
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            '<TargetFramework>net8.0</TargetFramework>'
            '<TargetFramework Condition="\'$(UnknownFlag)\' == \'1\'">net9.0</TargetFramework>'
            '</PropertyGroup></Project>'
        ))
        with self.assertRaisesRegex(ValueError, "framework"):
            self.discover("bad/Bad.cs")


if __name__ == "__main__":
    unittest.main()
