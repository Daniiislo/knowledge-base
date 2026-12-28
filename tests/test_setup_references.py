"""Compile-reference planning, installation and approval with synthetic packages. No test uses the network."""

import base64
from contextlib import redirect_stdout
import hashlib
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kb_test_support import helper_options, nupkg, pin, project_helper_gap
from plugins.kb.runtime import references as installer, requirements, workflow
from plugins.kb.runtime.packages import Package, PackageError
from plugins.kb.runtime.references import install_reference
from tools.source_map.adapters.dotnet.csharp.context_discovery import discover_project_context
from tools.source_map.adapters.dotnet.csharp.package_references import (
    ReferenceCache, compile_assets, declared_dependencies, declared_framework_references, exact_version, load_pins,
)
from tools.source_map.adapters.dotnet.csharp.project_context import load_project_context
from tools.source_map.adapters.dotnet.csharp.roslyn import accepts_project_context


HELPER, REFERENCES = os.environ.get("KB_TEST_ROSLYN_HELPER"), os.environ.get("KB_TEST_ROSLYN_REFERENCES")
NO_MAP = project_helper_gap()
RULES = {"lib/net7.0/Synthetic.Rules.dll": b"rules metadata", "tools/install.ps1": b"never run",
         "build/Synthetic.Rules.targets": b"<Project/>", "lib/net48/Synthetic.Rules.dll": b"old metadata"}


def project(*items, frameworks="net8.0", properties=""):
    return (f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>{frameworks}</TargetFramework>'
            f'{properties}</PropertyGroup><ItemGroup>{"".join(items)}</ItemGroup></Project>')


def package(name, version='Version="1.0.0"', extra=""):
    return f'<PackageReference Include="{name}" {version} {extra}/>'


def link(path, extra=""):
    return f'<ProjectReference Include="../{path}/{path}.csproj" {extra}/>'


class MetadataTest(unittest.TestCase):
    def test_only_one_literal_version_is_exact(self):
        for text, expected in (("6.0.1", "6.0.1"), ("[6.0.1]", "6.0.1"), ("1.0", "1.0.0"), ("1.2.3.0", "1.2.3"),
                               ("1.2.3.4", "1.2.3.4"), ("2.0.0-Beta.1", "2.0.0-beta.1"), ("6.*", None),
                               ("[1.0,2.0)", None), ("$(Version)", None), ("[1.0.0", None), ("../1", None), ("", None)):
            with self.subTest(text):
                self.assertEqual(exact_version(text), expected)

    def test_compile_assets_follow_nearest_framework_and_prefer_ref(self):
        names = ("lib/net8.0/A.dll", "lib/net6.0/A.dll", "ref/net6.0/A.dll", "lib/net48/A.dll", "lib/net8.0/vi/A.resources.dll")
        self.assertEqual(compile_assets(names, "net8.0"), ("ref/net6.0/A.dll",))
        self.assertEqual(compile_assets(names[:2], "net7.0"), ("lib/net6.0/A.dll",))
        self.assertEqual(compile_assets(("lib/netstandard2.0/A.dll", "lib/netcoreapp3.1/A.dll"), "net8.0"),
                         ("lib/netcoreapp3.1/A.dll",))
        self.assertIsNone(compile_assets(("lib/net9.0/A.dll", "lib/net48/A.dll"), "net8.0"))
        self.assertEqual(compile_assets(("lib/net8.0/_._",), "net8.0"), ())
        self.assertEqual(compile_assets(("build/A.targets",), "net8.0"), ())

    def test_dependencies_use_the_matching_group_and_skip_runtime_only_entries(self):
        def spec(body):
            return f"<package><metadata><dependencies>{body}</dependencies></metadata></package>".encode()

        body = spec('<group targetFramework=".NETStandard2.0"><dependency id="Old" version="1"/></group>'
                    '<group targetFramework="net6.0"><dependency id="New" version="1"/>'
                    '<dependency id="Hidden" version="1" exclude="Compile"/></group>')
        self.assertEqual(declared_dependencies(body, "net8.0"), ("new",))
        self.assertEqual(declared_dependencies(spec('<dependency id="Flat" version="1"/>'), "net8.0"), ("flat",))
        with self.assertRaises(ValueError):
            declared_dependencies(b"<!DOCTYPE x><package/>", "net8.0")

    def test_framework_references_use_matching_group_and_reject_dtd(self):
        def spec(body):
            return f"<package><metadata><frameworkReferences>{body}</frameworkReferences></metadata></package>".encode()

        body = spec('<group targetFramework=".NETStandard2.0"><frameworkReference name="Old.App"/></group>'
                    '<group targetFramework="net8.0"><frameworkReference name="Microsoft.AspNetCore.App"/></group>')
        self.assertEqual(declared_framework_references(body, "net8.0"), ("Microsoft.AspNetCore.App",))
        self.assertEqual(declared_framework_references(b"<package><metadata/></package>", "net8.0"), ())
        with self.assertRaises(ValueError):
            declared_framework_references(b"<!DOCTYPE x><package/>", "net8.0")


class ReferenceCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.repo, self.plugin, self.home = self.root / "repo", self.root / "plugin", self.root / "home"
        self.program, self.cache = self.root / "program", self.root / "cache"
        self.nuget = self.home / ".nuget/packages"
        for folder in (self.repo, self.plugin / "runtime/assets", self.home):
            folder.mkdir(parents=True)
        pack = self.program / "dotnet/packs/Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        (pack / "System.Runtime.dll").write_bytes(b"framework metadata")
        self.files = []

    def put(self, path, text):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        if path not in self.files:
            self.files.append(path)

    def add(self, name, *items, **options):
        """Create one project with one source file."""
        self.put(f"{name}/{name}.csproj", project(*items, **options))
        self.put(f"{name}/{name}Code.cs", f"public class {name}Code {{ }}")

    def pins(self, *rows):
        path = self.plugin / "runtime/references.json"
        path.write_text(json.dumps({"schema": 1, "packages": list(rows)}), encoding="utf-8")
        return load_pins(path)

    def rules(self, dependencies="", **changes):
        """Pin the synthetic package and ship its archive inside the plugin."""
        body = nupkg("Synthetic.Rules", RULES, dependencies)
        (self.plugin / "runtime/assets/synthetic.rules.1.0.0.nupkg").write_bytes(body)
        return self.pins(pin("synthetic.rules", "1.0.0", body, "lib/net7.0/Synthetic.Rules.dll", **changes))

    def cached(self, name, version, dependencies="", files=("lib/net8.0/{}.dll",), framework_references=""):
        folder = self.nuget / name.lower() / version
        for item in files:
            path = folder / item.format(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"cached metadata")
        fw = f"<frameworkReferences>{framework_references}</frameworkReferences>" if framework_references else ""
        (folder / f"{name.lower()}.nuspec").write_text(
            f"<package><metadata><dependencies>{dependencies}</dependencies>{fw}</metadata></package>", encoding="utf-8")

    def discover(self, *scope, pins=None, offer=True):
        sources = [path for path in self.files if path.endswith(".cs") and (not scope or path.split("/")[0] in scope)]
        return discover_project_context(self.repo, sources, self.files, self.program / "dotnet/packs", self.nuget,
                                        references=ReferenceCache(self.cache, pins or {}, offer=offer))

    @staticmethod
    def names(draft):
        """List each project's package references by file name, without the framework one."""
        return {row["name"]: [Path(ref).name for ref in row["references"] if not ref.endswith("System.Runtime.dll")]
                for row in draft.projects}

    @staticmethod
    def reasons(draft):
        return {(row["id"], row["version"], row["reason"]) for row in draft.unresolved}


