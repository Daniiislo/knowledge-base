"""Vue SFC fixture: CLI exact byte positions and bounded component links."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


MAIN = b'\xef\xbb\xbf<template>\r\n' + """<div>
  <template v-if="show">
    <span>Tiếng Việt</span><child-widget :show="show" />
    <local-alias />
    <pascal-only />
    <KebabOnly />
    <unbound />
    <div v-pre><child-widget /></div>
    <div v-html="value"><child-widget /></div>
    <slot><child-widget /></slot>
    <template v-slot:foo><child-widget /></template>
    <component is="ChildWidget" />
    <child-widget :[selector]="value" />
    <child-widget :is="target" />
    <child-widget v-bind="props" />
    <child-widget :title="'<fake-component />'" />
    <!-- <child-widget /> -->
    {{ "<child-widget />" }}
    <script>const hidden = "<child-widget />";</script>
    <svg><path /></svg>
    <div />
  </template>
</div>
</template>
<script>
import ChildWidget from './ChildWidget.vue'
import PascalOnly from "./ChildWidget.vue";
import KebabOnly from "./ChildWidget.vue";
import Data from "./module.js";
import Missing from "./Ghost.vue?raw";
import External from "@/Outside.vue";
export default {
  components: {
    ChildWidget, localAlias: ChildWidget, PascalOnly,
    'kebab-only': KebabOnly,
    Unbound: () => import("./ChildWidget.vue"),
    path: ChildWidget, div: ChildWidget,
  },
}
</script>
<style>.child { color: #123; }</style>
""".encode("utf-8")

SOURCES = {
    "src/App.vue": MAIN,
    "src/ChildWidget.vue": b"<template><div>child</div></template>",
    "src/Setup.vue": b"""<template><ChildWidget /></template>
<script setup>import ChildWidget from "./ChildWidget.vue";</script>""",
    "src/Computed.vue": b"""<template><ChildWidget /></template>
<script>import ChildWidget from "./ChildWidget.vue";
export default { components: {...extra, ChildWidget} };</script>""",
    "src/Duplicate.vue": b"""<template><ChildWidget /></template>
<script>import ChildWidget from "./ChildWidget.vue"; export default {components:{ChildWidget}};</script>
<script>export default {};</script>""",
    "src/Inline.vue": """<template><child-widget /></template><script lang="ts">import ChildWidget from "./ChildWidget.vue"; export default {components:{ChildWidget}};</script>""".encode("utf-8"),
    "src/NoSuffix.vue": b"""<template><ChildWidget /></template><script>import ChildWidget from "./ChildWidget"; export default {components:{ChildWidget}};</script>""",
    "src/module.js": b"export default function pref() {}",
    "ext/Outside.vue": b"<template><div>outside</div></template>",
}


def coordinates(source: bytes, token: bytes) -> tuple[int, int]:
    at = source.index(token)
    return source.count(b"\n", 0, at) + 1, at - source.rfind(b"\n", 0, at)


class VueNavigationTest(unittest.TestCase):
    def test_registration_and_template_fail_closed(self) -> None:
        from tools.source_map.adapters.web.vue.extract import read_file_facts

        for code in (
            br"export default {components:{Ghost}, \u0063omponents: replacement};",
            br"export default {components:{Ghost, \u0047host: replacement}};",
            b"export default {components:{Ghost}, __proto__: replacement};",
            b"export default {components:{Ghost, constructor: replacement}};",
        ):
            with self.subTest(code=code):
                source = b"<template><Ghost/></template><script>import Ghost from './Ghost.vue';" + code + b"</script>"
                facts = read_file_facts(source).resolver_data
                self.assertIsNone(facts.registrations)
                self.assertEqual(facts.imports[0].default_binding, "Ghost")

        for change in (b"Ghost = shadow;", b"const Ghost = shadow;", b"({Ghost} = shadow);"):
            with self.subTest(change=change):
                source = (b"<template><Ghost/></template><script>import Ghost from './Ghost.vue';"
                          + change + b"export default {components:{Ghost}};</script>")
                facts = read_file_facts(source).resolver_data
                self.assertEqual(facts.imports[0].specifier, "./Ghost.vue")
                self.assertIsNone(facts.imports[0].default_binding)
                self.assertIn("Ghost", facts.registrations)

        mark = read_file_facts(
            b'<template><main><Ghost v-html.trim="x"><Ghost/></Ghost>'
            b'<Ghost v-bind:is.sync="x"/><Ghost v-bind.prop="x"/>'
            b'<img src=/img/picture.svg /><Ghost/></main></template>'
        )
        self.assertFalse(mark.diagnostics)
        self.assertEqual([tag.reason for tag in mark.resolver_data.tags],
                         ["dynamic_component_selector", "dynamic_component_selector", None])
        pug = read_file_facts(
            b'<template lang="pug">div #[Ghost] {{/opaque/}}</template>'
            b'<script>import Ghost from "./Ghost.vue"; export default {components:{Ghost}};</script>'
        )
        self.assertFalse(pug.diagnostics)
        self.assertEqual([block.status for block in pug.resolver_data.blocks], ["unsupported_template", "observed"])
        self.assertEqual(pug.resolver_data.imports[0].specifier, "./Ghost.vue")
        self.assertFalse(pug.resolver_data.tags)

    def test_vue_exact_cli(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, content in SOURCES.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            left, right = root / "left.json", root / "right.json"
            for output in (left, right):
                subprocess.run(
                    (sys.executable, "-B", "-m", "tools.source_map", "build", "--repo", str(root),
                     "--allow", "src", "--output", str(output)),
                    check=True, capture_output=True,
                )
            raw = left.read_bytes()
            self.assertEqual(raw, right.read_bytes())
            graph = json.loads(raw)
        nodes = {node["id"]: node for node in graph["nodes"]}
        views = {node["path"]: node for node in nodes.values() if node.get("language") == "vue"}
        self.assertEqual(len(views), 7)

        refs = [(edge["path"], edge["line"], edge["byte_column"], nodes[edge["target"]]["path"])
                for edge in graph["edges"] if edge["relation"] == "uses_vue_component"]
        self.assertCountEqual(refs, [
            ("src/App.vue", *coordinates(MAIN, b"<child-widget :show"), "src/ChildWidget.vue"),
            ("src/App.vue", *coordinates(MAIN, b"<local-alias"), "src/ChildWidget.vue"),
            ("src/App.vue", *coordinates(MAIN, b"<pascal-only"), "src/ChildWidget.vue"),
            ("src/App.vue", *coordinates(MAIN, b"<child-widget :title"), "src/ChildWidget.vue"),
            ("src/Inline.vue", *coordinates(SOURCES["src/Inline.vue"], b"<child-widget"), "src/ChildWidget.vue"),
        ])
        modules = [(edge["path"], edge["line"], edge["byte_column"], nodes[edge["target"]]["path"])
                   for edge in graph["edges"] if edge["relation"] == "vue_import"]
        self.assertCountEqual(modules, [
            ("src/App.vue", *coordinates(MAIN, b"import ChildWidget"), "src/ChildWidget.vue"),
            ("src/App.vue", *coordinates(MAIN, b"import PascalOnly"), "src/ChildWidget.vue"),
            ("src/App.vue", *coordinates(MAIN, b"import KebabOnly"), "src/ChildWidget.vue"),
            ("src/App.vue", *coordinates(MAIN, b"import Data"), "src/module.js"),
            ("src/Computed.vue", *coordinates(SOURCES["src/Computed.vue"], b"import ChildWidget"), "src/ChildWidget.vue"),
            ("src/Inline.vue", *coordinates(SOURCES["src/Inline.vue"], b"import ChildWidget"), "src/ChildWidget.vue"),
        ])
        app = views["src/App.vue"]
        self.assertEqual(app["vue_blocks"][0]["byte_column"], 4)
        ref_by_pos = {(ref["line"], ref["byte_column"]): ref for ref in app["vue_components"]}
        self.assertEqual(ref_by_pos[coordinates(MAIN, b"<KebabOnly")]["reason"], "no_local_registration")
        self.assertEqual(ref_by_pos[coordinates(MAIN, b"<child-widget :is")]["reason"], "dynamic_component_selector")
        self.assertEqual(ref_by_pos[coordinates(MAIN, b"<child-widget :[selector]")]["reason"], "dynamic_component_selector")
        self.assertNotIn(coordinates(MAIN, b"<path"), ref_by_pos)
        self.assertEqual(views["src/Setup.vue"]["vue_components"][0]["reason"], "script_registration_not_verified")
        self.assertNotIn(b"?raw", raw)
        self.assertNotIn(b"@/Outside", raw)
