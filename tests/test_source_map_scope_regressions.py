from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.graph import build_graph


class CSharpScopeRegressionTest(unittest.TestCase):
    def build(self, source):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        subprocess.run(["git", "-C", str(root), "init", "--quiet"], check=True)
        (root / "Probe.cs").write_text(source, encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "add", "--", "Probe.cs"], check=True,
                       capture_output=True)
        return build_graph(root, allow=("Probe.cs",))

    def call_owners(self, graph):
        nodes = {node["id"]: node for node in graph["nodes"]}
        owners = {edge["target"]: nodes[edge["source"]]["qualified_name"]
                  for edge in graph["edges"] if edge["relation"] == "method"}
        return [(edge["line"], owners[edge["target"]]) for edge in graph["edges"]
                if edge["relation"] == "calls"]

    def reference_targets(self, graph, name):
        nodes = {node["id"]: node for node in graph["nodes"]}
        return [nodes[e["target"]]["qualified_name"] for e in graph["edges"]
                if e["relation"] == "references" and nodes[e["source"]]["name"] == name]

    def test_relative_qualified_receiver_and_type_use_prefer_lexical_namespace(self):
        graph = self.build(
            "namespace A { public class Target { public void Go() {} } }\n"
            "namespace X.A { public class Target { public void Go() {} } }\n"
            "namespace X { class Caller { public void Run(A.Target x) { x.Go(); } } }")
        self.assertEqual(self.call_owners(graph), [(3, "X.A.Target")])
        self.assertEqual(self.reference_targets(graph, "Run"), ["X.A.Target"])

    def test_unmodeled_namespace_alias_does_not_bind_unrelated_absolute_name(self):
        graph = self.build(
            "namespace A { public class Target { public void Go() {} } }\n"
            "namespace B { public class Target { public void Go() {} } }\n"
            "namespace X { using A = global::B; class Caller { "
            "public void Run(A.Target x) { x.Go(); } } }")
        self.assertEqual(self.call_owners(graph), [])
        self.assertEqual(self.reference_targets(graph, "Run"), [])
        self.assertEqual(len(graph["call_sites"]), 1)

    def test_global_and_unshadowed_qualified_calls_keep_working(self):
        graph = self.build(
            "namespace A { public class Target { public void Go() {} } }\n"
            "namespace X.A { public class Target { public void Go() {} } }\n"
            "namespace X { class Caller { public void Run(global::A.Target x) { x.Go(); } } }\n"
            "namespace Y { class Caller { public void Run(A.Target x) { x.Go(); } } }")
        self.assertEqual(self.call_owners(graph), [(3, "A.Target"), (4, "A.Target")])

    def test_foreach_unknown_binding_shadows_field_only_inside_loop(self):
        graph = self.build(
            "namespace A { public class Target { public void Go() {} }\n"
            "public class Other { public void Go() {} }\n"
            "class Caller { A.Target x; public void Run(Other[] items) {\n"
            "x.Go();\nforeach (var x in items) { x.Go(); }\nx.Go();\n} } }")
        self.assertEqual(self.call_owners(graph), [(4, "A.Target"), (6, "A.Target")])
        self.assertEqual(len(graph["call_sites"]), 3)

    def test_foreach_deconstruction_names_shadow_fields_only_inside_loop(self):
        for left, collection in (("var (x,y)", "(Other,Other)[]"),
                                 ("(Other x, Other y)", "(Other,Other)[]"),
                                 ("var (x,(y,z))", "(Other,(Other,Other))[]")):
            with self.subTest(left=left):
                graph = self.build(
                    "namespace A { public class Target { public void Go() {} }\n"
                    "public class Other { public void Go() {} }\n"
                    "class Caller { A.Target x; A.Target y; public void Run(" + collection + " items) {\n"
                    "x.Go(); y.Go();\nforeach (" + left + " in items) { x.Go(); y.Go(); }\n"
                    "x.Go(); y.Go();\n} } }")
                self.assertEqual(self.call_owners(graph), [(4, "A.Target"), (4, "A.Target"),
                                                           (6, "A.Target"), (6, "A.Target")])
                self.assertEqual(len(graph["call_sites"]), 6)

    def test_generic_nested_type_does_not_capture_nongeneric_import(self):
        graph = self.build(
            "using A; namespace A { public class Target {} }\n"
            "namespace B { class Outer { public class Target<T> {} public Target Value; } }")
        self.assertEqual(self.reference_targets(graph, "Value"), ["A.Target"])

    def test_nested_type_precedes_imported_type_for_field_reference(self):
        graph = self.build(
            "using A;\nnamespace A { public class Target {} }\n"
            "namespace B { class Outer { public class Target {} public Target Value; } }")
        self.assertEqual(self.reference_targets(graph, "Value"), ["B.Outer.Target"])

    def test_enclosing_nested_type_shadows_import_in_nested_caller(self):
        graph = self.build(
            "using A; namespace A { public class Target {} }\n"
            "namespace B { class Outer { public class Target {} "
            "class Inner { public Target Value; } } }")
        self.assertEqual(self.reference_targets(graph, "Value"), ["B.Outer.Target"])

    def test_class_and_method_type_parameters_block_imported_receiver_type(self):
        for declaration in (
            "class Caller<Target> where Target : A.Other { public void Run(Target x) { x.Go(); } }",
            "class Caller { public void Run<Target>(Target x) where Target : A.Other { x.Go(); } }",
        ):
            with self.subTest(declaration=declaration):
                graph = self.build(
                    "using A; namespace A { public class Target { public void Go() {} } "
                    "public class Other { public void Go() {} } }\nnamespace B { " + declaration + " }")
                self.assertEqual(self.call_owners(graph), [])
                self.assertEqual(len(graph["call_sites"]), 1)

    def test_relative_qualified_constructor_uses_lexical_namespace(self):
        graph = self.build(
            "namespace A { public class Target { public Target() {} } }\n"
            "namespace X.A { public class Target { public Target() {} } }\n"
            "namespace X { class Caller { public void Run() { new A.Target(); } } }")
        nodes = {node["id"]: node for node in graph["nodes"]}
        constructors = {edge["target"]: nodes[edge["source"]]["qualified_name"]
                        for edge in graph["edges"] if edge["relation"] == "defines"}
        self.assertEqual([constructors[e["target"]] for e in graph["edges"]
                          if e["relation"] == "calls"], ["X.A.Target"])

    def test_awaited_generic_method_result_does_not_bind_imported_type(self):
        graph = self.build(
            "using A; using System.Threading.Tasks;\n"
            "namespace A { public class Target { public void Go() {} } "
            "public class Other { public void Go() {} } }\n"
            "namespace B { interface IFactory { Task<Target> Fetch<Target>(Target item); } "
            "class Caller { public async Task Run(IFactory factory, A.Other other) { "
            "var result = await factory.Fetch(other); result.Go(); } } }")
        self.assertEqual(self.call_owners(graph), [])
        self.assertEqual(len(graph["call_sites"]), 2)