class DiscoveryTest(ReferenceCase):
    def test_exact_version_in_the_local_cache_needs_no_plan(self):
        self.add("App", package("Demo"))
        self.cached("Demo", "1.0.0")
        draft = self.discover()
        self.assertEqual((self.names(draft), draft.downloads, draft.warnings), ({"App": ["Demo.dll"]}, (), ()))

    def test_another_cached_version_is_never_used_instead(self):
        self.add("App", package("Demo"))
        self.cached("Demo", "1.0.1")
        draft = self.discover()
        self.assertEqual(self.names(draft), {"App": []})
        self.assertEqual(self.reasons(draft), {("demo", "1.0.0", "no_reviewed_download")})
        self.assertIn("App/App.csproj: package demo 1.0.0 not loaded", draft.warnings[0])

    def test_reviewed_package_becomes_a_readable_deterministic_plan(self):
        self.add("App", package("Synthetic.Rules"))
        pins = self.rules()
        draft = self.discover(pins=pins)
        [row] = draft.downloads
        self.assertEqual((row["id"], row["version"], row["frameworks"], row["projects"], row["assets"]),
                         ("synthetic.rules", "1.0.0", ["net8.0"], ["App/App.csproj"], ["lib/net7.0/Synthetic.Rules.dll"]))
        self.assertEqual(row["source"], "https://api.nuget.org/v3-flatcontainer/synthetic.rules/1.0.0/"
                                        "synthetic.rules.1.0.0.nupkg")
        self.assertTrue(Path(row["destination"]).is_relative_to(self.cache))
        self.assertEqual(draft, self.discover(pins=pins))
        self.assertFalse(self.cache.exists())
        declined = self.discover(pins=pins, offer=False)
        self.assertEqual((declined.downloads, self.reasons(declined)),
                         ((), {("synthetic.rules", "1.0.0", "download_declined")}))

    def test_packages_stay_with_their_project_and_flow_only_through_links(self):
        for name in ("Shared", "Hidden", "Tool", "Solo"):
            self.cached(name, "1.0.0")
        self.add("Lib", package("Shared"), package("Hidden", extra='PrivateAssets="compile"'),
                 package("Tool", extra='PrivateAssets="all"'))
        self.add("App", link("Lib"))
        self.add("Top", link("App"))
        self.add("Other", package("Solo"))
        self.assertEqual(self.names(self.discover()), {
            "Lib": ["Hidden.dll", "Shared.dll"], "App": ["Shared.dll"], "Top": ["Shared.dll"], "Other": ["Solo.dll"]})
        self.add("App", link("Lib", 'PrivateAssets="all"'))
        self.assertEqual(self.names(self.discover())["Top"], [])

    def test_links_pass_through_a_project_outside_the_scope(self):
        self.cached("Shared", "1.0.0")
        self.add("Lib")
        self.add("Middle", link("Lib"), package("Shared"))
        self.add("App", link("Middle"))
        draft = self.discover("App", "Lib")
        rows = {row["name"]: row for row in draft.projects}
        self.assertEqual((rows.keys(), rows["App"]["dependencies"]), ({"App", "Lib"}, ["Lib"]))
        self.assertEqual(self.names(draft), {"App": ["Shared.dll"], "Lib": []})
        self.assertIn("App/App.csproj: referenced project outside the approved source scope", draft.warnings)

    def test_project_with_many_packages_gets_all_of_them(self):
        count = 180
        for number in range(count):
            following = f'<dependency id="P{number + 1}" version="1.0.0" />' if number % 9 < 6 and number + 1 < count else ""
            self.cached(f"P{number}", "1.0.0", following)
        self.add("App", *(package(f"P{number}") for number in range(0, count, 9)),
                 *(package(f"P{number}") for number in range(count) if number % 9 > 6))
        draft = self.discover()
        self.assertEqual((len(self.names(draft)["App"]), self.reasons(draft)), (count, set()))

    def test_version_of_the_project_wins_over_the_range_of_a_dependency(self):
        self.cached("Shared", "3.0.0")
        self.cached("Uses", "1.0.0", '<dependency id="Shared" version="[2.0.0, 3.0.0)" />')
        self.add("App", package("Uses"), package("Shared", 'Version="3.0.0"'))
        draft = self.discover()
        self.assertEqual((self.names(draft)["App"], self.reasons(draft)), (["Shared.dll", "Uses.dll"], set()))
        self.assertEqual(draft.warnings, ("App/App.csproj: shared 3.0.0 is used as the project states, although "
                                          "another package asks for [2.0.0, 3.0.0)",))

    def test_global_usings_of_a_package_apply_to_the_project_that_names_it(self):
        self.cached("Kit", "1.0.0")
        build = self.nuget / "kit/1.0.0/build"
        build.mkdir()
        (build / "Kit.props").write_text(
            """<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003">
  <ItemGroup Condition="'$(Language)' == 'C#' AND ('$(ImplicitUsings)' == 'true' or '$(ImplicitUsings)' == 'enable')">
    <Using Include="Kit.Hosting" /><Using Include="Kit.Console" Static="true" /><Using Include="Kit.Unknown" Condition="$(Other)" />
  </ItemGroup>
  <Target Name="Never"><ItemGroup><Using Include="Kit.Target" /></ItemGroup></Target>
</Project>""", encoding="utf-8")
        implicit = "<PropertyGroup><ImplicitUsings>enable</ImplicitUsings></PropertyGroup>"
        self.add("App", package("Kit"))
        self.put("Named/Named.csproj", project(package("Kit")).replace("</Project>", implicit + "</Project>"))
        self.put("Named/Code.cs", "class Code { }")
        usings = {row["name"]: [name for name in row["global_usings"] if name.startswith("Kit")]
                  for row in self.discover().projects}
        self.assertEqual(usings, {"App": [], "Named": ["Kit.Hosting"]})
        (build / "Kit.props").write_text("<!DOCTYPE x><Project />", encoding="utf-8")
        self.assertIn("Named/Named.csproj: global usings of package kit were not read", self.discover().warnings)

    def test_conflicting_or_inexact_versions_stay_unresolved(self):
        self.cached("Shared", "1.0.0")
        self.cached("Shared", "2.0.0")
        self.add("One", package("Shared"))
        self.add("Two", package("Shared", 'Version="2.0.0"'))
        self.add("App", link("One"), link("Two"))
        self.add("Range", package("Shared", 'Version="1.*"'))
        draft = self.discover()
        self.assertEqual((self.names(draft)["App"], self.names(draft)["Range"]), ([], []))
        self.assertEqual(self.reasons(draft), {("shared", "", "version_conflict"), ("shared", "", "version_not_exact")})
        # The project's own version settles a conflict between its links.
        self.add("App", link("One"), link("Two"), package("Shared"))
        self.assertEqual(self.names(self.discover())["App"], ["Shared.dll"])

    def test_central_versions_and_properties_are_read_from_metadata(self):
        self.cached("Central", "1.0.0")
        self.cached("Override", "3.0.0")
        self.put("Directory.Packages.props", "<Project><PropertyGroup><ManagePackageVersionsCentrally>true"
                 "</ManagePackageVersionsCentrally><CentralVersion>1.0.0</CentralVersion></PropertyGroup><ItemGroup>"
                 '<PackageVersion Include="Central" Version="$(CentralVersion)"/>'
                 '<PackageVersion Include="Override" Version="1.0.0"/></ItemGroup></Project>')
        self.add("App", package("Central", ""), package("Override", 'VersionOverride="3.0.0"'))
        draft = self.discover()
        self.assertEqual((self.names(draft), draft.warnings), ({"App": ["Central.dll", "Override.dll"]}, ()))

    def test_unknown_condition_makes_the_version_unknown(self):
        self.cached("Demo", "1.0.0")
        self.add("App", package("Demo"), package("Demo", 'Version="2.0.0"', 'Condition="\'$(Unknown)\' == \'x\'"'))
        self.assertEqual(self.reasons(self.discover()), {("demo", "", "version_not_exact")})
        self.add("App", package("Demo", 'Version="$(DemoVersion)"'), properties="<DemoVersion>1.0.0</DemoVersion>"
                 "<DemoVersion Condition=\"'$(Unknown)' == 'x'\">2.0.0</DemoVersion>")
        self.assertEqual(self.reasons(self.discover()), {("demo", "", "version_not_exact")})

    def test_nuspec_declared_transitive_package_uses_compatible_cache(self):
        self.cached("Inner", "5.0.0")
        self.cached("Demo", "1.0.0", '<dependency id="Inner" version="5.0.0"/><dependency id="System.Runtime" version="4"/>')
        self.add("App", package("Demo"))
        draft = self.discover()
        self.assertEqual((self.names(draft), self.reasons(draft)),
                         ({"App": ["Demo.dll", "Inner.dll"]}, set()))
        # An available assembly is insufficient when the metadata states no version.
        self.cached("Demo", "1.0.0", '<dependency id="Inner"/>')
        unstated = self.discover()
        self.assertEqual((self.names(unstated), self.reasons(unstated)),
                         ({"App": ["Demo.dll"]}, {("inner", "", "version_not_stated")}))
        self.cached("Demo", "1.0.0", '<dependency id="Inner" version="5.0.0"/>')
        self.add("App", package("Demo"), package("Inner", 'Version="5.0.0"'))
        self.assertEqual(self.discover().warnings, ())

    def test_restored_package_with_missing_files_is_planned_from_its_exact_version(self):
        self.add("App", package("Synthetic.Rules", 'Version="1.*"'))
        self.put("App/obj/project.assets.json", json.dumps({
            "project": {"restore": {"projectPath": str(self.repo / "App/App.csproj")}},
            "libraries": {"Synthetic.Rules/1.0.0": {"path": "synthetic.rules/1.0.0"}},
            "targets": {"net8.0": {"Synthetic.Rules/1.0.0": {
                "type": "package", "compile": {"lib/net7.0/Synthetic.Rules.dll": {}}}}}}))
        self.assertEqual([row["id"] for row in self.discover(pins=self.rules()).downloads], ["synthetic.rules"])

    def test_package_declared_framework_reference_flows_across_non_private_links_only(self):
        asp = self.program / "dotnet/packs/Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        asp.mkdir(parents=True)
        (asp / "Microsoft.AspNetCore.Http.dll").write_bytes(b"aspnet metadata")
        self.cached(
            "AspNetHelper",
            "1.0.0",
            framework_references='<group targetFramework="net8.0"><frameworkReference name="Microsoft.AspNetCore.App"/></group>',
        )
        self.add("Core", package("AspNetHelper"))
        self.add("Services", link("Core"))
        self.add("Isolated")
        self.add("PrivatePkg", package("AspNetHelper", extra='PrivateAssets="compile"'))
        self.add("FromPrivatePkg", link("PrivatePkg"))
        self.add("PrivateRef", link("Core", 'PrivateAssets="all"'))
        self.add("BeyondPrivateRef", link("PrivateRef"))
        names = self.names(self.discover())
        for expected in ("Core", "Services", "PrivatePkg", "PrivateRef"):
            self.assertIn("Microsoft.AspNetCore.Http.dll", names[expected], expected)
        for excluded in ("Isolated", "FromPrivatePkg", "BeyondPrivateRef"):
            self.assertNotIn("Microsoft.AspNetCore.Http.dll", names[excluded], excluded)

    def test_unretrieved_aspnet_named_package_never_injects_framework_reference(self):
        asp = self.program / "dotnet/packs/Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        asp.mkdir(parents=True)
        (asp / "Microsoft.AspNetCore.Http.dll").write_bytes(b"aspnet metadata")
        self.add("Core", package("Microsoft.AspNetCore.Mvc.NewtonsoftJson", 'Version="8.0.4"'))
        self.add("Services", link("Core"))
        draft = self.discover()
        names = self.names(draft)
        self.assertNotIn("Microsoft.AspNetCore.Http.dll", names["Core"])
        self.assertNotIn("Microsoft.AspNetCore.Http.dll", names["Services"])
        self.assertIn(("microsoft.aspnetcore.mvc.newtonsoftjson", "8.0.4", "no_reviewed_download"), self.reasons(draft))

    def test_project_assets_framework_references_loaded_for_that_project_only(self):
        asp = self.program / "dotnet/packs/Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        asp.mkdir(parents=True)
        (asp / "Microsoft.AspNetCore.Http.dll").write_bytes(b"aspnet metadata")
        self.cached("AspNetHelper", "1.0.0")
        self.add("Core", package("AspNetHelper"))
        self.add("Isolated")
        self.put("Core/obj/project.assets.json", json.dumps({
            "project": {"restore": {"projectPath": str(self.repo / "Core/Core.csproj")}},
            "libraries": {"AspNetHelper/1.0.0": {"path": "aspnethelper/1.0.0"}},
            "targets": {"net8.0": {"AspNetHelper/1.0.0": {
                "type": "package",
                "compile": {"lib/net8.0/AspNetHelper.dll": {}},
                "frameworkReferences": ["Microsoft.AspNetCore.App"],
            }}},
        }))
        names = self.names(self.discover())
        self.assertIn("Microsoft.AspNetCore.Http.dll", names["Core"])
        self.assertNotIn("Microsoft.AspNetCore.Http.dll", names["Isolated"])

    def test_verified_reference_cache_package_loads_declared_framework_reference(self):
        asp = self.program / "dotnet/packs/Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        asp.mkdir(parents=True)
        (asp / "Microsoft.AspNetCore.Http.dll").write_bytes(b"aspnet metadata")
        body = nupkg(
            "Synthetic.WebExt",
            {"lib/net8.0/Synthetic.WebExt.dll": b"web ext"},
            framework_references='<group targetFramework="net8.0"><frameworkReference name="Microsoft.AspNetCore.App"/></group>',
        )
        (self.plugin / "runtime/assets/synthetic.webext.1.0.0.nupkg").write_bytes(body)
        pins = self.pins(pin("synthetic.webext", "1.0.0", body, "lib/net8.0/Synthetic.WebExt.dll"))
        install_reference(ReferenceCache(self.cache, pins), self.plugin, pins["synthetic.webext", "1.0.0"])
        self.add("Core", package("Synthetic.WebExt"))
        self.add("Services", link("Core"))
        self.add("Other")
        names = self.names(self.discover(pins=pins))
        self.assertIn("Microsoft.AspNetCore.Http.dll", names["Core"])
        self.assertIn("Microsoft.AspNetCore.Http.dll", names["Services"])
        self.assertNotIn("Microsoft.AspNetCore.Http.dll", names["Other"])


