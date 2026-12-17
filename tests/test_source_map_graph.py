from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.graph import build_graph


class SourceGraphTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "--quiet")

    def git(self, *args):
        subprocess.run(
            ["git", "-C", str(self.root), *args], capture_output=True, check=True
        )

    def put(self, path, content, *, track=True):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        if track:
            self.git("add", "--", path)
        return file

    def test_connects_each_method_to_its_file_without_merging_names(self):
        self.put("src/Session.cs", b"class Session { void Hint() {} }")
        self.put("src/Session.ts", b"class Session { Hint() {} }")
        self.put("elsewhere/Other.cs", b"class Other {}")

        graph = build_graph(self.root, allow=("src",))
        files = {node["id"]: node["path"] for node in graph["nodes"] if node["kind"] == "file"}
        methods = {node["id"]: node for node in graph["nodes"] if node["kind"] == "method"}
        linked = {
            (files[edge["source"]], methods[edge["target"]]["path"], edge["line"])
            for edge in graph["edges"]
            if edge["relation"] == "contains" and edge["target"] in methods
        }

        self.assertEqual(len(methods), 2)
        self.assertEqual(
            linked, {("src/Session.cs", "src/Session.cs", 1), ("src/Session.ts", "src/Session.ts", 1)}
        )
        self.assertEqual(set(files.values()), {"src/Session.cs", "src/Session.ts"})

    def test_keeps_ids_when_only_source_line_numbers_change(self):
        self.put("src/Session.cs", b"class Session { void Hint() {} void Hint(int n) {} }")

        def methods():
            return {
                node["id"]: node["line"]
                for node in build_graph(self.root, allow=("src",))["nodes"]
                if node["kind"] == "method"
            }

        before = methods()
        self.put("src/Session.cs", b"\nclass Session { void Hint() {} void Hint(int n) {} }", track=False)
        after = methods()

        self.assertEqual(len(before), 2)
        self.assertEqual(after, {key: line + 1 for key, line in before.items()})

    def test_keeps_unsupported_file_without_declaring_symbols_and_skips_missing_file(self):
        self.put("src/Notes.txt", b"\xff\xfe")
        self.put("src/Deleted.cs", b"class Deleted {}").unlink()

        graph = build_graph(self.root, allow=("src",))

        self.assertEqual([node["path"] for node in graph["nodes"]], ["src/Notes.txt"])
        self.assertEqual(graph["edges"], [])
        self.assertEqual(
            graph["skipped"],
            [
                {"path": "src/Deleted.cs", "reason": "missing"},
                {"path": "src/Notes.txt", "reason": "unsupported_language"},
            ],
        )

    def test_links_csharp_usings_to_one_namespace_not_to_a_file(self):
        self.put("src/Session.cs", b"using Demo.Coaching;\nclass Session {}")
        self.put("src/Coach.cs", b"\nusing Demo.Coaching;\nclass Coach {}")
        self.put("src/Part.cs", b"namespace Demo.Coaching { class Part {} }")

        graph = build_graph(self.root, allow=("src",))
        namespaces = [node for node in graph["nodes"] if node["kind"] == "namespace"]
        imports = [edge for edge in graph["edges"] if edge["relation"] == "imports"]

        self.assertEqual([node["name"] for node in namespaces], ["Demo.Coaching"])
        self.assertEqual({edge["target"] for edge in imports}, {namespaces[0]["id"]})
        self.assertEqual(
            {(edge["path"], edge["line"]) for edge in imports},
            {("src/Session.cs", 1), ("src/Coach.cs", 2)},
        )

    def test_links_csharp_classes_to_declared_namespaces_even_on_the_same_line(self):
        self.put(
            "src/Coaches.cs",
            b"namespace Demo.Live { class Coach {} } namespace Demo.Archive { class Coach {} }",
        )
        self.put("src/Mentor.cs", b"namespace Demo.Live;\nclass Mentor {}")
        self.put("src/Session.cs", b"using Demo.Live;\nclass Session {}")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        namespaces = [node for node in nodes.values() if node["kind"] == "namespace"]
        self.assertCountEqual([node["name"] for node in namespaces], ["Demo.Live", "Demo.Archive"])
        members = [
            (nodes[edge["source"]]["name"], nodes[edge["target"]]["name"],
             edge["path"], edge["line"], edge["target"])
            for edge in graph["edges"]
            if edge["relation"] == "contains" and nodes[edge["source"]]["kind"] == "namespace"
        ]
        self.assertCountEqual(
            [member[:4] for member in members],
            [("Demo.Live", "Coach", "src/Coaches.cs", 1),
             ("Demo.Archive", "Coach", "src/Coaches.cs", 1),
             ("Demo.Live", "Mentor", "src/Mentor.cs", 2)],
        )
        self.assertEqual(len({member[4] for member in members}), 3)
        imports = [edge for edge in graph["edges"] if edge["relation"] == "imports"]
        self.assertEqual([(edge["path"], nodes[edge["target"]]["name"]) for edge in imports],
                         [("src/Session.cs", "Demo.Live")])
        definitions = [
            (edge["path"], nodes[edge["target"]]["name"], edge["line"])
            for edge in graph["edges"]
            if edge["relation"] == "contains" and nodes[edge["target"]]["kind"] == "namespace"
        ]
        self.assertCountEqual(definitions, [
            ("src/Coaches.cs", "Demo.Live", 1),
            ("src/Coaches.cs", "Demo.Archive", 1),
            ("src/Mentor.cs", "Demo.Live", 1),
        ])


    def test_links_csharp_methods_to_the_class_that_declares_them(self):
        self.put(
            "src/Coaches.cs",
            b"namespace Demo.Live; class Coach { void Hint() {} void Hint(int n) {} "
            b"class Nested { void Hint() {} } } class Mentor { void Hint() {} } "
            b"interface ICoach { void Hint(); }",
        )
        self.put("src/Other.ts", b"class Other { Hint() {} }")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        methods = [edge for edge in graph["edges"] if edge["relation"] == "method"]
        ownership = [edge for edge in methods if nodes[edge["source"]]["language"] == "csharp"]
        typescript = [edge for edge in methods if nodes[edge["source"]]["language"] == "typescript"]
        self.assertEqual(
            [(nodes[edge["source"]]["name"], nodes[edge["target"]]["name"], edge["path"],
              nodes[edge["target"]]["language"]) for edge in typescript],
            [("Other", "Hint", "src/Other.ts", "typescript")],
        )
        self.assertCountEqual(
            [
                (nodes[edge["source"]]["kind"], nodes[edge["source"]]["name"],
                 nodes[edge["target"]]["kind"], nodes[edge["target"]]["name"],
                 edge["path"], edge["line"])
                for edge in ownership
            ],
            [("class", name, "method", "Hint", "src/Coaches.cs", 1)
             for name in ("Coach", "Coach", "Nested", "Mentor")],
        )
        self.assertEqual(len({edge["target"] for edge in ownership}), 4)


    def test_records_local_and_conditional_sites_with_exact_callable_ownership(self):
        self.put(
            "src/Session.cs",
            b"class Coach { public void Hint() {} }\n"
            b"class Mentor { public void Hint() {} }\n"
            b"class Session { void Run(Coach coach) {\n"
            b"    coach.Hint(); Finish();\n"
            b"    void Later() { coach.Hint(); }\n"
            b"    System.Action deferred = () => coach.Hint();\n"
            b"    coach?.Hint();\n"
            b"} void Finish() {} }\n",
        )

        graph = build_graph(self.root, allow=("src",))
        caller = next(node["id"] for node in graph["nodes"] if node["name"] == "Run")
        nodes = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual(
            [(nodes[s["caller"]]["name"], s["receiver"], s["name"], s["line"],
              s["byte_column"], s.get("conditional", False), s["resolution"])
             for s in graph["call_sites"]],
            [("Run", "coach", "Hint", 4, 5, False, "resolved"),
             ("Run", None, "Finish", 4, 19, False, "resolved"),
             ("Run", "coach", "Hint", 7, 5, True, "resolved"),
             ("Later", "coach", "Hint", 5, 20, False, "resolved")],
        )
        calls = [e for e in graph["edges"] if e["relation"] == "calls"]
        self.assertEqual([(nodes[e["source"]]["name"], nodes[e["target"]]["name"])
                          for e in calls], [("Run", "Hint"), ("Run", "Finish"),
                                            ("Run", "Hint"), ("Later", "Hint")])


    def test_keeps_csharp_parameter_types_on_the_exact_method_declaration(self):
        self.put(
            "src/Session.cs",
            b"class Session {\n"
            b"    void Run(Demo.Live.Coach coach, Box<int> cache) { coach.Hint(); }\n"
            b"    void Run(Mentor coach) { coach.Hint(); }\n"
            b"}\n",
        )

        graph = build_graph(self.root, allow=("src",))
        methods = {node["id"]: node for node in graph["nodes"] if node["kind"] == "method"}
        self.assertEqual(
            [
                (methods[site["caller"]]["line"], methods[site["caller"]].get("parameters"))
                for site in graph["call_sites"]
            ],
            [
                (2, [{"name": "coach", "declared_type": "Demo.Live.Coach", "line": 2},
                     {"name": "cache", "declared_type": "Box<int>", "line": 2}]),
                (3, [{"name": "coach", "declared_type": "Mentor", "line": 3}]),
            ],
        )
        self.assertFalse(any(edge["relation"] == "calls" for edge in graph["edges"]))


    def test_resolves_only_unique_fully_qualified_zero_argument_calls(self):
        self.put("src/Live.cs", b"namespace Demo.Live; class Coach { public void Hint() {} }")
        self.put("src/Archive.cs", b"namespace Demo.Archive; class Coach { public void Hint() {} }")
        self.put(
            "src/Busy.cs",
            b"namespace Demo.Busy; class Coach { public void Hint() {} public void Hint(int n) {} }",
        )
        self.put(
            "src/Words.cs",
            b"namespace Demo.Words; class Coach { public void Hint(params string[] words) {} }",
        )
        self.put(
            "src/Session.cs",
            b"class Session {\n"
            b"    void Run(Demo.Live.Coach coach, Coach shortName, Demo.Busy.Coach overloaded, "
            b"Demo.Words.Coach variadic) {\n"
            b"        coach.Hint(); shortName.Hint(); overloaded.Hint(); variadic.Hint();\n"
            b"        coach.Hint(1);\n"
            b"    }\n"
            b"}\n",
        )

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual(len(calls), 2)
        self.assertEqual([nodes[e["target"]]["path"] for e in calls], ["src/Live.cs", "src/Busy.cs"])
        edge = calls[0]
        self.assertEqual(
            (nodes[edge["source"]]["name"], nodes[edge["target"]]["name"],
             nodes[edge["target"]]["path"], edge["path"], edge["line"], edge["confidence"]),
            ("Run", "Hint", "src/Live.cs", "src/Session.cs", 3, "INFERRED"),
        )
        self.assertEqual(len(graph["call_sites"]), 5)

    def test_leaves_duplicate_qualified_classes_unresolved(self):
        self.put("src/A.cs", b"namespace Demo.Live; partial class Coach { public void Hint() {} }")
        self.put("src/B.cs", b"namespace Demo.Live; partial class Coach {}")
        self.put("src/Session.cs", b"class Session { void Run(Demo.Live.Coach c) { c.Hint(); } }")
        graph = build_graph(self.root, allow=("src",))
        self.assertEqual(len(graph["call_sites"]), 1)
        self.assertFalse(any(edge["relation"] == "calls" for edge in graph["edges"]))


    def test_resolves_short_parameter_type_only_through_the_callers_using(self):
        self.put("src/Live.cs", b"namespace Demo.Live; class Coach { public void Hint() {} }")
        self.put("src/Archive.cs", b"namespace Demo.Archive; class Coach { public void Hint() {} }")
        self.put("src/Session.cs", b"using Demo.Live; namespace Demo.App; "
                 b"class Session { void Run(Coach coach) { coach.Hint(); } }")
        self.put("src/Other.cs", b"class Other { void Run(Coach coach) { coach.Hint(); } }")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual(
            [(edge["path"], nodes[edge["target"]]["path"]) for edge in calls],
            [("src/Session.cs", "src/Live.cs")],
        )
        self.assertEqual(len(graph["call_sites"]), 2)

    def test_lexical_short_type_resolves_while_ambiguous_imports_stay_unresolved(self):
        self.put("src/Live.cs", b"namespace Demo.Live; class Coach { public void Hint() {} }")
        self.put("src/Archive.cs", b"namespace Demo.Archive; class Coach { public void Hint() {} }")
        self.put("src/Mixed.cs", b"using Demo.Live; using Demo.Archive; "
                 b"class Mixed { void Run(Coach coach) { coach.Hint(); } }")
        self.put("src/Alias.cs", b"using Demo.Live; using Coach = Demo.Archive.Coach; "
                 b"class Alias { void Run(Coach coach) { coach.Hint(); } }")
        self.put("src/Local.cs", b"using Demo.Live; namespace Demo.App; "
                 b"class Local { void Run(Coach coach) { coach.Hint(); } } "
                 b"class Coach { public void Hint() {} }")

        graph = build_graph(self.root, allow=("src",))
        self.assertEqual(len(graph["call_sites"]), 3)
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual([(e["path"], nodes[e["target"]]["path"]) for e in calls],
                         [("src/Local.cs", "src/Local.cs")])
        self.assertEqual([s["resolution"] for s in graph["call_sites"]],
                         ["unresolved", "resolved", "unresolved"])


    def test_source_map_tour_fixture_from_inventory_to_calls(self):
        fixtures = Path(__file__).parent / "fixtures" / "source-map"
        for name in ("SourceMapTour.cs", "NamespacedCoach.cs", "Session.ts"):
            self.put(f"fixture/{name}", (fixtures / name).read_bytes())
        self.put("fixture/Notes.txt", b"Not source code.")
        self.put("fixture/Untracked.cs", b"class Untracked {}", track=False)

        graph = build_graph(self.root, allow=("fixture",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        owners = {
            edge["target"]: nodes[edge["source"]]["name"]
            for edge in graph["edges"] if edge["relation"] == "method"
        }
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual(
            [(edge["line"], owners[edge["target"]], nodes[edge["target"]]["name"])
             for edge in calls],
            [(34, "Coach", "Hint"), (35, "Mentor", "Hint"), (36, "BusyCoach", "Hint"),
             (37, "Coach", "Record"), (38, "Session", "Finish"), (39, "Coach", "Hint"),
             (40, "Coach", "Hint"), (46, "Mentor", "Hint")],
        )
        self.assertEqual([site["line"] for site in graph["call_sites"]], [34, 35, 36, 37, 38, 39, 40, 46])
        self.assertEqual([nodes[e["source"]]["name"] for e in calls],
                         ["Run", "Run", "Run", "Run", "Run", "Run", "Later", "Run"])
        self.assertTrue(all(edge["confidence"] == "INFERRED" for edge in calls))
        self.assertTrue(any(node.get("path") == "fixture/Session.ts" and node["kind"] == "method"
                            for node in nodes.values()))
        self.assertFalse(any(node.get("name") == "Untracked.cs" for node in nodes.values()))
        self.assertEqual(graph["skipped"], [
            {"path": "fixture/Notes.txt", "reason": "unsupported_language"},
        ])


    def test_resolves_local_receiver_from_awaited_interface_return(self):
        self.put("src/IStore.cs", b"using Demo.Domain; namespace Demo.Storage; "
                 b"interface IStore { Task<Session> Load(int id); }")
        self.put("src/Session.cs", b"namespace Demo.Domain; partial class Session {}")
        self.put("src/Session.Hints.cs", b"namespace Demo.Domain; "
                 b"partial class Session { public void Hint() {} }")
        self.put("src/Other.cs", b"namespace Demo.Other; class Session { public void Hint() {} }")
        self.put("src/Handler.cs", b"using Demo.Storage; namespace Demo.App; "
                 b"class Handler(IStore store) { async Task Run() { "
                 b"var session = await store.Load(1); session.Hint(); "
                 b"var unknown = await missing.Load(1); unknown.Hint(); } }")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual(
            [(nodes[edge["source"]]["name"], nodes[edge["target"]]["path"],
              nodes[edge["target"]]["name"], edge["confidence"]) for edge in calls],
            [("Run", "src/IStore.cs", "Load", "INFERRED"),
             ("Run", "src/Session.Hints.cs", "Hint", "INFERRED")],
        )


    def test_await_resolution_prefers_the_callers_namespace_over_imports(self):
        self.put("src/Domain.cs", b"namespace Demo.Domain; "
                 b"class Imported { public void Hint() {} } class Local { public void Hint() {} }")
        self.put("src/Imported.cs", b"namespace Demo.Storage; "
                 b"interface IStore { Task<Demo.Domain.Imported> Load(); }")
        self.put("src/Handler.cs", b"using Demo.Storage; namespace Demo.App; "
                 b"interface IStore { Task<Demo.Domain.Local> Load(); } "
                 b"class Handler(IStore store) { async Task Run() { "
                 b"var session = await store.Load(); session.Hint(); } }")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        owners = {edge["target"]: nodes[edge["source"]]["name"]
                  for edge in graph["edges"] if edge["relation"] == "method"}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual([(nodes[e["target"]]["name"], nodes[e["target"]]["path"]) for e in calls],
                         [("Load", "src/Handler.cs"), ("Hint", "src/Domain.cs")])
        self.assertEqual([(owners[e["target"]], e["type_evidence"]["path"]) for e in calls
                          if "type_evidence" in e],
                         [("Local", "src/Handler.cs")])

    def test_await_result_type_uses_the_contracts_namespace_before_imports(self):
        self.put("src/Imported.cs", b"namespace Demo.Other; class Session { public void Hint() {} }")
        self.put("src/IStore.cs", b"using Demo.Other; namespace Demo.Storage; "
                 b"interface IStore { Task<Session> Load(); }")
        self.put("src/Session.cs", b"namespace Demo.Storage; class Session { public void Hint() {} }")
        self.put("src/Handler.cs", b"using Demo.Storage; namespace Demo.App; "
                 b"class Handler(IStore store) { async Task Run() { "
                 b"var session = await store.Load(); session.Hint(); } }")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual([nodes[e["target"]]["path"] for e in calls], ["src/IStore.cs", "src/Session.cs"])


    def test_bad_source_encoding_does_not_stop_other_csharp_files(self):
        self.put("src/A-Broken.cs", b"class Br\xffoken {}")
        self.put("src/B-Valid.cs", b"namespace Demo; class Valid { public void Run() {} }")

        graph = build_graph(self.root, allow=("src",))
        self.assertIn({"path": "src/A-Broken.cs", "reason": "invalid_source_encoding"},
                      graph["skipped"])
        self.assertTrue(any(node["name"] == "Valid" and node["kind"] == "class"
                            for node in graph["nodes"]))


    def test_awaited_locals_with_the_same_name_are_bound_by_block(self):
        self.put("src/Domain.cs", b"namespace Demo.Domain; "
                 b"class First { public void Hint() {} } class Second { public void Hint() {} }")
        self.put("src/Stores.cs", b"namespace Demo.Storage; "
                 b"interface IFirst { Task<Demo.Domain.First> Load(); } "
                 b"interface ISecond { Task<Demo.Domain.Second> Load(); }")
        self.put("src/Handler.cs", b"using Demo.Storage; namespace Demo.App; "
                 b"class Handler(IFirst first, ISecond second) { async Task Run() {\n"
                 b"    { var item = await first.Load(); item.Hint(); }\n"
                 b"    { var item = await second.Load(); item.Hint(); }\n"
                 b"    { var item = new Demo.Domain.First(); item.Hint(); }\n"
                 b"} }")

        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        owners = {edge["target"]: nodes[edge["source"]]["name"]
                  for edge in graph["edges"] if edge["relation"] == "method"}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual([(edge["line"], owners[edge["target"]]) for edge in calls
                          if "type_evidence" in edge],
                         [(2, "First"), (3, "Second")])
        self.assertEqual([(e["line"], nodes[e["target"]]["name"]) for e in calls],
                         [(2, "Load"), (2, "Hint"), (3, "Load"), (3, "Hint")])
        self.assertEqual([site["line"] for site in graph["call_sites"] if site["name"] == "Hint"],
                         [2, 3, 4])


    def test_reads_csharp_types_and_members_without_treating_locals_as_fields(self):
        fixture = Path(__file__).parent / "fixtures" / "source-map" / "CSharpDeclarations.cs"
        self.put("src/Declarations.cs", fixture.read_bytes())
        self.put("src/Canvas.Other.cs", b"namespace Demo.Shapes; partial class Canvas { int height; }")
        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        types = {
            node["qualified_name"]: node["kind"]
            for node in nodes.values() if "qualified_name" in node
        }
        self.assertEqual(types, {
            "Demo.Shapes.IShape": "interface", "Demo.Shapes.Point": "struct",
            "Demo.Shapes.Label": "record", "Demo.Shapes.Axis": "enum",
            "Demo.Shapes.Draw": "delegate", "Demo.Shapes.Canvas": "class",
            "Demo.Shapes.Canvas.Brush": "class",
        })
        declared = {
            (nodes[edge["source"]]["name"], nodes[edge["target"]]["kind"],
             nodes[edge["target"]]["name"], edge["relation"], edge["line"])
            for edge in graph["edges"]
            if nodes[edge["source"]]["kind"] not in {"file", "namespace"}
        }
        self.assertTrue({
            ("IShape", "property", "Area", "defines", 7),
            ("IShape", "method", "Render", "defines", 8),
            ("Point", "field", "x", "defines", 13),
            ("Point", "field", "y", "defines", 13),
            ("Point", "constructor", "Point", "defines", 14),
            ("Axis", "enum_member", "Vertical", "case_of", 18),
            ("Canvas", "event", "Changed", "defines", 24),
            ("Canvas", "class", "Brush", "contains", 25),
            ("Brush", "property", "Width", "defines", 25),
            ("Canvas", "field", "height", "defines", 1),
        } <= declared)
        self.assertTrue(any(
            nodes[edge["source"]]["name"] == "Demo.Shapes"
            and nodes[edge["target"]]["name"] == "IShape"
            and edge["relation"] == "contains"
            for edge in graph["edges"]
        ))
        self.assertFalse(any(node["name"] == "localOnly" for node in nodes.values()))
        parts = [node for node in nodes.values() if node.get("qualified_name") == "Demo.Shapes.Canvas"]
        self.assertEqual(len(parts), 2)
        self.assertTrue(all(node["is_partial"] for node in parts))


    def test_csharp_type_relations_keep_evidence_and_do_not_guess_ambiguous_imports(self):
        self.put("src/Core.cs", b"namespace Core; class Base {} interface IShape {} class Shape {}")
        self.put("src/Left.cs", b"namespace Left; class Item {}")
        self.put("src/Right.cs", b"namespace Right; class Item {}")
        self.put(
            "src/Canvas.cs",
            b"using Core; using Left; using Right; namespace Demo;\n"
            b"class Canvas : Core.Base, IShape {\n"
            b"    private Shape field;\n"
            b"    public Item Unresolved { get; }\n"
            b"    public Core.Shape Convert(Shape value) => value;\n"
            b"}",
        )
        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        edges = [
            (nodes[e["source"]]["name"], e["relation"], nodes[e["target"]]["name"],
             e["line"], e["type_role"])
            for e in graph["edges"]
            if e["relation"] in {"inherits", "implements", "references"}
        ]
        self.assertCountEqual(edges, [
            ("Canvas", "inherits", "Base", 2, "base"),
            ("Canvas", "implements", "IShape", 2, "base"),
            ("field", "references", "Shape", 3, "declared_type"),
            ("Convert", "references", "Shape", 5, "return_type"),
            ("Convert", "references", "Shape", 5, "parameter_type"),
        ])
        unresolved = next(node for node in nodes.values() if node["name"] == "Unresolved")
        self.assertEqual(unresolved["type_uses"][0]["name"], "Item")


    def test_csharp_call_gate_resolves_this_field_local_and_constructor(self):
        self.put("src/Worker.cs", b"namespace Demo; "
                 b"class Worker { public Worker() {} public void Hint() {} }")
        self.put("src/Runner.cs", b"namespace Demo; class Runner {\n"
                 b"    private Demo.Worker field; public void Ready() {}\n"
                 b"    public void Run() {\n"
                 b"        this.Ready();\n"
                 b"        field.Hint();\n"
                 b"        Demo.Worker local = new Demo.Worker();\n"
                 b"        local.Hint();\n"
                 b"        local.Hint(1);\n"
                 b"    } }")
        graph = build_graph(self.root, allow=("src",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        calls = [edge for edge in graph["edges"] if edge["relation"] == "calls"]
        self.assertEqual(
            [(edge["line"], nodes[edge["target"]]["kind"], nodes[edge["target"]]["name"])
             for edge in calls],
            [(4, "method", "Ready"), (5, "method", "Hint"),
             (6, "constructor", "Worker"), (7, "method", "Hint")],
        )
        self.assertEqual([site["line"] for site in graph["call_sites"]], [4, 5, 6, 7, 8])
