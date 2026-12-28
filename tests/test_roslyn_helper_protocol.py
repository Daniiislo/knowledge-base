"""Optional smoke coverage for a locally built, trusted RoslynHelper.dll."""

import json
import os
from pathlib import Path
import subprocess
import unittest


_HELPER = os.environ.get("KB_TEST_ROSLYN_HELPER")
_REFERENCES = os.environ.get("KB_TEST_ROSLYN_REFERENCE_DIR")


@unittest.skipUnless(_HELPER and _REFERENCES, "local Roslyn helper smoke test not configured")
class RoslynHelperProtocolTest(unittest.TestCase):
    def run_helper(self, sources, **context):
        request = {
            "files": [{"path": path, "text": text} for path, text in sources.items()],
            "references": sorted(str(path) for path in Path(_REFERENCES).glob("*.dll")),
            **context,
        }
        self.assertTrue(request["references"], "an approved SDK reference directory is required")
        return subprocess.run(
            ["dotnet", _HELPER],
            input=json.dumps(request, ensure_ascii=False).encode("utf-8"),
            capture_output=True, timeout=30,
        )

    def test_projects_bind_across_real_references_without_leaking_sibling_symbols(self):
        sources = {
            "App/Call.cs": "class Use { void Run() { Library.Target.Hit(); Other.Hidden.Hit(); } }",
            "Lib/Target.cs": "namespace Library; public class Target { public static void Hit() {} }",
            "Sibling/Hidden.cs": "namespace Other; public class Hidden { public static void Hit() {} }",
        }
        projects = [
            {"name": "App", "paths": ["App/Call.cs"], "dependencies": ["Lib"]},
            {"name": "Lib", "paths": ["Lib/Target.cs"], "dependencies": []},
            {"name": "Sibling", "paths": ["Sibling/Hidden.cs"], "dependencies": []},
        ]
        result = self.run_helper(sources, projects=projects)
        self.assertEqual(result.returncode, 0, result.stderr)
        files = {row["path"]: row for row in json.loads(result.stdout)["files"]}
        calls = files["App/Call.cs"]["calls"]
        self.assertEqual(calls[0]["target_path"], "Lib/Target.cs")
        self.assertIsNone(calls[1]["target_path"])
        projects[1]["dependencies"] = ["App"]
        self.assertEqual(self.run_helper(sources, projects=projects).returncode, 2)

    def test_linked_compile_item_has_one_output_and_preserves_its_call_target(self):
        sources = {
            "App/Call.cs": "class Use { void Run() { Shared.Factory.Make().Hit(); } }",
            "Lib/Target.cs": "namespace Library; public class Target { public void Hit() {} }",
            "Owner/Factory.cs": "namespace Shared; internal class Factory { public static Library.Target Make() => new(); }",
        }
        projects = [
            {"name": "App", "paths": ["App/Call.cs"], "dependencies": ["Lib"],
             "linked_paths": ["Owner/Factory.cs"]},
            {"name": "Lib", "paths": ["Lib/Target.cs"], "dependencies": []},
            {"name": "Owner", "paths": ["Owner/Factory.cs"], "dependencies": ["Lib"]},
        ]
        result = self.run_helper(sources, projects=projects)
        self.assertEqual(result.returncode, 0, result.stderr)
        records = json.loads(result.stdout)["files"]
        self.assertEqual(len(records), 3)
        calls = next(row["calls"] for row in records if row["path"] == "App/Call.cs")
        self.assertEqual({call["name"]: call["target_path"] for call in calls},
                         {"Hit": "Lib/Target.cs", "Make": "Owner/Factory.cs"})
        projects[0]["linked_paths"] = ["Outside.cs"]
        self.assertEqual(self.run_helper(sources, projects=projects).returncode, 2)

    def calls_of(self, source, **context):
        """Return each call of one file as (name, kind, target or reason)."""
        result = self.run_helper({"a.cs": source}, **context)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)["files"][0]
        names = [(entry["kind"], entry["name"], entry["line"]) for entry in record["declarations"]]
        return [(call["name"], call["kind"], names[call["target_index"]] if call["target_index"] is not None
                 else call["reason"]) for call in record["calls"]]

    def test_creation_links_to_the_constructor_or_the_type_that_declares_it(self):
        self.assertEqual(self.calls_of("""class Written { public Written(int x) { } }
class Plain { }
class Primary(int x) { }
record Point(int X);
struct Size { }
class Box<T> { }
static class Use {
  static object[] Make() => new object[] { new Written(1), new Plain(), new Primary(1), new Point(1), new Size(), new Box<int>() };
  static Plain Short() => new();
}
"""), [("Written", "constructor", ("constructor", "Written", 1)), ("Plain", "constructor", ("class", "Plain", 2)),
       ("Primary", "constructor", ("class", "Primary", 3)), ("Point", "constructor", ("record", "Point", 4)),
       ("Size", "constructor", ("struct", "Size", 5)), ("Box<int>", "constructor", ("class", "Box", 6)),
       ("new", "constructor", ("class", "Plain", 2))])

    def test_split_type_is_linked_only_where_its_constructor_is_written(self):
        self.assertEqual(self.calls_of("""partial class Split { }
partial class Split { }
partial class Known(int x) { }
partial class Known { }
class Use { object A() => new Split(); object B() => new Known(1); }
"""), [("Split", "constructor", "multiple_source_declarations"), ("Known", "constructor", ("class", "Known", 3))])

    def test_base_type_with_arguments_is_a_constructor_call(self):
        self.assertEqual(self.calls_of("class B(int x) { }\nclass A(int x) : B(x) { }\nclass E(string m) : System.Exception(m) { }\n"),
                         [("base", "constructor", ("class", "B", 1)), ("base", "constructor", "external_metadata_target")])

    def test_name_of_is_not_a_call(self):
        self.assertEqual(self.calls_of("class A { string a = nameof(A); string b = nameof(Missing); }\n"
                                       "class B { static string nameof(int x) => \"\"; string c = nameof(1); }\n"),
                         [("nameof", "invocation", ("method", "nameof", 2))])

    def test_other_calls_say_what_kept_them_from_a_target(self):
        self.assertEqual(self.calls_of("""using System;
record Point(int X);
class Use {
  void Run(Func<int> act, dynamic any, Missing gone, Point p) {
    Console.WriteLine();
    act();
    any.Go();
    gone.Go();
    new Missing();
    Take(gone);
    p.Deconstruct(out var x);
    this.Nothing();
  }
  void Take(int x) { }
  void Take(string x) { }
}
"""), [("WriteLine", "invocation", "external_metadata_target"), ("act", "invocation", "dynamic_call"),
       ("Go", "invocation", "dynamic_call"), ("Go", "invocation", "missing_type_information"),
       ("Missing", "constructor", "missing_type_information"), ("Take", "invocation", "missing_type_information"),
       ("Deconstruct", "invocation", "implicit_member"), ("Nothing", "invocation", "no_compiler_target")])

    def test_generated_types_are_known_by_name_only(self):
        source = """using Shop.Model;
namespace Shop.Grpc {
  class Service : Basket.BasketBase {
    public void Get(GetRequest request) { new BasketItem(); request.Validate(); Basket.Create(); }
    void Run() { Get(new GetRequest()); new Own(); }
  }
  partial class Own { }
}
namespace Shop.Model { class BasketItem { } }
"""
        project = {"name": "App", "paths": ["a.cs"], "dependencies": []}
        # Without the generated type, the compiler finds the only other class of that name.
        self.assertEqual(self.calls_of(source, projects=[project])[0], ("BasketItem", "constructor", ("class", "BasketItem", 9)))
        names = ["Shop.Grpc.BasketItem", "Shop.Grpc.GetRequest", "Shop.Grpc.Own", "Shop.Grpc.Basket", "Shop.Grpc.Basket.BasketBase"]
        self.assertEqual(self.calls_of(source, projects=[{**project, "generated_types": names}]), [
            ("BasketItem", "constructor", "outside_supplied_trees"), ("Validate", "invocation", "missing_type_information"),
            ("Create", "invocation", "missing_type_information"), ("Get", "invocation", ("method", "Get", 4)),
            ("GetRequest", "constructor", "outside_supplied_trees"), ("Own", "constructor", ("class", "Own", 7))])
        for wrong in (["Shop.Evil { } class X"], [f"Many.T{number}" for number in range(5000)], ["Shop.class"]):
            self.assertEqual(self.run_helper({"a.cs": source}, projects=[{**project, "generated_types": wrong}]).returncode, 2)

    def relations_of(self, sources, **context):
        """Return each relation as (relation, source, target), where a declaration is owner.name:line."""
        result = self.run_helper(sources, **context)
        self.assertEqual(result.returncode, 0, result.stderr)
        records = {row["path"]: row for row in json.loads(result.stdout)["files"]}

        def named(path, index):
            entries = records[path]["declarations"]
            owner = next((entries[row["owner"]]["name"] + "." for row in records[path]["members"]
                          if row["member"] == index), "")
            return f"{owner}{entries[index]['name']}:{entries[index]['line']}"

        rows = [(row["relation"], named(path, row["source"]), named(row["target_path"], row["target_index"]))
                for path, record in records.items() for row in record["relations"]]
        self.assertEqual(len(rows), len(set(rows)))
        return sorted(rows)

    def test_type_and_its_methods_name_the_interface_that_they_implement(self):
        self.assertEqual(self.relations_of({"a.cs": """interface IRead { int Get(int id); }
interface IStore<T> : IRead { void Save(T item); string Name { get; } void Log() { } }
abstract class Base { public int Get(int id) => id; }
class Store : Base, IStore<string> { public void Save(string item) { } public void Save(int item) { } public string Name => ""; }
struct Fixed : IRead { int IRead.Get(int id) => id; }
class Same { public int Get(int id) => id; }
interface IMore : IRead { }
class Broken : IRead, IMissing { public int Get(string id) => 0; }
class Watch : System.IDisposable { public void Dispose() { } }
"""}), [
            ("implements", "Base.Get:3", "IRead.Get:1"), ("implements", "Broken:8", "IRead:1"),
            ("implements", "Fixed.Get:5", "IRead.Get:1"), ("implements", "Fixed:5", "IRead:1"),
            ("implements", "Store.Save:4", "IStore.Save:2"), ("implements", "Store:4", "IRead:1"),
            ("implements", "Store:4", "IStore:2")])

    def test_relations_follow_parts_projects_and_overrides(self):
        sources = {
            "Api/Port.cs": "public interface IPort { void Open(); }\npublic abstract class Gate { public abstract void Shut(); public virtual void Lock() { } }",
            "App/Door.cs": "partial class Door { public void Open() { } }",
            "App/Door.Base.cs": "partial class Door : Gate, IPort { public override void Shut() { } public override string ToString() => \"\"; }",
            "App/Small.cs": "class Small : Door { public override void Lock() { } }\nrecord Note(int X);\nrecord Long(int X) : Note(X);",
        }
        projects = [{"name": "Api", "paths": ["Api/Port.cs"], "dependencies": []},
                    {"name": "App", "paths": sorted(name for name in sources if name.startswith("App")), "dependencies": ["Api"]}]
        # Only the part that names the interface shows the relation. A record member that nobody wrote takes no part.
        self.assertEqual(self.relations_of(sources, projects=projects), [
            ("implements", "Door.Open:1", "IPort.Open:1"), ("implements", "Door:1", "IPort:1"),
            ("implements", "Small:1", "IPort:1"), ("overrides", "Door.Shut:1", "Gate.Shut:2"),
            ("overrides", "Small.Lock:1", "Gate.Lock:2")])

    def test_method_that_is_passed_as_a_value_is_a_link_of_its_own_kind(self):
        source = """using System;
class App {
  public event Action Changed;
  public void Get(string path, Delegate handler) { }
  public void Run(Func<int, int> step) { }
}
static class Catalog { public static int Find(int id) => id; }
static class Routes {
  static int List() => 0;
  static int Two(int x) => x;
  static int Two(string x) => 0;
  static void OnChanged() { }
  static void Map(App app) {
    app.Get("/a", List);
    app.Get("/b", Catalog.Find);
    app.Run(Two);
    app.Get("/c", Two);
    app.Changed += OnChanged;
    app.Changed -= OnChanged;
    Func<int> held = List;
    Missing.Use(List);
    var name = nameof(List);
    app.Get("/d", Console.Beep);
  }
}
"""
        rows = [row for row in self.calls_of(source) if row[1] == "method_reference"]
        self.assertEqual(rows, [
            ("List", "method_reference", ("method", "List", 9)), ("Find", "method_reference", ("method", "Find", 7)),
            ("Two", "method_reference", ("method", "Two", 10)), ("Two", "method_reference", "ambiguous_compiler_target"),
            ("OnChanged", "method_reference", ("method", "OnChanged", 12)), ("List", "method_reference", ("method", "List", 9)),
            ("List", "method_reference", ("method", "List", 9))])
        record = json.loads(self.run_helper({"a.cs": source}).stdout)["files"][0]
        found = next(call for call in record["calls"] if call["name"] == "Find")
        # The position is the name of the method, so that a page can mark it.
        self.assertEqual((found["line"], found["byte_column"], found["receiver"], found["argument_count"]), (15, 27, "Catalog", 0))

    def test_error_blocks_only_the_call_that_it_belongs_to(self):
        self.assertEqual(self.calls_of("""class Chain {
  public Chain With(System.Action act) => this;
  public Chain Next() => this;
  public Chain Count(int x) => this;
  void Run() {
    With(() => { Missing.Go(); }).Next();
    With(null).Count("text").Next();
    Count(Missing.Value).Next();
    Take(new Chain { Bad = 1 });
    Take(new Chain { Good = Missing.Value }.Next());
  }
  public int Good;
  void Take(Chain x) { }
}
"""), [("Next", "invocation", ("method", "Next", 3)), ("With", "invocation", "inapplicable_compiler_candidate"),
       ("Go", "invocation", "missing_type_information"), ("Next", "invocation", ("method", "Next", 3)),
       ("Count", "invocation", "inapplicable_compiler_candidate"), ("With", "invocation", ("method", "With", 2)),
       ("Next", "invocation", ("method", "Next", 3)), ("Count", "invocation", "missing_type_information"),
       ("Take", "invocation", "call_has_compilation_error"), ("Chain", "constructor", ("class", "Chain", 1)),
       ("Take", "invocation", "call_has_compilation_error"), ("Next", "invocation", ("method", "Next", 3)),
       ("Chain", "constructor", ("class", "Chain", 1))])

    def test_compiler_target_and_utf8_coordinates(self):
        sources = {
            "src/Models.cs": """
namespace Models;
public interface IFactory { void Run(Base value); }
public class Base { public void Save(int value) {} public void Save(string value) {} }
public class Derived : Base {}
""",
            "src/Use.cs": """
using Alias = Models.Derived;
class Use {
    void Start(Models.IFactory factory, Alias target) {
        var 録 = 1; target.Save(録); target.Save("x");
        factory.Run(target);
        void Local() { target?.Save(1); }
        Local();
        System.Console.WriteLine("external");
        Missing();
    }
}
""",
        }
        result = self.run_helper(sources)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        records = {file["path"]: file for file in json.loads(result.stdout)["files"]}
        calls = records["src/Use.cs"]["calls"]
        links = [
            (call["name"], call["target_path"],
             records[call["target_path"]]["declarations"][call["target_index"]]["kind"])
            for call in calls if call["target_path"] is not None
        ]
        self.assertEqual(links, [
            ("Save", "src/Models.cs", "method"), ("Save", "src/Models.cs", "method"),
            ("Run", "src/Models.cs", "method"), ("Save", "src/Models.cs", "method"),
            ("Local", "src/Use.cs", "local_function"),
        ])
        self.assertNotEqual(calls[0]["target_index"], calls[1]["target_index"])
        owner = records["src/Use.cs"]["declarations"][calls[3]["caller"]]
        self.assertEqual((owner["name"], calls[3]["conditional"]), ("Local", True))
        line = sources["src/Use.cs"].splitlines()[calls[0]["line"] - 1]
        self.assertEqual(calls[0]["byte_column"], len(line[:line.index("target.Save")].encode()) + 1)
        self.assertEqual([(call["name"], call["reason"]) for call in calls if call["reason"]], [
            ("WriteLine", "external_metadata_target"), ("Missing", "no_compiler_target"),
        ])

    def test_unknown_configuration_or_path_does_not_link(self):
        sources = {
            "Safe.cs": "class Safe { void Run(Depends arg) { arg.Action(); } }",
            "Conditional.cs": "#if FEATURE\n// Config dependent.\n#endif\n"
                              "class Depends { public void Action() {} }",
        }
        result = self.run_helper(sources)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        safe, conditional = json.loads(result.stdout)["files"]
        self.assertEqual(safe["calls"][0]["reason"], "unknown_build_configuration")
        self.assertEqual(conditional["diagnostics"][0]["reason"], "unknown_build_configuration")
        bad = self.run_helper({"../OutOfScope.cs": "class NeverOpened {}"})
        self.assertEqual(bad.returncode, 2)
        self.assertFalse(bad.stdout)
        self.assertNotIn(b"OutOfScope", bad.stderr)

    def test_explicit_context_selects_branches_and_imports_without_a_virtual_output(self):
        files = {
            "Target.cs": """namespace Support.Models;
class Target {
#if SPECIAL
    public void Act(int value) {}
#else
    public void Act(object value) {}
#endif
}
""",
            "Use.cs": "class Use { void Run(Target target) { target.Act(1); } }",
        }
        for symbols, expected in ((["SPECIAL"], 4), ([], 6)):
            with self.subTest(symbols=symbols):
                result = self.run_helper(files, defines=symbols, global_usings=["Support.Models"])
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                target, caller = json.loads(result.stdout)["files"]
                call, = caller["calls"]
                self.assertEqual((call["target_path"], target["declarations"][call["target_index"]]["line"]),
                                 ("Target.cs", expected))
                self.assertEqual(target["diagnostics"], [])
        result = self.run_helper(files, global_usings=["Support.Models"])
        self.assertEqual(json.loads(result.stdout)["files"][1]["calls"][0]["reason"],
                         "unknown_build_configuration")

    def test_context_rejects_source_injection_and_invalid_identifiers(self):
        for context in ({"defines": ["FOO;BAR"]}, {"defines": ["true"]}, {"defines": [None]},
                        {"global_usings": ["System; class Invalid {}"]},
                        {"global_usings": ["System..IO"]}, {"global_usings": ["System.class"]}):
            with self.subTest(context=context):
                result = self.run_helper({"Safe.cs": "class Safe {}"}, **context)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)

    def test_positioned_framework_handler_metadata_uses_compiler_symbols(self):
        sources = {
            "Page.cs": """
using Event = System.EventArgs;
namespace App.Pages;
public interface IHook { void Hook(); }
public partial class Page : IHook {
    void IHook.Hook() {}
    protected void Spread(params object[] items) {}
    protected void Save(object sender, Event args) {}
    public static void Load(object sender, Event args) {}
    protected internal void Generic<T>(ref T item, int mode = 0) {}
    private void Unknown(MissingType item) {}
}
""",
            "Syntax.cs": "class Broken {",
            "Config.cs": "#if FEATURE\nclass Defined {}\n#endif\nclass Visible {}",
        }
        result = self.run_helper(sources)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        page, syntax, config = json.loads(result.stdout)["files"]
        by_name = {decl["name"]: decl for decl in page["declarations"]}
        self.assertEqual(by_name["Page"]["qualified_name"], "App.Pages.Page")
        save = by_name["Save"]
        self.assertEqual((save["visibility"], save["static"], save["generic_arity"], save["return_type"]),
                         ("protected", False, 0, "System.Void"))
        self.assertEqual([p["declared_type"] for p in save["parameters"]], ["System.Object", "System.EventArgs"])
        self.assertEqual(save["parameters"][0]["ref_kind"], "none")
        self.assertTrue(by_name["Load"]["static"])
        self.assertTrue(by_name["Spread"]["parameters"][0]["is_params"])
        self.assertTrue(any(decl.get("explicit_interface") for decl in page["declarations"]))
        self.assertNotIn("parameters", by_name["Page"])
        self.assertNotIn("return_type", by_name["Page"])
        generic = by_name["Generic"]
        self.assertEqual((generic["visibility"], generic["generic_arity"]), ("protected_internal", 1))
        self.assertEqual(generic["parameters"][0]["ref_kind"], "ref")
        self.assertTrue(generic["parameters"][1]["optional"])
        self.assertIsNone(by_name["Unknown"]["parameters"][0]["declared_type"])
        self.assertTrue(page["syntax_valid"])
        self.assertTrue(page["configuration_known"])
        self.assertFalse(syntax["syntax_valid"])
        self.assertFalse(config["configuration_known"])
