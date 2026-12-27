"""Compiler trial must be explicitly selectable and fail closed."""

from pathlib import Path
import shutil
import unittest

from tools.source_map.adapters import catalog


class JsxCompilerRegistrationTest(unittest.TestCase):
    def test_explicit_profile_requires_trusted_runtime_paths(self):
        self.assertIn("jsx-tsx-compiler", catalog.PROFILES)
        with self.assertRaisesRegex(ValueError, "node and compiler"):
            catalog.load_batch_profiles("jsx-tsx-compiler", [], repo_root=Path.cwd())

    def test_rejects_compiler_from_analyzed_repository(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            with self.assertRaisesRegex(ValueError, "outside the inspected repository"):
                catalog.load_batch_profiles("jsx-tsx-compiler", ["compiler=" + str(root / "typescript.js"),
                                                            "node=/trusted/node"], repo_root=root)

    def test_jsx_and_tsx_never_route_to_the_legacy_reader(self):
        import tempfile
        from tools.source_map.pipeline.build import build_graph
        for filename in ("Widget.tsx", "Widget.jsx", "WIDGET.TSX"):
            with self.subTest(filename=filename):
                self.assertIsNone(catalog.select_adapter(Path(filename)))
                self.assertIn("require the JS/TS compiler", catalog.required_compiler_error(Path(filename)))
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            _fixture(repo)
            with self.assertRaisesRegex(ValueError, "JSX/TSX files require the JS/TS compiler"):
                build_graph(repo, allow=("src",))
        self.assertIsNotNone(catalog.select_adapter(Path("plain.ts")))
        self.assertIsNotNone(catalog.select_adapter(Path("plain.js")))


def _fixture(root):
    import subprocess
    files = {
        "src/helpers.ts": "export function makeTitle(value: string) { return value; }\n",
        "src/Card.jsx": "export function Card() { return null; }\n",
        "src/Page.tsx": (
            'import { Card as Tile } from "./Card";\n'
            'import { makeTitle } from "./helpers";\n'
            'import { Outside } from "../private";\n'
            "export function Page() {\n"
            '    const name = makeTitle("hello");\n'
            "    return <><Tile /><Outside />{name}</>;\n"
            "}\n"
        ),
        "Types/contract.d.ts": "export function convert(text: string): number;\n",
        "Types/Probe.tsx": 'import { convert } from "./contract";\n'
                          'export enum Status { Ready }\n'
                          'export namespace Values { export const first = 1; }\n'
                          'export function run() { return convert("one"); }\n'
                          'export default () => [1].map(() => convert("nested"));\n'
                          'class Worker { getFiles = () => []; }\n'
                          'export function list(worker: Worker) { return worker.getFiles(); }\n',
        "private.tsx": "export function Outside() { return null; }\n",
    }
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(root), "add", "--", *files], check=True, capture_output=True)


