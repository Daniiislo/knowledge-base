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

    def discover(self, *sources):
        for source in sources:
            self.put(source, "class Placeholder {}")
        return discover_project_context(self.repo, sources, self.tracked, self.packs, self.cache)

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

    def test_compatible_framework_metadata_keeps_transitive_dependencies(self):
        pack = self.packs / "Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        for name in ("Microsoft.Extensions.Options.dll", "Microsoft.Extensions.DependencyInjection.Abstractions.dll"):
            (pack / name).write_bytes(b"metadata fixture")
        self.put("src/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><PackageReference Include="Microsoft.Extensions.Options" Version="8.0.0"/></ItemGroup></Project>')
        plan = self.discover("src/A.cs")
        self.assertIn(str(pack / "Microsoft.Extensions.DependencyInjection.Abstractions.dll"), plan.projects[0]["references"])
        self.assertTrue(any("instead of the exact" in item for item in plan.warnings))

    def test_unavailable_framework_does_not_fake_context(self):
        self.put("a/A.csproj", '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net7.0</TargetFramework></PropertyGroup></Project>')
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


if __name__ == "__main__":
    unittest.main()
