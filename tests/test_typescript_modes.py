from pathlib import Path
import tempfile
import unittest

from tools.source_map.pipeline.read import read_file_facts


class TypeScriptModeTests(unittest.TestCase):
    def test_mode_dispatch_and_ownership(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for suffix in (".ts", ".mts", ".cts", ".tsx"):
                with self.subTest(suffix=suffix):
                    path = root / ("input" + suffix)
                    return_value = "<main>{2}</main>" if suffix == ".tsx" else "2"
                    path.write_text(f"export class Holder {{ run() {{ return {return_value}; }} }}",
                                    encoding="utf-8")
                    facts = read_file_facts(path)
                    self.assertEqual(facts.language, "typescript")
                    self.assertEqual(facts.declarations, [("class", "Holder", 1), ("method", "run", 1)])
                    self.assertIn((0, 1, "method"), facts.relationships)
                    self.assertFalse(facts.diagnostics)

    def test_syntax_recovery_retains_unrelated_declarations(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "input.tsx"
            path.write_text("export function good() { return 1; }\nconst broken = ;\n",
                            encoding="utf-8")
            facts = read_file_facts(path)
            self.assertIn(("function", "good", 1), facts.declarations)
            self.assertTrue(facts.diagnostics)
