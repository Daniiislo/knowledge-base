"""Acceptance gates for TypeScript navigation over a synthetic, mixed-suffix project."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.source_map.pipeline.build import build_graph


FIXTURE = Path(__file__).parent / "fixtures" / "typescript_navigation"
CLI = (sys.executable, "-B", "-m", "tools.source_map")

# Every positive call is checked by site, caller, target file, and target declaration.
CALLS = (
    ("engine.ts", "arrow", "format", "engine.ts", "normalize", "function normalize"),
    ("engine.ts", "default-local", "render", "engine.ts", "format", "const format"),
    ("engine.ts", "class-local", "write", "engine.ts", "normalize", "function normalize"),
    ("consumer.ts", "imported-alias", "run", "engine.ts", "format", "const format"),
    ("consumer.ts", "imported-star", "run", "flags.ts", "flag", "function flag"),
    ("consumer.ts", "imported-default", "run", "engine.ts", "render", "function render"),
    ("consumer.ts", "namespace", "run", "engine.ts", "normalize", "function normalize"),
    ("consumer.ts", "lexical-shadow", "blockScope", "consumer.ts", "format", "const format"),
    ("View.tsx", "jsx-expression", "View", "engine.ts", "format", "const format"),
)
MODULES = (
    ("consumer.ts", "barrel", "facade.ts"),
    ("consumer.ts", "named-default", "engine.ts"),
    ("consumer.ts", "type-only", "engine.ts"),
    ("consumer.ts", "esm-side-effect", "bridge.mts"),
    ("facade.ts", "renamed", "engine.ts"),
    ("facade.ts", "star", "flags.ts"),
    ("View.tsx", "tsx-import", "engine.ts"),
)
DECLARATIONS = (
    ("engine.ts", "interface Formatter", "Formatter", "interface"),
    ("engine.ts", "type Payload", "Payload", "type_alias"),
    ("engine.ts", "enum Mode", "Mode", "enum"),
    ("engine.ts", "function normalize", "normalize", "function"),
    ("engine.ts", "const format", "format", None),
    ("engine.ts", "function render", "render", "function"),
    ("engine.ts", "class DefaultFormatter", "DefaultFormatter", "class"),
    ("engine.ts", "readonly prefix", "prefix", None),
    ("engine.ts", "write(text: string): string {", "write", "method"),
    ("View.tsx", "function View", "View", "function"),
    ("bridge.mts", "function esmEntry", "esmEntry", "function"),
    ("bridge.cts", "function cjsEntry", "cjsEntry", "function"),
    ("extras.ts", "namespace Billing", "Billing", None),
    ("extras.ts", "function quote", "quote", "function"),
    ("extras.ts", "abstract class Base", "Base", "class"),
    ("extras.ts", "class Concrete", "Concrete", "class"),
    ("extras.ts", "static create", "create", "method"),
)


def git(root, *args):
    subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)


def fixture_line(filename, needle):
    lines = (FIXTURE / filename).read_text(encoding="utf-8").splitlines()
    matches = [index for index, line in enumerate(lines, 1) if needle in line]
    if len(matches) != 1:
        raise AssertionError(f"{filename}: expected one source marker for {needle!r}")
    return matches[0]


def identity(node):
    return (node["path"], node["name"], node["line"])


class TypeScriptNavigationAcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        cls.root = Path(workspace.name)
        cls.source = cls.root / "src"
        shutil.copytree(FIXTURE, cls.source, ignore=shutil.ignore_patterns("README.md", "adversarial"))
        git(cls.root, "init", "--quiet")
        git(cls.root, "add", "--", "src")
        # A same-named lookalike outside the Git index must not create a symbol.
        (cls.source / "untracked.ts").write_text("function normalize() {}", encoding="utf-8")
        cls.graph = build_graph(cls.root, allow=("src",))
        cls.nodes = {node["id"]: node for node in cls.graph["nodes"]}
        cls.edges = cls.graph["edges"]

    def test_common_declarations_have_language_and_source_identity(self):
        self.assertEqual(self.graph["skipped"], [])
        self.assertEqual(self.graph["diagnostics"], [])
        for filename, marker, name, kind in DECLARATIONS:
            target = (f"src/{filename}", name, fixture_line(filename, marker))
            with self.subTest(target=target):
                matches = [n for n in self.nodes.values() if n.get("line") and identity(n) == target]
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]["language"], "typescript")
                if kind:
                    self.assertEqual(matches[0]["kind"], kind)
        paths = {node["path"] for node in self.nodes.values() if node["kind"] == "file"}
        self.assertNotIn("src/untracked.ts", paths)

    def test_relative_imports_and_reexports_link_the_intended_local_files(self):
        links = {(self.nodes[e["source"]]["path"], e["line"], self.nodes[e["target"]]["path"])
                 for e in self.edges if e["relation"] == "imports"}
        expected = {(f"src/{source}", fixture_line(source, f"module: {marker}"), f"src/{target}")
                    for source, marker, target in MODULES}
        self.assertEqual(links, expected)

    def test_calls_match_exact_source_lines_and_target_declarations(self):
        calls = [(self.nodes[e["source"]]["name"], e["path"], e["line"],
                  identity(self.nodes[e["target"]]))
                 for e in self.edges if e["relation"] == "calls"]
        for source, marker, caller, target_file, name, declaration in CALLS:
            target = (f"src/{target_file}", name, fixture_line(target_file, declaration))
            line = fixture_line(source, f"// call: {marker}")
            with self.subTest(site=(source, line), target=target):
                at_site = [c for c in calls if c[1:3] == (f"src/{source}", line)]
                self.assertEqual(at_site, [(caller, f"src/{source}", line, target)])

    def test_ambiguous_and_dynamic_calls_never_fall_back_to_name_only(self):
        for marker in ("parameter", "receiver", "computed"):
            source = "consumer.ts"
            line = fixture_line(source, f"// unresolved: {marker}")
            with self.subTest(site=(source, line)):
                self.assertFalse(any(e["relation"] == "calls" and
                                     (e["path"], e["line"]) == (f"src/{source}", line)
                                     for e in self.edges))
                sites = [s for s in self.graph["call_sites"]
                         if (s["path"], s["line"]) == (f"src/{source}", line)]
                if marker != "computed":
                    self.assertEqual(len(sites), 1)
                for site in sites:
                    self.assertEqual(site["resolution"], "unresolved")
                    self.assertTrue(site.get("reason"))
                    self.assertGreater(site["byte_column"], 0)

    def test_malformed_typescript_keeps_good_neighbors_and_reports_source_location(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "broken.ts").write_text(
                "export function bad() { const x = ; }\nexport function recover() {}\n",
                encoding="utf-8",
            )
            (root / "healthy.ts").write_text("export function healthy() {}\n", encoding="utf-8")
            git(root, "init", "--quiet")
            git(root, "add", "--", "broken.ts", "healthy.ts")
            graph = build_graph(root, allow=("broken.ts", "healthy.ts"))
        self.assertEqual(graph["skipped"], [])
        mistakes = [d for d in graph["diagnostics"] if d["reason"] == "syntax_error"]
        self.assertTrue(mistakes)
        self.assertTrue(all(d["path"] == "broken.ts" and d["line"] == 1 and d["byte_column"] > 0
                            for d in mistakes))
        self.assertTrue({"recover", "healthy"} <= {n["name"] for n in graph["nodes"]})

    def test_cli_output_is_repeatable_and_query_reads_saved_typescript_links(self):
        first, second = self.root / "first.json", self.root / "second.json"
        for output in (first, second):
            subprocess.run(
                (*CLI, "build", "--repo", str(self.root), "--allow", "src", "--output", str(output)),
                check=True, capture_output=True,
            )
        self.assertEqual(first.read_bytes(), second.read_bytes())
        response = subprocess.run(
            (*CLI, "query", "--graph", str(first), "--symbol", "normalize",
             "--direction", "in", "--relation", "calls"),
            check=True, capture_output=True,
        )
        found = json.loads(response.stdout)["matches"]
        self.assertEqual(len(found), 1)
        callers = {(item["neighbor"]["name"], item["edge"]["path"], item["edge"]["line"])
                   for item in found[0]["incoming"]}
        self.assertEqual(callers, {
            ("format", "src/engine.ts", fixture_line("engine.ts", "// call: arrow")),
            ("write", "src/engine.ts", fixture_line("engine.ts", "// call: class-local")),
            ("run", "src/consumer.ts", fixture_line("consumer.ts", "// call: namespace")),
        })


    def test_cyclic_barrels_resolve_a_unique_export_without_recursing_forever(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = {
                "a.ts": 'export * from "./b.js";',
                "b.ts": 'export * from "./a.js"; export function ready() { return true; }',
                "usage.ts": 'import { ready } from "./a.js"; export function start() { return ready(); }',
            }
            for name, code in sources.items():
                (root / name).write_text(code, encoding="utf-8")
            git(root, "init", "--quiet")
            git(root, "add", "--", *sources)
            response = subprocess.run(
                (*CLI, "build", "--repo", str(root),
                 *(part for source in sources for part in ("--allow", source)),
                 "--output", str(root / "graph.json")),
                check=True, capture_output=True, timeout=15,
            )
            self.assertEqual(response.returncode, 0)
            graph = json.loads((root / "graph.json").read_bytes())
        nodes = {n["id"]: n for n in graph["nodes"]}
        calls = [(nodes[e["source"]]["name"], nodes[e["target"]]["path"], nodes[e["target"]]["name"])
                 for e in graph["edges"] if e["relation"] == "calls"]
        self.assertEqual(calls, [("start", "b.ts", "ready")])

    def test_many_modules_resolve_neighbor_targets_without_global_guessing(self):
        # Each module deliberately exports the same name. Only the import can identify its target.
        count = 240
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "src"
            src.mkdir()
            (src / "module000.ts").write_text(
                "export function relay(): number { return 0; }\n", encoding="utf-8"
            )
            for index in range(1, count):
                (src / f"module{index:03}.ts").write_text(
                    f'import {{ relay as previous }} from "./module{index - 1:03}.js";\n'
                    "export function relay(): number { return previous() + 1; }\n",
                    encoding="utf-8",
                )
            git(root, "init", "--quiet")
            git(root, "add", "--", "src")
            graph = build_graph(root, allow=("src",))
        self.assertEqual(graph["diagnostics"], [])
        self.assertEqual(graph["skipped"], [])
        nodes = {n["id"]: n for n in graph["nodes"]}
        expected = {(f"src/module{i:03}.ts", f"src/module{i-1:03}.ts") for i in range(1, count)}
        for relation in ("imports", "calls"):
            with self.subTest(relation=relation):
                actual = [(nodes[e["source"]]["path"], nodes[e["target"]]["path"])
                          for e in graph["edges"] if e["relation"] == relation]
                self.assertEqual(len(actual), len(expected))
                self.assertEqual(set(actual), expected)



class TypeScriptAdversarialAcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        cls.root = Path(workspace.name)
        cls.source = cls.root / "src"
        shutil.copytree(FIXTURE / "adversarial", cls.source, ignore=shutil.ignore_patterns("README.md"))
        git(cls.root, "init", "--quiet")
        git(cls.root, "add", "--", "src")
        cls.graph = build_graph(cls.root, allow=("src",))
        cls.nodes = {n["id"]: n for n in cls.graph["nodes"]}

    def _line(self, name, marker):
        lines = (self.source / name).read_text(encoding="utf-8").splitlines()
        labels = ("resolves", "unresolved", "observed")
        needles = tuple(f"// {label}: {marker}" for label in labels)
        hits = [i for i, line in enumerate(lines, 1) if any(needle in line for needle in needles)]
        self.assertEqual(len(hits), 1)
        return hits[0]

    def _calls_at(self, name, marker):
        line = self._line(name, marker)
        return [e for e in self.graph["edges"] if e["relation"] == "calls" and
                (e["path"], e["line"]) == (f"src/{name}", line)]

    def test_nested_function_takes_precedence_over_module_declaration(self):
        calls = self._calls_at("scope.ts", "nested")
        self.assertEqual(len(calls), 1)
        target = self.nodes[calls[0]["target"]]
        declaration = (self.source / "scope.ts").read_text(encoding="utf-8").splitlines()
        self.assertIn("// declaration: nested", declaration[target["line"] - 1])
        self.assertEqual((target["path"], target["name"]), ("src/scope.ts", "run"))

    def test_shadowing_temporal_dead_zone_erased_and_ambiguous_bindings_are_conservative(self):
        expectations = (
            ("scope.ts", "temporal"),
            ("scope.ts", "destructured"),
            ("scope.ts", "catch"),
            ("scope.ts", "reassigned"),
            ("releases.ts", "external-package"),
            ("releases.ts", "type-only"),
            ("releases.ts", "star-ambiguity"),
        )
        for filename, marker in expectations:
            with self.subTest(filename=filename, marker=marker):
                self.assertEqual(self._calls_at(filename, marker), [])
                sites = [s for s in self.graph["call_sites"]
                         if (s["path"], s["line"]) == (f"src/{filename}", self._line(filename, marker))]
                self.assertEqual(len(sites), 1)
                self.assertEqual(sites[0]["resolution"], "unresolved")
                self.assertTrue(sites[0].get("reason"))

    def test_commonjs_runtime_suffix_points_to_cts_without_choosing_tsx_decoy(self):
        calls = self._calls_at("releases.ts", "cjs-and-extension")
        targets = {(self.nodes[e["target"]]["path"], self.nodes[e["target"]]["name"]) for e in calls}
        self.assertIn(("src/wire.cts", "ready"), targets)
        self.assertTrue(targets <= {("src/wire.cts", "ready"), ("src/choice.ts", "chosen")})
        imports = {self.nodes[e["target"]]["path"] for e in self.graph["edges"]
                   if e["relation"] == "imports" and e["path"] == "src/releases.ts"}
        self.assertIn("src/wire.cts", imports)
        self.assertNotIn("src/choice.tsx", imports)

    def test_modern_typescript_constructs_parse_without_losing_surrounding_symbols(self):
        self.assertEqual(self.graph["diagnostics"], [])
        self.assertEqual(self.graph["skipped"], [])
        expected = {"ElementOf", "KeyOf", "Account", "total", "add", "settings", "fallback", "notify"}
        names = {n["name"] for n in self.nodes.values() if n.get("path") == "src/modern.ts"}
        self.assertEqual(expected - names, set())
        tsx = {n["name"] for n in self.nodes.values() if n.get("path") == "src/modern-view.tsx"}
        self.assertTrue({"choose", "Panel", "Screen"} <= tsx)
        line = self._line("modern.ts", "optional")
        conditional = [s for s in self.graph["call_sites"]
                       if (s["path"], s["line"]) == ("src/modern.ts", line)]
        self.assertEqual(len(conditional), 1)
        self.assertTrue(conditional[0]["conditional"])
        self.assertEqual(conditional[0]["resolution"], "unresolved")


    def test_top_level_calls_have_a_stable_file_owner_even_without_declarations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "boot.ts").write_text(
                "function boot(): number { return 1; }\n"
                "boot();\n"
                "export const started = boot();\n",
                encoding="utf-8",
            )
            (root / "call-only.ts").write_text("external();\n", encoding="utf-8")
            git(root, "init", "--quiet")
            git(root, "add", "--", "boot.ts", "call-only.ts")
            graph = build_graph(root, allow=("boot.ts", "call-only.ts"))
        nodes = {n["id"]: n for n in graph["nodes"]}
        sites = {(s["path"], s["line"]): s for s in graph["call_sites"]}
        for path, line in (("boot.ts", 2), ("call-only.ts", 1)):
            with self.subTest(path=path, line=line):
                self.assertIn((path, line), sites)
                self.assertEqual(nodes[sites[path, line]["caller"]]["kind"], "file")
                self.assertEqual(nodes[sites[path, line]["caller"]]["path"], path)
        self.assertIn(("boot.ts", 3), sites)
        self.assertEqual(sites["call-only.ts", 1]["resolution"], "unresolved")
        edges = [e for e in graph["edges"] if e["relation"] == "calls"]
        self.assertFalse(any(e["path"] == "call-only.ts" for e in edges))
        for edge in edges:
            self.assertEqual((nodes[edge["target"]]["path"], nodes[edge["target"]]["name"]),
                             ("boot.ts", "boot"))


    def test_default_parameter_does_not_resolve_to_a_function_body_binding(self):
        calls = self._calls_at("scope.ts", "default-initializer")
        self.assertLessEqual(len(calls), 1)
        for edge in calls:
            target = self.nodes[edge["target"]]
            text = (self.source / "scope.ts").read_text(encoding="utf-8").splitlines()
            self.assertTrue(text[target["line"] - 1].startswith("export function stable"))
