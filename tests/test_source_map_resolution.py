"""What a map settles: the same counts for a query, a walk and the code map page."""

import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tools.source_map.__main__ import main
from tools.source_map.adapters.dotnet.csharp import roslyn
from tools.source_map.adapters.golang import adapter as golang
from tools.source_map.adapters.javascript.compiler import adapter as javascript
from tools.source_map.navigation import walk
from tools.source_map.resolution import CATEGORIES


def node(name, path, language, kind="method"):
    return {"id": name, "kind": kind, "name": name, "path": path, "language": language, "line": 1}


def site(caller, path, reason=None, **more):
    outcome = {"resolution": "unresolved", "reason": reason} if reason else {"resolution": "resolved"}
    return {"caller": caller, "receiver": None, "name": "call", "path": path, "line": 1, "byte_column": 1,
            "argument_count": 0, **outcome, **more}


def example():
    """One C# file, one Go file and one component page, with every kind of outcome."""
    return {
        "nodes": [node("a.cs", "a.cs", "csharp", "file"), node("Pay", "a.cs", "csharp"), node("Save", "a.cs", "csharp"),
                  node("a.go", "a.go", "go", "file"), node("Run", "a.go", "go", "function"),
                  {**node("a.razor", "a.razor", "blazor", "file"), "component_references": [
                      {"kind": "component_tag", "name": "Menu", "resolution": "resolved"},
                      {"kind": "component_tag", "name": "Title", "resolution": "unresolved",
                       "reason": "component_not_in_scope"}]}],
        "edges": [{"source": "Pay", "target": "Save", "relation": "calls", "path": "a.cs", "line": 1}],
        "call_sites": [
            site("Pay", "a.cs"), site("Pay", "a.cs", target_evidence="declaration_only", kind="constructor"),
            site("Pay", "a.cs", "external_metadata_target"), site("Pay", "a.cs", "external_or_implicit_target"),
            site("Save", "a.cs", "missing_type_information"), site("Save", "a.cs", "a_reason_from_a_newer_adapter"),
            site("Run", "a.go", "external_target"), site("Run", "a.go", "dynamic_call")],
        "skipped": [], "diagnostics": []}


class ResolutionSummaryTest(unittest.TestCase):
    def query(self, graph, symbol="Pay"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "map.json"
            path.write_text(json.dumps(graph), encoding="utf-8")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                main(["query", "--graph", str(path), "--symbol", symbol])
        return json.loads(printed.getvalue())["coverage"]

    def test_query_counts_every_call_of_the_map_once(self):
        coverage = self.query(example())
        calls = coverage["resolution_summary"]["calls"]
        self.assertEqual({key: calls[key] for key in ("total", "resolved_source", "resolved_declaration_only")},
                         {"total": 8, "resolved_source": 1, "resolved_declaration_only": 1})
        # A reason that the table does not know stays visible as unknown instead of being dropped or guessed.
        self.assertEqual(calls["unresolved"], {
            "external_known": 1, "external_or_implicit_legacy": 1, "missing_context": 1, "unknown": 1,
            "external_reference_unverified": 1, "dynamic": 1})
        self.assertEqual(coverage["unresolved_call_sites"], sum(calls["unresolved"].values()))

    def test_languages_and_references_are_counted_apart(self):
        summary = self.query(example())["resolution_summary"]
        languages = summary["calls"]["languages"]
        self.assertEqual({name: entry["total"] for name, entry in languages.items()}, {"csharp": 6, "go": 2})
        self.assertEqual(languages["csharp"]["kinds"], {"constructor": 1, "invocation": 5})
        self.assertEqual(languages["go"]["reasons"], {"dynamic_call": 1, "external_target": 1})
        # A component tag is not a call, so it never changes the number of calls.
        self.assertEqual(summary["references"], {"component_references": {
            "total": 2, "resolved": 1, "unresolved": 1, "reasons": {"component_not_in_scope": 1}}})

    def test_map_without_a_call_inventory_says_so(self):
        graph = example()
        del graph["call_sites"]
        self.assertEqual(self.query(graph)["resolution_summary"]["calls"], {"available": False})
        empty = self.query({**example(), "call_sites": []})["resolution_summary"]["calls"]
        self.assertEqual((empty["available"], empty["total"], empty["unresolved"]), (True, 0, {}))

    def test_walk_counts_only_what_it_visited(self):
        visited = walk(example(), ["Pay"], "out", ["calls"])["resolution_summary"]
        self.assertEqual(visited["calls"]["total"], 6)
        self.assertEqual(walk(example(), ["Run"], "out", ["calls"])["resolution_summary"]["calls"]["unresolved"],
                         {"dynamic": 1, "external_reference_unverified": 1})
        self.assertEqual(visited["references"], {})
        self.assertEqual(walk(example(), ["a.razor"], "out", [])["resolution_summary"]["references"]
                         ["component_references"]["total"], 2)

    def test_page_shows_the_counts_of_the_files_that_it_draws(self):
        with tempfile.TemporaryDirectory() as folder:
            root, work = Path(folder).resolve() / "project", Path(folder).resolve() / "work"
            (root / "src").mkdir(parents=True)
            work.mkdir()
            (root / "src/a.ts").write_text("function hint() {}\nfunction run() { hint(); fetch('x'); }\n", encoding="utf-8")
            (root / "src/b_test.ts").write_text("function check() { check(); fetch('y'); }\n", encoding="utf-8")
            for command in (["init", "-q"], ["add", "--", "src"]):
                subprocess.run(["git", "-C", str(root), *command], check=True, capture_output=True)
            graph = work / "map.json"
            self.assertEqual(main(["build", "--repo", str(root), "--allow", "src", "--output", str(graph)],
                                  bundled_adapters=()), 0)
            for language, words in (("en", "2 calls: 1 reach this source"), ("vi", "2 lời gọi: 1 tới mã trong repo")):
                printed, page = io.StringIO(), work / f"{language}.html"
                with contextlib.redirect_stdout(printed):
                    main(["view", "--graph", str(graph), "--repo", str(root), "--output", str(page),
                          "--exclude", "*_test.ts", "--language", language])
                calls = json.loads(printed.getvalue())["resolution_summary"]["calls"]
                self.assertEqual((calls["total"], calls["resolved_source"], calls["unresolved"]), (2, 1, {"unknown": 1}))
                data = json.loads(re.search(r'id="data">(.*?)</script>', page.read_text(encoding="utf-8"), re.S)[1])
                self.assertIn(words, data["labels"]["resolution"].format(**data["resolution"]))

    def test_every_reason_of_a_compiler_adapter_has_a_category(self):
        for name, reasons in (("csharp", roslyn._REASONS), ("go", golang._REASONS), ("javascript", javascript._REASONS)):
            with self.subTest(name):
                self.assertEqual(reasons - CATEGORIES.keys(), set())


if __name__ == "__main__":
    unittest.main()
