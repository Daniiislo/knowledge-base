"""Product CLI acceptance for approved Vue 2 and Vue 3 compiler runtimes."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


PANEL = b"<template><div>panel</div></template>\n"
SETUP = b"\xef\xbb\xbf" + (
    "<template>\r\n"
    "  <main>\r\n"
    '    Tiếng Việt 🔎 <Panel :is="choice" />\r\n'
    '    <component :is="choice" />\r\n'
    "    <div v-pre><Panel /></div>\r\n"
    "    <!-- <Panel /> -->\r\n"
    "    <TypesOnly />\r\n"
    "    <Outside />\r\n"
    "  </main>\r\n"
    "</template>\r\n"
    '<script setup lang="ts">\r\n'
    "import Panel from './Panel.vue'\r\n"
    "import type TypesOnly from './Panel.vue'\r\n"
    "import Outside from '../private/Outside.vue'\r\n"
    "import ignoredAlias from '@/PrivateAlias.vue'\r\n"
    "const choice = Panel\r\n"
    "</script>\r\n"
    "<style>.panel { color: navy; }</style>\r\n"
).encode("utf-8")
OPTIONS = b"""<template>
  <main>
    <local-panel />
    <local-panel :is="choice" />
    <component :is="choice" />
    <div v-pre><local-panel /></div>
  </main>