@unittest.skipUnless(os.name == "nt", "the preview installs packages on Windows only")
class InstallTest(ReferenceCase):
    def test_cold_cache_and_staging_preserve_inherited_windows_acl(self):
        from test_setup_packages import assert_inherited_windows_acl

        pins = self.rules()
        original = installer._fetch

        def check_stage(plugin, pin, archive):
            assert_inherited_windows_acl(self, archive.parent.parent)
            return original(plugin, pin, archive)

        with patch.object(installer, "_fetch", side_effect=check_stage):
            result = self.install(pins)
        for folder in (self.cache, result.parent, result):
            assert_inherited_windows_acl(self, folder)

    def install(self, pins):
        [entry] = pins.values()
        return install_reference(ReferenceCache(self.cache, pins), self.plugin, entry)

    def test_only_listed_compile_files_are_extracted_and_a_warm_run_is_offline(self):
        self.add("App", package("Synthetic.Rules"))
        self.add("Other")
        pins = self.rules()
        folder = self.install(pins)
        self.assertEqual({path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()},
                         {"package.nupkg", "lib/net7.0/Synthetic.Rules.dll"})
        (self.plugin / "runtime/assets/synthetic.rules.1.0.0.nupkg").unlink()
        with patch.object(installer, "_open_registry", side_effect=AssertionError("network")):
            self.assertEqual(self.install(pins), folder)
        draft = self.discover(pins=pins)
        self.assertEqual((self.names(draft), draft.downloads, draft.warnings),
                         ({"App": ["Synthetic.Rules.dll"], "Other": []}, (), ()))

    def test_wrong_hash_size_or_listed_file_never_reaches_the_cache(self):
        other = base64.b64encode(b"x" * 64).decode("ascii")
        for changes in ({"sha512": other}, {"size": 10}, {"size": 100000}, {"assets": ["lib/net7.0/Missing.dll"]}):
            with self.subTest(changes), self.assertRaises(PackageError):
                self.install(self.rules(**changes))
            self.assertFalse([path for path in self.cache.rglob("*") if path.is_file()])

    def test_changed_cache_files_are_refused_and_never_overwritten(self):
        pins = self.rules()
        folder = self.install(pins)
        for name in ("lib/net7.0/Synthetic.Rules.dll", "package.nupkg", "lib/net7.0/Extra.dll"):
            path = folder / name
            original = path.read_bytes() if path.exists() else None
            path.write_bytes(b"changed")
            with self.subTest(name):
                self.assertIsNone(ReferenceCache(self.cache, pins).locate("synthetic.rules", "1.0.0"))
                with self.assertRaisesRegex(PackageError, "refusing to overwrite"):
                    self.install(pins)
                self.assertEqual(path.read_bytes(), b"changed")
            path.unlink() if original is None else path.write_bytes(original)
        self.assertIsNotNone(ReferenceCache(self.cache, pins).locate("synthetic.rules", "1.0.0"))

    def test_archive_with_a_nearer_framework_than_the_catalog_is_not_loaded(self):
        self.add("App", package("Synthetic.Rules"))
        body = nupkg("Synthetic.Rules", {**RULES, "lib/net8.0/Synthetic.Rules.dll": b"nearer"})
        (self.plugin / "runtime/assets/synthetic.rules.1.0.0.nupkg").write_bytes(body)
        pins = self.pins(pin("synthetic.rules", "1.0.0", body, "lib/net7.0/Synthetic.Rules.dll"))
        self.install(pins)
        draft = self.discover(pins=pins)
        self.assertEqual((self.names(draft), self.reasons(draft)),
                         ({"App": []}, {("synthetic.rules", "1.0.0", "catalog_mismatch")}))

    def test_download_uses_only_the_exact_registry_address(self):
        pins = self.rules()
        body = (archive := self.plugin / "runtime/assets/synthetic.rules.1.0.0.nupkg").read_bytes()
        archive.unlink()
        with patch.object(installer, "_open_registry", return_value=BytesIO(body)) as opened:
            self.install(pins)
        opened.assert_called_once_with("https://api.nuget.org/v3-flatcontainer/synthetic.rules/1.0.0/"
                                       "synthetic.rules.1.0.0.nupkg")
        with self.assertRaisesRegex(PackageError, "redirect"):
            installer._NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid/x")

    def test_catalog_refuses_unsafe_or_ambiguous_entries(self):
        good = pin("demo", "1.0.0", b"body", "lib/net8.0/Demo.dll")
        for change in ({"id": "../demo"}, {"id": "Demo"}, {"version": "1.*"}, {"sha512": "abc"}, {"size": 0},
                       {"assets": []}, {"assets": ["tools/install.ps1"]}, {"assets": ["lib/../Demo.dll"]},
                       {"assets": ["C:/Demo.dll"]}, {"source": "https://example.invalid"}):
            with self.subTest(change), self.assertRaisesRegex(ValueError, "catalog is invalid"):
                self.pins({**good, **change})
        with self.assertRaisesRegex(ValueError, "catalog is invalid"):
            self.pins(good, good)

    def test_reviewed_manifest_accepts_only_verified_cache_files(self):
        self.put("App/AppCode.cs", "class A { }")
        pins = self.rules()
        folder = self.install(pins)
        manifest = self.root / "context.json"

        def load(reference, cache):
            manifest.write_text(json.dumps({"schema": 1, "projects": [
                {"name": "App", "paths": ["App/AppCode.cs"], "dependencies": [], "references": [str(reference)]}]}),
                encoding="utf-8")
            return load_project_context(manifest, self.repo, cache)

        verified = folder / "lib/net7.0/Synthetic.Rules.dll"
        self.assertEqual(load(verified, ReferenceCache(self.cache, pins)).projects[0]["references"], [str(verified)])
        loose = self.cache / "references/Loose.dll"
        loose.write_bytes(b"unreviewed")
        for reference, cache in ((loose, ReferenceCache(self.cache, pins)), (verified, None),
                                 (verified, ReferenceCache(self.cache, {}))):
            with self.subTest(reference.name, reviewed=cache is not None), self.assertRaises(ValueError):
                load(reference, cache)
        verified.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "reviewed package"):
            load(verified, ReferenceCache(self.cache, pins))


