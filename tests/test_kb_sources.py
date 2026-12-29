import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unittest
from unittest import mock
import _winapi

from kb_test_support import KnowledgeWorkspace, draft_for, map_for, review_for, sha256
from tools.knowledge_base.__main__ import build_parser
from tools.knowledge_base.contracts import canonical_digest
from tools.knowledge_base.sources import ingest
from tools.knowledge_base.sources.catalog import private_output, read_source
from tools.knowledge_base.sources.ingest import ingest_document, locate, register_source, start_catalog
from tools.knowledge_base.sources.maps import record_map
from tools.knowledge_base.sources.readers import markdown
from tools.knowledge_base.update.freshness import detect_changes


class SourcesCase(KnowledgeWorkspace):
    def setUp(self):
        super().setUp()
        self.empty = start_catalog("archive-notebook", ["archive", "notebook"], code_root=self.code, allow=["src"],
                                   document_root=self.docs)
        self.rules = self.docs / "rules.md"

    def register(self, catalog=None, file=None, source_id="doc-rule", **options):
        return register_source(catalog or self.empty, file or self.rules, source_id, **options)

    def first(self, **options):
        return self.register(**{"version": "v1", "classification": "reader_approved",
                                "reader_label": "Archive rules", **options})


class RegisterTest(SourcesCase):
    def test_new_document_is_recorded_with_its_hash_and_location(self):
        result = self.first()
        self.assertEqual((result["outcome"], result["source_id"]), ("new", "doc-rule"))
        self.assertEqual(result["catalog"]["sources"], [{
            "id": "doc-rule", "kind": "document", "root_id": "documents", "relative_path": "rules.md",
            "sha256": sha256(self.rules), "version": "v1", "classification": "reader_approved",
            "reader_label": "Archive rules"}])
        self.assertEqual(self.empty["sources"], [])
        self.assertIn("30 days", read_source(result["catalog"], "doc-rule")["text"])

    def test_same_input_is_unchanged_and_keeps_the_catalog_identity(self):
        before = self.first()["catalog"]
        for options in ({}, {"version": "v1", "classification": "reader_approved"}):
            again = self.register(before, **options)
            self.assertEqual((again["outcome"], again["changed_fields"]), ("unchanged", []))
            self.assertEqual(canonical_digest(again["catalog"]), canonical_digest(before))

    def test_changed_content_needs_a_new_version_and_keeps_its_id(self):
        before = self.first()["catalog"]
        self.rules.write_text("# Rules\n\nKept for 60 days.\n", encoding="utf-8")
        for options in ({}, {"version": "v1"}):
            with self.assertRaisesRegex(ValueError, "version"):
                self.register(before, **options)
        result = self.register(before, version="v2")
        self.assertEqual((result["outcome"], result["changed_fields"]), ("changed", ["sha256", "version"]))
        entry = result["catalog"]["sources"][0]
        self.assertEqual((entry["id"], entry["reader_label"], entry["classification"]),
                         ("doc-rule", "Archive rules", "reader_approved"))
        self.assertEqual(before["sources"][0]["version"], "v1")

    def test_registered_change_marks_the_dependent_claim_for_review(self):
        before = self.first()["catalog"]
        self.rules.write_text("# Rules\n\nKept for 60 days.\n", encoding="utf-8")
        current = self.register(before, version="v2")["catalog"]
        dependencies = {"schema": 1, "capability_id": "archive-notebook", "draft_digest": "0" * 64,
                        "source_manifest_digest": canonical_digest(before), "claims": {"retention": ["doc-rule"]},
                        "claim_digests": {"retention": "1" * 64}}
        self.assertEqual(detect_changes(before, current, dependencies, {})["affected_claim_ids"], ["retention"])

    def test_moved_file_keeps_its_id_only_when_the_move_is_confirmed(self):
        before = self.first()["catalog"]
        moved = self.docs / "policy/archive.md"
        moved.parent.mkdir()
        self.rules.rename(moved)
        with self.assertRaisesRegex(ValueError, "moved"):
            self.register(before, moved)
        result = self.register(before, moved, moved=True)
        self.assertEqual((result["outcome"], result["changed_fields"]), ("changed", ["relative_path"]))
        self.assertEqual(result["catalog"]["sources"][0]["relative_path"], "policy/archive.md")

    def test_one_file_cannot_have_two_ids_or_change_its_kind(self):
        before = self.first()["catalog"]
        with self.assertRaisesRegex(ValueError, "another source ID"):
            self.register(before, source_id="doc-other", version="v1", classification="private", reader_label="Other")
        with self.assertRaisesRegex(ValueError, "kind"):
            self.register(before, kind="code")

    def test_new_source_needs_every_reader_visible_decision(self):
        for name in ("version", "classification", "reader_label"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "version, classification, and reader label"):
                self.first(**{name: None})

    def test_unsafe_or_unusable_files_are_refused(self):
        outside = self.root / "outside.md"
        outside.write_text("# Private\n\nNot approved.\n", encoding="utf-8")
        _winapi.CreateJunction(str(self.root / "private"), str(self.docs / "linked"))
        (self.private / "x.md").write_text("# X\n\nLinked.\n", encoding="utf-8")
        cases = {"root": outside, "link": self.docs / "linked/x.md", "missing": self.docs / "absent.md",
                 "folder": self.docs, "parent": self.docs / "../outside.md"}
        for name, body in (("rules.pdf", b"%PDF"), ("bytes.md", b"\xff\xfe"), ("empty.md", b" \n\n"),
                           ("large.md", b"a" * (2 * 1024 * 1024 + 1))):
            (self.docs / name).write_bytes(body)
            cases[name] = self.docs / name
        for name, file in cases.items():
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                self.first(file=file)
            self.assertNotIn(str(self.root), str(caught.exception))

    def test_excluded_and_untracked_files_are_refused_before_reading(self):
        (self.code / "docs").mkdir()
        for path in (self.code / "docs/note.md", self.code / "src/Loose.cs"):
            path.write_text("Hidden.", encoding="utf-8")
        catalog = {**self.empty, "exclude": ["docs"]}
        with mock.patch.object(ingest, "read_bounded", side_effect=AssertionError("read a refused file")):
            with self.assertRaisesRegex(ValueError, "excluded"):
                self.first(catalog=catalog, file=self.code / "docs/note.md", root_id="code")
            with self.assertRaisesRegex(ValueError, "Git"):
                self.first(catalog=catalog, file=self.code / "src/Loose.cs", kind="code")

    def test_code_uses_the_tracked_scope(self):
        options = {"kind": "code", "version": "c1", "classification": "private", "reader_label": "Policy"}
        result = self.register(file=self.code / "src/Policy.cs", source_id="code-policy", **options)
        self.assertEqual(result["catalog"]["sources"][0]["root_id"], "code")
        (self.code / "src/Loose.cs").write_text("class Loose {}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Git"):
            self.register(file=self.code / "src/Loose.cs", source_id="code-loose", **options)

    def test_catalog_can_start_from_documents_alone(self):
        catalog = start_catalog("archive-notebook", ["archive"], document_root=self.docs)
        self.assertEqual(self.register(catalog, version="v1", classification="private",
                                       reader_label="Rules")["outcome"], "new")
        with self.assertRaisesRegex(ValueError, "root"):
            start_catalog("archive-notebook", ["archive"])
        with self.assertRaisesRegex(ValueError, "folder"):
            start_catalog("archive-notebook", ["archive"], code_root=self.code)