</template>
<script>
import Panel from "./Panel.vue"
export default { components: { LocalPanel: Panel }, data() { return { choice: null } } }
</script>
"""
MALFORMED = b"""<template><div><Panel /></template>
<script setup>import Panel from './Panel.vue'</script>
"""
OPAQUE = b"""<template lang="pug">Panel</template>
<script setup>import Panel from './Panel.vue'</script>
"""
SHADOWED = b"""<template><main><Panel v-for="Panel in items" :key="Panel" /></main></template>
<script setup>import Panel from './Panel.vue'; const items = []</script>
"""


def _coordinates(source, marker):
    offset = source.index(marker)
    return source.count(b"\n", 0, offset) + 1, offset - source.rfind(b"\n", 0, offset)


def _fixture(repo):
    sources = {
        "src/Setup.vue": SETUP,
        "src/Options.vue": OPTIONS,
        "src/Panel.vue": PANEL,
        "src/Malformed.vue": MALFORMED,
        "src/Opaque.vue": OPAQUE,
        "src/Shadowed.vue": SHADOWED,
        "private/Outside.vue": PANEL,
        "vue.config.js": b"throw new Error('must not load project Vue config')",
        "vite.config.js": b"throw new Error('must not load project Vite config')",
        "babel.config.js": b"throw new Error('must not load project Babel config')",
    }
    for name, source in sources.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source)
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", "add", "--", *sources],
                   check=True, capture_output=True)


def _build(repo, outfile, options=()):
    argv = [sys.executable, "-B", "-m", "tools.source_map", "build",
            "--repo", str(repo), "--allow", "src", "--output", str(outfile)]
    if options:
        argv.extend(("--adapter", "vue-compiler"))
        for option in options:
            argv.extend(("--adapter-option", option))
    return subprocess.run(argv, capture_output=True, text=True, check=False)


class VueCompilerRequiredTest(unittest.TestCase):
    def test_explicit_profile_without_runtime_fails_before_output(self):
        with TemporaryDirectory() as folder:
            repo = Path(folder)
            _fixture(repo)
            output = repo / "graph.json"
            result = _build(repo, output, ("version=3",))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("compiler", result.stderr.lower())
            self.assertFalse(output.exists())

    def test_compiler_from_analyzed_repository_is_rejected(self):
        with TemporaryDirectory() as folder:
            repo = Path(folder)
            _fixture(repo)
            output = repo / "graph.json"
            result = _build(repo, output, (
                "version=3", f"vue={repo / 'vue.config.js'}",
                f"typescript={repo / 'babel.config.js'}", f"node={repo / 'node.exe'}",
            ))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("outside the inspected repository", result.stderr)
            self.assertFalse(output.exists())


class VueCompilerGraphTest(unittest.TestCase):
    def _graph(self, major):
        node = os.environ.get("KB_TEST_VUE_NODE")
        typescript = os.environ.get("KB_TEST_VUE_TYPESCRIPT")
        vue = os.environ.get(f"KB_TEST_VUE{major}_COMPILER")
        if not (node and typescript and vue):
            self.skipTest(f"Provide the approved Node, TypeScript and Vue {major} compiler paths")
        with TemporaryDirectory() as folder:
            repo = Path(folder)
            _fixture(repo)
            first, repeat = repo / "first.json", repo / "repeat.json"
            options = (f"version={major}", f"node={node}", f"vue={vue}", f"typescript={typescript}")
            for output in (first, repeat):
                result = _build(repo, output, options)
                self.assertEqual(result.returncode, 0, result.stderr)
            raw = first.read_bytes()
            self.assertEqual(raw, repeat.read_bytes())
        return json.loads(raw), raw

    def _nodes_and_edges(self, graph):
        by_id = {node["id"]: node for node in graph["nodes"]}
        by_path = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
        self.assertNotIn("private/Outside.vue", by_path)
        self.assertTrue(all(node["language"] == "vue" for node in by_path.values()))
        component_edges = [
            (edge["path"], edge["line"], edge["byte_column"], by_id[edge["target"]]["path"])
            for edge in graph["edges"] if edge["relation"] == "uses_vue_component"
        ]
        return by_id, by_path, component_edges

    def test_vue3_script_setup_preserves_graph_contract_and_v3_is_prop(self):
        graph, raw = self._graph(3)
        by_id, nodes, edges = self._nodes_and_edges(graph)
        self.assertCountEqual([e for e in edges if e[0] == "src/Setup.vue"], [
            ("src/Setup.vue", *_coordinates(SETUP, b"<Panel :is"), "src/Panel.vue"),
        ])
        self.assertFalse(any(edge[0] in ("src/Malformed.vue", "src/Opaque.vue", "src/Shadowed.vue") for edge in edges))
        file = nodes["src/Setup.vue"]
        self.assertEqual(file["vue_blocks"][0], {
            "kind": "template", "line": 1, "byte_column": 4, "status": "observed",
        })
        self.assertEqual([block["kind"] for block in file["vue_blocks"]], ["template", "script", "style"])
        self.assertIn("unsupported_template", [block["status"] for block in nodes["src/Opaque.vue"]["vue_blocks"]])
        self.assertTrue(any(item["path"] == "src/Malformed.vue" for item in graph["diagnostics"]))
        imports = {(item["line"], item["byte_column"]): item for item in file["vue_imports"]}
        panel = imports[_coordinates(SETUP, b"import Panel")]
        self.assertEqual(by_id[panel["target"]]["path"], "src/Panel.vue")
        self.assertEqual(panel["resolution"], "resolved")
        self.assertIs(imports[_coordinates(SETUP, b"import type")]["type_only"], True)
        self.assertEqual(imports[_coordinates(SETUP, b"import Outside")]["resolution"], "unresolved")
        self.assertTrue(any(edge["relation"] == "vue_import" and edge["path"] == "src/Setup.vue"
                            and by_id[edge["target"]]["path"] == "src/Panel.vue"
                            for edge in graph["edges"]))
        self.assertNotIn(b"@/PrivateAlias", raw)
        self.assertNotIn(b"../private/Outside", raw)

    def test_vue2_options_registration_does_not_resolve_dynamic_is(self):
        graph, _ = self._graph(2)
        by_id, nodes, edges = self._nodes_and_edges(graph)
        self.assertCountEqual([e for e in edges if e[0] == "src/Options.vue"], [
            ("src/Options.vue", *_coordinates(OPTIONS, b"<local-panel />"), "src/Panel.vue"),
        ])
        self.assertFalse(any(edge[0] == "src/Setup.vue" for edge in edges))
        source = nodes["src/Options.vue"]
        self.assertEqual([block["kind"] for block in source["vue_blocks"]], ["template", "script"])
        imports = [edge for edge in graph["edges"] if edge["relation"] == "vue_import"
                   and edge["path"] == "src/Options.vue"]
        self.assertEqual([(edge["line"], edge["byte_column"], by_id[edge["target"]]["path"])
                          for edge in imports], [(*_coordinates(OPTIONS, b"import Panel"), "src/Panel.vue")])
        component = next(e for e in graph["edges"]
                         if e["path"] == "src/Options.vue" and e["relation"] == "uses_vue_component")
        self.assertEqual(component["registration_name"], "LocalPanel")
        self.assertEqual((component["registration_line"], component["registration_byte_column"]),
                         _coordinates(OPTIONS, b"LocalPanel: Panel"))

    def test_staged_init_runner_uses_requested_compiler_without_project_config(self):
        for major, source, marker in ((2, "Options", b"<local-panel />"), (3, "Setup", b"<Panel :is")):
            with self.subTest(major=major):
                plugin = os.environ.get(f"KB_TEST_VUE{major}_PLUGIN")
                if not plugin:
                    self.skipTest(f"Stage a Vue {major} preview build to run the packaged init helper")
                launcher = (Path(plugin) / "skills" / "init" / "run.py").resolve()
                with TemporaryDirectory() as folder:
                    repo = Path(folder)
                    _fixture(repo)
                    result = subprocess.run(
                        [sys.executable, "-I", "-S", str(launcher), "--repo", str(repo),
                         "--allow", "src", "--vue-major", str(major)],
                        check=False, capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    graph = json.loads((repo / "docs/kb/source-map.json").read_bytes())
                _, _, edges = self._nodes_and_edges(graph)
                expected = OPTIONS if major == 2 else SETUP
                self.assertIn((f"src/{source}.vue", *_coordinates(expected, marker), "src/Panel.vue"), edges)
