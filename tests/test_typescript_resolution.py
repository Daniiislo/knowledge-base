"""Focused regressions for TypeScript binding and declaration provenance."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.graph import build_graph


def graph_for(source: str) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        subprocess.run(["git", "-C", directory, "init", "--quiet"], check=True)
        (root / "sample.ts").write_text(source, encoding="utf-8")
        subprocess.run(["git", "-C", directory, "add", "sample.ts"],
                       check=True, capture_output=True)
        return build_graph(root, allow=("sample.ts",))


class TypeScriptResolutionTest(unittest.TestCase):
    def test_instance_constructor_uses_origin_scope(self):
        graph = graph_for("""class Thing { play() {} }
const value = new Thing();
function run() {
    class Thing { play() {} }
    value.play();
}""")
        nodes = {node["id"]: node for node in graph["nodes"]}
        call = next(edge for edge in graph["edges"] if edge["relation"] == "calls" and edge["line"] == 5)
        self.assertEqual(nodes[call["target"]]["line"], 1)

    def test_function_reassignment_destructuring_and_loop_are_not_ignored(self):
        graph = graph_for("""function wired() {}
function destructured() {}
function loop() {}
declare const replacement: () => void;
wired = replacement;
({ target: destructured } = { target: replacement });
for (loop of [replacement]) loop();
wired();
destructured();""")
        hits = {edge["line"] for edge in graph["edges"] if edge["relation"] == "calls"}
        self.assertTrue({7, 8, 9}.isdisjoint(hits))
        sites = {site["line"]: site for site in graph["call_sites"]}
        for line in (7, 8, 9):
            self.assertEqual(sites[line]["reason"], "reassigned_binding")

    def test_escape_identifier_masks_an_outer_name(self):
        graph = graph_for(r"""function ping() {}
function run() {
    const \u0070ing = () => 1;
    return ping();
}""")
        nodes = {node["id"]: node for node in graph["nodes"]}
        call = next(edge for edge in graph["edges"] if edge["relation"] == "calls")
        self.assertEqual(nodes[call["target"]]["line"], 3)

    def test_overload_signature_is_not_selected_as_executable_target(self):
        graph = graph_for("""class Runner {
    play(value: string): string;
    play(value: number): string;
    play(value: unknown): string { return String(value); }
    run() { return this.play(1); }
}""")
        nodes = {node["id"]: node for node in graph["nodes"]}
        call = next(edge for edge in graph["edges"] if edge["relation"] == "calls" and edge["line"] == 5)
        self.assertEqual(nodes[call["target"]]["line"], 4)


    def test_class_and_object_this_stay_in_the_correct_scope(self):
        graph = graph_for("""class Engine {
    static start() {}
    start() {}
    static { this.start(); }
    config = { fire() { this.start(); }, start() {} };
}
class RealName { static run() {} }
const Other = class RealName {
    static run() {}
    start() { RealName.run(); }
};""")
        nodes = {node["id"]: node for node in graph["nodes"]}
        targets = {edge["line"]: nodes[edge["target"]]["line"] for edge in graph["edges"]
                   if edge["relation"] == "calls"}
        self.assertEqual(targets, {4: 2, 10: 9})
        self.assertTrue(any(call["line"] == 5 and call["resolution"] == "unresolved"
                            for call in graph["call_sites"]))

    def test_written_class_members_are_not_linked_to_original_methods(self):
        graph = graph_for("""class Engine { static start() {} tick() {} run() { this.tick(); } }
declare const replacement: () => void;
Engine.start = replacement;
Engine.start();
const engine = new Engine();
engine.tick = replacement;
engine.tick();""")
        calls = {site["line"]: site for site in graph["call_sites"]}
        self.assertEqual({line: calls[line]["reason"] for line in (1, 4, 7)},
                         {line: "reassigned_class_member" for line in (1, 4, 7)})

    def test_default_and_callback_have_distinct_owners_and_scopes(self):
        graph = graph_for("""function outer() {}
function run(v = outer()) {
    function outer() {}
    [1].map(() => outer());
}""")
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = {edge["line"]: (nodes[edge["source"]]["name"], nodes[edge["target"]]["line"])
                 for edge in graph["edges"] if edge["relation"] == "calls"}
        self.assertEqual(calls, {2: ("run", 1), 4: ("<anonymous>", 3)})

    def test_namespace_qualified_write_is_seen_by_an_import_alias(self):
        graph = graph_for("""import * as ns from "./sample";
import { Engine as Local } from "./sample";
export class Engine { static start() {} }
declare const replacement: () => void;
ns.Engine.start = replacement;
Local.start();""")
        call = next(call for call in graph["call_sites"] if call["line"] == 6)
        self.assertEqual(call["reason"], "reassigned_class_member")
