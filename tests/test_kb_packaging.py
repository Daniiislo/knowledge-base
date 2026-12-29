import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from kb_test_support import (
    KnowledgeWorkspace, draft_for, helper_options, investigation_for, nupkg, pin, project_helper_gap, review_for,
)
from tools.knowledge_base.publish.snapshots import activate_snapshot, create_snapshot


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("init", "ask", "update")
try:
    import tree_sitter
    SITE = Path(tree_sitter.__file__).resolve().parents[1]
except ImportError:
    SITE = None
# A real assembly that the plain .NET framework pack does not contain, used as a synthetic package.
OPTIONS = next(iter(sorted(Path(os.environ.get("ProgramFiles", "/none")).glob(
    "dotnet/packs/Microsoft.AspNetCore.App.Ref/8.*/ref/net8.0/Microsoft.Extensions.Options.dll"))), None)
NO_MAP = project_helper_gap() or (None if OPTIONS else "The .NET 8 reference packs are not installed")


def launch(plugin, skill, *args, flags=("-I", "-S"), cwd=None, env=None):
    return subprocess.run([sys.executable, *flags, str(plugin / "skills" / skill / "run.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", cwd=cwd, env=env)


class SourcePluginTest(unittest.TestCase):
    def test_unassembled_plugin_reports_a_missing_engine(self):
        for skill in SKILLS:
            with self.subTest(skill):
                result = launch(ROOT / "plugins/kb", skill, "inspect")
                self.assertEqual(result.returncode, 1)
                self.assertIn("assembled", result.stderr)

    def test_normal_python_startup_is_refused(self):
        for skill in SKILLS:
            with self.subTest(skill):
                self.assertIn("-I -S", launch(ROOT / "plugins/kb", skill, "inspect", flags=()).stderr)


@unittest.skipUnless(SITE and sys.platform == "win32" and sys.version_info[:2] == (3, 14),
                     "Staging needs Windows, Python 3.14, and the pinned parser packages")
class StagedPluginTest(KnowledgeWorkspace):
    """Subprocess checks of a locally staged payload. They are not signed-in host acceptance."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        catalog = base / "input/catalog.json"
        catalog.parent.mkdir()
        catalog.write_text(json.dumps({"schema": 1, "packages": []}), encoding="utf-8")
        body = nupkg("Synthetic.Options", {
            "lib/net8.0/Microsoft.Extensions.Options.dll": OPTIONS.read_bytes() if OPTIONS else b"synthetic",
            "tools/install.ps1": b"never run"})
        references = base / "references/references.json"
        (references.parent / "assets").mkdir(parents=True)
        (references.parent / "assets/synthetic.options.1.0.0.nupkg").write_bytes(body)
        references.write_text(json.dumps({"schema": 1, "packages": [
            pin("synthetic.options", "1.0.0", body, "lib/net8.0/Microsoft.Extensions.Options.dll")]}), encoding="utf-8")
        cls.stage = [sys.executable, str(ROOT / "tools/assemble_plugin.py"), "--site-packages", str(SITE),
                     "--runtime-catalog", str(catalog)]
        subprocess.run([*cls.stage, "--destination", str(base / "market"), "--reference-catalog", str(references)],
                       check=True, capture_output=True)
        cls.plugin = base / "market/plugins/kb"

    def test_payload_contains_production_modules_only(self):
        engine = self.plugin / "engine/tools"
        self.assertEqual({path.name for path in engine.iterdir()}, {"source_map", "knowledge_base"})
        # the review page template is the only production file that is not a Python module.
        self.assertEqual({path.relative_to(engine).as_posix() for path in (engine / "knowledge_base").rglob("*")
                          if path.is_file()},
                         {path.relative_to(ROOT / "tools").as_posix()
                          for path in (ROOT / "tools/knowledge_base").rglob("*.py")}
                         | {"knowledge_base/read/review_page.html"})
        names = {path.name for path in self.plugin.rglob("*")}
        for forbidden in ("kb_evaluation", "kb_pilot", "primary-key.json", "pilot.json", "tests"):
            self.assertNotIn(forbidden, names)

    def test_staging_refuses_an_archive_that_differs_from_its_reference_catalog(self):
        shutil.copytree(self.plugin / "runtime/assets", self.root / "input/assets")
        shutil.copy2(self.plugin / "runtime/references.json", self.root / "input/references.json")
        (self.root / "input/assets/synthetic.options.1.0.0.nupkg").write_bytes(b"changed")
        result = subprocess.run([*self.stage, "--destination", str(self.root / "market"), "--reference-catalog",
                                 str(self.root / "input/references.json")], capture_output=True, text=True)
        self.assertIn("Invalid reference catalog", result.stderr)
        self.assertFalse((self.root / "market").exists())

    @unittest.skipIf(NO_MAP, NO_MAP)
    def test_installed_setup_supplies_a_missing_package_reference_and_builds_the_map(self):
        repo, home = self.root / "project", self.root / "home"
        code = ("public class {0}Rule {{ public void Hit() {{ }} }}\npublic class {0}Use {{ public void Run("
                "Microsoft.Extensions.Options.IOptions<{0}Rule> rule) {{ rule.Value.Hit(); }} }}\n")
        reference = '<ItemGroup><PackageReference Include="Synthetic.Options" Version="1.0.0"/></ItemGroup>'
        for name, items in (("App", reference), ("Other", "")):
            (repo / name).mkdir(parents=True)
            (repo / name / f"{name}.cs").write_text(code.format(name), encoding="utf-8")
            (repo / name / f"{name}.csproj").write_text(
                '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework>'
                f"</PropertyGroup>{items}</Project>", encoding="utf-8")
        for command in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git", "-C", str(repo), *command], check=True, capture_output=True)
        # The helper comes from the tool user's own configuration, in an isolated home folder.
        config = home / ".config/knowledge-base/roslyn.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps(helper_options()), encoding="utf-8")
        environment = {**os.environ, "USERPROFILE": str(home), "HOME": str(home)}

        def setup(*extra):
            return launch(self.plugin, "init", "map", "--repo", repo, "--allow", "App", "--allow", "Other",
                          "--cache", self.root / "cache", *extra, env=environment)

        planned = setup()
        self.assertEqual(planned.returncode, 3, planned.stderr)
        plan = json.loads(planned.stdout)
        self.assertEqual([(row["id"], row["projects"], row["origin"]) for row in plan["csharp_context"]["downloads"]],
                         [("synthetic.options", ["App/App.csproj"], "bundled")])
        self.assertFalse((self.root / "cache").exists())
        built = setup("--approve", plan["approval_id"])
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        graph = json.loads((repo / "docs/kb/source-map.json").read_text(encoding="utf-8"))
        paths = {node["id"]: node["path"] for node in graph["nodes"]}
        # Only App references the package, so the same call in Other must stay unresolved.
        self.assertEqual([paths[edge["target"]] for edge in graph["edges"] if edge["relation"] == "calls"],
                         ["App/App.cs"])
        self.assertFalse(list((self.root / "cache").rglob("*.ps1")))

    def test_missing_engine_is_reported(self):
        copy = self.root / "plugin"
        shutil.copytree(self.plugin, copy)
        shutil.rmtree(copy / "engine/tools/knowledge_base")
        result = launch(copy, "ask", "inspect")
        self.assertEqual(result.returncode, 1)
        self.assertIn("assembled", result.stderr)

    def test_builder_runs_and_ignores_modules_and_git_from_the_checkout(self):
        marker = self.root / "ran.txt"
        trap = f"open({str(marker)!r}, 'w').write('x')\n"
        for name in ("tools/knowledge_base/__main__.py", "tools/__init__.py", "runtime/knowledge.py", "json.py"):
            path = self.code / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(trap, encoding="utf-8")
        # A program named git.exe in the working folder must not replace the trusted Git.
        shutil.copy2(Path(sys.base_prefix) / "python.exe", self.code / "git.exe")
        catalog = self.write("catalog.json", self.manifest())
        result = launch(self.plugin, "init", "prepare", "--catalog", catalog, "--output",
                        self.private / "packet.json", cwd=self.code)
        self.assertEqual((result.returncode, marker.exists()), (0, False), result.stdout + result.stderr)
        packet = json.loads((self.private / "packet.json").read_text(encoding="utf-8"))
        self.assertTrue(packet["evidence"])
        self.assertEqual(len(packet["investigation_inventory"]), 4)
        self.assertEqual([row["source_id"] for row in packet["investigation_template"]["sources"]],
                         ["doc-rule", "doc-guide"])

    def test_installed_builder_prepare_view_overview_routes_under_isolated_python(self):
        catalog = self.write("catalog.json", self.manifest())
        full_path = self.private / "packet-full.json"
        overview_path = self.private / "packet-overview.json"
        full_run = launch(self.plugin, "init", "prepare", "--catalog", catalog,
                          "--output", full_path, cwd=self.code)
        overview_run = launch(self.plugin, "init", "prepare", "--catalog", catalog,
                              "--view", "overview", "--output", overview_path, cwd=self.code)
        self.assertEqual((full_run.returncode, overview_run.returncode), (0, 0),
                         full_run.stderr + overview_run.stderr)
        stdout = json.loads(overview_run.stdout)
        full_obj = json.loads(full_path.read_text(encoding="utf-8"))
        overview_text = overview_path.read_text(encoding="utf-8")
        overview_obj = json.loads(overview_text)
        self.assertEqual((stdout["status"], stdout["view"], stdout["evidence"], stdout["omitted_evidence"]),
                         ("prepared", "overview", 0, len(full_obj["evidence"])))
        self.assertNotIn("evidence", overview_obj)
        self.assertNotIn("sources", overview_obj)
        self.assertEqual(overview_obj["investigation_inventory"], full_obj["investigation_inventory"])
        self.assertEqual(overview_obj["gaps"], full_obj["gaps"])
        self.assertEqual(overview_obj["draft_template"], full_obj["draft_template"])
        self.assertEqual(overview_obj["investigation_template"], full_obj["investigation_template"])
        self.assertLess(len(overview_text.encode("utf-8")), len(full_path.read_bytes()))
        self.assertLess(len(overview_text.splitlines()), len(full_path.read_text(encoding="utf-8").splitlines()))

    def test_installed_builder_validate_draft_enforces_investigation_and_absolute_paths(self):
        catalog = self.catalog()
        manifest = self.private / "catalog.json"
        draft_obj = draft_for(catalog)
        draft_path = self.write("draft.json", draft_obj)
        inv_path = self.write("investigation.json", investigation_for(draft_obj, catalog))
        out_ok = self.private / "validation-ok.json"
        ok = launch(self.plugin, "init", "validate-draft", "--catalog", manifest, "--draft", draft_path,
                    "--investigation", inv_path, "--output", out_ok, cwd=self.code)
        self.assertEqual((ok.returncode, json.loads(ok.stdout)["status"]), (0, "awaiting_review"), ok.stderr)
        self.assertFalse(json.loads(out_ok.read_text(encoding="utf-8"))["investigation_summary"]["proves_semantic_completeness"])

        rel = launch(self.plugin, "init", "validate-draft", "--catalog", manifest, "--draft", draft_path,
                     "--investigation", "investigation.json", "--output", self.private / "validation-rel.json",
                     cwd=self.private)
        self.assertEqual(rel.returncode, 1)
        self.assertIn("absolute", rel.stderr)

    def test_installed_envelope_handoff_reaches_reviewed_snapshot(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        envelope = {"schema": 1, "draft": draft,
                    "investigation": {**investigation_for(draft, catalog),
                                      "draft_digest": "pending_envelope_binding"}}
        response = self.write("locked-response.json", envelope)
        destination = self.private / "envelope-handoff"
        unpacked = launch(self.plugin, "init", "unpack-builder", "--catalog",
                          self.private / "catalog.json", "--envelope", response,
                          "--destination", destination)
        self.assertEqual(unpacked.returncode, 0, unpacked.stdout + unpacked.stderr)
        self.assertEqual((destination / "response.json").read_bytes(), response.read_bytes())
        checked = launch(self.plugin, "init", "validate-draft", "--catalog",
                         self.private / "catalog.json", "--draft", destination / "draft.json",
                         "--investigation", destination / "investigation.json",
                         "--output", self.private / "envelope-validation.json")
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        review = self.write("envelope-review.json", review_for(draft))
        created = launch(self.plugin, "init", "snapshot", "--catalog",
                         self.private / "catalog.json", "--draft", destination / "draft.json",
                         "--review", review, "--destination", self.root / "reader/snapshots")
        self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
        self.assertEqual(json.loads(created.stdout)["status"], "created")

    def test_update_can_check_the_computer_and_create_a_map(self):
        checked = launch(self.plugin, "update", "check-computer", "--repo", self.code, cwd=self.code)
        self.assertEqual(json.loads(checked.stdout)["status"], "ready", checked.stderr)
        created = launch(self.plugin, "update", "map", "--help", cwd=self.code)
        self.assertIn("--replace-map", created.stdout, created.stderr)

    def test_installed_intake_registers_and_extracts_one_document(self):
        catalogs = [self.private / f"catalog-{number}.json" for number in range(2)]
        started = launch(self.plugin, "init", "start-catalog", "--capability", "archive-notebook",
                         "--vocabulary", "archive", "--code-root", self.code, "--allow", "src", "--document-root",
                         self.docs, "--output", catalogs[0], cwd=self.code)
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        added = launch(self.plugin, "init", "register-source", "--catalog", catalogs[0], "--file",
                       self.docs / "rules.md", "--source-id", "doc-rule", "--version", "v1", "--classification",
                       "private", "--reader-label", "Archive rules", "--output", catalogs[1], cwd=self.code)
        self.assertEqual(json.loads(added.stdout)["status"], "new", added.stderr)
        extract = launch(self.plugin, "init", "ingest-document", "--catalog", catalogs[1], "--source-id", "doc-rule",
                         "--output", self.private / "extract.json", cwd=self.code)
        self.assertEqual(json.loads(extract.stdout)["status"], "extracted", extract.stderr)

    def test_installed_builder_starts_and_resumes_a_whole_repository(self):
        # The knowledge commands run without site packages, so they must not import a parser.
        plan, work = self.private / "plan.json", self.private / "build"
        work.mkdir()
        plan.write_text(json.dumps({
            "schema": 1, "code_root": str(self.code), "allow": ["src"], "exclude": [], "document_root": None,
            "excluded": [], "capabilities": [{"id": "archive-notebook", "summary": "Archiving.",
                                              "vocabulary": ["archive"], "files": ["src"], "documents": []}],
        }), encoding="utf-8")
        shared = ("--plan", plan, "--work", work)
        checked = launch(self.plugin, "init", "check-plan", "--plan", plan, "--output",
                         self.private / "checked.json", cwd=self.code)
        self.assertEqual(json.loads(checked.stdout)["status"], "ready", checked.stderr)
        started = launch(self.plugin, "init", "start-build", *shared, "--classification", "private",
                         cwd=self.code)
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        status = launch(self.plugin, "init", "build-status", *shared, "--kb-root", self.root / "kb",
                        cwd=self.code)
        self.assertEqual(json.loads(status.stdout)["capabilities"][0]["next"], "draft", status.stderr)

    def test_relative_paths_are_refused_with_a_clear_message(self):
        result = launch(self.plugin, "ask", "inspect", "--index", "index.md", "--query", "x", "--output", "y.json",
                        cwd=self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn("absolute", result.stderr)
        result = launch(self.plugin, "init", "review-page", "--rules", self.root / "catalog.json", "draft.json",
                        "--output", self.root / "page.html", cwd=self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn("absolute", result.stderr)

    def test_reader_works_in_a_folder_without_git(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        kb = self.root / "export/kb"
        activate_snapshot(kb, create_snapshot(draft, catalog, review_for(draft), kb / "snapshots")["snapshot_id"], None)
        result = launch(self.plugin, "ask", "inspect", "--index", kb / "index.md", "--query", "archive notebook",
                        "--output", self.root / "found.json", cwd=kb)
        self.assertEqual((result.returncode, json.loads(result.stdout)["matches"]), (0, 1), result.stderr)

    def test_reader_learns_that_a_file_changed(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        kb = self.code / "docs/kb"
        activate_snapshot(kb, create_snapshot(draft, catalog, review_for(draft), kb / "snapshots")["snapshot_id"], None)
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        result = launch(self.plugin, "ask", "changed-sources", "--kb-root", kb, "--repo", self.code, cwd=self.code)
        self.assertEqual(json.loads(result.stdout)["changed_files"], 1, result.stderr)

    def test_init_still_refuses_to_replace_an_existing_map(self):
        existing = self.code / "docs/kb/source-map.json"
        existing.parent.mkdir(parents=True)
        existing.write_text("owner content", encoding="utf-8")
        result = launch(self.plugin, "init", "map", "--repo", self.code, "--allow", "src")
        self.assertEqual((result.returncode, existing.read_text(encoding="utf-8")), (1, "owner content"))
        self.assertIn("already exists", result.stderr)


if __name__ == "__main__":
    unittest.main()
