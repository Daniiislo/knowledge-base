"""Focused synthetic tests for C# compilation-support scope, metapackages, and setup wiring."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kb_test_support import helper_options, nupkg, pin, review_for
from plugins.kb.runtime import references as installer, requirements, workflow
from plugins.kb.runtime.packages import Package
from plugins.kb.runtime.references import install_reference
from tools.knowledge_base.sources.ingest import register_source, start_catalog
from tools.knowledge_base.sources.maps import record_map
from tools.knowledge_base.publish.snapshots import create_snapshot
from tools.source_map.adapters.dotnet.csharp.context_discovery import discover_project_context
from tools.source_map.adapters.dotnet.csharp.package_references import (
    ReferenceCache, declared_dependency_specs, load_pins, version_satisfies,
)
from tools.source_map.adapters.dotnet.csharp.profile import explicit_adapter
from tools.source_map.adapters.dotnet.csharp.project_context import load_project_context
from tools.source_map.adapters.dotnet.csharp.roslyn import (
    RoslynAdapterError, _decode, _request, accepts_compilation_support, accepts_private_dependencies,
)
from tools.source_map.pipeline.build import build_graph
from tools.source_map.pipeline.inventory import list_support_paths


_HELPER = os.environ.get("KB_TEST_ROSLYN_HELPER")
_REFERENCES = os.environ.get("KB_TEST_ROSLYN_REFERENCES")
_OLD_HELPER = os.environ.get("KB_TEST_OLD_ROSLYN_HELPER")


def _csproj(*items, frameworks="net8.0", properties=""):
    return (
        f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>{frameworks}</TargetFramework>'
        f'{properties}</PropertyGroup><ItemGroup>{"".join(items)}</ItemGroup></Project>'
    )


def _pkg(name, version='Version="1.0.0"', extra=""):
    return f'<PackageReference Include="{name}" {version} {extra}/>'


def _proj_ref(target, extra=""):
    return f'<ProjectReference Include="../{target}/{target}.csproj" {extra}/>'


def _git_init(repo: Path) -> None:
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)


def _git_commit_all(repo: Path, message: str = "init") -> None:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message], check=True, capture_output=True)


class MetapackageVersionAndTraversalTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.plugin = self.root / "plugin"
        self.home = self.root / "home"
        self.program = self.root / "program"
        self.cache = self.root / "cache"
        self.nuget = self.home / ".nuget/packages"
        for folder in (self.repo, self.plugin / "runtime/assets", self.home):
            folder.mkdir(parents=True)
        pack = self.program / "dotnet/packs/Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        (pack / "System.Runtime.dll").write_bytes(b"framework metadata")
        self.tracked: list[str] = []

    def put(self, rel: str, text: str) -> None:
        dest = self.repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        if rel not in self.tracked:
            self.tracked.append(rel)

    def add_project(self, name: str, *items: str, **kwargs) -> None:
        self.put(f"{name}/{name}.csproj", _csproj(*items, **kwargs))
        self.put(f"{name}/{name}Code.cs", f"public class {name}Code {{ }}")

    def cached(self, name: str, version: str, dependencies="", files=("lib/net8.0/{}.dll",), framework_references=""):
        folder = self.nuget / name.lower() / version
        folder.mkdir(parents=True, exist_ok=True)
        for item in files:
            path = folder / item.format(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"cached metadata")
        fw = f"<frameworkReferences>{framework_references}</frameworkReferences>" if framework_references else ""
        (folder / f"{name.lower()}.nuspec").write_text(
            f"<package><metadata><dependencies>{dependencies}</dependencies>{fw}</metadata></package>",
            encoding="utf-8",
        )

    def pins(self, *rows):
        path = self.plugin / "runtime/references.json"
        path.write_text(json.dumps({"schema": 1, "packages": list(rows)}), encoding="utf-8")
        return load_pins(path)

    def discover(self, *scope, pins=None, offer=True, support_sources=(), tracked_sources=()):
        sources = [p for p in self.tracked if p.endswith(".cs") and (not scope or p.split("/")[0] in scope)]
        return discover_project_context(
            self.repo, sources, self.tracked, self.program / "dotnet/packs", self.nuget,
            references=ReferenceCache(self.cache, pins or {}, offer=offer),
            support_sources=support_sources, tracked_sources=tracked_sources,
        )

    @staticmethod
    def ref_names(draft):
        return {
            row["name"]: [Path(ref).name for ref in row["references"] if not ref.endswith("System.Runtime.dll")]
            for row in draft.projects
        }

    @staticmethod
    def reasons(draft):
        return {(row["id"], row["version"], row["reason"]) for row in draft.unresolved}

    def test_version_range_compatibility_and_dependency_specs(self):
        self.assertTrue(version_satisfies("5.1.1", "5.1.1"))
        self.assertTrue(version_satisfies("5.2.0", "5.1.1"))
        self.assertFalse(version_satisfies("5.1.0", "5.1.1"))
        self.assertTrue(version_satisfies("5.1.1", "[5.1.1]"))
        self.assertFalse(version_satisfies("5.1.2", "[5.1.1]"))
        self.assertTrue(version_satisfies("5.1.1", "[5.1.1, 6.0.0)"))
        self.assertFalse(version_satisfies("6.0.0", "[5.1.1, 6.0.0)"))
        self.assertFalse(version_satisfies("5.2.0-alpha.1", "5.1.1"))
        self.assertFalse(version_satisfies("5.1.1", "5.*"))
        nuspec = (
            b'<package><metadata><dependencies>'
            b'<group targetFramework="net8.0">'
            b'<dependency id="Leaf.Core" version="[5.1.1, 6.0.0)"/>'
            b'<dependency id="RuntimeOnly" version="1.0.0" exclude="Compile"/>'
            b'</group></dependencies></metadata></package>'
        )
        self.assertEqual(declared_dependency_specs(nuspec, "net8.0"), (("leaf.core", "[5.1.1, 6.0.0)"),))

    def test_metapackage_attaches_cached_leaf_per_project_without_leakage_and_respects_private_assets(self):
        asp = self.program / "dotnet/packs/Microsoft.AspNetCore.App.Ref/8.0.34/ref/net8.0"
        asp.mkdir(parents=True)
        (asp / "Microsoft.AspNetCore.Http.dll").write_bytes(b"aspnet metadata")
        # Verified metapackage has no DLLs, points to Leaf.Core and Leaf.Web (with AspNetCore frameworkReference).
        self.cached(
            "Meta.Bundle", "5.1.1",
            dependencies='<group targetFramework="net8.0">'
                         '<dependency id="Leaf.Core" version="5.1.1"/>'
                         '<dependency id="Leaf.Web" version="[2.0.0, 3.0.0)"/>'
                         '<dependency id="Leaf.RuntimeOnly" version="1.0.0" exclude="Compile"/>'
                         '</group>',
            files=(),
        )
        self.cached("Leaf.Core", "5.1.1", files=("lib/net8.0/Leaf.Core.dll",))
        self.cached(
            "Leaf.Web", "2.1.0",
            files=("lib/net6.0/Leaf.Web.dll", "lib/net8.0/Leaf.Web.dll"),
            framework_references='<group targetFramework="net8.0"><frameworkReference name="Microsoft.AspNetCore.App"/></group>',
        )
        self.cached("Leaf.RuntimeOnly", "1.0.0", files=("lib/net8.0/Leaf.RuntimeOnly.dll",))

        self.add_project("Core", _pkg("Meta.Bundle", 'Version="5.1.1"'))
        self.add_project("Consumer", _proj_ref("Core"))
        self.add_project("PrivateLink", _proj_ref("Core", 'PrivateAssets="all"'))
        self.add_project("BeyondPrivateLink", _proj_ref("PrivateLink"))
        self.add_project("PrivateOwner", _pkg("Meta.Bundle", 'Version="5.1.1"', extra='PrivateAssets="compile"'))
        self.add_project("BehindPrivate", _proj_ref("PrivateOwner"))
        self.add_project("Unrelated")

        draft = self.discover()
        names = self.ref_names(draft)
        for expected in ("Core", "Consumer", "PrivateLink", "PrivateOwner"):
            self.assertIn("Leaf.Core.dll", names[expected], expected)
            self.assertIn("Leaf.Web.dll", names[expected], expected)
            self.assertIn("Microsoft.AspNetCore.Http.dll", names[expected], expected)
            self.assertNotIn("Leaf.RuntimeOnly.dll", names[expected], expected)
        for excluded in ("BeyondPrivateLink", "BehindPrivate", "Unrelated"):
            self.assertEqual(names[excluded], [], excluded)

    def test_metapackage_does_not_guess_missing_parent_even_when_leaf_is_cached(self):
        self.cached("Leaf.Core", "5.1.1", files=("lib/net8.0/Leaf.Core.dll",))
        self.add_project("App", _pkg("Leaf", 'Version="5.1.1"'))
        draft = self.discover()
        self.assertEqual(self.ref_names(draft), {"App": []})
        self.assertIn(("leaf", "5.1.1", "no_reviewed_download"), self.reasons(draft))

    def test_metapackage_cycle_incompatible_version_and_depth_limit_fail_explicitly(self):
        # Cycle: MetaA -> MetaB -> MetaA
        self.cached("MetaA", "1.0.0", dependencies='<dependency id="MetaB" version="1.0.0"/>', files=())
        self.cached("MetaB", "1.0.0", dependencies='<dependency id="MetaA" version="1.0.0"/>', files=())
        self.add_project("CycleApp", _pkg("MetaA", 'Version="1.0.0"'))
        cycle_draft = self.discover("CycleApp")
        self.assertTrue(any(r[2] == "dependency_cycle" for r in self.reasons(cycle_draft)))

        # Incompatible cached version: MetaRange wants [5.1.1, 6.0.0), only 6.0.0 cached.
        self.cached("MetaRange", "1.0.0", dependencies='<dependency id="LeafRange" version="[5.1.1, 6.0.0)"/>', files=())
        self.cached("LeafRange", "6.0.0", files=("lib/net8.0/LeafRange.dll",))
        self.add_project("RangeApp", _pkg("MetaRange", 'Version="1.0.0"'))
        range_draft = self.discover("RangeApp")
        self.assertEqual(self.ref_names(range_draft)["RangeApp"], [])
        self.assertIn(("leafrange", "", "version_incompatible"), self.reasons(range_draft))

        # Depth limit: 10-hop metapackage chain exceeds depth limit (8) cleanly without hanging.
        for idx in range(10):
            nxt = f'<dependency id="Deep{idx + 1}" version="1.0.0"/>' if idx < 9 else ""
            self.cached(f"Deep{idx}", "1.0.0", dependencies=nxt, files=())
        self.add_project("DeepApp", _pkg("Deep0", 'Version="1.0.0"'))
        deep_draft = self.discover("DeepApp")
        self.assertTrue(any(r[2] == "dependency_limit_exceeded" for r in self.reasons(deep_draft)))

    def test_direct_leaf_dependencies_use_verified_cache_and_keep_missing_versions(self):
        self.cached("Leaf.Direct", "1.0.0", dependencies='<dependency id="Leaf.Child" version="1.0.0"/>',
                    files=("lib/net8.0/Leaf.Direct.dll",))
        self.cached("Leaf.Child", "1.0.0", dependencies='<dependency id="Leaf.Grandchild" version="1.0.0"/>',
                    files=("lib/net8.0/Leaf.Child.dll",))
        self.cached("Leaf.Grandchild", "1.0.0", files=("lib/net8.0/Leaf.Grandchild.dll",))
        self.add_project("DirectApp", _pkg("Leaf.Direct", 'Version="1.0.0"'))
        self.add_project("Unrelated")
        draft = self.discover("DirectApp", "Unrelated")
        self.assertEqual(set(self.ref_names(draft)["DirectApp"]),
                         {"Leaf.Direct.dll", "Leaf.Child.dll", "Leaf.Grandchild.dll"})
        self.assertEqual(self.ref_names(draft)["Unrelated"], [])
        self.assertEqual(draft.unresolved, ())

        self.cached("Leaf.Gap", "1.0.0", dependencies='<dependency id="Leaf.Absent" version="2.0.0"/>',
                    files=("lib/net8.0/Leaf.Gap.dll",))
        self.add_project("GapApp", _pkg("Leaf.Gap", 'Version="1.0.0"'))
        gap = self.discover("GapApp")
        self.assertIn(("leaf.absent", "2.0.0", "no_reviewed_download"), self.reasons(gap))

    def test_metapackage_leaf_transitive_dependencies_are_traversed_or_reported(self):
        # Finding 4: Leaf.A reached via Meta.Bundle has compile dependency Leaf.B [1.0.0, 2.0.0).
        self.cached("Meta.Chain", "1.0.0", dependencies='<dependency id="Leaf.A" version="1.0.0"/>', files=())
        self.cached(
            "Leaf.A", "1.0.0",
            dependencies='<group targetFramework="net8.0"><dependency id="Leaf.B" version="[1.0.0, 2.0.0)"/></group>',
            files=("lib/net8.0/Leaf.A.dll",),
        )
        self.cached("Leaf.B", "1.0.0", files=("lib/net8.0/Leaf.B.dll",))
        self.add_project("ChainApp", _pkg("Meta.Chain", 'Version="1.0.0"'))
        draft = self.discover("ChainApp")
        self.assertIn("Leaf.A.dll", self.ref_names(draft)["ChainApp"])
        self.assertIn("Leaf.B.dll", self.ref_names(draft)["ChainApp"])
        self.assertEqual(draft.unresolved, ())

        # Uncached transitive leaf dependency must be reported explicitly, not silently dropped.
        self.cached(
            "Leaf.MissingDep", "1.0.0",
            dependencies='<group targetFramework="net8.0"><dependency id="Leaf.Absent" version="1.0.0"/></group>',
            files=("lib/net8.0/Leaf.MissingDep.dll",),
        )
        self.cached("Meta.Gap", "1.0.0", dependencies='<dependency id="Leaf.MissingDep" version="1.0.0"/>', files=())
        self.add_project("GapApp", _pkg("Meta.Gap", 'Version="1.0.0"'))
        gap_draft = self.discover("GapApp")
        self.assertIn("Leaf.MissingDep.dll", self.ref_names(gap_draft)["GapApp"])
        self.assertIn(("leaf.absent", "1.0.0", "no_reviewed_download"), self.reasons(gap_draft))

    def test_metapackage_diamond_version_conflict_is_reported_not_silently_ignored(self):
        # Finding 5: Disjoint diamond ranges must report version_conflict and not attach an incompatible DLL.
        self.cached(
            "Meta.Root", "1.0.0",
            dependencies='<dependency id="Meta.One" version="1.0.0"/><dependency id="Meta.Two" version="1.0.0"/>',
            files=(),
        )
        self.cached("Meta.One", "1.0.0", dependencies='<dependency id="Leaf.Shared" version="[1.0.0, 2.0.0)"/>', files=())
        self.cached("Meta.Two", "1.0.0", dependencies='<dependency id="Leaf.Shared" version="[2.0.0, 3.0.0)"/>', files=())
        self.cached("Leaf.Shared", "1.0.0", files=("lib/net8.0/Leaf.Shared.dll",))
        self.cached("Leaf.Shared", "2.0.0", files=("lib/net8.0/Leaf.Shared.dll",))
        self.add_project("DiamondApp", _pkg("Meta.Root", 'Version="1.0.0"'))
        draft = self.discover("DiamondApp")
        self.assertEqual(self.ref_names(draft)["DiamondApp"], [])
        self.assertIn(("leaf.shared", "", "version_conflict"), self.reasons(draft))

        # Compatible diamond: Branch 1 allows >= 1.0.0, Branch 2 requires [2.0.0, 3.0.0) -> upgrades cleanly to 2.0.0.
        self.cached("Meta.Open", "1.0.0", dependencies='<dependency id="Leaf.Shared" version="1.0.0"/>', files=())
        self.cached(
            "Meta.CompatRoot", "1.0.0",
            dependencies='<dependency id="Meta.Open" version="1.0.0"/><dependency id="Meta.Two" version="1.0.0"/>',
            files=(),
        )
        self.add_project("CompatApp", _pkg("Meta.CompatRoot", 'Version="1.0.0"'))
        compat = self.discover("CompatApp")
        compat_refs = [r for r in compat.projects[0]["references"] if r.endswith("Leaf.Shared.dll")]
        self.assertEqual(len(compat_refs), 1)
        self.assertIn("2.0.0", compat_refs[0])
        self.assertEqual(compat.unresolved, ())

    def test_multi_direct_metapackage_diamond_conflicts_and_project_isolation(self):
        # Residual R1: Two direct PackageReference metapackages in one project share constraint state;
        # separate projects stay isolated.
        self.cached("Meta.One", "1.0.0", dependencies='<dependency id="Leaf.Shared" version="[1.0.0, 2.0.0)"/>', files=())
        self.cached("Meta.Two", "1.0.0", dependencies='<dependency id="Leaf.Shared" version="[2.0.0, 3.0.0)"/>', files=())
        self.cached("Meta.Open", "1.0.0", dependencies='<dependency id="Leaf.Shared" version="1.0.0"/>', files=())
        self.cached("Leaf.Shared", "1.0.0", files=("lib/net8.0/Leaf.Shared.dll",))
        self.cached("Leaf.Shared", "2.0.0", files=("lib/net8.0/Leaf.Shared.dll",))

        self.add_project("ConflictProj", _pkg("Meta.One", 'Version="1.0.0"'), _pkg("Meta.Two", 'Version="1.0.0"'))
        self.add_project("CompatProj", _pkg("Meta.Open", 'Version="1.0.0"'), _pkg("Meta.Two", 'Version="1.0.0"'))
        self.add_project("CleanProj", _pkg("Meta.One", 'Version="1.0.0"'))

        draft = self.discover("ConflictProj", "CompatProj", "CleanProj")
        names = self.ref_names(draft)
        self.assertEqual(names["ConflictProj"], [])
        self.assertTrue(any(
            row["id"] == "leaf.shared" and row["reason"] == "version_conflict" and "ConflictProj/ConflictProj.csproj" in row["projects"]
            for row in draft.unresolved
        ), draft.unresolved)
        by_name = {row["name"]: row for row in draft.projects}
        compat_refs = [r for r in by_name["CompatProj"]["references"] if r.endswith("Leaf.Shared.dll")]
        clean_refs = [r for r in by_name["CleanProj"]["references"] if r.endswith("Leaf.Shared.dll")]
        self.assertEqual(len(compat_refs), 1)
        self.assertIn("2.0.0", compat_refs[0])
        self.assertEqual(len(clean_refs), 1)
        self.assertIn("1.0.0", clean_refs[0])
        self.assertFalse(any(
            "CompatProj/CompatProj.csproj" in row["projects"] or "CleanProj/CleanProj.csproj" in row["projects"]
            for row in draft.unresolved
        ))

    @unittest.skipUnless(os.name == "nt", "reference installation is supported on Windows only")
    def test_verified_reference_cache_metapackage_pin_proposes_and_resolves_cached_leaf(self):
        meta_body = nupkg(
            "Meta.Pinned", {},
            dependencies='<group targetFramework="net8.0"><dependency id="Leaf.Pinned" version="1.0.0"/></group>',
        )
        leaf_body = nupkg("Leaf.Pinned", {"lib/net8.0/Leaf.Pinned.dll": b"leaf dll"})
        (self.plugin / "runtime/assets/meta.pinned.1.0.0.nupkg").write_bytes(meta_body)
        (self.plugin / "runtime/assets/leaf.pinned.1.0.0.nupkg").write_bytes(leaf_body)
        pins = self.pins(
            pin("meta.pinned", "1.0.0", meta_body, metapackage=True),
            pin("leaf.pinned", "1.0.0", leaf_body, "lib/net8.0/Leaf.Pinned.dll"),
        )
        # Pre-install leaf only: before meta is installed, discovery proposes meta download (no guessing).
        cache = ReferenceCache(self.cache, pins)
        install_reference(cache, self.plugin, pins["leaf.pinned", "1.0.0"])
        self.add_project("App", _pkg("Meta.Pinned", 'Version="1.0.0"'))
        self.add_project("Other")
        first = self.discover(pins=pins)
        self.assertEqual([(d["id"], d["assets"]) for d in first.downloads], [("meta.pinned", [])])
        self.assertEqual(self.ref_names(first)["App"], [])

        # Install verified metapackage: now App gets Leaf.Pinned.dll, Other does not.
        install_reference(ReferenceCache(self.cache, pins), self.plugin, pins["meta.pinned", "1.0.0"])
        second = self.discover(pins=pins)
        self.assertEqual(second.downloads, ())
        self.assertEqual(self.ref_names(second), {"App": ["Leaf.Pinned.dll"], "Other": []})


class SupportDiscoveryAndMetadataTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.packs = self.root / "packs"
        self.nuget = self.root / "nuget"
        self.repo.mkdir()
        pack = self.packs / "Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        (pack / "System.Runtime.dll").write_bytes(b"framework metadata")
        self.tracked: list[str] = []

    def put(self, rel: str, text: str, *, tracked: bool = True) -> None:
        dest = self.repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        if tracked and rel not in self.tracked:
            self.tracked.append(rel)

    def test_discovery_proposes_supporting_project_paths_without_reading_unapproved_source(self):
        self.put("src/Core/Core.csproj", _csproj())
        self.put("src/Core/CoreExt.cs", "public static class CoreExt { /* SECRET_UNAPPROVED_TEXT */ }")
        self.put("src/App/App.csproj", _csproj(_proj_ref("Core")))
        self.put("src/App/AppMain.cs", "public class AppMain { }")
        self.put("src/App/AppExtra.cs", "public class AppExtra { /* SECRET_EXTRA_TEXT */ }")

        tracked_cs = ["src/App/AppExtra.cs", "src/App/AppMain.cs", "src/Core/CoreExt.cs"]
        # Discovery with no approved support_sources proposes both folders without loading support_paths.
        draft = discover_project_context(
            self.repo, ["src/App/AppMain.cs"], self.tracked, self.packs, self.nuget,
            tracked_sources=tracked_cs,
        )
        self.assertEqual(draft.support_hashes, {})
        proposed = {(row["path"], row["reason"], row["missing_file_count"]) for row in draft.support_proposals}
        self.assertIn(("src/App", "same_project_sources", 1), proposed)
        self.assertIn(("src/Core", "referenced_project_sources", 1), proposed)
        self.assertFalse(any(row.get("support_paths") for row in draft.projects))

        # After explicit approval of support_sources, Core is added as a support-only project and hashed.
        approved = discover_project_context(
            self.repo, ["src/App/AppMain.cs"], self.tracked, self.packs, self.nuget,
            support_sources=["src/App/AppExtra.cs", "src/Core/CoreExt.cs"],
            tracked_sources=tracked_cs,
        )
        self.assertEqual(approved.support_proposals, ())
        by_name = {row["name"]: row for row in approved.projects}
        self.assertEqual(by_name["App"]["paths"], ["src/App/AppMain.cs"])
        self.assertEqual(by_name["App"]["support_paths"], ["src/App/AppExtra.cs"])
        self.assertEqual(by_name["App"]["dependencies"], ["Core"])
        self.assertEqual(by_name["Core"]["paths"], [])
        self.assertEqual(by_name["Core"]["support_paths"], ["src/Core/CoreExt.cs"])
        self.assertEqual(set(approved.support_hashes.keys()), {"src/App/AppExtra.cs", "src/Core/CoreExt.cs"})

        # Editing support file bytes changes the draft digest.
        self.put("src/Core/CoreExt.cs", "public static class CoreExt { public static int X => 1; }")
        edited = discover_project_context(
            self.repo, ["src/App/AppMain.cs"], self.tracked, self.packs, self.nuget,
            support_sources=["src/App/AppExtra.cs", "src/Core/CoreExt.cs"],
            tracked_sources=tracked_cs,
        )
        self.assertNotEqual(approved.digest, edited.digest)

    def test_ancestor_get_path_of_file_above_and_omitted_metadata_reporting(self):
        self.put("Directory.Build.props", "<Project><PropertyGroup><ImplicitUsings>enable</ImplicitUsings></PropertyGroup></Project>")
        self.put(
            "test/Directory.Build.props",
            '<Project><Import Project="$([MSBuild]::GetPathOfFileAbove(\'Directory.Build.props\', \'$(MSBuildThisFileDirectory)../\'))" />'
            '<PropertyGroup><DefineConstants>$(DefineConstants);TEST_FLAG</DefineConstants></PropertyGroup></Project>',
        )
        self.put("test/Unit/Unit.csproj", _csproj(_proj_ref("MissingHub")))
        self.put("test/Unit/UnitTests.cs", "public class UnitTests { }")
        draft = discover_project_context(self.repo, ["test/Unit/UnitTests.cs"], self.tracked, self.packs, self.nuget)
        proj = draft.projects[0]
        self.assertIn("System.Threading.Tasks", proj["global_usings"])
        self.assertIn("TEST_FLAG", proj["defines"])
        self.assertTrue(any(item["kind"] == "project_reference" for item in draft.omitted_metadata))

    def test_enable_default_compile_items_false_excludes_uncompiled_support_templates(self):
        # Finding 9: EnableDefaultCompileItems=false must clear default support items too.
        self.put(
            "Core/Core.csproj",
            _csproj('<Compile Include="Included.cs"/>',
                    properties="<EnableDefaultCompileItems>false</EnableDefaultCompileItems>"),
        )
        self.put("Core/Included.cs", "public static class Included { public static int Ok() => 1; }")
        self.put("Core/NotCompiledTemplate.cs", "<<< INVALID C# TEMPLATE >>>")
        self.put("App/App.csproj", _csproj(_proj_ref("Core")))
        self.put("App/Main.cs", "public class Main {}")
        draft = discover_project_context(
            self.repo, ["App/Main.cs"], self.tracked, self.packs, self.nuget,
            support_sources=["Core/Included.cs", "Core/NotCompiledTemplate.cs"],
        )
        by_name = {row["name"]: row for row in draft.projects}
        self.assertEqual(by_name["Core"]["support_paths"], ["Core/Included.cs"])
        self.assertEqual(set(draft.support_hashes.keys()), {"Core/Included.cs"})


class SupportProtocolAndSecurityTest(unittest.TestCase):
    def test_old_helper_fails_closed_when_support_files_sent(self):
        with self.assertRaisesRegex(RoslynAdapterError, "compilation-support"):
            _decode(b'{"files":[{"path":"A.cs","declarations":[],"members":[],"calls":[],"diagnostics":[],"configuration_known":true,"syntax_valid":true}],"project_count":1}',
                    {"A.cs": "class A {}"}, project_count=1, support_file_count=1)
        with self.assertRaisesRegex(RoslynAdapterError, "private C# project dependencies"):
            _decode(b'{"files":[{"path":"A.cs","declarations":[],"members":[],"calls":[],"diagnostics":[],"configuration_known":true,"syntax_valid":true}],"project_count":1}',
                    {"A.cs": "class A {}"}, project_count=1, private_dependency_count=1)

    def test_default_empty_support_keeps_request_compatible_with_old_protocol(self):
        req_bytes, _ = _request(
            {"A.cs": b"class A {}"}, (),
            projects=({"name": "A", "paths": ["A.cs"], "dependencies": []},),
        )
        payload = json.loads(req_bytes.decode("utf-8"))
        self.assertNotIn("support_files", payload)

    def test_reviewed_project_context_validates_support_paths_and_hashes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "repo"
            (repo / "sup").mkdir(parents=True)
            sup = repo / "sup/Helper.cs"
            sup.write_text("public class Helper {}", encoding="utf-8")
            manifest = root / "ctx.json"
            good_hash = __import__("hashlib").sha256(sup.read_bytes()).hexdigest()
            manifest.write_text(json.dumps({
                "schema": 1,
                "projects": [
                    {"name": "App", "paths": ["app/Main.cs"], "dependencies": ["Sup"]},
                    {"name": "Sup", "paths": [], "support_paths": ["sup/Helper.cs"], "dependencies": []},
                ],
                "support_hashes": {"sup/Helper.cs": good_hash},
            }), encoding="utf-8")
            # Finding 1: Default empty allowed_support_paths rejects manifest support BEFORE any read.
            opened: list[Path] = []
            real_open = Path.open

            def spy_open(self_path, *a, **kw):
                if self_path.resolve() == sup.resolve():
                    opened.append(self_path)
                return real_open(self_path, *a, **kw)

            with patch.object(Path, "open", spy_open):
                with self.assertRaisesRegex(ValueError, "compilation-support scope") as match_err:
                    load_project_context(manifest, repo)
                manifest.write_text(json.dumps({
                    "schema": 1,
                    "projects": [
                        {"name": "App", "paths": ["app/Main.cs"], "dependencies": ["Sup"]},
                        {"name": "Sup", "paths": [], "support_paths": ["sup/Helper.cs"], "dependencies": []},
                    ],
                    "support_hashes": {"sup/Helper.cs": "0" * 64},
                }), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "compilation-support scope") as wrong_err:
                    load_project_context(manifest, repo)
            self.assertEqual(opened, [])
            self.assertEqual(str(match_err.exception), str(wrong_err.exception))

            # Explicitly authorized support path succeeds and verifies bytes.
            manifest.write_text(json.dumps({
                "schema": 1,
                "projects": [
                    {"name": "App", "paths": ["app/Main.cs"], "dependencies": ["Sup"]},
                    {"name": "Sup", "paths": [], "support_paths": ["sup/Helper.cs"], "dependencies": []},
                ],
                "support_hashes": {"sup/Helper.cs": good_hash},
            }), encoding="utf-8")
            loaded = load_project_context(manifest, repo, allowed_support_paths=("sup/Helper.cs",))
            self.assertEqual(loaded.support_hashes, {"sup/Helper.cs": good_hash})
            # Byte change invalidates reviewed manifest hash.
            sup.write_text("public class Helper { public int X; }", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash|changed"):
                load_project_context(manifest, repo, allowed_support_paths=("sup/Helper.cs",))

    def test_project_context_digest_changes_when_support_bytes_change_without_manifest_hashes(self):
        # Finding 8: ProjectContext.digest must bind approved support bytes even when support_hashes is omitted.
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "repo"
            (repo / "sup").mkdir(parents=True)
            sup = repo / "sup/Helper.cs"
            sup.write_text("public class Helper { public int V1; }", encoding="utf-8")
            manifest = root / "ctx.json"
            manifest.write_text(json.dumps({
                "schema": 1,
                "projects": [
                    {"name": "App", "paths": ["app/Main.cs"], "dependencies": ["Sup"]},
                    {"name": "Sup", "paths": [], "support_paths": ["sup/Helper.cs"], "dependencies": []},
                ],
            }), encoding="utf-8")
            first = load_project_context(manifest, repo, allowed_support_paths=("sup/Helper.cs",))
            sup.write_text("public class Helper { public int V2; }", encoding="utf-8")
            second = load_project_context(manifest, repo, allowed_support_paths=("sup/Helper.cs",))
            self.assertNotEqual(first.digest, second.digest)

    def test_case_folded_disjointness_and_unique_support_ownership_across_boundaries(self):
        # Finding 7: Case-folded collisions rejected in manifest, batch, and adapter request.
        from tools.source_map.pipeline.batch import BatchAdapter, prepare_batches
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "repo"
            (repo / "Core").mkdir(parents=True)
            (repo / "App").mkdir(parents=True)
            (repo / "Core/Helper.cs").write_text("public class Helper {}", encoding="utf-8")
            (repo / "App/Main.cs").write_text("public class Main {}", encoding="utf-8")
            manifest = root / "ctx.json"
            manifest.write_text(json.dumps({
                "schema": 1,
                "projects": [
                    {"name": "P1", "paths": ["App/Main.cs"], "support_paths": ["Core/Helper.cs"], "dependencies": []},
                    {"name": "P2", "paths": [], "support_paths": ["core/helper.cs"], "dependencies": []},
                ],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ownership|duplicate|case"):
                load_project_context(manifest, repo, allowed_support_paths=("Core/Helper.cs", "core/helper.cs"))

            adapter = BatchAdapter("csharp", frozenset({".cs"}), lambda s: {}, extract_with_support=lambda s, u: {})
            with self.assertRaisesRegex(ValueError, "disjoint|duplicate|collide"):
                prepare_batches(repo, ["App/Main.cs"], (adapter,), support_paths=["app/main.cs"])

            with self.assertRaisesRegex(RoslynAdapterError, "disjoint|duplicate"):
                _request(
                    {"App/Main.cs": b"class Main {}"}, (),
                    projects=({"name": "App", "paths": ["App/Main.cs"], "support_paths": ["app/main.cs"], "dependencies": []},),
                    support_sources={"app/main.cs": b"class Main {}"},
                )

    def test_hash_support_inputs_enforces_bounds_and_rejects_ntfs_hardlinks(self):
        # Finding 3 (bounds) and Finding 10 (NTFS hardlinks).
        from tools.source_map.pipeline.provenance import hash_support_inputs
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "repo"
            (repo / "sup").mkdir(parents=True)
            # Count limit enforced before opening any file.
            too_many = [f"sup/F{i}.cs" for i in range(4097)]
            with self.assertRaisesRegex(ValueError, "count|limit"):
                hash_support_inputs(repo, too_many)
            # Total byte limit enforced across multiple legal-sized files without leaking source text.
            secret_marker = "TOP_SECRET_MARKER_DO_NOT_LEAK"
            chunk = (f"// {secret_marker}\n" + ("a" * (1024 * 1024))).encode("utf-8")
            names = []
            for idx in range(17):
                rel = f"sup/Part{idx}.cs"
                (repo / rel).write_bytes(chunk)
                names.append(rel)
            with self.assertRaisesRegex(ValueError, "limit") as err:
                hash_support_inputs(repo, names)
            self.assertNotIn(secret_marker, str(err.exception))
            # Hardlink rejection on Windows (st_nlink > 1).
            if os.name == "nt":
                outside = root / "outside_secret.cs"
                outside.write_text("public class SecretHardlink {}", encoding="utf-8")
                hl = repo / "sup/Hardlink.cs"
                res = subprocess.run(["cmd", "/c", "mklink", "/H", str(hl), str(outside)], capture_output=True)
                if res.returncode == 0:
                    with self.assertRaisesRegex(ValueError, "hardlink|regular local file"):
                        hash_support_inputs(repo, ["sup/Hardlink.cs"])

    def test_mixed_csharp_and_tsx_repo_routes_support_to_csharp_only(self):
        # Finding 2: Adjacent .tsx under --support-allow must not be opened/hashed or abort mixed builds.
        from tools.source_map.models import BatchFileFacts, FileFacts
        from tools.source_map.pipeline.batch import BatchAdapter
        with TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            _git_init(repo)
            for rel, body in (
                ("App/Main.cs", "public class Main {}"),
                ("App/Page.tsx", "export function Page() { return <div/>; }"),
                ("Core/Ext.cs", "public static class Ext {}"),
                ("Core/Widget.tsx", "export function Widget() { return <span/>; }"),
            ):
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")
            _git_commit_all(repo)

            seen_cs_support = []
            cs_adapter = BatchAdapter(
                "csharp", frozenset({".cs"}),
                lambda s: {k: BatchFileFacts(FileFacts("csharp", [])) for k in s},
                extract_with_support=lambda s, u: (
                    seen_cs_support.extend(sorted(u)),
                    {k: BatchFileFacts(FileFacts("csharp", [])) for k in s},
                )[1],
            )
            ts_adapter = BatchAdapter(
                "typescript", frozenset({".ts", ".tsx", ".js", ".jsx"}),
                lambda s: {k: BatchFileFacts(FileFacts("typescript", [])) for k in s},
            )
            widget = (repo / "Core/Widget.tsx").resolve()
            opened_widget = []
            real_open = Path.open

            def spy_open(self_path, *a, **kw):
                if self_path.resolve() == widget:
                    opened_widget.append(self_path)
                return real_open(self_path, *a, **kw)

            with patch.object(Path, "open", spy_open):
                graph = build_graph(
                    repo, allow=("App",), support_allow=("Core",),
                    batch_adapters=(cs_adapter, ts_adapter),
                )
            self.assertEqual(opened_widget, [])
            self.assertEqual(seen_cs_support, ["Core/Ext.cs"])
            file_nodes = {n["path"] for n in graph["nodes"] if n["kind"] == "file"}
            self.assertEqual(file_nodes, {"App/Main.cs", "App/Page.tsx"})

    def test_support_inventory_rejects_outside_root_and_honors_exclude(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            _git_init(repo)
            for rel, body in (
                ("app/Main.cs", "class Main {}"),
                ("sup/Keep.cs", "class Keep {}"),
                ("sup/Skip.cs", "class Skip {}"),
            ):
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")
            _git_commit_all(repo)
            self.assertEqual(
                list_support_paths(repo, support_allow=("sup",), exclude=("sup/Skip.cs",), emitted=("app/Main.cs",)),
                ["sup/Keep.cs"],
            )
            with self.assertRaisesRegex(ValueError, "repository-relative"):
                list_support_paths(repo, support_allow=("../outside",))

    def test_support_batch_rejects_oversized_and_redirected_support_files(self):
        from tools.source_map.pipeline.batch import BatchAdapter, prepare_batches
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "repo"
            outside = root / "outside.cs"
            outside.write_text("public class Outside {}", encoding="utf-8")
            (repo / "app").mkdir(parents=True)
            (repo / "sup").mkdir(parents=True)
            (repo / "app/Main.cs").write_text("public class Main {}", encoding="utf-8")
            big = repo / "sup/Big.cs"
            big.write_bytes(b" " * (2 * 1024 * 1024 + 10))
            adapter = BatchAdapter("csharp", frozenset({".cs"}), lambda s: {}, extract_with_support=lambda s, u: {})
            with self.assertRaisesRegex(ValueError, "size limit"):
                prepare_batches(repo, ["app/Main.cs"], (adapter,), support_paths=["sup/Big.cs"])
            # Adapter without support capability fails closed.
            no_sup = BatchAdapter("csharp", frozenset({".cs"}), lambda s: {})
            (repo / "sup/Small.cs").write_text("public class Small {}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "compilation-support"):
                prepare_batches(repo, ["app/Main.cs"], (no_sup,), support_paths=["sup/Small.cs"])
            # Windows junction / redirected directory fails closed.
            if os.name == "nt":
                target_dir = root / "outside_dir"
                target_dir.mkdir()
                (target_dir / "Leak.cs").write_text("public class Leak {}", encoding="utf-8")
                junc = repo / "sup/link_dir"
                res = subprocess.run(["cmd", "/c", "mklink", "/J", str(junc), str(target_dir)], capture_output=True)
                if res.returncode == 0:
                    try:
                        with self.assertRaisesRegex(ValueError, "regular local file|symlink|redirect|outside"):
                            prepare_batches(repo, ["app/Main.cs"], (adapter,), support_paths=["sup/link_dir/Leak.cs"])
                    finally:
                        subprocess.run(["cmd", "/c", "rmdir", str(junc)], capture_output=True)


class SetupSupportWorkflowTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo, self.plugin, self.home = self.root / "repo", self.root / "plugin", self.root / "home"
        self.program, self.cache = self.root / "program", self.root / "cache"
        for folder in (self.repo, self.plugin / "runtime/assets", self.home):
            folder.mkdir(parents=True)
        pack = self.program / "dotnet/packs/Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        (pack / "System.Runtime.dll").write_bytes(b"framework metadata")
        bundle = self.plugin / "engine/roslyn"
        (bundle / "refs/net8.0").mkdir(parents=True)
        (bundle / "refs/net8.0/System.Runtime.dll").write_bytes(b"framework metadata")
        (bundle / "RoslynHelper.exe").write_bytes(b"synthetic helper")
        _git_init(self.repo)
        self.built = []

    def put(self, rel: str, text: str) -> None:
        dest = self.repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")

    def run_setup(self, allow, *extra, supports_projects=True, supports_compilation_support=True):
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True, capture_output=True)
        argv = ["--repo", str(self.repo), *(f"--allow={a}" for a in allow), *extra]
        _, args = workflow._args("setup", argv)
        inputs = workflow.Inputs(
            self.plugin, self.repo, self.cache,
            tuple(sorted(set(args.allow))), tuple(sorted(set(args.exclude))),
            args.vue_major, args.csharp_context, args.output_name,
            support_allow=tuple(sorted(set(args.support_allow))),
        )
        def fake_build(inp, sel, prof, context=None):
            self.built.append((inp, context))
            return 0
        out = StringIO()
        with (patch.object(Path, "home", return_value=self.home),
              patch.object(workflow, "_source_map", fake_build),
              patch("tools.source_map.adapters.dotnet.csharp.roslyn.accepts_project_context", return_value=supports_projects),
              patch("tools.source_map.adapters.dotnet.csharp.roslyn.accepts_compilation_support", return_value=supports_compilation_support),
              patch.object(installer, "_open_registry", side_effect=AssertionError("network")),
              redirect_stdout(out)):
            code = workflow._execute("setup", args, inputs, self.program)
        lines = out.getvalue().splitlines()
        return SimpleNamespace(code=code, plan=json.loads(lines[-1]) if lines else None)

    def test_support_approval_invalidated_on_support_byte_change_and_old_helper_fails_closed(self):
        self.put("Core/Core.csproj", _csproj())
        self.put("Core/Ext.cs", "public static class Ext { }")
        self.put("App/App.csproj", _csproj(_proj_ref("Core")))
        self.put("App/Main.cs", "public class Main { }")

        # 1. Without --support-allow, setup proposes Core as compilation support.
        proposal = self.run_setup(("App",))
        self.assertEqual(proposal.code, workflow.APPROVAL_REQUIRED)
        self.assertTrue(any(p["path"] == "Core" for p in proposal.plan["csharp_context"]["support_proposals"]))

        # 2. With --support-allow Core on an old helper lacking compilation-support capability -> fail closed.
        with self.assertRaisesRegex(ValueError, "compilation-support"):
            self.run_setup(("App",), "--support-allow=Core", supports_compilation_support=False)

        # 3. With compatible helper, setup returns an approval plan bound to support hashes.
        planned = self.run_setup(("App",), "--support-allow=Core")
        self.assertEqual(planned.code, workflow.APPROVAL_REQUIRED)
        self.assertEqual(planned.plan["csharp_context"]["compilation_support"]["file_count"], 1)
        approval_id = planned.plan["approval_id"]

        # 4. Modifying a support file byte invalidates approval.
        self.put("Core/Ext.cs", "public static class Ext { public static void Touch() {} }")
        with self.assertRaisesRegex(ValueError, "plan changed"):
            self.run_setup(("App",), "--support-allow=Core", f"--approve={approval_id}")

        # 5. Re-plan and approve succeeds.
        replanned = self.run_setup(("App",), "--support-allow=Core")
        approved = self.run_setup(("App",), "--support-allow=Core", f"--approve={replanned.plan['approval_id']}")
        self.assertEqual(approved.code, 0)
        self.assertEqual(len(self.built), 1)
        self.assertEqual(self.built[0][0].support_allow, ("Core",))

    def test_manifest_setup_rejects_untracked_support_before_opening_file(self):
        # Finding 1 (workflow boundary): setup with --csharp-context must not open untracked support files.
        self.put("App/Main.cs", "public class Main {}")
        subprocess.run(["git", "-C", str(self.repo), "add", "App/Main.cs"], check=True, capture_output=True)
        # Create untracked file WITHOUT git add.
        secret = self.repo / "Secrets/Untracked.cs"
        secret.parent.mkdir(parents=True, exist_ok=True)
        secret.write_text("public class Secret {}", encoding="utf-8")
        manifest = self.root / "ctx.json"
        manifest.write_text(json.dumps({
            "schema": 1,
            "projects": [
                {"name": "App", "paths": ["App/Main.cs"], "dependencies": ["Sec"]},
                {"name": "Sec", "paths": [], "support_paths": ["Secrets/Untracked.cs"], "dependencies": []},
            ],
            "support_hashes": {"Secrets/Untracked.cs": "0" * 64},
        }), encoding="utf-8")
        opened = []
        real_open = Path.open

        def spy_open(self_path, *a, **kw):
            if self_path.resolve() == secret.resolve():
                opened.append(self_path)
            return real_open(self_path, *a, **kw)

        argv = ["--repo", str(self.repo), "--allow=App", f"--csharp-context={manifest}"]
        _, args = workflow._args("setup", argv)
        inputs = workflow.Inputs(self.plugin, self.repo, self.cache, ("App",), (), None, manifest)
        with (patch.object(Path, "open", spy_open),
              patch.object(Path, "home", return_value=self.home),
              patch("tools.source_map.adapters.dotnet.csharp.roslyn.accepts_project_context", return_value=True)):
            with self.assertRaisesRegex(ValueError, "compilation-support scope"):
                workflow._execute("setup", args, inputs, self.program)
        self.assertEqual(opened, [])

    def test_workflow_manifest_accepts_valid_support_subset_without_reading_uncompiled_files(self):
        # Residual R2 (manifest subset): valid manifest omitting noncompiled templates succeeds without reading them.
        self.put("App/App.csproj", _csproj(_proj_ref("Core")))
        self.put("App/Main.cs", "public class Main {}")
        self.put(
            "Core/Core.csproj",
            _csproj('<Compile Include="Included.cs"/>',
                    properties="<EnableDefaultCompileItems>false</EnableDefaultCompileItems>"),
        )
        self.put("Core/Included.cs", "public static class Included { public static int Ok() => 1; }")
        bad_tpl = self.repo / "Core/BadTemplate.cs"
        bad_tpl.write_bytes(b"\xff\xfe<<< NOT UTF8 TEMPLATE >>>")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True, capture_output=True)

        manifest = self.root / "subset-ctx.json"
        inc_hash = __import__("hashlib").sha256((self.repo / "Core/Included.cs").read_bytes()).hexdigest()
        manifest.write_text(json.dumps({
            "schema": 1,
            "projects": [
                {"name": "App", "paths": ["App/Main.cs"], "dependencies": ["Core"]},
                {"name": "Core", "paths": [], "support_paths": ["Core/Included.cs"], "dependencies": []},
            ],
            "support_hashes": {"Core/Included.cs": inc_hash},
        }), encoding="utf-8")

        opened = []
        real_open = Path.open

        def spy_open(self_path, *a, **kw):
            if self_path.resolve() == bad_tpl.resolve():
                opened.append(self_path)
            return real_open(self_path, *a, **kw)

        with patch.object(Path, "open", spy_open):
            res = self.run_setup(("App",), "--support-allow=Core", f"--csharp-context={manifest}")
        self.assertEqual(opened, [])
        self.assertEqual(res.code, 0)
        self.assertEqual(len(self.built), 1)
        self.assertEqual(self.built[0][1].support_hashes, {"Core/Included.cs": inc_hash})

    def test_runtime_catalog_accepts_compilation_support_capability_and_gates_offering(self):
        pkg_old = Package("roslyn", "1.0.0", "assets/r.zip", "0" * 64, 10, {"RoslynHelper.exe": "0" * 64},
                          capabilities=("csharp_projects",))
        pkg_new = Package("roslyn", "2.0.0", "assets/r.zip", "0" * 64, 10, {"RoslynHelper.exe": "0" * 64},
                          capabilities=("csharp_projects", "csharp_compilation_support"))
        (self.plugin / "runtime/assets/r.zip").write_bytes(b"0" * 10)
        self.assertFalse(requirements.offerable(self.plugin, pkg_old, csharp_projects=True, csharp_support=True))
        self.assertTrue(requirements.offerable(self.plugin, pkg_new, csharp_projects=True, csharp_support=True))


@unittest.skipUnless(_HELPER and _REFERENCES, "Provide locally built Roslyn helper and references")
class RealRoslynCompilationSupportTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.packs = self.root / "packs"
        pack = self.packs / "Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        pack.mkdir(parents=True)
        for dll in Path(_REFERENCES).glob("*.dll"):
            (pack / dll.name).write_bytes(dll.read_bytes())
        _git_init(self.repo)

    def put(self, rel: str, text: str) -> None:
        dest = self.repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")

    def _build_fixture_repo(self) -> None:
        # Core (support-only project): provides InvokeExt extension method + SupportMarker type.
        # Mid (support-only project): bridges App -> TargetLib and references Core.
        # TargetLib (emitted): declares IHandler.HandleAsync() and HandlerImpl.HandleAsync().
        # App (emitted): invokes handlers via InvokeExt.InvokeAsync((h, x) => h.HandleAsync(x))
        #                AND calls SupportMarker.SupportOnlyMethod() (must remain outside_output_scope!).
        # Sibling (unreferenced support project): declares decoy SecretSiblingHelper (must NEVER bind or leak).
        self.put("Core/Core.csproj", _csproj())
        self.put(
            "Core/InvokeExt.cs",
            "using System;\n"
            "namespace CoreSupport;\n"
            "public static class InvokeExt {\n"
            "    public static void InvokeAll<T>(T item, Action<T> callback) => callback(item);\n"
            "    public static void SupportSecretHelper_NEVER_LEAK() {}\n"
            "}\n",
        )
        self.put("TargetLib/TargetLib.csproj", _csproj())
        self.put(
            "TargetLib/Handler.cs",
            "namespace TargetDomain;\n"
            "public interface IHandler { void Handle(); }\n"
            "public class ConcreteHandler : IHandler { public void Handle() {} }\n",
        )
        self.put("Mid/Mid.csproj", _csproj(_proj_ref("Core"), _proj_ref("TargetLib")))
        self.put(
            "Mid/Bridge.cs",
            "using TargetDomain;\n"
            "namespace MidSupport;\n"
            "public static class MidBridge {\n"
            "    public static ConcreteHandler Wrap(ConcreteHandler h) => h;\n"
            "}\n",
        )
        self.put("App/App.csproj", _csproj(_proj_ref("Mid")))
        self.put(
            "App/Runner.cs",
            "using CoreSupport;\n"
            "using MidSupport;\n"
            "using TargetDomain;\n"
            "namespace AppDomain;\n"
            "public class Runner {\n"
            "    public void Execute(ConcreteHandler handler) {\n"
            "        InvokeExt.InvokeAll(MidBridge.Wrap(handler), h => h.Handle());\n"
            "        InvokeExt.SupportSecretHelper_NEVER_LEAK();\n"
            "        UnlinkedType.Hit();\n"
            "    }\n"
            "}\n",
        )
        self.put("Sibling/Sibling.csproj", _csproj())
        self.put(
            "Sibling/Decoy.cs",
            "namespace CoreSupport;\n"
            "public static class UnlinkedType { public static void Hit() {} }\n"
            "public static class DecoySibling_NEVER_LEAK { public static void Ping() {} }\n",
        )
        _git_commit_all(self.repo)

    def test_real_roslyn_repairs_cross_project_binding_without_leaking_support_to_graph_or_snapshot(self):
        self._build_fixture_repo()
        options = helper_options()
        self.assertTrue(accepts_compilation_support(options))

        tracked = [
            "Core/Core.csproj", "Mid/Mid.csproj", "TargetLib/TargetLib.csproj",
            "App/App.csproj", "Sibling/Sibling.csproj",
        ]
        emitted = ["App/Runner.cs", "TargetLib/Handler.cs"]

        # 1. Without support scope: InvokeExt/MidBridge missing -> h.Handle() cannot bind!
        draft_without = discover_project_context(self.repo, emitted, tracked, self.packs, self.root / "empty-nuget")
        graph_without = build_graph(
            self.repo, allow=("App", "TargetLib"),
            batch_adapters=(explicit_adapter(options, projects=draft_without.projects),),
        )
        calls_without = [s for s in graph_without["call_sites"] if s["name"] == "Handle"]
        self.assertEqual(len(calls_without), 1)
        self.assertEqual(calls_without[0]["resolution"], "unresolved")

        # 2. With explicitly approved compilation-support scope (Core, Mid, Sibling):
        #    h.Handle() resolves to TargetLib/Handler.cs across App -> Mid -> TargetLib!
        #    InvokeExt.InvokeAll / MidBridge.Wrap / SupportSecretHelper_NEVER_LEAK remain unresolved (outside_output_scope)!
        support_files = ["Core/InvokeExt.cs", "Mid/Bridge.cs", "Sibling/Decoy.cs"]
        draft_with = discover_project_context(
            self.repo, emitted, tracked, self.packs, self.root / "empty-nuget",
            support_sources=support_files,
        )
        graph_with = build_graph(
            self.repo, allow=("App", "TargetLib"), support_allow=("Core", "Mid", "Sibling"),
            batch_adapters=(explicit_adapter(
                options, projects=draft_with.projects,
                support_scope=("Core", "Mid", "Sibling"), support_hashes=draft_with.support_hashes,
            ),),
        )
        nodes = {n["id"]: n for n in graph_with["nodes"]}
        handle_edges = [
            (nodes[e["source"]]["path"], nodes[e["target"]]["path"], nodes[e["target"]]["name"])
            for e in graph_with["edges"] if e["relation"] == "calls"
        ]
        self.assertEqual(handle_edges, [("App/Runner.cs", "TargetLib/Handler.cs", "Handle")])

        # Support-only call targets remain explicitly outside_output_scope with zero emitted edges.
        # Unlinked sibling project symbols remain completely invisible (missing_type_information).
        by_name = {s["name"]: s for s in graph_with["call_sites"]}
        self.assertEqual(by_name["InvokeAll"]["resolution"], "unresolved")
        self.assertEqual(by_name["InvokeAll"]["reason"], "outside_output_scope")
        self.assertEqual(by_name["Wrap"]["resolution"], "unresolved")
        self.assertEqual(by_name["Wrap"]["reason"], "outside_output_scope")
        self.assertEqual(by_name["SupportSecretHelper_NEVER_LEAK"]["reason"], "outside_output_scope")
        self.assertEqual(by_name["Hit"]["resolution"], "unresolved")
        self.assertEqual(by_name["Hit"]["reason"], "missing_type_information")

        # Support paths, filenames, and unreferenced sibling names NEVER appear anywhere in graph JSON!
        raw_graph = json.dumps(graph_with, sort_keys=True)
        for forbidden in ("Core/InvokeExt.cs", "InvokeExt.cs", "Mid/Bridge.cs", "Bridge.cs",
                          "Sibling/Decoy.cs", "Decoy.cs", "DecoySibling_NEVER_LEAK"):
            self.assertNotIn(forbidden, raw_graph)
        self.assertEqual(graph_with["provenance"]["compilation_support"]["file_count"], 3)
        self.assertEqual({n["path"] for n in graph_with["nodes"] if n["kind"] == "file"},
                         {"App/App.csproj", "App/Runner.cs", "TargetLib/Handler.cs", "TargetLib/TargetLib.csproj"})

        # 3. End-to-end KB sources + snapshot export: zero support leakage and zero unknown provenance!
        doc_root = self.root / "docs"
        doc_root.mkdir()
        (doc_root / "policy.md").write_text("# Runner policy\n\nRunner invokes handlers.\n", encoding="utf-8")
        cat = start_catalog("run-handler", ["handler"], code_root=self.repo, allow=("App", "TargetLib"),
                            document_root=doc_root, tool_identity="kb-test")
        cat = register_source(cat, self.repo / "App/Runner.cs", "code-runner", kind="code", root_id="code",
                              version="v1", classification="private", reader_label="Runner module")["catalog"]
        cat = register_source(cat, self.repo / "TargetLib/Handler.cs", "code-handler", kind="code", root_id="code",
                              version="v1", classification="private", reader_label="Handler module")["catalog"]
        cat = record_map(cat, graph_with)
        draft_kb = {
            "schema": 1, "capability_id": "run-handler",
            "source_manifest_digest": __import__("tools.knowledge_base.contracts", fromlist=["canonical_digest"]).canonical_digest(cat),
            "claims": [{
                "id": "runner-dispatches-handler",
                "text": "The runner invokes the handler during execution.",
                "kind": "observed_implementation", "role": "outcome",
                "evidence_ids": ["code-runner", "code-handler"],
                "locator_refs": ["code-runner#L7-L7", "code-handler#L3-L3"],
                "decisive": True, "conflicts_with": [],
            }],
            "question_coverage": [{"question_id": "Q1", "status": "verified",
                                   "claim_ids": ["runner-dispatches-handler"], "gap_ids": []}],
            "gaps": [],
        }
        review = review_for(draft_kb)
        snap_dest = self.root / "snapshots"
        snap_dest.mkdir()
        snap = create_snapshot(draft_kb, cat, review, snap_dest)
        snap_dir = snap_dest / snap["snapshot_id"]
        for file in snap_dir.rglob("*"):
            if file.is_file():
                body = file.read_text(encoding="utf-8")
                for forbidden in ("Core/InvokeExt.cs", "Mid/Bridge.cs", "Sibling/Decoy.cs", "DecoySibling"):
                    self.assertNotIn(forbidden, body)

    def test_old_frozen_helper_fails_closed_on_compilation_support(self):
        if not _OLD_HELPER:
            self.skipTest("KB_TEST_OLD_ROSLYN_HELPER not set")
        old_options = {**helper_options(), "helper": _OLD_HELPER}
        self.assertFalse(accepts_compilation_support(old_options))
        self.assertFalse(accepts_private_dependencies(old_options))
        prior_helper = os.environ.get("KB_TEST_PRIOR_ROSLYN_HELPER")
        if prior_helper:
            prior_options = {**helper_options(), "helper": prior_helper}
            self.assertTrue(accepts_compilation_support(prior_options))
            self.assertFalse(accepts_private_dependencies(prior_options))
        self.assertTrue(accepts_private_dependencies(helper_options()))

    def test_build_graph_aborts_when_support_file_changes_mid_scan(self):
        self._build_fixture_repo()
        from tools.source_map.pipeline.batch import BatchAdapter

        def mutating_extract(sources, supports):
            # Mutate a support file mid-scan; build_graph must refuse to return a mixed-version graph.
            (self.repo / "Core/InvokeExt.cs").write_text("namespace CoreSupport; public class Mutated {}", encoding="utf-8")
            from tools.source_map.models import BatchFileFacts, FileFacts
            return {path: BatchFileFacts(FileFacts("csharp", [])) for path in sources}

        adapter = BatchAdapter("csharp", frozenset({".cs"}), lambda s: {}, extract_with_support=mutating_extract)
        with self.assertRaisesRegex(ValueError, "changed during the scan"):
            build_graph(self.repo, allow=("App",), support_allow=("Core",), batch_adapters=(adapter,))

    def test_build_graph_rejects_post_approval_support_byte_mutation_before_extraction(self):
        # Finding 3: Mutating support bytes after discovery/approval and before build_graph must fail closed.
        self._build_fixture_repo()
        options = helper_options()
        tracked = ["Core/Core.csproj", "Mid/Mid.csproj", "TargetLib/TargetLib.csproj", "App/App.csproj"]
        draft = discover_project_context(
            self.repo, ["App/Runner.cs", "TargetLib/Handler.cs"], tracked, self.packs, self.root / "empty-nuget",
            support_sources=["Core/InvokeExt.cs", "Mid/Bridge.cs"],
        )
        # Mutate Core/InvokeExt.cs AFTER approval and BEFORE build_graph runs.
        self.put(
            "Core/InvokeExt.cs",
            "using System;\nnamespace CoreSupport;\n"
            "public static class InvokeExt {\n"
            "    public static void InvokeAll<T>(T item, Action<T> callback) => callback(item);\n"
            "    public static void UnapprovedV2() {}\n"
            "}\n",
        )
        with self.assertRaisesRegex(RoslynAdapterError, "approved|hash"):
            build_graph(
                self.repo, allow=("App", "TargetLib"), support_allow=("Core", "Mid"),
                batch_adapters=(explicit_adapter(
                    options, projects=draft.projects,
                    support_scope=("Core", "Mid"), support_hashes=draft.support_hashes,
                ),),
            )

    def test_private_project_reference_visible_to_direct_owner_but_not_transitive_consumer(self):
        # Finding 6: Mid --PrivateAssets=all--> SecretCore -> TargetLib.
        # Direct owner Mid CAN see SecretCore; transitive consumer App MUST NOT see SecretCore or TargetLib via it.
        options = helper_options()
        self.put("TargetLib/TargetLib.csproj", _csproj())
        self.put("TargetLib/Handler.cs", "namespace TargetDom; public class HandleObj { public void Handle() {} }")
        self.put("SecretCore/SecretCore.csproj", _csproj(_proj_ref("TargetLib")))
        self.put(
            "SecretCore/SecretApi.cs",
            "using TargetDom;\nnamespace SecretNs;\n"
            "public static class SecretApi { public static HandleObj Make() => new HandleObj(); }\n",
        )
        self.put("Mid/Mid.csproj", _csproj(_proj_ref("SecretCore", 'PrivateAssets="all"')))
        self.put(
            "Mid/MidApi.cs",
            "using SecretNs;\nnamespace MidNs;\n"
            "public static class MidApi { public static void UseDirectly() { SecretApi.Make().Handle(); } }\n",
        )
        self.put("App/App.csproj", _csproj(_proj_ref("Mid")))
        self.put(
            "App/Runner.cs",
            "using MidNs;\nusing SecretNs;\nnamespace AppDom;\n"
            "public class Runner {\n"
            "    public void Run() { MidApi.UseDirectly(); SecretApi.Make().Handle(); }\n"
            "}\n",
        )
        _git_commit_all(self.repo)
        tracked = ["TargetLib/TargetLib.csproj", "SecretCore/SecretCore.csproj", "Mid/Mid.csproj", "App/App.csproj"]
        emitted = ["App/Runner.cs", "Mid/MidApi.cs", "TargetLib/Handler.cs"]
        draft = discover_project_context(
            self.repo, emitted, tracked, self.packs, self.root / "empty-nuget",
            support_sources=["SecretCore/SecretApi.cs"],
        )
        graph = build_graph(
            self.repo, allow=("App", "Mid", "TargetLib"), support_allow=("SecretCore",),
            batch_adapters=(explicit_adapter(
                options, projects=draft.projects,
                support_scope=("SecretCore",), support_hashes=draft.support_hashes,
            ),),
        )
        nodes = {n["id"]: n for n in graph["nodes"]}
        edges = [
            (nodes[e["source"]]["path"], nodes[e["target"]]["path"], nodes[e["target"]]["name"])
            for e in graph["edges"] if e["relation"] == "calls"
        ]
        # Mid/MidApi.cs (direct owner of PrivateAssets=all ref) DOES resolve Handle -> TargetLib/Handler.cs.
        self.assertIn(("Mid/MidApi.cs", "TargetLib/Handler.cs", "Handle"), edges)
        # App/Runner.cs resolves direct MidApi.UseDirectly -> Mid/MidApi.cs...
        self.assertIn(("App/Runner.cs", "Mid/MidApi.cs", "UseDirectly"), edges)
        # ...but MUST NOT see SecretCore or transitively resolve Handle through Mid's private reference!
        self.assertNotIn(("App/Runner.cs", "TargetLib/Handler.cs", "Handle"), edges)
        app_sites = {s["name"]: s for s in graph["call_sites"] if s["path"] == "App/Runner.cs"}
        self.assertEqual(app_sites["Make"]["reason"], "missing_type_information")
        self.assertEqual(app_sites["Handle"]["reason"], "missing_type_information")
        mid_sites = {s["name"]: s for s in graph["call_sites"] if s["path"] == "Mid/MidApi.cs"}
        self.assertEqual(mid_sites["Make"]["reason"], "outside_output_scope")

    def test_workflow_folder_support_skips_noncompiled_utf8_invalid_and_oversized_templates(self):
        # Residual R2 (end-to-end workflow._execute with real Roslyn helper):
        # Folder-level --support-allow=Core with invalid-UTF8 AND >2MiB noncompiled templates must plan, approve,
        # and build kb-source-map.json cleanly without ever opening either template.
        self.put("TargetLib/TargetLib.csproj", _csproj())
        self.put("TargetLib/Handler.cs", "namespace TargetDom; public class HandleObj { public void Handle() {} }")
        self.put(
            "Core/Core.csproj",
            _csproj('<Compile Include="Included.cs"/>', _proj_ref("TargetLib"),
                    properties="<EnableDefaultCompileItems>false</EnableDefaultCompileItems>"),
        )
        self.put(
            "Core/Included.cs",
            "using System;\nnamespace CoreSup;\n"
            "public static class InvokeExt { public static void Run<T>(T x, Action<T> f) => f(x); }\n",
        )
        bad_utf8 = self.repo / "Core/BadUtf8Template.cs"
        bad_utf8.write_bytes(b"\xff\xfe<<< INVALID UTF8 TEMPLATE >>>")
        huge_tpl = self.repo / "Core/HugeTemplate.cs"
        huge_tpl.write_bytes(b" " * (2 * 1024 * 1024 + 64))
        self.put("App/App.csproj", _csproj(_proj_ref("Core")))
        self.put(
            "App/Runner.cs",
            "using CoreSup;\nusing TargetDom;\nnamespace AppDom;\n"
            "public class Runner { public void Go(HandleObj h) { InvokeExt.Run(h, x => x.Handle()); } }\n",
        )
        _git_commit_all(self.repo)

        opened = []
        forbidden_files = {bad_utf8.resolve(), huge_tpl.resolve()}
        real_open = Path.open

        def spy_open(self_path, *a, **kw):
            if self_path.resolve() in forbidden_files:
                opened.append(self_path)
            return real_open(self_path, *a, **kw)

        # Point workflow program/dotnet/packs at self.packs by setting program = self.root and packs at self.root/dotnet/packs.
        packs_dir = self.root / "dotnet/packs/Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        if not packs_dir.exists():
            packs_dir.mkdir(parents=True)
            for dll in Path(_REFERENCES).glob("*.dll"):
                (packs_dir / dll.name).write_bytes(dll.read_bytes())

        plugin = self.root / "wf_plugin_r2"
        cache = self.root / "wf_cache_r2"
        home = self.root / "wf_home_r2"
        for folder in (plugin / "runtime/assets", home):
            folder.mkdir(parents=True, exist_ok=True)
        options = helper_options()

        def run_wf(*extra):
            argv = ["--repo", str(self.repo), "--allow=App", "--allow=TargetLib", "--support-allow=Core", *extra]
            _, args = workflow._args("setup", argv)
            inputs = workflow.Inputs(
                plugin, self.repo, cache,
                tuple(sorted(set(args.allow))), tuple(sorted(set(args.exclude))),
                args.vue_major, args.csharp_context, args.output_name,
                support_allow=tuple(sorted(set(args.support_allow))),
            )
            out = StringIO()
            with (patch.object(Path, "open", spy_open),
                  patch.object(Path, "home", return_value=home),
                  patch.dict(requirements._BUNDLE_PROBES, roslyn=("roslyn", lambda _: options, lambda _: options)),
                  patch.object(installer, "_open_registry", side_effect=AssertionError("network")),
                  redirect_stdout(out)):
                code = workflow._execute("setup", args, inputs, self.root)
            return code, out.getvalue().splitlines()

        code1, lines1 = run_wf()
        self.assertEqual(code1, workflow.APPROVAL_REQUIRED)
        plan1 = json.loads(lines1[-1])
        self.assertEqual(plan1["csharp_context"]["compilation_support"]["file_count"], 1)
        code2, lines2 = run_wf(f"--approve={plan1['approval_id']}")
        self.assertEqual(code2, 0, lines2)
        self.assertEqual(opened, [])
        graph = json.loads((self.repo / workflow.OUTPUT).read_text(encoding="utf-8"))
        nodes = {n["id"]: n for n in graph["nodes"]}
        edges = [(nodes[e["source"]]["path"], nodes[e["target"]]["path"], nodes[e["target"]]["name"])
                 for e in graph["edges"] if e["relation"] == "calls"]
        self.assertEqual(edges, [("App/Runner.cs", "TargetLib/Handler.cs", "Handle")])
        raw_graph = json.dumps(graph, sort_keys=True)
        for forbidden in ("Core/Included.cs", "BadUtf8Template.cs", "HugeTemplate.cs"):
            self.assertNotIn(forbidden, raw_graph)

    def test_workflow_all_excluded_support_folder_stays_empty_on_approve(self):
        # Residual R3: When EnableDefaultCompileItems=false excludes ALL files in --support-allow=Core,
        # approving the plan keeps compiled support empty (never falls back to raw --support-allow=Core).
        self.put(
            "Core/Core.csproj",
            _csproj(properties="<EnableDefaultCompileItems>false</EnableDefaultCompileItems>"),
        )
        tpl = self.repo / "Core/NotCompiledTemplate.cs"
        tpl.write_bytes(b"\xff\xfe<<< NON-COMPILED TEMPLATE >>>")
        self.put("App/App.csproj", _csproj(_proj_ref("Core")))
        self.put("App/Main.cs", "public class Main { public void Hit() {} public void Go() => Hit(); }")
        _git_commit_all(self.repo)

        packs_dir = self.root / "dotnet/packs/Microsoft.NETCore.App.Ref/8.0.34/ref/net8.0"
        if not packs_dir.exists():
            packs_dir.mkdir(parents=True)
            for dll in Path(_REFERENCES).glob("*.dll"):
                (packs_dir / dll.name).write_bytes(dll.read_bytes())

        plugin = self.root / "wf_plugin_r3"
        cache = self.root / "wf_cache_r3"
        home = self.root / "wf_home_r3"
        for folder in (plugin / "runtime/assets", home):
            folder.mkdir(parents=True, exist_ok=True)
        options = helper_options()
        opened = []
        real_open = Path.open

        def spy_open(self_path, *a, **kw):
            if self_path.resolve() == tpl.resolve():
                opened.append(self_path)
            return real_open(self_path, *a, **kw)

        def run_wf(*extra):
            argv = ["--repo", str(self.repo), "--allow=App", "--support-allow=Core", *extra]
            _, args = workflow._args("setup", argv)
            inputs = workflow.Inputs(
                plugin, self.repo, cache,
                tuple(sorted(set(args.allow))), tuple(sorted(set(args.exclude))),
                args.vue_major, args.csharp_context, args.output_name,
                support_allow=tuple(sorted(set(args.support_allow))),
            )
            out = StringIO()
            with (patch.object(Path, "open", spy_open),
                  patch.object(Path, "home", return_value=home),
                  patch.dict(requirements._BUNDLE_PROBES, roslyn=("roslyn", lambda _: options, lambda _: options)),
                  patch.object(installer, "_open_registry", side_effect=AssertionError("network")),
                  redirect_stdout(out)):
                code = workflow._execute("setup", args, inputs, self.root)
            return code, out.getvalue().splitlines()

        code1, lines1 = run_wf()
        self.assertEqual(code1, workflow.APPROVAL_REQUIRED)
        plan1 = json.loads(lines1[-1])
        self.assertEqual(plan1["csharp_context"]["compilation_support"]["file_count"], 0)
        self.assertTrue(any("no compiled" in w.lower() for w in plan1["csharp_context"]["warnings"]))
        code2, lines2 = run_wf(f"--approve={plan1['approval_id']}")
        self.assertEqual(code2, 0, lines2)
        self.assertEqual(opened, [])
        graph = json.loads((self.repo / workflow.OUTPUT).read_text(encoding="utf-8"))
        self.assertTrue(any(e["relation"] == "calls" for e in graph["edges"]))
        self.assertNotIn("NotCompiledTemplate", json.dumps(graph))


class SetupSkillCompilationSupportTest(unittest.TestCase):
    def test_skill_explains_compilation_support_in_product_terms(self):
        path = Path(__file__).parents[1] / "plugins/kb/skills/setup/SKILL.md"
        skill = " ".join(path.read_text(encoding="utf-8").split())
        for phrase in ("--support-allow", "support_proposals", "omitted_metadata", "Never ask the user to find a DLL"):
            self.assertIn(phrase, skill)


if __name__ == "__main__":
    unittest.main()
