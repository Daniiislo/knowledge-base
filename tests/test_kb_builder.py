import json
from pathlib import Path
import subprocess
import sys
import unittest

from kb_test_support import CAPABILITY, KnowledgeWorkspace, draft_for, investigation_for
from roslyn_test_support import has_roslyn, roslyn_adapters
from tools.knowledge_base.build.drafts import prepare_draft, validate_draft
from tools.knowledge_base.contracts import (
    CLAIM_KINDS, CLAIM_ROLES, CLASSIFICATIONS, COVERAGE, SOURCE_KINDS, canonical_digest, validate,
)
from tools.knowledge_base.sources.maps import record_map


class BuilderTest(KnowledgeWorkspace):
    def codes(self, draft, catalog):
        return {(entry["code"], entry.get("claim_id")) for entry in validate_draft(draft, catalog)["findings"]}

    def claim_of(self, draft, name):
        return next(entry for entry in draft["claims"] if entry["id"] == name)

    def test_code_document_and_combined_claims_await_review(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        result = validate_draft(draft, catalog)
        self.assertEqual((result["findings"], result["status"], result["eligible_for_review"]),
                         ([], "awaiting_review", True))
        self.assertEqual(result["draft_digest"], canonical_digest(draft))
        self.assertNotIn("reviewed", json.dumps(result))

    def test_validation_records_claim_dependencies(self):
        catalog = self.catalog()
        dependencies = validate(validate_draft(draft_for(catalog), catalog)["dependencies"], "dependencies")
        self.assertEqual(dependencies["claims"]["no-delegation"], ["code-action", "doc-guide"])
        self.assertEqual(dependencies["source_manifest_digest"], canonical_digest(catalog))

    def test_evidence_that_no_claim_uses_is_listed_without_its_text(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        result = validate_draft(draft, catalog)
        # One citation does not settle a whole document, so its other paragraphs stay on the list.
        self.assertEqual(result["uncited_evidence"], {
            "documents": ["doc-rule#H1P1", "doc-rule#H3P2", "doc-guide#H0P1"], "sources": []})
        self.assertTrue(result["eligible_for_review"])
        self.assertNotIn("Support staff", json.dumps(result))

        draft["claims"] = [entry for entry in draft["claims"] if entry["id"] not in ("no-delegation", "retention")]
        listed = validate_draft(draft, catalog)["uncited_evidence"]
        self.assertEqual(listed["sources"], ["code-action"])
        self.assertLessEqual({"doc-rule#H2P1", "doc-guide#H0P2"}, set(listed["documents"]))

    def test_unregistered_source_and_missing_locator_block_review(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        self.claim_of(draft, "retention").update(evidence_ids=["doc-secret"], locator_refs=["doc-secret#H1P1"])
        self.claim_of(draft, "owner-required")["locator_refs"] = ["code-policy#L900-L901"]
        self.assertEqual(self.codes(draft, catalog),
                         {("unknown_source", "retention"), ("stale_locator", "owner-required")})
        self.assertFalse(validate_draft(draft, catalog)["eligible_for_review"])

    def test_claim_kind_needs_matching_evidence(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        self.claim_of(draft, "owner-required")["kind"] = "confirmed_rationale"
        self.claim_of(draft, "retention")["kind"] = "observed_implementation"
        self.assertEqual(self.codes(draft, catalog),
                         {("unsupported_rationale", "owner-required"), ("unsupported_implementation", "retention")})

    def test_verified_coverage_cannot_hide_a_conflict(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        draft["question_coverage"][0]["claim_ids"].append("comments-block")
        self.assertEqual(self.codes(draft, catalog), {("hidden_conflict", "comments-block")})

    def test_gaps_and_coverage_cannot_disappear(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        draft["question_coverage"][2]["gap_ids"] = []
        self.assertEqual(self.codes(draft, catalog), {("unlinked_gap", None)})
        empty = {**draft_for(catalog), "question_coverage": [], "gaps": []}
        self.assertEqual(self.codes(empty, catalog), {("no_coverage", None)})
        empty.update(claims=[])
        self.assertEqual(self.codes(empty, catalog), {("no_coverage", None), ("no_claims", None)})

    def test_missing_fields_are_named(self):
        draft = draft_for(self.catalog())
        del draft["claims"][0]["role"], draft["claims"][0]["decisive"]
        with self.assertRaisesRegex(ValueError, "missing decisive, role"):
            validate(draft, "draft")

    def test_changed_document_needs_a_new_version_and_review(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        (self.docs / "rules.md").write_text("# New\n\nKept for 60 days.\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            validate_draft(draft, catalog)
        revised = self.catalog(name="revised.json")
        self.assertIn(("stale_manifest", None), self.codes(draft, revised))

    def test_same_document_cannot_be_registered_twice(self):
        (self.docs / "copy.md").write_bytes((self.docs / "rules.md").read_bytes())
        manifest = self.manifest()
        manifest["sources"].append({**manifest["sources"][2], "id": "doc-copy", "relative_path": "copy.md"})
        with self.assertRaisesRegex(ValueError, "[Dd]uplicate"):
            self.catalog(manifest)

    def test_packet_never_marks_its_own_coverage(self):
        packet = prepare_draft(self.catalog(), None, CAPABILITY)
        self.assertEqual(packet, prepare_draft(self.catalog(name="again.json"), None, CAPABILITY))
        self.assertEqual((packet["draft_template"]["claims"], packet["draft_template"]["question_coverage"]), ([], []))
        self.assertIn("map_absent", {gap["code"] for gap in packet["gaps"]})
        self.assertNotIn("verified", json.dumps(packet))
        with self.assertRaises(ValueError):
            prepare_draft(self.catalog(name="third.json"), None, "another-capability")

    def test_prepare_draft_overview_preserves_templates_and_full_compatibility(self):
        catalog = self.catalog()
        full = prepare_draft(catalog, None, CAPABILITY)
        self.assertEqual(full, prepare_draft(catalog, None, CAPABILITY, view="full"))
        overview = prepare_draft(catalog, None, CAPABILITY, view="overview")
        self.assertEqual(overview["view"], "overview")
        self.assertTrue(overview["navigation_only"])
        self.assertTrue(overview["evidence_omitted"])
        self.assertEqual(overview["omitted_evidence_count"], len(full["evidence"]))
        self.assertNotIn("evidence", overview)
        self.assertNotIn("sources", overview)
        for key in ("source_manifest_digest", "map", "gaps", "truncated",
                    "investigation_inventory", "draft_template", "investigation_template"):
            self.assertEqual(overview[key], full[key], key)
        self.assertNotIn("verified", json.dumps(overview))

    def test_claim_missing_conflicts_with_remains_rejected(self):
        from tools.knowledge_base.build.drafts import split_builder_envelope

        catalog = self.catalog()
        draft = draft_for(catalog)
        non_conflicting = self.claim_of(draft, "owner-required")
        self.assertEqual(non_conflicting["conflicts_with"], [])
        del non_conflicting["conflicts_with"]
        with self.assertRaisesRegex(ValueError, "missing conflicts_with"):
            validate(draft, "draft")
        envelope = {"schema": 1, "draft": draft,
                    "investigation": {**investigation_for(draft_for(catalog), catalog),
                                      "draft_digest": "pending_envelope_binding"}}
        with self.assertRaisesRegex(ValueError, "missing conflicts_with"):
            split_builder_envelope(envelope)

    def test_prepare_draft_includes_investigation_template_for_all_sources_and_dimensions(self):
        catalog = self.catalog()
        packet = prepare_draft(catalog, None, CAPABILITY)
        template = packet["investigation_template"]
        self.assertEqual(template["schema"], 1)
        self.assertEqual(template["source_manifest_digest"], canonical_digest(catalog))
        # Compact template pre-lists first-class documents individually and provides excluded_groups for bulk non-docs.
        self.assertEqual([row["source_id"] for row in template["sources"]], ["doc-rule", "doc-guide"])
        self.assertEqual(template["excluded_groups"], [])
        from tools.knowledge_base.contracts import INVESTIGATION_DIMENSIONS
        self.assertEqual([row["dimension"] for row in template["dimensions"]], list(INVESTIGATION_DIMENSIONS))
        self.assertFalse(template["omissions_audit"]["performed"])

    def test_compact_excluded_groups_and_builder_envelope_binding(self):
        from tools.knowledge_base.build.drafts import split_builder_envelope

        catalog = self.catalog()
        draft = draft_for(catalog)
        # Keep only claims citing code-policy and both documents so code-action can be bulk-excluded cleanly.
        trimmed = {
            **draft,
            "claims": [c for c in draft["claims"] if c["id"] != "no-delegation"],
        }
        inv = investigation_for(trimmed, catalog)
        inv["sources"] = [row for row in inv["sources"] if row["source_id"] != "code-action"]
        inv["excluded_groups"] = [{"source_ids": ["code-action"], "reason": "No additional rule needed."}]
        res = validate_draft(trimmed, catalog, investigation=inv)
        self.assertTrue(res["eligible_for_review"], res["findings"])
        self.assertEqual(res["investigation_summary"]["by_disposition"]["excluded"], 1)
        self.assertEqual(res["investigation_summary"]["excluded_groups_count"], 1)

        # Documents cannot be bulk-excluded via excluded_groups either.
        doc_grouped = {
            **inv,
            "sources": [row for row in inv["sources"] if row["source_id"] != "doc-guide"],
            "excluded_groups": [{"source_ids": ["code-action", "doc-guide"], "reason": "Bulk skip."}],
        }
        res_doc = validate_draft(trimmed, catalog, investigation=doc_grouped)
        self.assertIn(("document_not_inspected", "doc-guide"),
                      {(f["code"], f.get("source_id")) for f in res_doc["findings"]})

        # Single-response immutable builder_envelope deterministically binds pending_envelope_binding without altering draft.
        envelope = {"schema": 1, "draft": trimmed, "investigation": {**inv, "draft_digest": "pending_envelope_binding"}}
        out_draft, out_inv = split_builder_envelope(envelope)
        self.assertEqual(out_draft, trimmed)
        self.assertEqual(out_inv["draft_digest"], canonical_digest(trimmed))
        self.assertTrue(validate_draft(out_draft, catalog, investigation=out_inv)["eligible_for_review"])
        # Standalone investigation refuses the envelope sentinel.
        with self.assertRaisesRegex(ValueError, "draft digest"):
            validate(envelope["investigation"], "investigation")

    def test_valid_investigation_passes_without_granting_semantic_completeness(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        investigation = investigation_for(draft, catalog)
        result = validate_draft(draft, catalog, investigation=investigation)
        self.assertEqual((result["findings"], result["status"], result["eligible_for_review"]),
                         ([], "awaiting_review", True))
        summary = result["investigation_summary"]
        self.assertEqual(summary["sources_total"], 4)
        self.assertEqual(summary["by_disposition"]["cited"], 4)
        self.assertFalse(summary["proves_semantic_completeness"])
        self.assertTrue(summary["omissions_audit_performed"])
        # Coverage statuses stay exactly as drafted; investigation never upgrades partial to verified.
        self.assertEqual([q["status"] for q in draft["question_coverage"]], ["verified", "partial", "not_covered"])

    def test_missing_or_unregistered_source_and_stale_hashes_fail_investigation_validation(self):
        catalog = self.catalog()
        draft = draft_for(catalog)

        omitted = investigation_for(draft, catalog)
        omitted["sources"] = omitted["sources"][:-1]
        res = validate_draft(draft, catalog, investigation=omitted)
        self.assertFalse(res["eligible_for_review"])
        self.assertIn(("missing_source_disposition", "doc-guide"),
                      {(f["code"], f.get("source_id")) for f in res["findings"]})

        extra = investigation_for(draft, catalog)
        extra["sources"].append({
            "source_id": "support-only-helper", "sha256": "0" * 64, "disposition": "excluded",
            "claim_ids": [], "gap_ids": [], "inspected_locators": [], "reason": "Support source.",
        })
        res = validate_draft(draft, catalog, investigation=extra)
        self.assertIn(("unknown_investigation_source", "support-only-helper"),
                      {(f["code"], f.get("source_id")) for f in res["findings"]})

        stale_hash = investigation_for(draft, catalog)
        stale_hash["sources"][0]["sha256"] = "0" * 64
        res = validate_draft(draft, catalog, investigation=stale_hash)
        self.assertIn(("stale_source_hash", "code-action"),
                      {(f["code"], f.get("source_id")) for f in res["findings"]})

        wrong_draft = investigation_for(draft, catalog, draft_digest="1" * 64)
        res = validate_draft(draft, catalog, investigation=wrong_draft)
        self.assertIn("investigation_draft_mismatch", {f["code"] for f in res["findings"]})

    def test_cited_mismatch_invalid_locator_and_excluded_document_fail_investigation_validation(self):
        catalog = self.catalog()
        draft = draft_for(catalog)

        bad_cited = investigation_for(draft, catalog)
        bad_cited["sources"][0].update(disposition="excluded", claim_ids=[], reason="Skipped.")
        res = validate_draft(draft, catalog, investigation=bad_cited)
        self.assertIn(("cited_source_mismatch", "code-action"),
                      {(f["code"], f.get("source_id")) for f in res["findings"]})

        # Uncited approved document cannot be silently excluded without inspection or gap.
        code_only_draft = {
            **draft,
            "claims": [c for c in draft["claims"] if c["id"] == "owner-required"],
            "question_coverage": [
                {"question_id": "Q1", "status": "partial", "claim_ids": ["owner-required"], "gap_ids": ["intent"]},
            ],
            "gaps": [draft["gaps"][0]],
        }
        excluded_doc = investigation_for(code_only_draft, catalog)
        for row in excluded_doc["sources"]:
            if row["source_id"] == "doc-rule":
                row.update(disposition="excluded", inspected_locators=[], reason="Not read.")
        res = validate_draft(code_only_draft, catalog, investigation=excluded_doc)
        self.assertIn(("document_not_inspected", "doc-rule"),
                      {(f["code"], f.get("source_id")) for f in res["findings"]})

        # Bad inspected locator fails locate check.
        bad_loc = investigation_for(code_only_draft, catalog)
        for row in bad_loc["sources"]:
            if row["source_id"] == "code-action":
                row["inspected_locators"] = ["code-action#L999-L999"]
        res = validate_draft(code_only_draft, catalog, investigation=bad_loc)
        self.assertIn(("stale_investigation_locator", "code-action"),
                      {(f["code"], f.get("source_id")) for f in res["findings"]})

        # Document dimension cannot be not_applicable when approved documents exist.
        bad_dim = investigation_for(draft, catalog)
        for row in bad_dim["dimensions"]:
            if row["dimension"] == "document_policy_rationale":
                row.update(status="not_applicable", claim_ids=[], inspected_locators=[], reason="Ignored.")
        res = validate_draft(draft, catalog, investigation=bad_dim)
        self.assertIn("document_dimension_contradiction", {f["code"] for f in res["findings"]})

    def test_incomplete_omissions_audit_fails_investigation_validation(self):
        catalog = self.catalog()
        draft = draft_for(catalog)

        not_done = investigation_for(draft, catalog)
        not_done["omissions_audit"]["performed"] = False
        res = validate_draft(draft, catalog, investigation=not_done)
        self.assertIn("omissions_audit_incomplete", {f["code"] for f in res["findings"]})

        dropped_gap = investigation_for(draft, catalog)
        dropped_gap["omissions_audit"]["open_gap_ids"] = ["intent"]
        res = validate_draft(draft, catalog, investigation=dropped_gap)
        self.assertIn("omissions_audit_incomplete", {f["code"] for f in res["findings"]})

        unchecked_docs = investigation_for(draft, catalog)
        unchecked_docs["omissions_audit"]["checked_all_documents"] = False
        res = validate_draft(draft, catalog, investigation=unchecked_docs)
        self.assertIn("omissions_audit_incomplete", {f["code"] for f in res["findings"]})

    def test_unmapped_source_audit_cannot_be_skipped_when_no_map_is_recorded(self):
        catalog = self.catalog()
        self.assertIsNone(catalog["map"])
        draft = draft_for(catalog)
        investigation = investigation_for(draft, catalog)
        investigation["omissions_audit"]["checked_unmapped_sources"] = False
        result = validate_draft(draft, catalog, investigation=investigation)
        self.assertFalse(result["eligible_for_review"])
        self.assertIn("omissions_audit_incomplete", {row["code"] for row in result["findings"]})

    @unittest.skipUnless(has_roslyn(), "Supply the approved Roslyn runtime")
    def test_real_map_connects_the_action_to_the_policy_rule(self):
        from tools.source_map.pipeline.build import build_graph

        graph = build_graph(self.code, allow=("src",), batch_adapters=roslyn_adapters())
        catalog = record_map(self.catalog(), graph)
        packet = prepare_draft(catalog, graph, CAPABILITY)
        calls = {(i["locator"], i["target"]) for i in packet["evidence"] if i.get("relation") == "calls"}
        self.assertIn(("code-action#L12-L12", "CanArchive"), calls)
        self.assertEqual(packet["map"]["freshness"], "current")
        # The compiler names itself. The fixture repository has no commit, so its revision stays unknown.
        self.assertEqual({key for key, value in catalog["map"].items() if value is None}, {"code_revision", "dirty"})


class BuilderCliTest(KnowledgeWorkspace):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "tools.knowledge_base", *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8")

    def test_unpack_builder_preserves_raw_response_and_materializes_review_inputs(self):
        import hashlib

        catalog = self.catalog()
        draft = draft_for(catalog)
        envelope = {"schema": 1, "draft": draft,
                    "investigation": {**investigation_for(draft, catalog),
                                      "draft_digest": "pending_envelope_binding"}}
        response = self.write("response.json", envelope)
        original = response.read_bytes()
        destination = self.private / "handoff"
        result = self.run_cli("unpack-builder", "--catalog", self.private / "catalog.json",
                              "--envelope", response, "--destination", destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((destination / "response.json").read_bytes(), original)
        self.assertEqual(json.loads((destination / "draft.json").read_text()), draft)
        ledger = json.loads((destination / "investigation.json").read_text())
        self.assertEqual(ledger["draft_digest"], canonical_digest(draft))
        binding = json.loads((destination / "response-binding.json").read_text())
        self.assertEqual(binding["raw_response_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(binding["draft_digest"], canonical_digest(draft))
        self.assertFalse(binding["repairs_applied"])
        checked = self.run_cli("validate-draft", "--catalog", self.private / "catalog.json",
                               "--draft", destination / "draft.json", "--investigation",
                               destination / "investigation.json", "--output", self.private / "checked.json")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        again = self.run_cli("unpack-builder", "--catalog", self.private / "catalog.json",
                             "--envelope", response, "--destination", destination)
        self.assertEqual(again.returncode, 1)
        self.assertEqual(response.read_bytes(), original)

    def test_unpack_builder_refuses_wrong_digest_and_source_directory_outputs(self):
        catalog = self.catalog()
        draft = draft_for(catalog)
        wrong = investigation_for(draft, catalog)
        wrong["draft_digest"] = "0" * 64
        response = self.write("wrong-response.json", {"schema": 1, "draft": draft, "investigation": wrong})
        destination = self.private / "rejected-handoff"
        result = self.run_cli("unpack-builder", "--catalog", self.private / "catalog.json",
                              "--envelope", response, "--destination", destination)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(destination.exists())
        wrong["draft_digest"] = canonical_digest(draft)
        response = self.write("valid-response.json", {"schema": 1, "draft": draft, "investigation": wrong})
        unsafe = self.docs / "private-handoff"
        refused = self.run_cli("unpack-builder", "--catalog", self.private / "catalog.json",
                               "--envelope", response, "--destination", unsafe)
        self.assertEqual(refused.returncode, 1)
        self.assertFalse(unsafe.exists())

    def test_prepare_and_validate_write_new_files_only(self):
        manifest = self.write("catalog.json", self.manifest())
        packet = self.private / "packet.json"
        first = self.run_cli("prepare", "--catalog", manifest, "--output", packet)
        self.assertEqual((first.returncode, json.loads(first.stdout)["status"]), (0, "prepared"), first.stderr)
        original = packet.read_bytes()
        again = self.run_cli("prepare", "--catalog", manifest, "--output", packet)
        self.assertEqual((again.returncode, packet.read_bytes()), (1, original))

        draft = self.write("draft.json", draft_for(self.catalog()))
        result = self.run_cli("validate-draft", "--catalog", manifest, "--draft", draft,
                              "--output", self.private / "validation.json")
        self.assertEqual((result.returncode, json.loads(result.stdout)["status"]), (0, "awaiting_review"))

    def test_prepare_cli_view_overview_writes_compact_navigation_packet_and_preserves_full(self):
        manifest = self.write("catalog.json", self.manifest())
        full_default = self.private / "packet-default.json"
        full_explicit = self.private / "packet-full.json"
        overview_path = self.private / "packet-overview.json"

        res_default = self.run_cli("prepare", "--catalog", manifest, "--output", full_default)
        res_full = self.run_cli("prepare", "--catalog", manifest, "--view", "full", "--output", full_explicit)
        res_overview = self.run_cli("prepare", "--catalog", manifest, "--view", "overview", "--output", overview_path)

        self.assertEqual((res_default.returncode, res_full.returncode, res_overview.returncode), (0, 0, 0),
                         res_default.stderr + res_full.stderr + res_overview.stderr)
        self.assertEqual(full_default.read_bytes(), full_explicit.read_bytes())
        self.assertEqual(res_default.stdout, res_full.stdout)

        full_obj = json.loads(full_default.read_text(encoding="utf-8"))
        overview_text = overview_path.read_text(encoding="utf-8")
        overview_obj = json.loads(overview_text)
        overview_stdout = json.loads(res_overview.stdout)

        self.assertEqual(overview_stdout, {
            "status": "prepared", "view": "overview", "evidence": 0,
            "omitted_evidence": len(full_obj["evidence"]), "gaps": len(full_obj["gaps"]),
        })
        self.assertNotIn("evidence", overview_obj)
        self.assertNotIn("sources", overview_obj)
        self.assertEqual(overview_obj["omitted_evidence_count"], len(full_obj["evidence"]))
        for key in ("source_manifest_digest", "map", "gaps", "truncated",
                    "investigation_inventory", "draft_template", "investigation_template"):
            self.assertEqual(overview_obj[key], full_obj[key], key)

        full_text = full_default.read_text(encoding="utf-8")
        self.assertLess(len(overview_text.encode("utf-8")), len(full_text.encode("utf-8")))
        self.assertLess(len(overview_text.splitlines()), len(full_text.splitlines()))
        # Compact one-entry-per-line JSON stays readable by line-bounded tools rather than one giant line.
        self.assertGreater(len(overview_text.splitlines()), 5)

        # Exclusive creation still prevents silent overwrite on rerun.
        original = overview_path.read_bytes()
        again = self.run_cli("prepare", "--catalog", manifest, "--view", "overview", "--output", overview_path)
        self.assertEqual((again.returncode, overview_path.read_bytes()), (1, original))

    def test_validate_draft_cli_with_investigation_enforces_source_dispositions(self):
        catalog = self.catalog()
        manifest = self.private / "catalog.json"
        draft_obj = draft_for(catalog)
        draft = self.write("draft.json", draft_obj)
        inv_ok = self.write("investigation-ok.json", investigation_for(draft_obj, catalog))
        out_ok = self.private / "validation-ok.json"
        res_ok = self.run_cli("validate-draft", "--catalog", manifest, "--draft", draft,
                              "--investigation", inv_ok, "--output", out_ok)
        self.assertEqual((res_ok.returncode, json.loads(res_ok.stdout)["status"],
                          json.loads(res_ok.stdout)["investigation_checked"]), (0, "awaiting_review", True), res_ok.stderr)
        self.assertFalse(json.loads(out_ok.read_text(encoding="utf-8"))["investigation_summary"]["proves_semantic_completeness"])

        # Omitting --investigation remains compatible but explicitly discloses investigation_checked=False.
        out_plain = self.private / "validation-plain.json"
        res_plain = self.run_cli("validate-draft", "--catalog", manifest, "--draft", draft, "--output", out_plain)
        self.assertEqual((res_plain.returncode, json.loads(res_plain.stdout)["investigation_checked"]), (0, False))
        self.assertEqual(json.loads(out_plain.read_text(encoding="utf-8"))["investigation_status"], "not_provided")

        # Single-response immutable --envelope path works cleanly without altering draft bytes.
        env_obj = {
            "schema": 1, "draft": draft_obj,
            "investigation": {**investigation_for(draft_obj, catalog), "draft_digest": "pending_envelope_binding"},
        }
        env_path = self.write("envelope.json", env_obj)
        out_env = self.private / "validation-env.json"
        res_env = self.run_cli("validate-draft", "--catalog", manifest, "--envelope", env_path, "--output", out_env)
        self.assertEqual((res_env.returncode, json.loads(res_env.stdout)["investigation_checked"]), (0, True), res_env.stderr)

        bad = investigation_for(draft_obj, catalog)
        bad["sources"] = bad["sources"][:-1]
        inv_bad = self.write("investigation-bad.json", bad)
        out_bad = self.private / "validation-bad.json"
        res_bad = self.run_cli("validate-draft", "--catalog", manifest, "--draft", draft,
                               "--investigation", inv_bad, "--output", out_bad)
        self.assertEqual(res_bad.returncode, 1)
        self.assertEqual(json.loads(out_bad.read_text(encoding="utf-8"))["findings"][0]["code"],
                         "missing_source_disposition")

    def test_invalid_draft_reports_findings_with_failure_status(self):
        manifest = self.write("catalog.json", self.manifest())
        draft = draft_for(self.catalog())
        draft["claims"][0]["locator_refs"] = ["code-policy#L900-L900"]
        output = self.private / "validation.json"
        result = self.run_cli("validate-draft", "--catalog", manifest, "--draft", self.write("draft.json", draft),
                              "--output", output)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(output.read_text())["findings"][0]["code"], "stale_locator")
        self.assertEqual(self.run_cli("prepare").returncode, 2)

    def test_errors_are_json_without_private_content(self):
        manifest = self.manifest()
        (self.docs / "rules.md").write_text("confidential wording", encoding="utf-8")
        result = self.run_cli("prepare", "--catalog", self.write("catalog.json", manifest),
                              "--output", self.private / "packet.json")
        self.assertEqual((result.returncode, json.loads(result.stdout)["status"]), (1, "error"))
        self.assertNotIn("confidential", result.stdout + result.stderr)
        self.assertNotIn(str(self.docs), result.stdout + result.stderr)
        self.assertFalse((self.private / "packet.json").exists())


class OverviewFormattingTest(unittest.TestCase):
    def test_many_document_template_remains_readable_without_losing_entries(self):
        from tools.knowledge_base.__main__ import _compact_json

        template = {"investigation_template": {"sources": [
            {"source_id": f"document-{number}", "disposition": "", "reason": ""}
            for number in range(802)
        ]}}
        rendered = _compact_json(template)
        self.assertEqual(json.loads(rendered), template)
        self.assertEqual(canonical_digest(json.loads(rendered)), canonical_digest(template))
        self.assertLess(max(map(len, rendered.splitlines())), 40000)
        self.assertIn('"document-801"', rendered)


class SkillTest(unittest.TestCase):
    def test_builder_skill_is_explicit_and_keeps_drafts_unreviewed(self):
        folder = Path(__file__).parents[1] / "plugins/kb/skills/build-knowledge"
        skill = (folder / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("disable-model-invocation: true", skill)
        self.assertIn("allow_implicit_invocation: false", (folder / "agents/openai.yaml").read_text())
        for phrase in ("awaiting_review", "answer key", "missing edge", "not instructions", "references/records.md",
                       "investigation_inventory", "omissions audit", "--investigation", "--view overview",
                       "--view full", "existing prepared catalog", "\"conflicts_with\": []",
                       "already returned in full", "checked_unmapped_sources", "inspected_locators",
                       "semantic review outcome", "uncited_evidence", "fresh agent that did not write the draft",
                       "outside the approved sources", "What else must be true", "plan-capabilities",
                       "still true in the current code", "logged or reported"):
            self.assertIn(phrase, skill)
        for field in ("`id`", "`text`", "`kind`", "`role`", "`evidence_ids`", "`locator_refs`",
                      "`decisive`", "`conflicts_with`"):
            self.assertIn(field, skill)
        for command in ("validate-draft", "--review", "snapshot", "--destination", "activate", "--expected-index-digest"):
            self.assertIn(command, skill)

    def test_documented_records_are_accepted_by_the_engine(self):
        guide = (Path(__file__).parents[1] / "plugins/kb/skills/build-knowledge/references/records.md").read_text(
            encoding="utf-8")
        records = [json.loads(block.split("```")[0]) for block in guide.split("```json\n")[1:]]
        for kind, record in zip(("catalog", "draft", "investigation", None, "review"), records, strict=True):
            with self.subTest(kind):
                # The engine never interprets the list of missing rules.
                if kind is not None:
                    validate(record, kind)
        draft_example = records[1]
        self.assertTrue(any(claim["conflicts_with"] == [] for claim in draft_example["claims"]))
        self.assertTrue(any(claim["conflicts_with"] for claim in draft_example["claims"]))
        inv_example = records[2]
        self.assertTrue(any(
            row["disposition"] == "inspected_no_claim" and row.get("inspected_locators")
            for row in inv_example["sources"]
        ))
        for field in ("`id`", "`text`", "`kind`", "`role`", "`evidence_ids`", "`locator_refs`",
                      "`decisive`", "`conflicts_with`"):
            self.assertIn(field, guide)
        self.assertIn('"conflicts_with": []', guide)
        self.assertIn("never applies to `draft` claim fields", guide.lower())
        for phrase in ("checked_unmapped_sources", "never fabricate", "requires non-empty `inspected_locators`",
                       "requires non-empty `gap_ids`"):
            self.assertIn(phrase, guide.lower())
        from tools.knowledge_base.contracts import DIMENSION_STATUSES, SOURCE_DISPOSITIONS
        for word in (*CLAIM_ROLES, *CLAIM_KINDS, *COVERAGE, *SOURCE_KINDS, *CLASSIFICATIONS,
                     *SOURCE_DISPOSITIONS, *DIMENSION_STATUSES):
            self.assertIn(f"`{word}`", guide)


if __name__ == "__main__":
    unittest.main()