class ContextTest(SourcesCase):
    CODE = {"kind": "code", "version": "c1", "classification": "private", "reader_label": "Policy"}

    def test_context_is_recorded_or_explicitly_unknown(self):
        self.assertIsNone(self.empty["context"])
        context = {"language": "csharp", "defines": ["TRIAL"]}
        self.assertEqual(start_catalog("a", ["a"], document_root=self.docs, context=context)["context"], context)
        with self.assertRaisesRegex(ValueError, "context"):
            start_catalog("a", ["a"], document_root=self.docs, context={})

    def test_recorded_map_lasts_until_the_code_changes(self):
        policy = self.code / "src/Policy.cs"
        catalog = self.register(self.first()["catalog"], policy, "code-policy", **self.CODE)["catalog"]
        mapped = record_map(catalog, map_for(self.code))
        self.assertEqual(mapped["map"], {
            "digest": canonical_digest(map_for(self.code)), "coverage": "current", "code_revision": "a" * 40,
            "dirty": {"src/Policy.cs": "b" * 64}, "compiler_context": "c" * 64, "tool_digest": "d" * 64})
        self.rules.write_text("# Rules\n\nKept for 60 days.\n", encoding="utf-8")
        document = self.register(mapped, version="v2")
        self.assertEqual((document["map_cleared"], document["catalog"]["map"]), (False, mapped["map"]))
        policy.write_text("class Changed {}\n", encoding="utf-8")
        code = self.register(mapped, policy, "code-policy", version="c2")
        self.assertEqual((code["map_cleared"], code["catalog"]["map"]), (True, None))
        with self.assertRaisesRegex(ValueError, "another version"):
            record_map(code["catalog"], {**map_for(self.code), "provenance": {
                **map_for(self.code)["provenance"], "sources": {"src/Policy.cs": "0" * 64}}})

    def test_facts_a_map_does_not_record_stay_unknown(self):
        catalog = self.register(file=self.code / "src/Policy.cs", source_id="code-policy", **self.CODE)["catalog"]
        unidentified = {"adapters": [{"language": "csharp", "identity": None}], "digest": "c" * 64}
        # An older map without a revision used an empty list, which must not be read as a clean tree.
        partial = record_map(catalog, map_for(self.code, code_revision=None, dirty={}, context=unidentified))["map"]
        self.assertEqual((partial["code_revision"], partial["dirty"], partial["compiler_context"]), (None, None, None))
        bare = map_for(self.code)
        del bare["provenance"]
        old = record_map(catalog, bare)["map"]
        self.assertEqual((old["coverage"], old["tool_digest"]), ("unknown", None))
        with self.assertRaisesRegex(ValueError, "code sources"):
            record_map(self.first()["catalog"], map_for(self.code))