class SetupCase(ReferenceCase):
    """Run setup's planner in this process. Only the final map build or the helper is replaced."""

    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        bundle = self.plugin / "preview/roslyn"
        (bundle / "refs/net8.0").mkdir(parents=True)
        (bundle / "refs/net8.0/System.Runtime.dll").write_bytes(b"framework metadata")
        (bundle / "RoslynHelper.exe").write_bytes(b"synthetic helper; never started")
        self.contexts = []

    def scope(self):
        return tuple(sorted({path.split("/")[0] for path in self.files}))

    def setup(self, *extra, supports=True, mode="setup"):
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True, capture_output=True)
        _, args = workflow._args(mode, ["--repo", str(self.repo), "--allow", "all", *extra])
        inputs = workflow.Inputs(self.plugin, self.repo, self.cache, self.scope(), (), None, args.csharp_context)

        def build(_, __, ___, context=None):
            self.contexts.append(context)
            return 0

        output = StringIO()
        with (patch.object(Path, "home", return_value=self.home), patch.object(workflow, "_source_map", build),
              patch("tools.source_map.adapters.dotnet.csharp.roslyn.accepts_project_context", return_value=supports),
              patch.object(installer, "_open_registry", side_effect=AssertionError("network")),
              redirect_stdout(output)):
            code = workflow._execute(mode, args, inputs, self.program)
        lines = output.getvalue().splitlines()
        return SimpleNamespace(code=code, plan=json.loads(lines[-1]) if lines else None)


