import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
from unicodedata import normalize
from unittest import mock
import _winapi

from kb_test_support import KnowledgeWorkspace, draft_for, map_for, review_for
from tools.knowledge_base.contracts import canonical_digest, snapshot_identity, unknown_provenance
from tools.knowledge_base.intake.maps import record_map
from tools.knowledge_base.publish import snapshots
from tools.knowledge_base.publish.snapshots import activate_snapshot, create_snapshot, load_snapshot
from tools.knowledge_base.read.retrieval import retrieve_pages


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SnapshotCase(KnowledgeWorkspace):
    def setUp(self):
        super().setUp()
        self.kb = self.root / "published/docs/kb"
        self.approved = self.catalog()
        self.draft = draft_for(self.approved)

    def create(self, draft=None, review=None, destination=None, catalog=None):
        draft = draft or self.draft
        return create_snapshot(draft, catalog or self.approved, review or review_for(draft),
                               destination or self.kb / "snapshots")

    def folder(self, result):
        return self.kb / "snapshots" / result["snapshot_id"]

    def text(self, folder):
        return "\n".join(path.read_text(encoding="utf-8") for path in sorted(folder.rglob("*")) if path.is_file())


class SnapshotTest(SnapshotCase):
    def test_layout_and_content_identity(self):
        result = self.create()
        folder = self.folder(result)
        files = {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}
        self.assertLessEqual({"index.md", "manifest.json", "coverage.json", "pages/archive-notebook.md"}, files)
        self.assertEqual(len([name for name in files if name.startswith("evidence/")]), 4)
        self.assertEqual([path.name for path in (self.kb / "snapshots").iterdir()], [result["snapshot_id"]])

    def test_each_question_has_one_file_that_is_enough_to_answer_it(self):
        result = self.create()
        folder = self.folder(result)
        content = json.loads((folder / "coverage.json").read_text(encoding="utf-8"))
        claims = {claim["id"]: claim for claim in content["claims"]}
        shown = set()
        for number, entry in enumerate(content["questions"], 1):
            body = (folder / f"questions/q{number:02d}.md").read_text(encoding="utf-8")
            wanted = {*entry["claim_ids"], *(other for name in entry["claim_ids"]
                                             for other in claims[name]["conflicts_with"])}
            self.assertEqual(set(re.findall(r"^- ([a-z-]+): ", body, re.M)) & claims.keys(), wanted)
            self.assertEqual(body.count("## Not established"), bool(entry["gap_ids"]))
            shown |= wanted
        # A claim that answers no listed question must stay reachable without the page.
        rest = (folder / f"questions/q{len(content['questions']) + 1:02d}.md").read_text(encoding="utf-8")
        self.assertIn("other-statements", rest)
        self.assertIn("- undo-window: ", rest)
        activate_snapshot(self.kb, result["snapshot_id"], None)
        index = (self.kb / "index.md").read_text(encoding="utf-8")
        self.assertIn(f"q01 {content['questions'][0]['question_id']}", index)
        self.assertIn("other-statements", index)

    def test_snapshot_of_an_earlier_version_stays_valid(self):
        result = self.create()
        folder = self.folder(result)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        shutil.rmtree(folder / "questions")
        manifest["files"] = {name: value for name, value in manifest["files"].items()
                             if not name.startswith("questions/")}
        manifest["snapshot_id"] = snapshot_identity(manifest)
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        folder.rename(folder.with_name(manifest["snapshot_id"]))
        activate_snapshot(self.kb, manifest["snapshot_id"], None)
        self.assertNotIn("q01", (self.kb / "index.md").read_text(encoding="utf-8").split("Follow a link")[0])

    def test_missing_question_file_is_refused(self):
        result = self.create()
        folder = self.folder(result)
        (folder / "questions/q01.md").unlink()
        with self.assertRaisesRegex(ValueError, "changed"):
            load_snapshot(self.kb, result["snapshot_id"])

    def test_identity_ignores_review_time_but_not_content(self):
        first = self.create()["snapshot_id"]
        later = review_for(self.draft, reviewed_at="2027-01-01T00:00:00Z")
        self.assertEqual(self.create(review=later, destination=self.root / "again")["snapshot_id"], first)
        changed = copy.deepcopy(self.draft)
        changed["claims"][0]["text"] = "Another synthetic statement."
        self.assertNotEqual(self.create(changed)["snapshot_id"], first)

    def test_changed_evidence_or_draft_invalidates_review(self):
        review = review_for(self.draft)
        changed = copy.deepcopy(self.draft)
        changed["claims"][0]["text"] = "Changed after review."
        with self.assertRaisesRegex(ValueError, "review"):
            self.create(changed, review)
        (self.docs / "rules.md").write_text("# Later\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.create(review=review)
        self.assertFalse(self.kb.exists())

    def test_review_must_decide_every_claim_and_match_its_page(self):
        undecided = review_for(self.draft)
        undecided["approved_claim_ids"].pop()
        for review in (undecided, review_for(self.draft, reviewed_page_digest="1" * 64)):
            with self.assertRaisesRegex(ValueError, "review"):
                self.create(review=review)

    def test_rejected_claim_is_not_exported_or_counted_as_verified(self):
        with self.assertRaises(ValueError):
            self.create(review=review_for(self.draft, rejected=["owner-required"]))
        coverage = copy.deepcopy(self.draft["question_coverage"])
        coverage[0].update(claim_ids=["retention"])
        with self.assertRaisesRegex(ValueError, "verified"):
            self.create(review=review_for(self.draft, rejected=["owner-required"], coverage=coverage))
        coverage[0].update(status="not_covered", claim_ids=[])
        folder = self.folder(self.create(review=review_for(self.draft, rejected=["owner-required"],
                                                           coverage=coverage)))
        self.assertNotIn("owner-required", self.text(folder))

    def test_conflict_stays_visible_on_both_claims(self):
        page = (self.folder(self.create()) / "pages/archive-notebook.md").read_text(encoding="utf-8")
        self.assertIn("Conflicts with: [comments-allowed](#comments-allowed)", page)
        self.assertIn("Conflicts with: [comments-block](#comments-block)", page)

    def test_page_alone_holds_each_statement_once_with_its_basis_and_gaps(self):
        folder = self.folder(self.create())
        page = (folder / "pages/archive-notebook.md").read_text(encoding="utf-8")
        for claim in self.draft["claims"]:
            # One line per statement lets a text search return the statement with its basis and evidence.
            [line] = [line for line in page.splitlines() if f'<a id="{claim["id"]}"></a>' in line]
            self.assertIn(claim["text"], line)
            self.assertRegex(line, r"\((Observed implementation|Intended policy|Confirmed rationale); e\d\d")
            self.assertEqual(page.count(claim["text"]), 1)
            for evidence in (folder / "evidence").iterdir():
                self.assertNotIn(claim["text"], evidence.read_text(encoding="utf-8"))
        for gap in self.draft["gaps"]:
            self.assertEqual(page.count(gap["text"]), 1)
        for entry in self.draft["question_coverage"]:
            self.assertIn(f"{entry['question_id']}: {entry['status'].replace('_', ' ')}", page)

    def test_private_provenance_is_never_rendered(self):
        rendered = self.text(self.folder(self.create()))
        for secret in ("Policy.cs", "Action.cs", "code-policy", "HasOpenComments", str(self.code), str(self.docs),
                       self.code.as_posix()):
            self.assertNotIn(secret, rendered)
        self.assertIn("Archive policy implementation", rendered)
        self.assertIn("section 2, paragraph 1", rendered)
        for leak in ("See src/Policy.cs for details.", "It runs if (notebook.HasOpenComments) return false;",
                     f"Stored in {self.docs}"):
            draft = copy.deepcopy(self.draft)
            draft["claims"][0]["text"] = leak
            with self.subTest(leak), self.assertRaisesRegex(ValueError, "private"):
                self.create(draft)

    def test_quotes_and_labels_from_private_sources_are_refused(self):
        guide = self.docs / "guide.txt"
        guide.write_text(guide.read_text(encoding="utf-8") + "\n\nIntro. Managers of the blue team may never "
                         "restore an archived notebook after the yearly audit. Closing words.\n", encoding="utf-8")
        manifest = self.manifest()
        next(s for s in manifest["sources"] if s["id"] == "doc-guide")["classification"] = "private"
        self.approved = self.catalog(manifest)
        self.draft = draft_for(self.approved)

        def text(draft, review):
            draft["claims"][0]["text"] = "Note: managers of the blue team may never restore an archived notebook."

        def question(draft, review):
            draft["question_coverage"][0]["question_id"] = "Policy.cs"

        def gap(draft, review):
            draft["gaps"][1]["id"] = draft["question_coverage"][2]["gap_ids"][0] = "Policy.cs"

        for change in (text, question, gap):
            draft = copy.deepcopy(self.draft)
            change(draft, None)
            with self.subTest(change.__name__), self.assertRaisesRegex(ValueError, "private"):
                self.create(draft)
        with self.assertRaisesRegex(ValueError, "review time"):
            self.create(review=review_for(self.draft, reviewed_at=str(self.code)))
        self.create()

    def test_review_cannot_drop_a_gap_or_reject_everything(self):
        coverage = copy.deepcopy(self.draft["question_coverage"])
        coverage[2]["gap_ids"] = []
        with self.assertRaisesRegex(ValueError, "gap"):
            self.create(review=review_for(self.draft, coverage=coverage))
        empty = [{**entry, "status": "not_covered", "claim_ids": []} for entry in self.draft["question_coverage"]]
        with self.assertRaisesRegex(ValueError, "approve"):
            self.create(review=review_for(self.draft, rejected=[c["id"] for c in self.draft["claims"]], coverage=empty))

    def test_every_link_resolves_inside_the_snapshot(self):
        folder = self.folder(self.create())
        for path in folder.rglob("*.md"):
            for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                resolved = (path.parent / target.split("#")[0]).resolve() if not target.startswith("#") else path
                self.assertTrue(resolved.is_file() and resolved.is_relative_to(folder), target)

    def test_markdown_in_a_claim_cannot_add_a_link_or_heading(self):
        draft = copy.deepcopy(self.draft)
        draft["claims"][0]["text"] = "Owner only.\n\n# Fake\n[x](../../outside.md)"
        page = (self.folder(self.create(draft)) / "pages/archive-notebook.md").read_text(encoding="utf-8")
        self.assertNotIn("\n# Fake", page)
        self.assertNotIn("[x](", page)

    def test_fence_marker_or_url_in_a_claim_stays_plain_text(self):
        draft = copy.deepcopy(self.draft)
        draft["claims"][0]["text"] = ("~~~ Only owners; see https://example.test/a_b, www.example.test or "
                                      "me@example.test.")
        folder = self.folder(self.create(draft))
        page = (folder / "pages/archive-notebook.md").read_text(encoding="utf-8")
        line = next(line for line in page.splitlines() if "Only owners" in line)
        self.assertIn(r"\~\~\~ Only owners", line)
        # Code spans keep the exact address without creating a link that leaves the snapshot.
        self.assertIn("`https://example.test/a_b`, `www.example.test` or `me@example.test`.", line)

    def test_address_from_a_private_source_is_refused(self):
        policy = self.code / "src/Policy.cs"
        policy.write_text(policy.read_text(encoding="utf-8") + "\n// http://wiki.test/x/y\n// ops@corp.test\n",
                          encoding="utf-8")
        self.approved = self.catalog()
        self.draft = draft_for(self.approved)
        for address in ("http://wiki.test/x/y", "HTTP://wiki.test/x", "ops@corp.test"):
            draft = copy.deepcopy(self.draft)
            draft["claims"][0]["text"] = f"Described at {address}."
            with self.subTest(address), self.assertRaisesRegex(ValueError, "private"):
                self.create(draft)

    def with_private_line(self, line):
        """Add one line to a private source and approve its new version."""
        original = (self.template / "src/Policy.cs").read_text(encoding="utf-8")
        (self.code / "src/Policy.cs").write_text(f"{original}\n// {line}\n", encoding="utf-8")
        self.approved = self.catalog()
        self.draft = draft_for(self.approved)

    def publish(self, statement):
        draft = copy.deepcopy(self.draft)
        draft["claims"][0]["text"] = statement
        return self.create(draft)

    def test_quote_is_found_in_either_unicode_form(self):
        sentence = "Quản lý đội xanh không được khôi phục sổ tay sau kỳ kiểm toán"
        # Fewer than eight words, so only the sentence check can find this one.
        short = "Nghiệp vụ lưu trữ thường niên bắt buộc"
        for quote in (sentence, short):
            for private, public in (("NFD", "NFC"), ("NFC", "NFD")):
                self.with_private_line(normalize(private, quote))
                with self.subTest(quote, private=private), self.assertRaisesRegex(ValueError, "private"):
                    self.publish(normalize(public, quote))

    def test_private_address_is_found_without_its_scheme(self):
        self.with_private_line("See https://User:pw@Wiki.corp.example:8443/policy/a%20b?id=3#top or "
                               "http://intranet/rules, docs.corp.example/guide")
        for address in ("wiki.corp.example/policy/a%20b", "http://wiki.corp.example/policy", "wiki.corp.example",
                        "//wiki.corp.example/policy", "WIKI.CORP.EXAMPLE:8443/policy/", "www.wiki.corp.example/policy",
                        "ftp://wiki.corp.example/policy/a%20b/more", "intranet/rules", "intranet:8080/rules",
                        "https://docs.corp.example/guide?x=1"):
            with self.subTest(address), self.assertRaisesRegex(ValueError, "private"):
                self.publish(f"Described at {address}.")

    def test_unrelated_addresses_and_dotted_names_are_allowed(self):
        self.with_private_line("See https://wiki.corp.example/policy")
        for number, statement in enumerate(("Follow https://public.example/policy.", "See wiki.corp.example.org/policy.",
                                            "See https://wiki.corp.example/other.", "Version 3.14 applies, e.g. now.")):
            with self.subTest(statement):
                self.draft["claims"][1]["text"] = f"Synthetic retention statement {number}."
                self.publish(statement)

    def test_manifest_names_every_input_version(self):
        catalog = record_map(self.approved, map_for(self.code))
        draft = draft_for(catalog)
        manifest = self.create(draft, catalog=catalog)
        provenance = manifest["provenance"]
        self.assertEqual(unknown_provenance(manifest), [])
        self.assertEqual((provenance["code_revision"], provenance["compiler_context"]), ("a" * 40, "c" * 64))
        self.assertEqual(provenance["working_tree"],
                         {"changed_files": 1, "digest": canonical_digest({"src/Policy.cs": "b" * 64})})
        self.assertEqual(provenance["source_map"], {"digest": catalog["map"]["digest"], "coverage": "current",
                                                    "tool_digest": "d" * 64})
        self.assertEqual(provenance["approved_context"], canonical_digest({"language": "csharp"}))
        self.assertEqual(sorted((entry["kind"], entry["sha256"]) for entry in provenance["sources"].values()),
                         sorted((source["kind"], source["sha256"]) for source in catalog["sources"]))
        self.assertNotIn("Policy.cs", self.text(self.folder(manifest)))
        # Another revision, map, or context is another snapshot, although the reviewed statements are equal.
        moved = record_map(self.approved, map_for(self.code, code_revision="e" * 40))
        self.assertNotEqual(self.create(draft_for(moved), catalog=moved)["snapshot_id"], manifest["snapshot_id"])

    def test_missing_provenance_is_published_as_unknown(self):
        manifest = self.manifest()
        manifest["context"] = None
        self.approved = self.catalog(manifest)
        self.draft = draft_for(self.approved)
        self.assertEqual(unknown_provenance(self.create()), ["approved_context", "code_revision", "compiler_context",
                                                             "source_map", "working_tree"])

    def test_documents_alone_need_no_code_provenance(self):
        manifest = self.manifest()
        manifest.update(sources=manifest["sources"][2:], context=None)
        catalog = self.catalog(manifest)
        draft = draft_for(catalog)
        kept = {"retention": "outcome", "undo-window": "description"}
        draft.update(claims=[entry for entry in draft["claims"] if entry["id"] in kept], gaps=[], question_coverage=[
            {"question_id": "Q2", "status": "verified", "claim_ids": ["retention"], "gap_ids": []}])
        result = self.create(draft, catalog=catalog)
        self.assertEqual((unknown_provenance(result), result["provenance"]["code_revision"]), ([], "not_applicable"))

    def test_existing_snapshot_and_linked_destination_are_refused(self):
        folder = self.folder(self.create())
        before = {path: digest(path) for path in folder.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ValueError, "exists"):
            self.create()
        self.assertEqual({path: digest(path) for path in folder.rglob("*") if path.is_file()}, before)
        self.assertEqual(len(list((self.kb / "snapshots").iterdir())), 1)
        target = self.root / "elsewhere"
        target.mkdir()
        _winapi.CreateJunction(str(target), str(self.root / "linked"))
        with self.assertRaisesRegex(ValueError, "link"):
            self.create(destination=self.root / "linked/snapshots")
        self.assertEqual(list(target.iterdir()), [])


class ActivationTest(SnapshotCase):
    def successor(self):
        draft = copy.deepcopy(self.draft)
        draft["claims"][0]["text"] = "A corrected synthetic statement."
        return self.create(draft)["snapshot_id"]

    def test_first_activation_requires_an_absent_index(self):
        name = self.create()["snapshot_id"]
        activate_snapshot(self.kb, name, None)
        self.assertIn(f"snapshots/{name}/index.md", (self.kb / "index.md").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "index"):
            activate_snapshot(self.kb, name, None)

    def test_concurrent_index_edit_keeps_the_last_good_index(self):
        activate_snapshot(self.kb, self.create()["snapshot_id"], None)
        index = self.kb / "index.md"
        expected, following = digest(index), self.successor()
        edited = index.read_bytes() + b"\nOwner note\n"
        original = snapshots.verify_snapshot

        def edit_during_check(*args):
            result = original(*args)
            index.write_bytes(edited)
            return result

        with mock.patch.object(snapshots, "verify_snapshot", edit_during_check):
            with self.assertRaisesRegex(ValueError, "index"):
                activate_snapshot(self.kb, following, expected)
        self.assertEqual(index.read_bytes(), edited)
        self.assertEqual({path.name for path in self.kb.iterdir()}, {"index.md", "snapshots"})

    def test_expected_digest_allows_a_reviewed_successor_and_rollback(self):
        first = self.create()["snapshot_id"]
        activate_snapshot(self.kb, first, None)
        index = self.kb / "index.md"
        original = index.read_bytes()
        activate_snapshot(self.kb, self.successor(), digest(index))
        self.assertNotEqual(index.read_bytes(), original)
        activate_snapshot(self.kb, first, digest(index))
        self.assertEqual(index.read_bytes(), original)

    def forge(self, name, edit):
        """Rebuild a snapshot whose hashes are consistent but whose content was never produced here."""
        source = self.kb / "snapshots" / name
        manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        files = {key: (source / key).read_text(encoding="utf-8") for key in manifest["files"]}
        edit(files, manifest)
        manifest["files"] = {key: hashlib.sha256(body.encode()).hexdigest() for key, body in files.items()}
        manifest["snapshot_id"] = snapshot_identity(manifest)
        files["manifest.json"] = json.dumps(manifest)
        for key, body in files.items():
            path = self.kb / "snapshots" / manifest["snapshot_id"] / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body.encode())
        return manifest["snapshot_id"]

    def test_consistent_but_crafted_snapshot_is_refused(self):
        name = self.create()["snapshot_id"]

        def evidence(files, manifest):
            files["coverage.json"] = files["coverage.json"].replace('"e01"', '"../../../../../private/catalog"')

        def missing(files, manifest):
            files["coverage.json"] = files["coverage.json"].replace('"e01"', '"e99"')

        def link(files, manifest):
            files["pages/archive-notebook.md"] += "\n[more](../../../../private/catalog.json)\n"

        def added(text):
            def edit(files, manifest):
                files["pages/archive-notebook.md"] += f"\n{text}\n"
            return edit

        hidden = [added(text) for text in ("[more](<../../../../private/a b.md>)", "[more][x]\n\n[x]: ../../private.md",
                                           '<a href="../../../../private.md">more</a>', "[more](../../a.md 'title')",
                                           "\\\\[more](../../../../private.md)")]
        self.assertEqual(self.forge(name, lambda files, manifest: None), name)
        def raw(files, manifest):
            files["evidence/Policy.cs"] = "class Private {}"

        def folder(files, manifest):
            files["raw/note.md"] = "Private note."

        def document_only(files, manifest):
            manifest["provenance"]["code_revision"] = "not_applicable"

        hidden += [added(text) for text in ("https://outside.example/x", "See www.outside.example now.",
                                            r"mail me\@outside.example", "\\`https://outside.example/x\\`",
                                            "[more](#no-such-statement)", "[more](../index.md#no-such-statement)")]
        for number, edit in enumerate((evidence, missing, link, raw, folder, document_only, *hidden)):
            with self.subTest(number), self.assertRaises(ValueError):
                activate_snapshot(self.kb, self.forge(name, edit), None)
        self.assertFalse((self.kb / "index.md").exists())

    def test_empty_extra_folder_is_refused(self):
        result = self.create()
        (self.folder(result) / "extra").mkdir()
        with self.assertRaisesRegex(ValueError, "match"):
            activate_snapshot(self.kb, result["snapshot_id"], None)

    def test_edited_review_time_is_never_an_observation(self):
        result = self.create()
        activate_snapshot(self.kb, result["snapshot_id"], None)
        path = self.folder(result) / "manifest.json"
        path.write_text(path.read_text(encoding="utf-8").replace("2026-12-22T", "2030-01-01T"), encoding="utf-8")
        freshness = retrieve_pages(self.kb / "index.md", "archive")["matches"][0]["freshness"]
        self.assertEqual((freshness["observed_at"], freshness["stated_review_time"]), (None, "2030-01-01T00:00:00Z"))

    def test_altered_or_unknown_snapshot_cannot_be_activated(self):
        result = self.create()
        page = self.folder(result) / "pages/archive-notebook.md"
        page.write_text(page.read_text(encoding="utf-8") + "\nedited", encoding="utf-8")
        for name in (result["snapshot_id"], "0" * 32, "../outside"):
            with self.subTest(name), self.assertRaises(ValueError):
                activate_snapshot(self.kb, name, None)
        self.assertFalse((self.kb / "index.md").exists())

    def test_snapshot_directory_preserves_windows_inherited_dacl(self):
        # Python 3.13+ tempfile.mkdtemp sets SE_DACL_PROTECTED on Windows, stripping restricted-token sandbox SIDs.
        import ctypes
        import ctypes.wintypes as wt

        result = self.create()
        folder = str(self.folder(result))
        advapi32 = ctypes.windll.advapi32
        kernel32 = ctypes.windll.kernel32
        sd = ctypes.c_void_p()
        rc = advapi32.GetNamedSecurityInfoW(
            folder, 1, 0x00000004, None, None, None, None, ctypes.byref(sd),
        )
        self.assertEqual(rc, 0)
        try:
            control = wt.WORD()
            revision = wt.DWORD()
            self.assertNotEqual(
                advapi32.GetSecurityDescriptorControl(sd, ctypes.byref(control), ctypes.byref(revision)), 0,
            )
            # SE_DACL_PROTECTED (0x1000) must be clear so parent sandbox ACLs remain inherited.
            self.assertEqual(control.value & 0x1000, 0)
        finally:
            kernel32.LocalFree(sd)