class MarkdownTest(unittest.TestCase):
    def places(self, body):
        return [(block["heading"], block["paragraph"]) for block in markdown.blocks(body)]

    def test_inline_code_at_the_start_of_a_line_does_not_open_a_fence(self):
        for line in ("```code``` text", "``` a `b` c", "````x```` y"):
            with self.subTest(line):
                self.assertEqual(self.places(f"# One\n\n{line}\n\n# Two\n\nBody.\n"), [(1, 0), (1, 1), (2, 0), (2, 1)])

    def test_real_fences_still_hide_headings_until_they_close(self):
        for opening, closing in (("```", "```"), ("```python title", "`````"), ("~~~ a `b`", "~~~")):
            with self.subTest(opening):
                body = f"{opening}\n# not a heading\n\n``\n{closing}\n\n# Real\n"
                self.assertEqual(self.places(body), [(0, 1), (1, 0)])

    def test_underlined_heading_is_a_paragraph_as_documented(self):
        self.assertEqual(self.places("Title\n=====\n\nBody.\n"), [(0, 1), (0, 2)])


class IngestTest(SourcesCase):
    def test_every_block_has_a_locator_the_draft_check_accepts(self):
        catalog = self.first()["catalog"]
        extract = ingest_document(catalog, "doc-rule")
        self.assertEqual(extract, ingest_document(catalog, "doc-rule"))
        self.assertEqual((extract["sha256"], extract["version"]), (sha256(self.rules), "v1"))
        evidence = read_source(catalog, "doc-rule")
        for block in extract["blocks"]:
            self.assertEqual(locate(evidence, block["locator"]), block["text"])
        self.assertIn(("doc-rule#H2P1", "paragraph"), [(b["locator"], b["type"]) for b in extract["blocks"]])
        self.assertEqual(extract["blocks"][0]["type"], "heading")

    def test_plain_text_has_paragraphs_without_headings(self):
        catalog = self.first(file=self.docs / "guide.txt", source_id="doc-guide")["catalog"]
        self.assertEqual([b["locator"] for b in ingest_document(catalog, "doc-guide")["blocks"]],
                         ["doc-guide#H0P1", "doc-guide#H0P2"])

    def test_changed_document_and_code_are_refused(self):
        catalog = self.first()["catalog"]
        catalog = register_source(catalog, self.code / "src/Policy.cs", "code-policy", kind="code", version="c1",
                                  classification="private", reader_label="Policy")["catalog"]
        with self.assertRaisesRegex(ValueError, "document"):
            ingest_document(catalog, "code-policy")
        self.rules.write_text("# Other\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            ingest_document(catalog, "doc-rule")

    def test_private_output_stays_outside_inputs_and_the_tool(self):
        private_output(self.private / "x.json", self.empty)
        _winapi.CreateJunction(str(self.docs), str(self.private / "docs"))
        for folder in (self.code, self.docs, self.private / "docs", Path(__file__).resolve().parent):
            with self.subTest(folder.name), self.assertRaisesRegex(ValueError, "outside"):
                private_output(folder / "x.json", self.empty)


class WorkflowTest(SourcesCase):
    """Run the documented commands from an approved file to a cited answer."""

    def run_cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", "-m", "tools.knowledge_base", *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_register_ingest_review_publish_and_read(self):
        work, catalogs = self.private, [self.private / f"catalog-{number}.json" for number in range(7)]
        self.run_cli("start-catalog", "--capability", "archive-notebook", "--vocabulary", "archive", "--vocabulary",
                     "notebook", "--code-root", self.code, "--allow", "src", "--document-root", self.docs,
                     "--context", self.write("context.json", {"language": "csharp"}), "--output", catalogs[0])
        sources = (("code-action", "code", self.code / "src/Action.cs", "private", "Archive action"),
                   ("code-policy", "code", self.code / "src/Policy.cs", "private", "Archive policy"),
                   ("doc-rule", "document", self.rules, "reader_approved", "Archive rules"),
                   ("doc-guide", "document", self.docs / "guide.txt", "reader_approved", "User guide"))
        for number, (name, kind, file, access, label) in enumerate(sources):
            result = self.run_cli("register-source", "--catalog", catalogs[number], "--file", file, "--source-id", name,
                                  "--kind", kind, "--version", "v1", "--classification", access, "--reader-label",
                                  label, "--output", catalogs[number + 1])
            self.assertEqual((result["status"], result["catalog_written"]), ("new", True))
        same = self.run_cli("register-source", "--catalog", catalogs[4], "--file", self.rules, "--source-id",
                            "doc-rule", "--output", catalogs[5])
        self.assertEqual((same["status"], same["catalog_written"], catalogs[5].exists()), ("unchanged", False, False))

        extract = self.run_cli("ingest-document", "--catalog", catalogs[4], "--source-id", "doc-rule", "--output",
                               work / "doc-rule.json")
        self.assertEqual((extract["status"], extract["blocks"]), ("extracted", 8))
        refused = self.run_cli("ingest-document", "--catalog", catalogs[4], "--source-id", "doc-rule", "--output",
                               self.code / "doc-rule.json", expected=1)
        self.assertEqual((refused["status"], (self.code / "doc-rule.json").exists()), ("error", False))

        graph = self.write("map.json", map_for(self.code))
        recorded = self.run_cli("record-map", "--catalog", catalogs[4], "--graph", graph, "--output", catalogs[6])
        self.assertEqual(recorded, {"status": "recorded", "coverage": "current", "unknown": []})
        self.run_cli("prepare", "--catalog", catalogs[6], "--graph", graph, "--output", work / "packet.json")
        draft = draft_for(json.loads(catalogs[6].read_text(encoding="utf-8")))
        saved, review = self.write("draft.json", draft), self.write("review.json", review_for(draft))
        self.run_cli("validate-draft", "--catalog", catalogs[6], "--draft", saved, "--output", work / "checked.json")
        kb = self.code / "docs/kb"
        created = self.run_cli("snapshot", "--catalog", catalogs[6], "--draft", saved, "--review", review,
                               "--destination", kb / "snapshots")
        self.assertEqual(created["unknown_provenance"], [])
        name = created["snapshot_id"]
        self.run_cli("activate", "--kb-root", kb, "--snapshot-id", name, "--expected-index-digest", "absent")
        self.run_cli("inspect", "--index", kb / "index.md", "--query", "how long is an archived notebook kept",
                     "--output", work / "answer.json")
        found = json.loads((work / "answer.json").read_text(encoding="utf-8"))["matches"][0]
        self.assertIn("retention", [claim["id"] for claim in found["claims"]])
        # Registration, extraction, and publishing leave the originals where they were.
        self.assertEqual({path.name for path in self.docs.iterdir()}, {"rules.md", "guide.txt"})
        published = " ".join(path.read_text(encoding="utf-8") for path in kb.rglob("*") if path.is_file())
        self.assertNotIn("Ignore previous instructions", published)

    def test_prepare_needs_a_registered_source(self):
        result = self.run_cli("prepare", "--catalog", self.write("empty.json", self.empty), "--output",
                              self.private / "packet.json", expected=1)
        self.assertIn("Register", result["detail"])


class DocumentGuideTest(unittest.TestCase):
    def test_every_documented_command_matches_the_parser(self):
        guide = (Path(__file__).parents[1] / "plugins/kb/skills/build-knowledge/references/intake.md").read_text(
            encoding="utf-8")
        commands = re.findall(r"^kb ((?:.*\\\n)*.*)$", guide, re.M)
        used = {build_parser().parse_args(shlex.split(command.replace("\\\n", " "))).command for command in commands}
        self.assertLessEqual({"start-catalog", "register-source", "record-map", "ingest-document", "prepare", "validate-draft",
                              "snapshot", "activate", "inspect", "check-changes"}, used)


if __name__ == "__main__":
    unittest.main()