@unittest.skipUnless(os.name == "nt", "the preview installs packages on Windows only")
class SetupFlowTest(SetupCase):
    def test_sparse_omitted_approved_csharp_fails_before_runtime_or_context_read(self):
        self.add("App")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True, capture_output=True)
        (self.repo / "App/AppCode.cs").unlink()
        _, args = workflow._args("setup", ["--repo", str(self.repo), "--allow", "App"])
        inputs = workflow.Inputs(self.plugin, self.repo, self.cache, ("App",), (), None, None)
        with (patch.object(workflow, "load_catalog", side_effect=AssertionError("runtime discovery started")),
              self.assertRaisesRegex(ValueError, "missing from the working tree.*sparse checkout")):
            workflow._execute("setup", args, inputs, self.program)
        self.assertFalse(self.cache.exists())

    def test_missing_reference_is_planned_approved_installed_and_then_reused(self):
        self.add("App", package("Synthetic.Rules"))
        self.add("Other")
        self.rules()
        first = self.setup()
        self.assertEqual((first.code, self.contexts, self.cache.exists()), (workflow.APPROVAL_REQUIRED, [], False))
        context = first.plan["csharp_context"]
        self.assertEqual((context["mode"], context["warnings"], context["unresolved"]), ("partial", [], []))
        self.assertEqual([(row["id"], row["origin"]) for row in context["downloads"]], [("synthetic.rules", "bundled")])
        approved = self.setup("--approve", first.plan["approval_id"])
        self.assertEqual((approved.code, approved.plan["status"], approved.plan["csharp_context"]["mode"]),
                         (0, "ready", "project"))
        rows = {row["name"]: row["references"] for row in self.contexts[-1].projects}
        self.assertTrue(any(ref.endswith("Synthetic.Rules.dll") for ref in rows["App"]))
        self.assertFalse(any(ref.endswith("Synthetic.Rules.dll") for ref in rows["Other"]))
        warm = self.setup()
        self.assertEqual((warm.code, warm.plan["csharp_context"]["downloads"], len(self.contexts)), (0, [], 2))

    def test_changed_plan_invalidates_the_approval(self):
        self.add("App", package("Synthetic.Rules"))
        self.rules()
        approval = self.setup().plan["approval_id"]
        self.add("App", package("Synthetic.Rules"), properties="<DefineConstants>CHANGED</DefineConstants>")
        with self.assertRaisesRegex(ValueError, "plan changed"):
            self.setup("--approve", approval)
        # The same package from another origin is another plan.
        approval = self.setup().plan["approval_id"]
        (self.plugin / "runtime/assets/synthetic.rules.1.0.0.nupkg").unlink()
        with self.assertRaisesRegex(ValueError, "plan changed"):
            self.setup("--approve", approval)
        self.assertEqual((self.contexts, self.cache.exists()), ([], False))

    def test_gap_revealed_by_the_package_needs_a_new_decision(self):
        self.add("App", package("Synthetic.Rules"))
        self.rules('<dependency id="Synthetic.Inner" version="1.0.0"/>')
        second = self.setup("--approve", self.setup().plan["approval_id"])
        self.assertEqual((second.code, self.contexts), (workflow.APPROVAL_REQUIRED, []))
        self.assertEqual([(row["id"], row["reason"]) for row in second.plan["csharp_context"]["unresolved"]],
                         [("synthetic.inner", "no_reviewed_download")])
        final = self.setup("--approve", second.plan["approval_id"])
        self.assertEqual((final.code, final.plan["csharp_context"]["mode"]), (0, "partial"))

    def test_declined_or_unreviewed_package_leaves_an_explicit_partial_context(self):
        self.add("App", package("Synthetic.Rules"), package("Unknown"))
        self.rules()
        declined = self.setup("--no-reference-downloads")
        self.assertEqual({row["id"]: row["reason"] for row in declined.plan["csharp_context"]["unresolved"]},
                         {"synthetic.rules": "download_declined", "unknown": "no_reviewed_download"})
        self.assertEqual(self.setup("--no-reference-downloads", "--approve", declined.plan["approval_id"]).code, 0)
        self.assertFalse(self.cache.exists())


