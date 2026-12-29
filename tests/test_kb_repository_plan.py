"""Check that every file of an approved scope is assigned to a capability, excluded with a reason, or reported."""

import copy
import json
import subprocess
import sys
import unittest

from kb_test_support import KnowledgeWorkspace
from tools.knowledge_base.contracts import read_json
from tools.knowledge_base.sources.plan import check_plan, source_kind
from tools.knowledge_base.publish.snapshots import plan_capabilities


class PlanCase(KnowledgeWorkspace):
    def setUp(self):
        super().setUp()
        for path in ("src/Billing/Invoice.cs", "src/Billing/Generated/Client.cs", "src/Shared/Clock.cs",
                     "assets/logo.png", "other/Tool.cs"):
            file = self.code / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"// {path}\n", encoding="utf-8")
        self.git("add", "--", ".")
        (self.code / "src/Draft.cs").write_text("// not tracked\n", encoding="utf-8")
        self.plan = {
            "schema": 1, "code_root": str(self.code), "allow": ["src", "assets"], "exclude": [],
            "document_root": str(self.docs),
            "capabilities": [
                self.capability("archive-notebook", ["src/Policy.cs", "src/Action.cs", "src/Shared"], ["rules.md"]),
                self.capability("billing", ["src/Billing", "src/Shared"], ["guide.txt"])],
            "excluded": [{"files": ["src/**/Generated"], "documents": [], "reason": "Generated client."},
                         {"files": ["**/*.png"], "documents": [], "reason": "Images hold no rules."}]}

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.code), *args], check=True, capture_output=True)

    def capability(self, name, files, documents=()):
        return {"id": name, "summary": f"Rules for {name}.", "vocabulary": [name.split("-")[0]],
                "files": list(files), "documents": list(documents)}


