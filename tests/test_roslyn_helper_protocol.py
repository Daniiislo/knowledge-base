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
            ("WriteLine", "external_or_implicit_target"), ("Missing", "no_compiler_target"),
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