class HelperCompatibilityTest(SetupCase):
    def catalog(self, **changes):
        (self.plugin / "runtime/assets/roslyn.zip").write_bytes(b"synthetic")
        row = {"id": "roslyn", "version": "9.9.9", "source": "assets/roslyn.zip", "sha256": "0" * 64, "size": 9,
               "files": {"RoslynHelper.exe": "0" * 64}, **changes}
        (self.plugin / "runtime/catalog.json").write_text(json.dumps({"schema": 1, "packages": [row]}), encoding="utf-8")

    def test_outdated_helper_stops_before_any_plan(self):
        self.add("App")
        with self.assertRaisesRegex(ValueError, "does not support project context"):
            self.setup(supports=False)
        self.catalog()
        with self.assertRaisesRegex(ValueError, "no compatible helper to offer"):
            self.setup(supports=False)
        with self.assertRaisesRegex(ValueError, "Run kb:setup"):
            self.setup(supports=False, mode="init")
        self.assertEqual((self.contexts, self.cache.exists()), ([], False))

    def test_compatible_candidate_is_offered_when_the_catalog_has_one(self):
        self.add("App")
        self.catalog(capabilities=["csharp_projects"])
        result = self.setup(supports=False)
        self.assertEqual((result.code, [row["id"] for row in result.plan["packages"]]),
                         (workflow.APPROVAL_REQUIRED, ["roslyn"]))

    def test_scope_without_projects_keeps_using_an_older_helper(self):
        self.put("Loose.cs", "class Loose { }")
        self.assertEqual((self.setup(supports=False).code, self.contexts), (0, [None]))

    def test_catalog_refuses_an_unknown_capability(self):
        self.catalog(capabilities=["anything"])
        with self.assertRaisesRegex(ValueError, "catalog is invalid"):
            requirements.load_catalog(self.plugin)
        self.assertFalse(requirements.offerable(
            self.plugin, Package("roslyn", "1", "assets/roslyn.zip", "0" * 64, 1, {}), csharp_projects=True))

    @unittest.skipUnless(HELPER and REFERENCES, "Provide a Roslyn helper and its references")
    def test_probe_answers_for_the_real_helper_without_an_error(self):
        self.assertIs(type(accepts_project_context(helper_options())), bool)
        self.assertFalse(accepts_project_context({"helper": str(self.root / "RoslynHelper.exe"), "references": REFERENCES}))