class FileAccountingTest(PlanCase):
    def test_complete_plan_is_ready_and_counts_shared_files_once_per_capability(self):
        result = check_plan(self.plan)
        self.assertEqual((result["status"], result["unassigned"], result["unmatched"]),
                         ("ready", {"files": {}, "documents": {}}, []))
        sizes = {entry["id"]: (entry["files"], entry["documents"]) for entry in result["capabilities"]}
        self.assertEqual(sizes, {"archive-notebook": (3, 1), "billing": (2, 1)})
        self.assertEqual(result["capabilities"][1]["sources"],
                         {"files": {"src/Billing": ["Invoice.cs"], "src/Shared": ["Clock.cs"]},
                          "documents": {".": ["guide.txt"]}})
        self.assertEqual((result["totals"]["files"], result["totals"]["excluded"], result["totals"]["shared"]),
                         (6, 2, 1))

    def test_empty_plan_lists_the_whole_scope_by_folder(self):
        result = check_plan({**self.plan, "capabilities": [], "excluded": []})
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["unassigned"]["files"], {
            "assets": ["logo.png"], "src": ["Action.cs", "Policy.cs"], "src/Billing": ["Invoice.cs"],
            "src/Billing/Generated": ["Client.cs"], "src/Shared": ["Clock.cs"]})
        self.assertEqual(result["unassigned"]["documents"], {".": sorted(p.name for p in self.docs.iterdir())})

    def test_new_file_and_misspelled_path_are_reported(self):
        (self.code / "src/Refund.cs").write_text("// new\n", encoding="utf-8")
        self.git("add", "--", "src/Refund.cs")
        plan = copy.deepcopy(self.plan)
        plan["capabilities"][0]["files"].append("src/Polcy.cs")
        result = check_plan(plan)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["unassigned"]["files"], {"src": ["Refund.cs"]})
        self.assertEqual(result["unmatched"], [{"owner": "archive-notebook", "path": "src/Polcy.cs"}])

    def test_exclusion_wins_over_an_assignment_and_is_visible(self):
        plan = copy.deepcopy(self.plan)
        plan["excluded"].append({"files": ["src/Policy.cs"], "documents": [], "reason": "Old."})
        result = check_plan(plan)
        self.assertEqual(result["capabilities"][0]["files"], 2)
        self.assertEqual([row["files"] for row in result["excluded"]], [1, 1, 1])
        self.assertEqual([row["also_assigned"]["files"] for row in result["excluded"]],
                         [{"src/Billing/Generated": ["Client.cs"]}, {}, {"src": ["Policy.cs"]}])

    def test_excluded_code_that_a_capability_uses_is_reported(self):
        for path, text in {"src/Billing/Page.cs": "class Page : ScreenBase {}\n", "src/Shared/ScreenBase.cs": "class A {}\n",
                           "src/Shared/Unused.cs": "class B {}\n", "src/Shared/ScreenBase.css": "a {}\n",
                           "src/Shared/Tests/Invoice.cs": "class C {}\n"}.items():
            (self.code / path).parent.mkdir(parents=True, exist_ok=True)
            (self.code / path).write_text(text, encoding="utf-8")
        self.git("add", "--", ".")
        self.git("rm", "-q", "--cached", "src/Draft.cs")
        plan = copy.deepcopy(self.plan)
        plan["excluded"].append({"files": ["src/Shared/ScreenBase.*", "src/Shared/Unused.cs", "src/Shared/Tests"],
                                 "documents": [], "reason": "Display helpers."})
        result = check_plan(plan)
        # It is a question for the owner, not an error. Unused code, styles, and test helpers are not worth asking.
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["excluded_code_in_use"], [
            {"path": "src/Shared/ScreenBase.cs", "used_by": 1, "examples": ["src/Billing/Page.cs"]}])

    def test_only_a_separate_word_makes_a_file_a_test(self):
        for path in ("src/GetLatest.cs", "src/Latest/Rate.cs", "src/Contest.cs", "src/aspect.cs", "src/Inspect.cs"):
            with self.subTest(path):
                self.assertEqual(source_kind(path), "code")
        for path in ("src/OrderTests.cs", "src/order_test.go", "src/cart.spec.ts", "tests/a.cs", "Shop.Tests/a.cs", "Test.cs",
                     "src/unittest/a.py", "UnitTests/a.cs", "APITest/a.cs", "src/test_order.py", "Order.UnitTests/a.cs"):
            with self.subTest(path):
                self.assertEqual(source_kind(path), "test")
        for path, body in (("src/Rates/Latest.cs", "class Latest {}\n"), ("src/Billing/Invoice.cs", "class Invoice { Latest rate; }\n")):
            (self.code / path).parent.mkdir(parents=True, exist_ok=True)
            (self.code / path).write_text(body, encoding="utf-8")
        self.git("add", "--", "src/Rates")
        self.plan["excluded"].append({"files": ["src/Rates"], "documents": [], "reason": "Looked like tests."})
        self.assertEqual([row["path"] for row in check_plan(self.plan)["excluded_code_in_use"]], ["src/Rates/Latest.cs"])

    def test_star_stays_inside_one_folder(self):
        plan = {**self.plan, "excluded": [], "capabilities": [self.capability("all", ["src/*.cs"], ["*"])]}
        self.assertEqual(check_plan(plan)["capabilities"][0]["files"], 2)
        plan["capabilities"][0]["files"] = ["src/B*/*.cs", "src/pol*"]
        self.assertEqual(check_plan(plan)["capabilities"][0]["files"], 1)

    def test_capability_without_sources_or_with_too_many_is_flagged(self):
        plan = copy.deepcopy(self.plan)
        plan["capabilities"][1].update(files=["src/Billing/Generated"], documents=[])
        self.assertEqual(check_plan(plan)["status"], "incomplete")
        self.assertEqual(check_plan(plan)["capabilities"][1]["notes"], ["no_sources"])
        big = self.code / "src/Shared/Big.cs"
        big.write_text("// x\n" * 220_000, encoding="utf-8")
        self.git("add", "--", "src/Shared/Big.cs")
        result = check_plan(self.plan)
        # A large capability is a reason to split, not an error; a file that no command can read is.
        self.assertEqual(result["capabilities"][0]["notes"], ["large"])
        self.assertEqual(result["status"], "ready")
        big.write_text("// x\n" * 500_000, encoding="utf-8")
        result = check_plan(self.plan)
        self.assertEqual((result["status"], result["unreadable"]), ("incomplete", ["src/Shared/Big.cs"]))

    def test_documents_inside_the_repository_are_counted_once(self):
        for path in ("docs/rules.md", "docs/kb/index.md", "src/README.md"):
            (self.code / path).parent.mkdir(parents=True, exist_ok=True)
            (self.code / path).write_text(f"# {path}\n", encoding="utf-8")
        self.git("add", "--", "docs", "src/README.md")
        (self.code / "docs/untracked.md").write_text("# Untracked\n", encoding="utf-8")
        plan = {**self.plan, "document_root": str(self.code), "exclude": ["docs/kb"], "capabilities": [],
                "excluded": []}
        result = check_plan(plan)
        self.assertEqual(result["unassigned"]["documents"], {"docs": ["rules.md"], "src": ["README.md"]})
        self.assertNotIn("README.md", result["unassigned"]["files"]["src"])

    def test_document_folder_around_the_repository_follows_the_same_rules(self):
        for path in ("docs/rules.md", "docs/kb/index.md", "src/README.md", "private/plan.md"):
            (self.code / path).parent.mkdir(parents=True, exist_ok=True)
            (self.code / path).write_text(f"# {path}\n", encoding="utf-8")
        self.git("add", "--", "docs", "src/README.md", "private")
        for path in ("docs/untracked.md", "node_modules/kit/README.md"):
            (self.code / path).parent.mkdir(parents=True, exist_ok=True)
            (self.code / path).write_text("# Untracked\n", encoding="utf-8")
        plan = {**self.plan, "document_root": str(self.root), "exclude": ["docs/kb", "private"], "capabilities": [], "excluded": []}
        result = check_plan(plan)
        # Files beside the repository have no Git rules, so all of them count.
        self.assertEqual(result["unassigned"]["documents"], {
            "code/docs": ["rules.md"], "code/src": ["README.md"], "documents": ["guide.txt", "rules.md"]})
        self.assertNotIn("README.md", result["unassigned"]["files"]["src"])


