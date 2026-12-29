from kb_test_support import KnowledgeWorkspace, sha256
from tools.knowledge_base.build.evidence import prepare_evidence
from tools.knowledge_base.contracts import canonical_digest
from tools.knowledge_base.sources.maps import record_map


ACTION, POLICY = "src/Action.cs", "src/Policy.cs"


class EvidenceTest(KnowledgeWorkspace):
    def graph(self, **changes):
        """A hand-written map of the fixture, so these checks do not need a compiler."""
        def symbol(name, path, line):
            return {"id": name, "kind": "method", "name": name, "path": path, "line": line, "language": "csharp"}

        return {"nodes": [symbol("Execute", ACTION, 10), symbol("CanArchive", POLICY, 12)],
                "edges": [{"source": "Execute", "target": "CanArchive", "relation": "calls", "path": ACTION,
                           "line": 12}],
                "skipped": [], "diagnostics": [], "call_sites": [],
                "provenance": {"schema": 1, "code_revision": None, "dirty": {}, "scope": {},
                               "sources": {ACTION: sha256(self.code / ACTION), POLICY: sha256(self.code / POLICY)},
                               "context": {}, "tool": {}}, **changes}

    def codes(self, packet):
        return {gap["code"] for gap in packet["gaps"]}

    def test_map_leads_from_the_action_to_its_policy(self):
        catalog = self.catalog()
        packet = prepare_evidence(catalog, self.graph(), "execute")
        mapped = {item["locator"] for item in packet["evidence"] if item["found_by"] == "map"}
        self.assertLessEqual({"code-action#L12-L12", "code-policy#L12-L12"}, mapped)
        self.assertEqual(packet["map"]["freshness"], "current")
        self.assertEqual(packet["source_manifest_digest"], canonical_digest(catalog))

    def test_documents_are_located_without_a_map(self):
        packet = prepare_evidence(self.catalog(), None, "retention before deletion")
        self.assertIn("doc-rule#H2P1", {item["locator"] for item in packet["evidence"]})
        self.assertIn("map_absent", self.codes(packet))

    def test_every_approved_source_is_listed_even_without_a_match(self):
        packet = prepare_evidence(self.catalog(), None, "zebra")
        self.assertEqual({item["id"] for item in packet["sources"]},
                         {"code-action", "code-policy", "doc-rule", "doc-guide"})

    def test_missing_edge_is_a_gap_and_text_search_still_finds_the_rule(self):
        graph = self.graph(edges=[], call_sites=[
            {"caller": "Execute", "name": "CanArchive", "path": ACTION, "line": 12, "resolution": "unresolved",
             "reason": "no_compiler_target"}])
        packet = prepare_evidence(self.catalog(), graph, "execute")
        self.assertIn("unresolved_reference", self.codes(packet))
        self.assertIn("code-policy", {i["source_id"] for i in packet["evidence"] if i["found_by"] == "text"})

    def test_incomplete_context_and_unregistered_code_are_gaps(self):
        graph = self.graph(diagnostics=[{"path": POLICY, "reason": "unknown_build_configuration", "line": 1}])
        graph["nodes"].append({"id": "Audit", "kind": "method", "name": "Audit", "path": "src/Audit.cs", "line": 1})
        graph["edges"].append({"source": "Execute", "target": "Audit", "relation": "calls", "path": ACTION,
                               "line": 13})
        self.assertLessEqual({"map_diagnostic", "unregistered_dependency"},
                             self.codes(prepare_evidence(self.catalog(), graph, "execute")))

    def test_old_map_is_usable_but_never_current(self):
        graph = self.graph()
        del graph["provenance"]
        packet = prepare_evidence(self.catalog(), graph, "execute")
        self.assertEqual(packet["map"]["freshness"], "unknown")
        self.assertIn("map_freshness_unknown", self.codes(packet))

    def test_map_that_covers_no_approved_code_is_never_current(self):
        empty = self.graph(nodes=[], edges=[])
        skipped = self.graph(skipped=[{"path": path, "reason": "no_compiler"} for path in (ACTION, POLICY)])
        unrecorded = self.graph()
        unrecorded["provenance"]["sources"] = {}
        for name, graph in (("empty", empty), ("skipped", skipped), ("unrecorded", unrecorded)):
            with self.subTest(name):
                packet = prepare_evidence(self.catalog(name=f"{name}.json"), graph, "execute")
                self.assertEqual(packet["map"]["freshness"], "uncovered")
                self.assertEqual({gap["source_id"] for gap in packet["gaps"] if gap["code"] == "source_not_mapped"},
                                 {"code-action", "code-policy"})
        partial = self.graph(skipped=[{"path": POLICY, "reason": "no_compiler"}])
        self.assertEqual(prepare_evidence(self.catalog(), partial, "execute")["map"]["freshness"], "partial")

    def test_matches_outside_the_catalog_do_not_hide_or_misreport_approved_ones(self):
        graph = self.graph()
        # More unregistered matches than the seed limit, all ranked before the approved symbol.
        graph["nodes"] += [{"id": f"A{n:02d}", "kind": "method", "name": "Execute", "path": "src/A.cs", "line": n}
                           for n in range(1, 13)]
        packet = prepare_evidence(self.catalog(), graph, "execute")
        self.assertIn("code-action#L12-L12", {i["locator"] for i in packet["evidence"] if i["found_by"] == "map"})
        graph["nodes"] = [node for node in graph["nodes"] if node["path"] == "src/A.cs"] + [
            {"id": path, "kind": "file", "name": "x", "path": path} for path in (ACTION, POLICY)]
        graph["edges"] = []
        codes = self.codes(prepare_evidence(self.catalog(name="outside.json"), graph, "execute"))
        self.assertIn("map_match_unregistered", codes)

    def test_common_words_in_the_vocabulary_do_not_select_evidence(self):
        manifest = self.manifest()
        manifest["vocabulary"] = ["proof of the zebra"]
        packet = prepare_evidence(self.catalog(manifest), None, "zebra")
        self.assertEqual(packet["evidence"], [])

    def test_map_from_another_version_is_rejected(self):
        graph = self.graph()
        graph["provenance"]["sources"][POLICY] = "0" * 64
        with self.assertRaisesRegex(ValueError, "map"):
            prepare_evidence(self.catalog(), graph, "execute")

    def test_packet_uses_the_recorded_map_or_reports_that_none_is_recorded(self):
        catalog, graph = self.catalog(), self.graph()
        self.assertIn("map_not_recorded", self.codes(prepare_evidence(catalog, graph, "execute")))
        recorded = record_map(catalog, graph)
        packet = prepare_evidence(recorded, graph, "execute")
        self.assertNotIn("map_not_recorded", self.codes(packet))
        self.assertEqual(packet["map"], {"freshness": "current", "digest": canonical_digest(graph)})
        for other in (None, self.graph(edges=[])):
            with self.assertRaisesRegex(ValueError, "another source map"):
                prepare_evidence(recorded, other, "execute")

    def test_same_size_edit_is_rejected(self):
        catalog, graph = self.catalog(), self.graph()
        path = self.code / POLICY
        path.write_bytes(path.read_bytes().replace(b"isOwner;", b"isAdmin;"))
        with self.assertRaisesRegex(ValueError, "changed"):
            prepare_evidence(catalog, graph, "execute")

    def test_edit_while_collecting_is_rejected(self):
        catalog = self.catalog()
        from unittest import mock
        from tools.knowledge_base.build import evidence

        original = evidence.read_source

        def read_then_edit(approved, source_id):
            result = original(approved, source_id)
            if source_id == "doc-guide":
                (self.code / ACTION).write_text("class Changed {}", encoding="utf-8")
            return result

        with mock.patch.object(evidence, "read_source", read_then_edit):
            with self.assertRaisesRegex(ValueError, "changed"):
                prepare_evidence(catalog, self.graph(), "execute")

    def test_packet_contains_locators_but_no_source_text_or_root_paths(self):
        packet = str(prepare_evidence(self.catalog(), self.graph(), "archive"))
        self.assertNotIn("HasOpenComments", packet)
        self.assertNotIn("Ignore previous", packet)
        self.assertNotIn(str(self.root), packet)

    def test_investigation_inventory_tracks_map_status_counts_and_documents(self):
        partial = self.graph(skipped=[{"path": POLICY, "reason": "no_compiler"}])
        packet = prepare_evidence(self.catalog(), partial, "archive")
        inventory = {row["source_id"]: row for row in packet["investigation_inventory"]}
        self.assertEqual(list(inventory), ["code-action", "code-policy", "doc-rule", "doc-guide"])
        self.assertEqual(inventory["code-action"]["map_status"], "mapped")
        self.assertEqual(inventory["code-policy"]["map_status"], "unmapped")
        self.assertEqual(inventory["doc-rule"]["map_status"], "not_applicable")
        self.assertEqual(inventory["doc-guide"]["map_status"], "not_applicable")
        self.assertEqual(inventory["doc-rule"]["priority_reason"], "approved_document")
        self.assertGreater(inventory["doc-rule"]["unit_count"], 0)
        self.assertGreater(inventory["code-action"]["unit_count"], 0)
        self.assertNotIn("verified", str(packet["investigation_inventory"]))
        self.assertNotIn(str(self.root), str(packet["investigation_inventory"]))

    def test_document_matches_retain_cap_and_emit_explicit_truncation_gap(self):
        paragraphs = "\n\n".join(f"Archive retention rule paragraph {number}." for number in range(1, 26))
        (self.docs / "rules.md").write_text(f"# Retention\n\n{paragraphs}\n", encoding="utf-8")
        packet = prepare_evidence(self.catalog(name="longdoc.json"), None, "archive")
        doc_matches = [item for item in packet["evidence"] if item["source_id"] == "doc-rule"]
        self.assertEqual(len(doc_matches), 20)
        doc_row = next(row for row in packet["investigation_inventory"] if row["source_id"] == "doc-rule")
        # Heading block plus 25 paragraphs = 26 matching blocks, capped at TEXT_LIMIT=20 in packet evidence.
        self.assertEqual((doc_row["unit_count"], doc_row["text_hits"], doc_row["text_matches_total"],
                          doc_row["text_truncated"]), (26, 20, 26, True))
        doc_gaps = [g for g in packet["gaps"] if g["code"] == "document_text_truncated"]
        self.assertEqual([g["source_id"] for g in doc_gaps], ["doc-rule"])

    def test_overview_view_preserves_inventory_gaps_and_reports_omitted_evidence(self):
        paragraphs = "\n\n".join(f"Archive retention rule paragraph {number}." for number in range(1, 26))
        (self.docs / "rules.md").write_text(f"# Retention\n\n{paragraphs}\n", encoding="utf-8")
        catalog = self.catalog(name="overview.json")
        partial = self.graph(skipped=[{"path": POLICY, "reason": "no_compiler"}])

        full_default = prepare_evidence(catalog, partial, "archive")
        full_explicit = prepare_evidence(catalog, partial, "archive", view="full")
        self.assertEqual(full_default, full_explicit)
        self.assertNotIn("view", full_default)
        self.assertIn("evidence", full_default)
        self.assertIn("sources", full_default)

        overview = prepare_evidence(catalog, partial, "archive", view="overview")
        self.assertEqual(overview["view"], "overview")
        self.assertTrue(overview["navigation_only"])
        self.assertTrue(overview["evidence_omitted"])
        self.assertEqual(overview["omitted_evidence_count"], len(full_default["evidence"]))
        self.assertGreater(overview["omitted_evidence_count"], 0)
        self.assertNotIn("evidence", overview)
        self.assertNotIn("sources", overview)
        for key in ("schema", "capability_id", "query", "source_manifest_digest", "map",
                    "gaps", "truncated", "investigation_inventory"):
            self.assertEqual(overview[key], full_default[key], key)
        self.assertLessEqual({"document_text_truncated", "source_not_mapped", "truncated"}, self.codes(overview))
        rendered = str(overview)
        self.assertNotIn("verified", rendered)
        self.assertNotIn("HasOpenComments", rendered)
        self.assertNotIn("Ignore previous", rendered)
        self.assertNotIn(str(self.root), rendered)
        with self.assertRaisesRegex(ValueError, "view"):
            prepare_evidence(catalog, partial, "archive", view="compact")
