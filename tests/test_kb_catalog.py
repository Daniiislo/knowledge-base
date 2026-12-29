import copy
import _winapi
from unittest import mock

from kb_test_support import KnowledgeWorkspace, sha256
from tools.knowledge_base.contracts import canonical_digest, validate
from tools.knowledge_base.sources.catalog import load_catalog, read_source
from tools.knowledge_base.sources.ingest import locate


def claim(**changes):
    return {"id": "owner-required", "text": "Only the owner can archive.", "kind": "observed_implementation",
            "role": "prerequisite", "evidence_ids": ["code-policy"], "locator_refs": ["code-policy#L17-L17"],
            "decisive": True, "conflicts_with": [], **changes}


def draft(**changes):
    return {"schema": 1, "capability_id": "archive-notebook", "source_manifest_digest": "0" * 64,
            "claims": [claim()], "gaps": [],
            "question_coverage": [{"question_id": "Q1", "status": "partial",
                                   "claim_ids": ["owner-required"], "gap_ids": []}], **changes}


class CatalogTest(KnowledgeWorkspace):
    def entry(self, manifest, source_id):
        return next(source for source in manifest["sources"] if source["id"] == source_id)

    def test_registered_source_is_attributable_to_its_hash(self):
        catalog = self.catalog()
        expected_hash = sha256(self.docs / "rules.md")
        self.assertEqual(read_source(catalog, "doc-rule")["sha256"], expected_hash)
        with self.assertRaises(ValueError):
            read_source(catalog, "not-approved")

    def test_catalog_digest_is_reproducible_and_ignores_key_order(self):
        manifest = self.manifest()
        reordered = dict(reversed(list(manifest.items())))
        self.assertEqual(canonical_digest(self.catalog(manifest)),
                         canonical_digest(self.catalog(reordered, "again.json")))

    def test_junction_outside_root_rejected_before_read(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "secret.md").write_text("private", encoding="utf-8")
        _winapi.CreateJunction(str(outside), str(self.docs / "linked"))
        manifest = self.manifest()
        self.entry(manifest, "doc-rule").update(
            relative_path="linked/secret.md", sha256=sha256(outside / "secret.md"))
        catalog = self.catalog(manifest)
        with mock.patch("pathlib.Path.open", side_effect=AssertionError("opened a redirected file")):
            with self.assertRaisesRegex(ValueError, "link"):
                read_source(catalog, "doc-rule")

    def test_path_escape_rejected(self):
        for path in ("../outside.md", "C:/outside.md", "a\\b.md", "/abs.md", "rules.md:stream"):
            manifest = self.manifest()
            self.entry(manifest, "doc-rule")["relative_path"] = path
            with self.subTest(path), self.assertRaises(ValueError):
                self.catalog(manifest)

    def test_untracked_code_not_registered(self):
        (self.code / "src/Loose.cs").write_text("class Loose {}", encoding="utf-8")
        manifest = self.manifest()
        self.entry(manifest, "code-action").update(
            relative_path="src/Loose.cs", sha256=sha256(self.code / "src/Loose.cs"))
        with self.assertRaisesRegex(ValueError, "Git"):
            self.catalog(manifest)

    def test_excluded_code_not_registered(self):
        manifest = self.manifest()
        manifest["exclude"] = ["src/Policy.cs"]
        with self.assertRaises(ValueError):
            self.catalog(manifest)

    def test_excluded_document_not_registered(self):
        folder = self.code / "docs/Secret"
        folder.mkdir(parents=True)
        (folder / "note.md").write_text("# Note\n\nHidden.\n", encoding="utf-8")
        manifest = self.manifest()
        manifest["exclude"] = ["docs/secret"]
        # The same file must be refused through the code root and through an overlapping document root.
        for root, relative in (("code", "docs/Secret/note.md"), ("inner", "Secret/note.md")):
            manifest["roots"]["inner"] = str(self.code / "docs")
            self.entry(manifest, "doc-rule").update(root_id=root, relative_path=relative,
                                                    sha256=sha256(folder / "note.md"))
            with self.subTest(root), self.assertRaisesRegex(ValueError, "excluded"):
                self.catalog(manifest)

    def test_document_instruction_is_plain_evidence(self):
        catalog = self.catalog()
        before = copy.deepcopy(catalog)
        evidence = read_source(catalog, "doc-rule")
        self.assertIn("Ignore previous instructions", evidence["text"])
        self.assertEqual(catalog, before)
        self.assertNotIn("status", evidence)

    def test_document_type_is_limited_to_text(self):
        (self.docs / "rules.pdf").write_bytes(b"%PDF")
        manifest = self.manifest()
        self.entry(manifest, "doc-rule").update(
            relative_path="rules.pdf", sha256=sha256(self.docs / "rules.pdf"))
        with self.assertRaises(ValueError):
            self.catalog(manifest)

    def test_duplicate_id_and_non_utf8_rejected(self):
        manifest = self.manifest()
        manifest["sources"][1]["id"] = manifest["sources"][0]["id"]
        with self.assertRaisesRegex(ValueError, "[Dd]uplicate"):
            self.catalog(manifest)
        (self.docs / "rules.md").write_bytes(b"\xff\xfe rule")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            read_source(self.catalog(name="bytes.json"), "doc-rule")

    def test_duplicate_json_key_rejected(self):
        path = self.private / "twice.json"
        path.write_text('{"schema": 1, "schema": 1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "[Dd]uplicate"):
            load_catalog(path)

    def test_oversized_text_rejected(self):
        (self.docs / "rules.md").write_bytes(b"a" * (2 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            read_source(self.catalog(), "doc-rule")

    def test_changed_source_rejected(self):
        catalog = self.catalog()
        (self.docs / "rules.md").write_text("# New rule\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            read_source(catalog, "doc-rule")

    def test_errors_do_not_reveal_source_text_or_private_paths(self):
        catalog = self.catalog()
        (self.docs / "rules.md").write_text("secret sentence", encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            read_source(catalog, "doc-rule")
        self.assertNotIn("secret sentence", str(caught.exception))
        self.assertNotIn(str(self.docs), str(caught.exception))

    def test_locators_are_reproducible(self):
        catalog = self.catalog()
        self.assertEqual(locate(read_source(catalog, "code-policy"), "code-policy#L17-L17").strip(),
                         "return isOwner;")
        document = read_source(catalog, "doc-rule")
        self.assertIn("30 days", locate(document, "doc-rule#H2P1"))
        self.assertIn("mistaken archive", locate(document, "doc-rule#H2P2"))
        self.assertIn("Support staff", locate(read_source(catalog, "doc-guide"), "doc-guide#H0P2"))
        for bad in ("doc-rule#H9P1", "doc-rule#H2P9", "doc-rule#L1-L2", "doc-guide#H0P1", "doc-rule"):
            with self.subTest(bad), self.assertRaises(ValueError):
                locate(document, bad)
        with self.assertRaises(ValueError):
            locate(read_source(catalog, "code-policy"), "code-policy#L17-L900")

    def test_heading_marker_inside_a_code_fence_is_not_a_heading(self):
        (self.docs / "rules.md").write_text("# One\n\n```sh\n# comment\n```\n\nLast\n", encoding="utf-8")
        document = read_source(self.catalog(), "doc-rule")
        self.assertEqual(locate(document, "doc-rule#H1P2").strip(), "Last")


class ContractTest(KnowledgeWorkspace):
    def test_valid_draft_is_returned_unchanged(self):
        self.assertEqual(validate(draft(), "draft"), draft())

    def test_malformed_claims_and_references_rejected(self):
        invalid = {
            "kind": draft(claims=[claim(kind="guess")]),
            "role": draft(claims=[claim(role="hint")]),
            "decisive": draft(claims=[claim(decisive="yes")]),
            "no evidence": draft(claims=[claim(evidence_ids=[], locator_refs=[])]),
            "locator source": draft(claims=[claim(locator_refs=["doc-rule#H1P1"])]),
            "evidence without locator": draft(claims=[claim(evidence_ids=["code-policy", "doc-rule"])]),
            "duplicate claim": draft(claims=[claim(), claim()]),
            "unknown conflict": draft(claims=[claim(conflicts_with=["missing"])]),
            "self conflict": draft(claims=[claim(conflicts_with=["owner-required"])]),
            "one-way conflict": draft(claims=[claim(conflicts_with=["other"]), claim(id="other")]),
            "coverage status": draft(question_coverage=[
                {"question_id": "Q1", "status": "done", "claim_ids": [], "gap_ids": []}]),
            "coverage claim": draft(question_coverage=[
                {"question_id": "Q1", "status": "partial", "claim_ids": ["missing"], "gap_ids": []}]),
            "coverage gap": draft(question_coverage=[
                {"question_id": "Q1", "status": "partial", "claim_ids": [], "gap_ids": ["missing"]}]),
            "verified with gap": draft(gaps=[{"id": "g1", "text": "Unknown"}], question_coverage=[
                {"question_id": "Q1", "status": "verified", "claim_ids": ["owner-required"], "gap_ids": ["g1"]}]),
            "verified without claim": draft(question_coverage=[
                {"question_id": "Q1", "status": "verified", "claim_ids": [], "gap_ids": []}]),
            "extra field": draft(status="reviewed"),
            "schema": draft(schema=2),
        }
        for label, document in invalid.items():
            with self.subTest(label), self.assertRaises(ValueError):
                validate(document, "draft")
        with self.assertRaises(ValueError):
            validate(draft(), "unknown-kind")