def _verify_graph(test, graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    test.assertNotIn("private.tsx", {node.get("path") for node in nodes.values()})
    edges = [(edge["line"], nodes[edge["target"]]["path"], nodes[edge["target"]]["name"])
             for edge in graph["edges"] if edge["relation"] == "calls" and edge["path"] == "src/Page.tsx"]
    test.assertCountEqual(edges, [(5, "src/helpers.ts", "makeTitle"), (6, "src/Card.jsx", "Card")])
    sites = {site["name"]: site for site in graph["call_sites"] if site["path"] == "src/Page.tsx"}
    test.assertEqual(sites["Tile"]["kind"], "jsx_component")
    test.assertEqual(sites["Outside"]["resolution"], "unresolved")
    edges = {(edge["specifier"], nodes[edge["target"]]["path"]) for edge in graph["edges"]
             if edge["relation"] == "imports" and edge["path"] == "src/Page.tsx"}
    test.assertEqual(edges, {("./Card", "src/Card.jsx"), ("./helpers", "src/helpers.ts")})


class JsxCompilerIntegrationTest(unittest.TestCase):
    def test_compiler_resolves_tsx_jsx_and_ts_in_one_scoped_batch(self):
        import os
        import tempfile
        from tools.source_map.pipeline.build import build_graph
        node = os.environ.get("KB_TEST_JSX_NODE")
        compiler = os.environ.get("KB_TEST_JSX_COMPILER")
        if not (node and compiler):
            self.skipTest("Provide an approved TypeScript compiler and Node")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            _fixture(repo)
            profiles = catalog.load_batch_profiles("jsx-tsx-compiler",
                                                  ["node=" + node, "compiler=" + compiler], repo_root=repo)
            _verify_graph(self, build_graph(repo, allow=("src",), batch_adapters=profiles))

    def test_real_compiler_labels_declaration_only_targets(self):
        import os
        import tempfile
        from tools.source_map.pipeline.build import build_graph
        node = os.environ.get("KB_TEST_JSX_NODE")
        compiler = os.environ.get("KB_TEST_JSX_COMPILER")
        if not (node and compiler):
            self.skipTest("Provide an approved TypeScript compiler and Node")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            _fixture(repo)
            profiles = catalog.load_batch_profiles("jsx-tsx-compiler",
                                                  ["node=" + node, "compiler=" + compiler], repo_root=repo)
            graph = build_graph(repo, allow=("Types",), batch_adapters=profiles)
        self.assertTrue({("Status", "enum"), ("Ready", "enum_member"), ("Values", "namespace")}
                        <= {(n["name"], n["kind"]) for n in graph["nodes"]})
        nodes = {n["id"]: n for n in graph["nodes"]}
        linked = [e for e in graph["edges"] if e["path"] == "Types/Probe.tsx" and e["relation"] == "calls"
                  and nodes[e["target"]]["name"] == "convert"]
        self.assertEqual([(nodes[e["source"]]["name"], e["target_evidence"]) for e in linked],
                         [("run", "declaration_only"), ("<anonymous>", "declaration_only")])
        self.assertIn("default", {n["name"] for n in nodes.values()})
        self.assertTrue(any(e["relation"] == "calls" and nodes[e["source"]]["name"] == "list"
                            and nodes[e["target"]]["name"] == "getFiles" for e in graph["edges"]))
        self.assertEqual(graph["call_sites"][0]["target_evidence"], "declaration_only")

    def test_js_ts_only_bundle_runs_without_roslyn_or_node_on_path(self):
        import json
        import os
        import subprocess
        import sys
        import tempfile
        plugin = os.environ.get("KB_TEST_JSX_PLUGIN")
        if not plugin:
            self.skipTest("Stage a JS/TS-only preview bundle")
        launcher = Path(plugin) / "skills/init/run.py"
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            _fixture(repo)
            git = shutil.which("git")
            self.assertIsNotNone(git)
            env = os.environ | {"PATH": str(Path(git).parent),
                                "NODE_OPTIONS": "--require invalid-and-untrusted"}
            result = subprocess.run(
                [sys.executable, "-I", "-S", str(launcher), "--repo", str(repo), "--allow", "src"],
                capture_output=True, text=True, check=False, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((Path(plugin) / "preview/roslyn").exists())
            _verify_graph(self, json.loads((repo / "docs/kb/source-map.json").read_text(encoding="utf-8")))

    def test_csharp_only_bundle_reports_missing_js_ts_before_writing_output(self):
        import os
        import subprocess
        import sys
        import tempfile
        plugin = os.environ.get("KB_TEST_INIT_PLUGIN")
        if not plugin:
            self.skipTest("Stage the C#-only preview bundle")
        plugin_path = Path(plugin)
        if (plugin_path / "preview/jsx-compiler").exists():
            self.skipTest("Requires a C#-only bundle")
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory).resolve()
            repo = scratch / "repo"
            _fixture(repo)
            result = subprocess.run(
                [sys.executable, "-I", "-S", str(plugin_path / "skills/init/run.py"),
                 "--repo", str(repo), "--allow", "src", "--cache", str(scratch / "cache")],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("typescript", result.stderr)
            self.assertIn("Run kb:setup first", result.stderr)
            self.assertFalse((repo / "docs/kb/source-map.json").exists())
