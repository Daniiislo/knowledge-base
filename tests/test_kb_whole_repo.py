"""Check that one knowledge base holds several capabilities that change independently."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

from kb_test_support import KnowledgeWorkspace, draft_for, review_for
from tools.knowledge_base.build.drafts import validate_draft
from tools.knowledge_base.contracts import read_json, validate
from tools.knowledge_base.intake.ingest import document_blocks
from tools.knowledge_base.maintain.freshness import apply_proposal, detect_changes, make_proposal, update_status
from tools.knowledge_base.publish.snapshots import (
    activate_snapshot, create_snapshot, index_digest, linked_snapshots, load_snapshot, plan_capabilities,
)
from tools.knowledge_base.read.retrieval import retrieve_pages


ARCHIVE, SHARE = "archive-notebook", "share_notebook"
CHECKED = "2026-12-27T00:00:00Z"


class WholeRepoCase(KnowledgeWorkspace):
    """Two capabilities that read the same sources but have their own catalog, draft, and review."""

    def setUp(self):
        super().setUp()
        self.kb = self.root / "published/docs/kb"
        self.index = self.kb / "index.md"
        self.catalogs = {name: self.catalog_for(name) for name in (ARCHIVE, SHARE)}
        self.snapshots = {name: self.export(name) for name in (ARCHIVE, SHARE)}
        self.dependencies = {name: validate_draft(self.draft(name), self.catalogs[name])["dependencies"]
                             for name in (ARCHIVE, SHARE)}

    def catalog_for(self, capability, label="base"):
        manifest = {**self.manifest(), "capability_id": capability}
        if capability == SHARE:
            manifest["vocabulary"] = ["share", "invitation"]
        return self.catalog(manifest, f"{capability}-{label}.json")

    def draft(self, capability, catalog=None, **texts):
        draft = {**draft_for(catalog or self.catalogs[capability]), "capability_id": capability}
        for entry in draft["claims"]:
            entry["text"] = texts.get(entry["id"], entry["text"])
        return draft

    def export(self, capability, catalog=None, **texts):
        draft = self.draft(capability, catalog, **texts)
        return create_snapshot(draft, catalog or self.catalogs[capability], review_for(draft),
                               self.kb / "snapshots")["snapshot_id"]

    def activate(self, snapshot):
        activate_snapshot(self.kb, snapshot, index_digest(self.kb))

    def activate_both(self):
        for name in (ARCHIVE, SHARE):
            self.activate(self.snapshots[name])

    def plan(self, *names):
        document = {"schema": 1, "capabilities": [{"id": name, "summary": f"About {name}."} for name in names]}
        plan_capabilities(self.kb, document, index_digest(self.kb))

    def states(self, query="notebook"):
        return {entry["capability_id"]: entry["state"] for entry in retrieve_pages(self.index, query)["capabilities"]}

    def changes(self, capability, current):
        return detect_changes(self.catalogs[capability], current, self.dependencies[capability],
                              document_blocks(current))

    def mark(self, capability, current):
        path = self.kb / "status.json"
        update_status(self.kb, self.snapshots[capability], self.changes(capability, current),
                      hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None,
                      index_digest(self.kb), CHECKED)

    def revise(self):
        path = self.docs / "rules.md"
        path.write_text(path.read_text(encoding="utf-8").replace("30 days", "60 days"), encoding="utf-8",
                        newline="\n")
        return {name: self.catalog_for(name, "revised") for name in (ARCHIVE, SHARE)}


class IndexTest(WholeRepoCase):
    def test_second_capability_joins_the_first(self):
        self.activate_both()
        self.assertEqual(set(linked_snapshots(self.index)), set(self.snapshots.values()))
        body = self.index.read_text(encoding="utf-8")
        # The vocabulary lets a reader choose a page without opening the other snapshots.
        [line] = [line for line in body.splitlines() if self.snapshots[SHARE] in line]
        self.assertIn("share, invitation", line)
        page = retrieve_pages(self.index, "invitation")["matches"]
        self.assertEqual([match["capability_id"] for match in page], [SHARE])

    def test_new_version_and_rollback_change_only_their_own_entry(self):
        self.activate_both()
        before = self.index.read_text(encoding="utf-8").splitlines()
        successor = self.export(ARCHIVE, retention="Corrected statement.")
        self.activate(successor)
        self.assertEqual(set(linked_snapshots(self.index)), {successor, self.snapshots[SHARE]})
        after = self.index.read_text(encoding="utf-8").splitlines()
        self.assertEqual(sum(old != new for old, new in zip(before, after, strict=True)), 1)
        self.activate(self.snapshots[ARCHIVE])
        self.assertEqual(self.index.read_text(encoding="utf-8").splitlines(), before)

    def test_order_of_activation_does_not_change_the_index(self):
        self.activate_both()
        first = self.index.read_bytes()
        self.index.unlink()
        for name in (SHARE, ARCHIVE):
            self.activate(self.snapshots[name])
        self.assertEqual(self.index.read_bytes(), first)

    def test_index_written_by_the_pilot_is_upgraded(self):
        self.index.write_text(f"# Project knowledge\n\n- [{ARCHIVE}](snapshots/{self.snapshots[ARCHIVE]}/index.md)\n\n"
                              "Follow the link for reviewed statements, evidence, and coverage.\n", encoding="utf-8")
        self.activate(self.snapshots[SHARE])
        self.assertEqual(self.states(), {ARCHIVE: "covered", SHARE: "covered"})

    def test_damaged_or_missing_neighbour_stops_the_change(self):
        self.activate(self.snapshots[ARCHIVE])
        before = self.index.read_bytes()
        page = self.kb / "snapshots" / self.snapshots[ARCHIVE] / f"pages/{ARCHIVE}.md"
        original = page.read_bytes()
        page.write_bytes(original + b"edited")
        with self.assertRaisesRegex(ValueError, "changed after review"):
            self.activate(self.snapshots[SHARE])
        page.write_bytes(original)
        (page.parents[1]).rename(self.root / "lost")
        with self.assertRaisesRegex(ValueError, "missing"):
            self.activate(self.snapshots[SHARE])
        self.assertEqual(self.index.read_bytes(), before)

    def test_damaged_active_version_can_be_replaced_by_its_own_capability(self):
        self.activate_both()
        page = self.kb / "snapshots" / self.snapshots[ARCHIVE] / f"pages/{ARCHIVE}.md"
        page.write_bytes(page.read_bytes() + b"edited")
        successor = self.export(ARCHIVE, retention="Corrected statement.")
        self.activate(successor)
        self.assertEqual(set(linked_snapshots(self.index)), {successor, self.snapshots[SHARE]})


class PlanTest(WholeRepoCase):
    def test_planned_capability_stays_visible_until_it_has_a_page(self):
        self.plan(ARCHIVE, SHARE, "billing")
        self.assertEqual(self.states(), dict.fromkeys((ARCHIVE, SHARE, "billing"), "not_covered"))
        self.assertEqual(retrieve_pages(self.index, "archive")["status"], "no_match")
        self.activate_both()
        self.assertEqual(self.states(), {ARCHIVE: "covered", SHARE: "covered", "billing": "not_covered"})
        missing = [entry for entry in retrieve_pages(self.index, "refund")["capabilities"]
                   if entry["state"] == "not_covered"]
        self.assertEqual(missing, [{"capability_id": "billing", "state": "not_covered", "summary": "About billing."}])

    def test_new_plan_replaces_the_old_list_but_never_a_page(self):
        self.activate(self.snapshots[ARCHIVE])
        self.plan(SHARE, "billing")
        self.plan("reports")
        self.assertEqual(self.states(), {ARCHIVE: "covered", "reports": "not_covered"})

    def test_changed_line_endings_do_not_lose_the_list(self):
        self.plan("billing")
        self.index.write_bytes(self.index.read_bytes().replace(b"\n", b"\r\n"))
        self.activate(self.snapshots[ARCHIVE])
        self.assertEqual(self.states(), {ARCHIVE: "covered", "billing": "not_covered"})

    def test_plan_needs_the_expected_index_and_valid_names(self):
        self.activate(self.snapshots[ARCHIVE])
        before = self.index.read_bytes()
        plan = {"schema": 1, "capabilities": [{"id": "billing", "summary": "Invoices."}]}
        with self.assertRaisesRegex(ValueError, "index"):
            plan_capabilities(self.kb, plan, "f" * 64)
        for bad in ([], [{"id": "a b", "summary": "x"}], [{"id": "a", "summary": ""}],
                    [{"id": "a", "summary": "x"}] * 2, [{"id": "a", "summary": "x", "files": ["src/a.cs"]}]):
            with self.subTest(bad), self.assertRaises(ValueError):
                plan_capabilities(self.kb, {"schema": 1, "capabilities": bad}, index_digest(self.kb))
        self.assertEqual(self.index.read_bytes(), before)

    def test_summary_stays_text_through_later_activations(self):
        summary = "Uses a_b, [x](../../private.md) and https://example.test/a_b.\n- [y](snapshots/z/index.md)"
        plan_capabilities(self.kb, {"schema": 1, "capabilities": [{"id": "billing", "summary": summary}]}, None)
        self.activate_both()
        self.assertEqual(set(linked_snapshots(self.index)), set(self.snapshots.values()))
        [entry] = [e for e in retrieve_pages(self.index, "x")["capabilities"] if e["capability_id"] == "billing"]
        self.assertEqual(entry["summary"], " ".join(summary.split()))

    def test_command_reads_a_plan_file(self):
        plan = self.write("plan.json", {"schema": 1, "capabilities": [{"id": "billing", "summary": "Invoices."}]})
        command = [sys.executable, "-B", "-m", "tools.knowledge_base", "plan-capabilities", "--kb-root", str(self.kb),
                   "--plan", str(plan), "--expected-index-digest"]
        first = subprocess.run([*command, "absent"], capture_output=True, text=True)
        self.assertEqual((first.returncode, json.loads(first.stdout)["not_covered"]), (0, ["billing"]), first.stdout)
        self.assertEqual(subprocess.run([*command, "absent"], capture_output=True).returncode, 1)


class IndependentMaintenanceTest(WholeRepoCase):
    def setUp(self):
        super().setUp()
        self.activate_both()

    def test_each_capability_keeps_its_own_freshness(self):
        current = self.revise()
        self.mark(ARCHIVE, current[ARCHIVE])
        self.assertEqual(self.states(), {ARCHIVE: "needs_reverification", SHARE: "covered"})
        share = next(match for match in retrieve_pages(self.index, "share")["matches"]
                     if match["capability_id"] == SHARE)
        # A check of one capability says nothing about the other.
        self.assertEqual((share["overlay"]["status"], share["freshness"]["status"]), ("absent", "snapshot_build_time"))
        self.mark(SHARE, current[SHARE])
        self.assertEqual(set(self.states().values()), {"needs_reverification"})
        self.assertEqual(len(read_json(self.kb / "status.json")["capabilities"]), 2)

    def test_update_of_one_capability_leaves_the_other_untouched(self):
        current = self.revise()
        for name in (ARCHIVE, SHARE):
            self.mark(name, current[name])
        draft = self.draft(ARCHIVE, current[ARCHIVE], retention="Kept for 60 days.")
        proposal = make_proposal(load_snapshot(self.kb, self.snapshots[ARCHIVE]),
                                 self.changes(ARCHIVE, current[ARCHIVE]), draft)
        result = apply_proposal(proposal, review_for(draft), current[ARCHIVE], self.kb, index_digest(self.kb))
        self.assertEqual(result["index_digest"], index_digest(self.kb))
        self.assertEqual(set(linked_snapshots(self.index)), {result["snapshot_id"], self.snapshots[SHARE]})
        # The update settled its own warning; the other capability still needs its check.
        self.assertEqual(self.states(), {ARCHIVE: "covered", SHARE: "needs_reverification"})
        entries = {entry["capability_id"]: entry for entry in read_json(self.kb / "status.json")["capabilities"]}
        self.assertEqual((entries[ARCHIVE]["snapshot_id"], entries[ARCHIVE]["affected_claim_ids"]),
                         (result["snapshot_id"], []))
        self.assertEqual(self.states(), {ARCHIVE: "covered", SHARE: "needs_reverification"})

    def test_status_written_by_the_pilot_is_kept(self):
        entry = {"snapshot_id": self.snapshots[ARCHIVE], "checked_at": CHECKED,
                 "source_manifest_digest": "a" * 64, "affected_claim_ids": ["retention"]}
        (self.kb / "status.json").write_text(json.dumps({"schema": 1, **entry}), encoding="utf-8")
        self.assertEqual(self.states(), {ARCHIVE: "needs_reverification", SHARE: "covered"})
        self.mark(SHARE, self.catalogs[SHARE])
        self.assertEqual(self.states(), {ARCHIVE: "needs_reverification", SHARE: "covered"})

    def test_status_refuses_two_entries_for_one_capability(self):
        entry = {"capability_id": ARCHIVE, "snapshot_id": self.snapshots[ARCHIVE], "checked_at": CHECKED,
                 "source_manifest_digest": "a" * 64, "affected_claim_ids": []}
        validate({"schema": 1, "capabilities": [entry]}, "status")
        with self.assertRaisesRegex(ValueError, "capability"):
            validate({"schema": 1, "capabilities": [entry, entry]}, "status")


if __name__ == "__main__":
    unittest.main()
