"""Focused wire checks for the scoped Vue compiler profile."""

import json
import os
import unittest
from unittest.mock import patch

from tools.source_map.adapters.catalog import load_batch_profiles
from tools.source_map.adapters.web.vue.compiler.adapter import _decode, explicit_adapter


class VueCompilerWireTest(unittest.TestCase):
    def setUp(self):
        self.source = b"<template>\r\n" + "😀<Child />\r\n</template>".encode()
        self.sources = {"src/View.vue": self.source}
        self.record = {
            "blocks": [["template", 0, "observed"]],
            "imports": [],
            "registrations": None,
            "tags": [["Child", 14, True, None, True]],
            "diagnostics": [],
        }

    def decode(self):
        return _decode(json.dumps({"src/View.vue": self.record}).encode(), self.sources, 3)

    def test_validated_utf16_offsets_preserve_utf8_position(self):
        facts = self.decode()["src/View.vue"].facts.resolver_data
        self.assertEqual(facts.compiler_version, 3)
        self.assertEqual(facts.tags[0].location, (2, 5))
        self.assertTrue(facts.tags[0].conditional)

    def test_rejects_mid_surrogate_position_and_unknown_file(self):
        self.record["tags"][0][1] = 13
        with self.assertRaisesRegex(ValueError, "invalid source-map facts"):
            self.decode()
        with self.assertRaisesRegex(ValueError, "invalid source-map facts"):
            _decode(json.dumps({"other.vue": self.record}).encode(), self.sources, 3)

    def test_invalid_explicit_profile_never_uses_legacy_or_starts_helper(self):
        with patch("tools.source_map.adapters.web.vue.compiler.adapter.subprocess.Popen") as start:
            with self.assertRaisesRegex(ValueError, "Vue compiler requires"):
                load_batch_profiles("vue-compiler", ["version=2"])
        start.assert_not_called()


    def test_vue3_does_not_discard_imports_for_non_tag_setup_bindings(self):
        env = {key: os.environ.get(variable) for key, variable in {
            "node": "KB_TEST_VUE_NODE", "vue": "KB_TEST_VUE3_COMPILER",
            "typescript": "KB_TEST_VUE_TYPESCRIPT",
        }.items()}
        if not all(env.values()):
            self.skipTest("Provide trusted Vue 3 and TypeScript runtimes")
        body = """<template><Panel /></template>
<script setup lang="ts">
import _Hidden from "./Panel.vue";
import $Internal from "./Panel.vue";
import Ä from "./Panel.vue";
import Panel from "./Panel.vue";
</script>"""
        adapter = explicit_adapter({**env, "version": "3"})
        result = adapter.extract({
            "src/Setup.vue": body.encode(),
            "src/Panel.vue": b"<template><b/></template>",
        })
        facts = result["src/Setup.vue"].facts.resolver_data
        self.assertEqual(len(facts.imports), 4)
        self.assertEqual(list(facts.registrations), ["Panel"])
        self.assertEqual([tag.name for tag in facts.tags], ["Panel"])

    def test_selected_compiler_does_not_fall_back_if_input_reappears(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.source_map.pipeline.build import _read_inputs

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "Reappeared.vue").write_text("<template><b/></template>", encoding="utf-8")
            with patch("tools.source_map.pipeline.build.read_file_facts") as legacy:
                row, = _read_inputs(root, ["Reappeared.vue"], {}, {".vue"})
            legacy.assert_not_called()
            self.assertEqual(row.record, "compiler_input_unavailable")

    def test_vue2_literal_tag_resolves_via_registry_despite_v_for_name(self):
        env = {key: os.environ.get(variable) for key, variable in {
            "node": "KB_TEST_VUE_NODE", "vue": "KB_TEST_VUE2_COMPILER",
            "typescript": "KB_TEST_VUE_TYPESCRIPT",
        }.items()}
        if not all(env.values()):
            self.skipTest("Provide trusted Vue 2 and TypeScript runtimes")
        adapter = explicit_adapter({**env, "version": "2"})
        result = adapter.extract({"src/Wrap.vue": b"""
<template><div><todo v-for="(todo, index) in entries" :key="index"/></div></template>
<script>import Todo from './Todo.vue'; export default {components: {Todo}};</script>
"""})
        tag, = result["src/Wrap.vue"].facts.resolver_data.tags
        self.assertEqual((tag.name, tag.reason, tag.conditional), ("todo", None, True))
