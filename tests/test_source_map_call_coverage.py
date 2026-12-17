from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.graph import build_graph


class CSharpCallCoverageTest(unittest.TestCase):
    def build(self, source):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        subprocess.run(["git", "-C", str(root), "init", "--quiet"], check=True)
        files = {"Case.cs": source} if isinstance(source, str) else source
        for path, text in files.items():
            (root / path).write_text(text, encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "add", "--", *files], check=True,
                       capture_output=True)
        return build_graph(root, allow=tuple(files))

    def calls(self, graph):
        nodes = {n["id"]: n for n in graph["nodes"]}
        return [(nodes[e["source"]], nodes[e["target"]], e) for e in graph["edges"]
                if e["relation"] == "calls"]

    def test_four_surfaces_with_correct_local_function_ownership(self):
        source = (Path(__file__).parent / "fixtures/source-map/CallableCoverage.cs").read_text()
        graph = self.build(source)
        calls = self.calls(graph)
        self.assertEqual([(a["name"], b["name"], e["line"]) for a, b, e in calls], [
            ("Run", "Finish", 22), ("Run", "Finish", 23), ("Run", "Log", 24),
            ("Run", "Hint", 25), ("Run", "Hint", 26), ("Run", "Hint", 27),
            ("Run", "Hint", 28), ("Run", "Record", 29), ("Run", "Later", 30),
            ("Run", "Recurse", 41), ("Run", "Inside", 44),
            ("Later", "Hint", 33), ("Later", "Finish", 34), ("Recurse", "Recurse", 39),
            ("Inside", "Finish", 43), ("Shadow", "Finish", 51),
        ])
        self.assertEqual([b["line"] for a, b, e in calls if b["name"] == "Hint"], [9, 10, 10, 11, 10])
        self.assertEqual([e["line"] for _, _, e in calls if e.get("conditional")], [25, 26])
        locals_ = [n for n in graph["nodes"] if n["kind"] == "local_function"]
        self.assertEqual([n["name"] for n in locals_], ["Later", "Recurse", "Inside"])
        unresolved = [s for s in graph["call_sites"] if s.get("resolution") == "unresolved"]
        self.assertEqual([(s["line"], s["reason"]) for s in unresolved], [(50, "shadowed_callable")])

    def test_literal_and_declared_argument_types_disambiguate_overloads(self):
        graph = self.build('namespace Demo; class C { '
                           'void Pick(int x) {} void Pick(string x) {} '
                           'void Run(int n, string text) { Pick(1); Pick("a"); Pick(n); Pick(text); } }')
        self.assertEqual([b["parameters"][0]["declared_type"] for _, b, _ in self.calls(graph)],
                         ["int", "string", "int", "string"])

    def test_unique_arity_selects_zero_argument_overload(self):
        graph = self.build('class C { void Pick() {} void Pick(int x) {} void Run() { Pick(); } }')
        self.assertEqual([(b["name"], b.get("parameters", [])) for _, b, _ in self.calls(graph)],
                         [("Pick", [])])

    def test_unknown_argument_and_generic_candidate_stay_unresolved(self):
        for declarations, call in (
            ('void Pick(int x) {} void Pick(string x) {}', 'Pick(Get());'),
            ('void Pick(object x) {} void Pick<T>(T x) {}', 'Pick(1);'),
            ('void Pick(int x = 0) {}', 'Pick();'),
            ('void Pick(params int[] xs) {}', 'Pick(1);'),
        ):
            with self.subTest(call=call, declarations=declarations):
                graph = self.build('class C { dynamic Get() => new object(); ' + declarations
                                   + ' void Run() { ' + call + ' } }')
                picks = [b for _, b, _ in self.calls(graph) if b["name"] == "Pick"]
                self.assertEqual(picks, [])
                sites = [s for s in graph["call_sites"] if s["name"] == "Pick"]
                self.assertEqual(len(sites), 1)
                self.assertEqual(sites[0].get("resolution"), "unresolved")

    def test_local_function_shadowing_and_sibling_visibility(self):
        graph = self.build('class C { void Pick() {} void Run() { '
                           '{ void Pick() {} Pick(); } Pick(); } }')
        self.assertEqual([b["kind"] for _, b, _ in self.calls(graph)], ["local_function", "method"])

    def test_capture_is_shadowed_by_local_function_parameter(self):
        graph = self.build('namespace D; class A { public void Go() {} } '
                           'class B { public void Go() {} } class C { '
                           'void Run(A item, B other) { void Local(B item) { item.Go(); } Local(other); } }')
        calls = self.calls(graph)
        local_go = [(b["enclosing_types"], e) for a, b, e in calls if a["name"] == "Local"]
        self.assertEqual(len(local_go), 1)
        self.assertEqual(local_go[0][0], ["D.B"])

    def test_conditional_complex_receiver_is_observed_without_guessing(self):
        graph = self.build('class C { C Next => this; void Go() {} void Run(C x) { x.Next?.Go(); } }')
        self.assertEqual(self.calls(graph), [])
        self.assertEqual(len(graph["call_sites"]), 1)
        self.assertTrue(graph["call_sites"][0].get("conditional"))
        self.assertEqual(graph["call_sites"][0].get("resolution"), "unresolved")

    def test_own_static_bare_call_does_not_resolve_instance_member(self):
        graph = self.build('class C { static void Static() {} void Instance() {} '
                           'static void Run() { Static(); } }')
        self.assertEqual([b["name"] for _, b, _ in self.calls(graph)], ["Static"])

    def test_unsigned_and_long_literals_use_magnitude_not_suffix_alone(self):
        for literal in ("4294967296U", "9223372036854775808L"):
            with self.subTest(literal=literal):
                graph = self.build('class C { void Pick(uint x) {} void Pick(ulong x) {} '
                                   'void Run() { Pick(' + literal + '); } }')
                self.assertEqual([b["parameters"][0]["declared_type"] for _, b, _ in self.calls(graph)],
                                 ["ulong"])

    def test_invalid_capture_before_declaration_does_not_guess_receiver_type(self):
        # Syntax-only negative: Roslyn reports CS0841 even if Local is invoked later.
        graph = self.build('namespace N; class A { public void Go() {} } class C { '
                           'void Run(A input) { void Local() { receiver.Go(); } '
                           'A receiver = input; Local(); } }')
        self.assertEqual([(a["name"], b["name"]) for a, b, _ in self.calls(graph)],
                         [("Run", "Local")])

    def test_pattern_for_and_deconstruction_delegate_bindings_shadow_methods(self):
        for body in (
            'if (value is System.Action Pick) { Pick(); } this.Pick();',
            'for (System.Action Pick = action; false;) { Pick(); } this.Pick();',
            'var (Pick, count) = (action, 1); Pick(); this.Pick();',
            'if (Try(out var Pick)) { Pick(); } this.Pick();',
        ):
            with self.subTest(body=body):
                graph = self.build('class C { void Pick() {} bool Try(out System.Action action) { '
                                   'action = () => {}; return true; } '
                                   'void Run(object value, System.Action action) { ' + body + ' } }')
                picks = [(a["name"], b["name"], e) for a, b, e in self.calls(graph) if b["name"] == "Pick"]
                self.assertEqual(len(picks), 1)
                unresolved = [s for s in graph["call_sites"] if s["name"] == "Pick"
                              and s["resolution"] == "unresolved"]
                self.assertEqual(len(unresolved), 1)
                self.assertEqual(unresolved[0]["reason"], "shadowed_callable")

    def test_relative_system_type_spelling_does_not_bypass_namespace_shadowing(self):
        graph = self.build('namespace N.System { public class Int32 {} } namespace N { '
                           'class C { void Pick(int x) {} void Pick(System.Int32 x) {} '
                           'void Run(System.Int32 value) { Pick(value); } } }')
        self.assertEqual([b["parameters"][0]["declared_type"] for _, b, _ in self.calls(graph)],
                         ["System.Int32"])

    def test_local_function_inside_unsupported_lambda_does_not_capture_outer_field(self):
        graph = self.build('namespace N; class A { public void Go() {} } '
                           'class B { public void Go() {} } class C { A item; void Run() { '
                           'System.Action<B> callback = item => { void Local() { item.Go(); } Local(); }; } }')
        self.assertEqual(self.calls(graph), [])
        self.assertFalse(any(node["kind"] == "local_function" for node in graph["nodes"]))

    def test_typed_receiver_chain_uses_each_members_declaration_scope(self):
        graph = self.build({
            "Domain.cs": "namespace Domain; public class Worker { public void Go() {} } "
            "public class Team { public Worker Lead { get; } = new Worker(); } "
            "public class Order { public Team Team = new Team(); }",
            "Caller.cs": "namespace App; class Worker { public void Go() {} } "
            "class Runner { void Run(Domain.Order order) { order.Team.Lead.Go(); } }",
        })
        calls = self.calls(graph)
        self.assertEqual([(a["path"], a["name"], b["path"], b["name"]) for a, b, _ in calls],
                         [("Caller.cs", "Run", "Domain.cs", "Go")])

    def test_receiver_chain_does_not_guess_when_intermediate_type_is_unproven(self):
        graph = self.build(
            "class Worker { public void Go() {} } "
            "class Bag { public dynamic Unknown { get; set; } "
            "public static Worker Shared { get; } = new Worker(); } "
            "class Runner { void Go() {} void Run(Bag bag) { "
            "bag.Unknown.Go(); Bag.Shared.Go(); } }"
        )
        self.assertEqual(self.calls(graph), [])
        self.assertEqual([(s["receiver"], s["resolution"]) for s in graph["call_sites"]],
                         [("bag.Unknown", "unresolved"), ("Bag.Shared", "unresolved")])

    def test_conditional_build_keeps_sites_but_not_unqualified_call_edges(self):
        graph = self.build(
            "class C { void Gone() {} void Go() {}\n"
            "void Run() {\n#if FEATURE\nGone();\n#else\nGo();\n#endif\nGo();\n}\n"
            "void Control() { Go(); } }"
        )
        self.assertEqual([(a["name"], b["name"]) for a, b, _ in self.calls(graph)],
                         [("Control", "Go")])
        self.assertEqual([(s["line"], s.get("reason")) for s in graph["call_sites"][:-1]],
                         [(4, "unknown_build_configuration"), (6, "unknown_build_configuration"),
                          (8, "unknown_build_configuration")])
        self.assertEqual([(d["line"], d["reason"]) for d in graph["diagnostics"]],
                         [(3, "unknown_build_configuration")])

    def test_conditional_member_can_change_cross_file_target(self):
        graph = self.build({
            "Worker.cs": "class Worker { public void Go(long n) {}\n"
                         "#if FEATURE\npublic void Go(int n) {}\n#endif\n}",
            "Caller.cs": "class C { void Run(Worker worker) { worker.Go(1); } }",
        })
        self.assertEqual(self.calls(graph), [])
        self.assertEqual(graph["call_sites"][0]["resolution"], "unresolved")
        conditional_method = next(n for n in graph["nodes"] if n.get("line") == 3)
        self.assertTrue(conditional_method["configuration_dependent"])

    def test_executable_properties_are_reported_without_wrong_call_owners(self):
        graph = self.build(
            "class C {\nint Go() => 1;\n"
            "int Getter { get { return Go(); } }\n"
            "int Expr => Go();\n"
            "static int Make() => 1;\n"
            "int Initializer { get; } = Make();\n"
            "int Auto { get; set; }\n}"
        )
        self.assertEqual([(d["line"], d["reason"]) for d in graph["diagnostics"]],
                         [(3, "unsupported_property_body"), (4, "unsupported_property_body"),
                          (6, "unsupported_property_body")])
        self.assertEqual(self.calls(graph), [])

    def test_nullable_struct_plain_receiver_does_not_bind_underlying_method(self):
        graph = self.build({
            "Value.cs": "namespace Demo; public struct W { public void Go() {} } "
            "public static class Extensions { public static void Go(this W? w) {} }",
            "Caller.cs": "namespace Demo; class C { W? field = default; W? Property => field; "
            "void Run(W? parameter) { W? local = parameter; "
            "parameter.Go(); local.Go(); field.Go(); Property.Go(); } "
            "void Conditional(W? value) { value?.Go(); } void Ordinary(W value) { value.Go(); } }",
        })
        self.assertEqual([(a["name"], b["name"], e.get("conditional", False))
                          for a, b, e in self.calls(graph)],
                         [("Conditional", "Go", True), ("Ordinary", "Go", False)])
        sites = [s for s in graph["call_sites"] if s.get("reason") == "nullable_value_receiver"]
        self.assertEqual([s["receiver"] for s in sites], ["parameter", "local", "field", "Property"])
        self.assertTrue(all(s["resolution"] == "unresolved" for s in sites))

    def test_nullable_record_struct_is_not_treated_as_nullable_reference(self):
        graph = self.build(
            "#nullable enable\n"
            "record struct V { public void Go() {} } record R { public void Go() {} } "
            "static class Extensions { public static void Go(this V? value) {} } "
            "class C { void Value(V? v) { v.Go(); v?.Go(); } "
            "void Reference(R? r) { r.Go(); } }"
        )
        self.assertEqual([(a["name"], e.get("conditional", False)) for a, _, e in self.calls(graph)],
                         [("Value", True), ("Reference", False)])
        self.assertEqual(graph["call_sites"][0].get("reason"), "nullable_value_receiver")
