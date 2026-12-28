"""The page shows every mapped function and call of any language, at the exact place in unchanged source text."""

import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tools.source_map.__main__ import main
from tools.source_map.models import BatchFileFacts, CallSite, CallTarget, FileFacts
from tools.source_map.pipeline.batch import BatchAdapter


CART = """import { price } from "./price";

export function total(items: string[]) {
  return items.map((item) => {
    return price(item);
  });
}

class Cart {
  pay() {
    return total([]);
  }
}
"""
PRICE = """export function price(item: string) {
  return item.length;
}
"""

ORDER = """interface IStore { void Save(); }

class Order : IStore {
  public int Total { get; }
  public Order() { }
  public void Save() { }
  public void Pay() { var é = "😀"; Save(); Log(Total); new Order(); }
}
"""


class SourceMapViewTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "project"
        self.work = Path(folder.name).resolve() / "work"
        self.root.mkdir()
        self.work.mkdir()

    def build(self, files, adapters=None):
        """Write tracked files and map them through the public command."""
        for name, body in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8", newline="\n")
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "--", *files], check=True, capture_output=True)
        graph = self.work / "map.json"
        allowed = [part for name in sorted({name.split("/")[0] for name in files}) for part in ("--allow", name)]
        self.assertEqual(main(["build", "--repo", str(self.root), *allowed, "--output", str(graph)],
                              bundled_adapters=adapters), 0)
        return graph

    def csharp(self, body, declarations, members, sites):
        """Map one C# file from given facts, because the real compiler helper is not available everywhere."""
        def extract(sources):
            facts = FileFacts("csharp", declarations, relationships=members,
                              call_sites=[CallSite(caller, None, name, line, column, 0)
                                          for caller, name, line, column, _ in sites])
            targets = tuple(None if target is None else CallTarget("Order.cs", target) for *_, target in sites)
            return {"Order.cs": BatchFileFacts(facts, targets, tuple("external_target" if target is None else None
                                                                     for target in targets))}

        return self.build({"Order.cs": body}, (BatchAdapter("csharp", frozenset({".cs"}), extract),))

    def view(self, graph, *options):
        """Run the command and return its result with the data inside the page."""
        output = self.work / f"page-{len(list(self.work.iterdir()))}.html"
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(main(["view", "--graph", str(graph), "--repo", str(self.root),
                                   "--output", str(output), *options]), 0)
        self.result = json.loads(printed.getvalue())
        self.html = output.read_text(encoding="utf-8")
        embedded = re.findall(r'<script type="application/json" id="data">(.*?)</script>', self.html, re.S)
        self.assertEqual(len(embedded), 1)
        return json.loads(embedded[0])

    def refuse(self, message, *arguments):
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed), self.assertRaises(SystemExit) as stopped:
            main(["view", *map(str, arguments)])
        self.assertEqual(stopped.exception.code, 1)
        self.assertIn(message, printed.getvalue())

    def calls(self, data):
        """Return each call as (caller, target, line, marked text)."""
        rows = []
        for source, target, line, column, length in data["calls"]:
            text = data["files"][data["functions"][source]["file"]]["text"]
            marked = None
            if length:
                # The page counts UTF-16 units, as JavaScript does.
                units = text.split("\n")[line - 1].encode("utf-16-le")
                marked = units[column * 2:(column + length) * 2].decode("utf-16-le")
            rows.append((data["functions"][source]["name"], data["functions"][target]["name"], line, marked))
        return sorted(rows)

    def test_typescript_functions_and_calls_keep_their_exact_place(self):
        data = self.view(self.build({"src/cart.ts": CART, "src/price.ts": PRICE}))
        files = [entry["path"] for entry in data["files"]]
        self.assertEqual({(row["name"], files[row["file"]], row["line"]) for row in data["functions"]},
                         {("total", "src/cart.ts", 3), ("Cart.pay", "src/cart.ts", 10), ("price", "src/price.ts", 1)})
        self.assertEqual(self.calls(data), [("Cart.pay", "total", 11, "total"), ("total", "price", 5, "price")])
        self.assertEqual({entry["path"]: entry["text"] for entry in data["files"]},
                         {"src/cart.ts": CART, "src/price.ts": PRICE})
        self.assertEqual({key: self.result[key] for key in ("status", "functions", "calls", "files", "changed_files")},
                         {"status": "created", "functions": 3, "calls": 2, "files": 2, "changed_files": 0})

    def test_csharp_members_are_named_after_their_owner(self):
        pay = ORDER.splitlines()[6]
        column = {name: len(pay[:pay.index(name)].encode("utf-8")) + 1 for name in ("Save(", "Log(", "Total", "Order(")}
        graph = self.csharp(
            ORDER,
            [("interface", "IStore", 1), ("method", "Save", 1), ("class", "Order", 3), ("property", "Total", 4),
             ("constructor", "Order", 5), ("method", "Save", 6), ("method", "Pay", 7), ("property", "Unused", 4)],
            [(0, 1, "method"), (2, 3, "defines"), (2, 4, "defines"), (2, 5, "method"), (2, 6, "method"), (2, 7, "defines")],
            [(6, "Save", 7, column["Save("], 5), (6, "Log", 7, column["Log("], None),
             (6, "Total", 7, column["Total"], 3), (6, "Order", 7, column["Order("], 4)])
        # An override also stands behind the method that a caller names, and a passed method is not a call.
        content = json.loads(graph.read_text(encoding="utf-8"))
        saves = [node["id"] for node in content["nodes"] if node["name"] == "Save"]
        kinds = {node["name"]: node["id"] for node in content["nodes"] if node["kind"] in ("class", "interface")}
        content["edges"] += [
            {"source": saves[1], "target": saves[0], "relation": "implements", "path": "Order.cs", "line": 6},
            {"source": kinds["Order"], "target": kinds["IStore"], "relation": "implements", "path": "Order.cs", "line": 3},
            {"source": saves[1], "target": saves[0], "relation": "overrides", "path": "Order.cs", "line": 6}]
        next(edge for edge in content["edges"] if edge["relation"] == "calls" and edge["target"] == saves[1])["kind"] = "method_reference"
        graph.write_text(json.dumps(content), encoding="utf-8")

        data = self.view(graph)
        self.assertEqual([(row["name"], row["interface"]) for row in data["functions"]],
                         [("IStore.Save", True), ("Order.Total", False), ("new Order", False), ("Order.Save", False),
                          ("Order.Pay", False)])
        # A letter outside ASCII and an emoji come before every call on this line.
        self.assertEqual(self.calls(data), [
            ("Order.Pay", "Order.Save", 7, "Save"), ("Order.Pay", "Order.Total", 7, "Total"),
            ("Order.Pay", "new Order", 7, "Order")])
        names = [row["name"] for row in data["functions"]]
        self.assertEqual([(names[source], names[target]) for source, target in data["implements"]],
                         [("Order.Save", "IStore.Save"), ("Order.Save", "IStore.Save")])
        self.assertEqual([names[data["calls"][row][1]] for row in data["passed"]], ["Order.Save"])
        self.assertEqual({row["name"]: row["unresolved"] for row in data["functions"]}["Order.Pay"], 1)

    def test_method_without_an_owner_edge_uses_its_qualified_name(self):
        graph = self.csharp("class A { void Run() { } }\n", [("method", "Run", 1)], [], [])
        content = json.loads(graph.read_text(encoding="utf-8"))
        next(node for node in content["nodes"] if node["kind"] == "method")["qualified_name"] = "shop/billing.A.Run"
        graph.write_text(json.dumps(content), encoding="utf-8")
        self.assertEqual([row["name"] for row in self.view(graph)["functions"]], ["A.Run"])

    def test_unnamed_function_belongs_to_the_named_function_around_it(self):
        lines = ["void Outer(", "  int a", ") {", "  void Before() {", "  }", "  if (a) {", "    Use(() => {",
                 "      Use();", "    });", "  }", "}", "void Use() { }", "Use(() => Use());"]
        graph = self.csharp(
            "\n".join(lines) + "\n",
            [("function", "Outer", 1), ("function", "Before", 4), ("function", "<anonymous>", 7),
             ("function", "Use", 12), ("function", "<anonymous>", 13)], [],
            [(2, "Use", 8, 7, 3), (4, "Use", 13, 11, 3)])
        data = self.view(graph)
        self.assertEqual([row["name"] for row in data["functions"]], ["Order.cs", "Outer", "Before", "Use"])
        self.assertEqual(self.calls(data), [("Order.cs", "Use", 13, "Use"), ("Outer", "Use", 8, "Use")])

    def test_every_unresolved_call_is_counted_on_the_page(self):
        data = self.view(self.build({"src/start.ts": "external();\n[1].map(() => other());\nfunction empty() {}\n"}))
        counts = {row["name"]: row["unresolved"] for row in data["functions"]}
        self.assertGreater(counts["start.ts"], 0)
        self.assertEqual((counts["empty"], sum(counts.values())), (0, self.result["unresolved_calls"]))

    def test_function_that_calls_itself_keeps_that_call(self):
        data = self.view(self.build({"src/again.ts": "function again(n: number) {\n  if (n) again(n - 1);\n}\n"}))
        self.assertEqual(self.calls(data), [("again", "again", 2, "again")])

    def test_excluded_files_take_their_calls_with_them(self):
        graph = self.build({"src/cart.ts": CART, "src/price.ts": PRICE,
                            "src/cart.test.ts": 'import { price } from "./price";\nfunction check() { price(""); }\n'})
        self.assertIn(("check", "price", 2, "price"), self.calls(self.view(graph)))
        data = self.view(graph, "--exclude", "*.test.ts", "--exclude", "src/cart.ts")
        self.assertEqual(([row["name"] for row in data["functions"]], data["calls"]), (["price"], []))

    def test_changed_or_missing_file_is_drawn_without_its_text(self):
        graph = self.build({"src/cart.ts": CART, "src/price.ts": PRICE})
        (self.root / "src/cart.ts").write_text("// private edit\n" + CART, encoding="utf-8")
        (self.root / "src/price.ts").unlink()
        data = self.view(graph)
        self.assertEqual([entry["text"] for entry in data["files"]], [None, None])
        self.assertEqual(self.result["changed_files"], 2)
        self.assertNotIn("private edit", self.html)
        # The call stays visible, but nothing claims a place in text that is not shown.
        self.assertIn(("Cart.pay", "total", 11, None), self.calls(data))

    def test_paths_outside_the_repository_are_never_read(self):
        graph = self.build({"src/price.ts": PRICE})
        secret = self.work / "secret.ts"
        secret.write_text(PRICE, encoding="utf-8")
        original = graph.read_text(encoding="utf-8")
        targets = [secret.as_posix(), "../work/secret.ts"]
        # A Windows account may lack the privilege to create a link; the other refusals still apply.
        with contextlib.suppress(OSError):
            (self.root / "src/link.ts").symlink_to(secret)
            targets.append("src/link.ts")
        for target in targets:
            with self.subTest(target):
                graph.write_text(original.replace("src/price.ts", target), encoding="utf-8")
                self.assertEqual([entry["text"] for entry in self.view(graph)["files"]], [None])

    def test_source_text_cannot_add_markup_or_reach_a_network(self):
        hostile = 'export function price() { return "</script><img src=x onerror=alert(1)>{{language}}"; }\n'
        data = self.view(self.build({"src/price.ts": hostile}))
        self.assertEqual(data["files"][0]["text"], hostile)
        self.assertEqual(self.html.count("</script>"), 2)
        self.assertNotIn("<img", self.html)
        self.assertIn("default-src 'none'", self.html)
        for word in ("innerHTML", "http://", "https://", "eval(", "fetch("):
            self.assertNotIn(word, self.html.replace("http://www.w3.org/2000/svg", ""))

    def test_output_stays_outside_the_repository_and_is_never_replaced(self):
        graph = self.build({"src/price.ts": PRICE})
        common = ["--graph", graph, "--repo", self.root, "--output"]
        self.refuse("outside the repository", *common, self.root / "page.html")
        self.assertFalse((self.root / "page.html").exists())
        kept = self.work / "kept.html"
        kept.write_text("mine", encoding="utf-8")
        self.refuse("exists", *common, kept)
        self.assertEqual(kept.read_text(encoding="utf-8"), "mine")

    def test_page_beside_the_knowledge_base_is_refreshed_and_links_the_rules(self):
        graph = self.build({"src/price.ts": PRICE})
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "Add sources"], check=True)
        folder = self.root / "docs/kb"
        folder.mkdir(parents=True)
        page = folder / "code-map.html"
        common = ["view", "--graph", str(graph), "--repo", str(self.root), "--output"]

        def data():
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([*common, str(page)]), 0)
            return json.loads(re.search(r'id="data"[^>]*>(.*?)</script>', page.read_text(encoding="utf-8"), re.S)[1])

        self.assertIsNone(data()["review_page"])
        (folder / "review.html").write_text("rules", encoding="utf-8")
        self.assertEqual(data()["review_page"], "review.html")
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["code-map.html", "review.html"])
        self.refuse("outside the repository", *common[1:], folder / "other.html")
        # A file that Git does not share must not reach a page that Git shares.
        before = page.read_bytes()
        subprocess.run(["git", "-C", str(self.root), "rm", "-q", "--cached", "src/price.ts"], check=True)
        self.refuse("does not track", *common[1:], page)
        self.assertEqual(page.read_bytes(), before)

    def test_shared_code_map_refuses_uncommitted_source_bytes(self):
        graph = self.build({"src/price.ts": PRICE})
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "Add sources"], check=True)
        page = self.root / "docs/kb/code-map.html"
        page.parent.mkdir(parents=True)
        page.write_text("previous page", encoding="utf-8")
        local = PRICE.replace("return item.length;", "return item.length + 1; // SYNTHETIC_LOCAL_EVIDENCE")
        graph.unlink()
        graph = self.build({"src/price.ts": local})
        subprocess.run(["git", "-C", str(self.root), "reset", "-q", "HEAD", "--", "src/price.ts"], check=True)
        for staged in (False, True):
            with self.subTest(staged=staged):
                if staged:
                    subprocess.run(["git", "-C", str(self.root), "add", "src/price.ts"], check=True)
                self.refuse("not committed", "--graph", graph, "--repo", self.root, "--output", page)
                self.assertEqual(page.read_text(encoding="utf-8"), "previous page")
        self.assertEqual(self.view(graph)["files"][0]["text"], local)

    def test_shared_code_map_requires_a_commit(self):
        graph = self.build({"src/price.ts": PRICE})
        page = self.root / "docs/kb/code-map.html"
        page.parent.mkdir(parents=True)
        self.refuse("not committed", "--graph", graph, "--repo", self.root, "--output", page)
        self.assertFalse(page.exists())

    def test_shared_code_map_accepts_checkout_line_endings(self):
        graph = self.build({"src/price.ts": PRICE})
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "Add sources"], check=True)
        graph.unlink()
        graph = self.build({"src/price.ts": PRICE.replace("\n", "\r\n")})
        page = self.root / "docs/kb/code-map.html"
        page.parent.mkdir(parents=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["view", "--graph", str(graph), "--repo", str(self.root),
                                   "--output", str(page)]), 0)
        self.assertTrue(page.is_file())

    def test_map_without_functions_says_so(self):
        graph = self.build({"docs/a.md": "# A\n"})
        self.refuse("no functions", "--graph", graph, "--repo", self.root, "--output", self.work / "page.html")
        self.assertFalse((self.work / "page.html").exists())

    def test_same_input_gives_the_same_page(self):
        graph = self.build({"src/cart.ts": CART, "src/price.ts": PRICE})
        self.view(graph)
        first = self.html
        self.view(graph)
        self.assertEqual(first, self.html)

    def test_both_languages_define_every_label_that_the_page_uses(self):
        graph = self.build({"src/price.ts": PRICE})
        english, vietnamese = (self.view(graph, "--language", code)["labels"] for code in ("en", "vi"))
        self.assertEqual(english.keys(), vietnamese.keys())
        used = set(re.findall(r'\bsay\("(\w+)"', self.html)) | set(re.findall(r'data-label="(\w+)"', self.html))
        self.assertEqual(used, english.keys())
        self.assertIn('<html lang="vi">', self.html)


if __name__ == "__main__":
    unittest.main()