class PlanContractTest(PlanCase):
    def test_invalid_plans_are_refused(self):
        def edit(**changes):
            return {**copy.deepcopy(self.plan), **changes}

        first = self.plan["capabilities"][0]
        bad = {"duplicate": edit(capabilities=[first, first]), "no scope": edit(allow=[]),
               "outside": edit(excluded=[{"files": ["../x"], "documents": [], "reason": "x"}]),
               "no reason": edit(excluded=[{"files": ["src"], "documents": [], "reason": " "}]),
               "empty exclusion": edit(excluded=[{"files": [], "documents": [], "reason": "x"}]),
               "no vocabulary": edit(capabilities=[{**first, "vocabulary": []}]),
               "documents without a root": edit(document_root=None)}
        for label, plan in bad.items():
            with self.subTest(label), self.assertRaises(ValueError):
                check_plan(plan)

    def test_published_summary_cannot_name_a_private_path(self):
        for leak in (str(self.code), "src/Billing/Invoice.cs"):
            plan = copy.deepcopy(self.plan)
            plan["capabilities"][0]["summary"] = f"See {leak} for the rules."
            with self.subTest(leak), self.assertRaisesRegex(ValueError, "private path"):
                check_plan(plan)

    def test_result_identifies_the_plan_and_the_files_behind_it(self):
        before = check_plan(self.plan)
        self.assertEqual(check_plan(self.plan), before)
        (self.code / "assets/icon.png").write_text("x", encoding="utf-8")
        self.git("add", "--", "assets/icon.png")
        after = check_plan(self.plan)
        self.assertEqual(after["plan_digest"], before["plan_digest"])
        self.assertNotEqual(after["scope_digest"], before["scope_digest"])


class PlanCommandTest(PlanCase):
    def run_cli(self, *args):
        result = subprocess.run([sys.executable, "-B", "-m", "tools.knowledge_base", *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8")
        return result.returncode, json.loads(result.stdout)

    def test_ready_plan_supplies_the_published_list_without_paths(self):
        plan, public = self.write("plan.json", self.plan), self.private / "public.json"
        code, result = self.run_cli("check-plan", "--plan", plan, "--output", self.private / "result.json",
                                    "--public-plan", public)
        self.assertEqual((code, result["status"], result["public_plan_written"]), (0, "ready", True))
        text = public.read_text(encoding="utf-8")
        self.assertNotIn("src", text)
        missing = plan_capabilities(self.root / "kb", read_json(public), None)
        self.assertEqual(missing, ["archive-notebook", "billing"])

    def test_incomplete_plan_writes_no_published_list(self):
        plan = self.write("plan.json", {**self.plan, "capabilities": []})
        code, result = self.run_cli("check-plan", "--plan", plan, "--output", self.private / "result.json",
                                    "--public-plan", self.private / "public.json")
        self.assertEqual((code, result["status"], result["public_plan_written"]), (0, "incomplete", False))
        self.assertFalse((self.private / "public.json").exists())
        # The result lists repository paths, so it must stay outside the repository.
        self.assertEqual(self.run_cli("check-plan", "--plan", plan, "--output", self.code / "result.json")[0], 1)


if __name__ == "__main__":
    unittest.main()