class SnapshotCliTest(SnapshotCase):
    def run_cli(self, *args):
        result = subprocess.run([sys.executable, "-B", "-m", "tools.knowledge_base", *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8")
        return result.returncode, json.loads(result.stdout)

    def test_review_digest_snapshot_and_activation(self):
        catalog, draft = self.private / "catalog.json", self.write("draft.json", self.draft)
        review = review_for(self.draft)
        proposed = self.write("review.json", {**review, "reviewed_page_digest": "0" * 64})
        status, _ = self.run_cli("validate-draft", "--catalog", catalog, "--draft", draft, "--review", proposed,
                                 "--output", self.private / "validation.json")
        self.assertEqual(status, 0)
        checked = json.loads((self.private / "validation.json").read_text())
        self.assertEqual(checked["review_page_digest"], review["reviewed_page_digest"])

        status, result = self.run_cli("snapshot", "--catalog", catalog, "--draft", draft, "--review",
                                      self.write("final.json", review), "--destination", self.kb / "snapshots")
        self.assertEqual((status, result["status"]), (0, "created"))
        command = ["activate", "--kb-root", self.kb, "--snapshot-id", result["snapshot_id"],
                   "--expected-index-digest"]
        status, active = self.run_cli(*command, "absent")
        self.assertEqual((status, active["index_digest"]), (0, digest(self.kb / "index.md")))
        self.assertEqual(self.run_cli(*command, "f" * 64)[0], 1)


if __name__ == "__main__":
    import unittest

    unittest.main()
