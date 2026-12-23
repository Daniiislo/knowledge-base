"""Profile routing is selected by trusted user config, never a scanned checkout."""

import json
from contextlib import contextmanager
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools.source_map.adapters import catalog
from tools.source_map.adapters.dotnet.csharp import profile as profiles
from tools.source_map.pipeline.build import build_graph
from tools.source_map.models import BatchFileFacts, FileFacts


@contextmanager
def compiler_factory():
    """The factory supplies ordinary and support-aware extractors; assert ordinary routing here."""
    ordinary_factory = Mock()

    def unexpected_support(*args, **kwargs):
        raise AssertionError("Compilation support is outside these no-support routing fixtures")

    def paired_factory(*args, **kwargs):
        return ordinary_factory(*args, **kwargs), unexpected_support

    with patch("tools.source_map.adapters.dotnet.csharp.roslyn.create_roslyn_extractors",
               side_effect=paired_factory):
        yield ordinary_factory


class SourceMapProfilesTest(unittest.TestCase):
    def setUp(self):
        context = tempfile.TemporaryDirectory(prefix="kb-profile-test-")
        self.addCleanup(context.cleanup)
        self.root = Path(context.name).resolve()
        self.repo = self.root / "inspected"
        self.repo.mkdir()
        self.config = self.root / "user" / "KnowledgeBase" / "roslyn.json"
        self.config.parent.mkdir(parents=True)
        location = patch.object(profiles, "_user_config_path", return_value=self.config, create=True)
        location.start()
        self.addCleanup(location.stop)
        self.settings = {key: str(self.root / key) for key in ("helper", "references", "dotnet")}

    def given_repo(self):
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        (self.repo / "source.cs").write_text("class Map {}\n", encoding="utf-8")
        (self.repo / "readme.md").write_text("# Readme\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "source.cs", "readme.md"],
                       check=True, capture_output=True)

    def configure(self, value=None):
        self.config.write_text(json.dumps(self.settings if value is None else value), encoding="utf-8")

    def test_configured_default_resolves_lazily_and_forwards_explicit_overrides(self):
        self.given_repo()
        self.configure()
        with compiler_factory() as factory:
            factory.return_value.side_effect = lambda sources: {
                path: BatchFileFacts(FileFacts("csharp", [("class", "CompilerMap", 1)]))
                for path in sources
            }
            selected = catalog.load_batch_profiles(None, [
                'defines=["FEATURE"]', 'global_usings=[]',
            ])
            factory.assert_not_called()
            self.assertEqual(len(selected), 1)
            build_graph(self.repo, allow=("readme.md",), batch_adapters=selected)
            factory.assert_not_called()
            graph = build_graph(self.repo, allow=("source.cs",), batch_adapters=selected)
            self.assertIn("CompilerMap", {n["name"] for n in graph["nodes"]})
            factory.assert_called_once_with(
                *(Path(self.settings[k]) for k in ("helper", "references", "dotnet")),
                defines=("FEATURE",), global_usings=(),
            )
            self.assertEqual(set(factory.return_value.call_args.args[0]), {"source.cs"})

    def test_malformed_present_config_fails_only_for_approved_csharp(self):
        self.given_repo()
        self.config.write_text('{"helper":"do-not-use","helper":"also-bad"}', encoding="utf-8")
        selected = catalog.load_batch_profiles(None, [])
        build_graph(self.repo, allow=("readme.md",), batch_adapters=selected)
        with self.assertRaisesRegex(ValueError, "Roslyn configuration"):
            build_graph(self.repo, allow=("source.cs",), batch_adapters=selected)

    def test_missing_user_config_requires_roslyn_only_for_approved_csharp(self):
        self.given_repo()
        with patch.object(profiles, "_user_config_path", return_value=self.config) as location:
            selected = catalog.load_batch_profiles(None, ["defines=[]"], repo_root=self.repo)
            self.assertEqual(len(selected), 1)
            location.assert_not_called()
            build_graph(self.repo, allow=("readme.md",), batch_adapters=selected)
            location.assert_not_called()
            with self.assertRaisesRegex(ValueError, "C# requires a trusted Roslyn configuration"):
                build_graph(self.repo, allow=("source.cs",), batch_adapters=selected)

    def test_repository_configuration_never_supplies_roslyn(self):
        self.given_repo()
        candidate = self.repo / ".config" / "knowledge-base" / "roslyn.json"
        candidate.parent.mkdir(parents=True)
        candidate.write_text(json.dumps(self.settings), encoding="utf-8")
        selected = catalog.load_batch_profiles(None, [], repo_root=self.repo)
        with self.assertRaisesRegex(ValueError, "C# requires a trusted Roslyn configuration"):
            build_graph(self.repo, allow=("source.cs",), batch_adapters=selected)
        with patch.object(profiles, "_user_config_path", return_value=candidate):
            selected = catalog.load_batch_profiles(None, [], repo_root=self.repo)
            with patch.object(profiles, "_read_config") as reader:
                with self.assertRaisesRegex(ValueError, "outside the inspected repository"):
                    build_graph(self.repo, allow=("source.cs",), batch_adapters=selected)
                reader.assert_not_called()

    def test_only_roslyn_is_exposed_for_csharp(self):
        profiles_for_cs = {key for key, entry in catalog.PROFILES.items() if ".cs" in entry.suffixes}
        self.assertEqual(profiles_for_cs, {"csharp-roslyn"})

    def test_mixed_code_and_markup_still_uses_roslyn(self):
        self.given_repo()
        self.configure()
        (self.repo / "Page.cshtml").write_text("@{ var value = 1; }\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "Page.cshtml"],
                       check=True, capture_output=True)
        with compiler_factory() as factory:
            factory.return_value.side_effect = lambda sources: {
                path: BatchFileFacts(FileFacts("csharp", [("class", "CompilerMap", 1)]))
                for path in sources
            }
            selected = catalog.load_batch_profiles(None, [], repo_root=self.repo)
            graph = build_graph(self.repo, allow=("source.cs", "Page.cshtml"), batch_adapters=selected)
        self.assertIn("CompilerMap", {n["name"] for n in graph["nodes"]})
        self.assertIn("Page.cshtml", {n.get("path") for n in graph["nodes"]})

    def test_implicit_compiler_paths_cannot_point_into_the_analyzed_repository(self):
        settings = self.settings | {"dotnet": str(self.repo / "dotnet.exe")}
        self.configure(settings)
        with compiler_factory() as factory:
            selected = catalog.load_batch_profiles(None, [], repo_root=self.repo)
            with self.assertRaisesRegex(ValueError, "outside the inspected repository"):
                selected[0].extract({"source.cs": b"class Map {}"})
            factory.assert_not_called()

    def test_default_profile_rejects_bad_sdk_paths_before_factory(self):
        for helper in (13, "", "nul\x00path", "tab\tpath"):
            self.configure(self.settings | {"helper": helper})
            selected = catalog.load_batch_profiles(None, [], repo_root=self.repo)
            with (self.subTest(helper=helper),
                  compiler_factory() as factory):
                with self.assertRaisesRegex(ValueError, "Invalid Roslyn configuration"):
                    selected[0].extract({"source.cs": b"class Map {}"})
                factory.assert_not_called()

    def test_configured_self_contained_roslyn_omits_dotnet(self):
        self.given_repo()
        native = {"helper": str(self.root / "RoslynHelper.exe"), "references": self.settings["references"]}
        self.configure(native)
        with compiler_factory() as factory:
            factory.return_value.side_effect = lambda sources: {
                path: BatchFileFacts(FileFacts("csharp", [("class", "NativeMap", 1)]))
                for path in sources
            }
            selected = catalog.load_batch_profiles(None, ["defines=[]"], repo_root=self.repo)
            factory.assert_not_called()
            graph = build_graph(self.repo, allow=("source.cs",), batch_adapters=selected)
            self.assertIn("NativeMap", {node["name"] for node in graph["nodes"]})
            factory.assert_called_once_with(Path(native["helper"]), Path(native["references"]),
                                            None, defines=())

    def test_native_explicit_profile_and_containment(self):
        native = {"helper": str(self.repo / "RoslynHelper.exe"), "references": self.settings["references"]}
        self.configure(native)
        with compiler_factory() as factory:
            implicit = catalog.load_batch_profiles(None, [], repo_root=self.repo)
            with self.assertRaisesRegex(ValueError, "outside the inspected repository"):
                implicit[0].extract({"source.cs": b"class Map {}"})
            factory.assert_not_called()
            self.assertEqual(len(catalog.load_batch_profiles("csharp-roslyn",
                             [f"{key}={value}" for key, value in native.items()])), 1)
            factory.assert_called_once_with(Path(native["helper"]), Path(native["references"]), None)

    def test_configured_dotnet_is_either_omitted_or_a_nonempty_path(self):
        for value in (None, "", 123):
            self.configure(self.settings | {"dotnet": value})
            selected = catalog.load_batch_profiles(None, [], repo_root=self.repo)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Invalid Roslyn configuration"):
                selected[0].extract({"source.cs": b"class Map {}"})

    def test_explicit_roslyn_uses_legacy_required_paths_and_strict_optional_arrays(self):
        args = [f"{key}={value}" for key, value in self.settings.items()]
        with compiler_factory() as factory:
            self.assertEqual(len(catalog.load_batch_profiles("csharp-roslyn", args)), 1)
            factory.assert_called_once_with(*(Path(self.settings[k]) for k in ("helper", "references", "dotnet")))
        for value in ("null", '"HELLO"', '[1]', '[""]', '["X","X"]', '{bad'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                catalog.load_batch_profiles("csharp-roslyn", [*args, f"defines={value}"])