@unittest.skipIf(NO_MAP, NO_MAP)
class SetupToMapTest(ReferenceCase):
    def test_installed_package_type_resolves_a_call_only_in_the_project_that_references_it(self):
        # The package holds a real reference assembly, so the compiler must really read the installed file.
        source = Path(REFERENCES) / "System.Collections.Immutable.dll"
        body = nupkg("Synthetic.Lists", {"lib/net8.0/System.Collections.Immutable.dll": source.read_bytes()})
        (self.plugin / "runtime/assets/synthetic.lists.1.0.0.nupkg").write_bytes(body)
        self.pins(pin("synthetic.lists", "1.0.0", body, "lib/net8.0/System.Collections.Immutable.dll"))
        packs = self.program / "dotnet/packs/Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        for path in Path(REFERENCES).glob("*.dll"):
            if path.name != source.name:
                (packs / path.name).write_bytes(path.read_bytes())
        code = ("public class {0}Rule {{ public void Hit() {{ }} }}\npublic class {0}Use {{ public void Run("
                "System.Collections.Immutable.ImmutableList<{0}Rule> rules) {{ rules[0].Hit(); }} }}\n")
        for name, items in (("App", [package("Synthetic.Lists")]), ("Other", [])):
            self.put(f"{name}/{name}.csproj", project(*items))
            self.put(f"{name}/{name}.cs", code.format(name))
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True, capture_output=True)
        options = helper_options()
        inputs = workflow.Inputs(self.plugin, self.repo, self.cache, ("App", "Other"), (), None)

        def run(*extra):
            _, args = workflow._args("setup", ["--repo", str(self.repo), "--allow", "all", *extra])
            output = StringIO()
            with (patch.object(Path, "home", return_value=self.home), redirect_stdout(output),
                  patch.dict(requirements._BUNDLE_PROBES, roslyn=("roslyn", lambda _: options, lambda _: options))):
                return workflow._execute("setup", args, inputs, self.program), output.getvalue()

        code, output = run()
        self.assertEqual(code, workflow.APPROVAL_REQUIRED)
        code, output = run("--approve", json.loads(output.splitlines()[-1])["approval_id"])
        self.assertEqual(code, 0, output)
        graph = json.loads((self.repo / workflow.OUTPUT).read_text(encoding="utf-8"))
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [nodes[edge["target"]]["path"] for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual(calls, ["App/App.cs"])


class SetupSkillTest(unittest.TestCase):
    def test_skill_never_asks_the_user_to_find_a_library(self):
        path = Path(__file__).parents[1] / "plugins/kb/skills/setup/SKILL.md"
        skill = " ".join(path.read_text(encoding="utf-8").split())
        for phrase in ("csharp_context.downloads", "csharp_context.unresolved", "--no-reference-downloads",
                       "Never ask the user to find a DLL"):
            self.assertIn(phrase, skill)
        self.assertIsNone(re.search(r"ask the user (for|to provide) (a|the) (DLL|package version|library)", skill))


if __name__ == "__main__":
    unittest.main()
