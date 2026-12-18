from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.source_map.pipeline.read import read_file_facts
from tools.source_map.pipeline.build import build_graph


class FileFactsContractTest(unittest.TestCase):
    def test_typescript_provides_the_named_contract(self):
        from tools.source_map.models import FileFacts

        fixtures = Path(__file__).parent / "fixtures" / "source-map"
        facts = read_file_facts(fixtures / "Session.ts")
        self.assertIsInstance(facts, FileFacts)
        self.assertEqual(facts.language, "typescript")
        self.assertEqual(facts.declarations, [("class", "Session", 1), ("method", "hint", 3)])
        self.assertIsNotNone(facts.resolver_data)

    def test_registered_adapter_can_build_and_resolve_without_csharp_facts(self):
        from tools.source_map.adapters.tree_sitter import Grammar, collect_declarations
        from tools.source_map.models import FileFacts
        from tools.source_map.adapters.catalog import ADAPTERS, LanguageAdapter

        def extract(root, source):
            declarations = collect_declarations(root, source, {"class_declaration": "class"})
            return FileFacts(language="example", declarations=declarations)

        def resolve(graph, files):
            file = files[0]
            return [{"source": file.symbol_ids[0], "target": file.symbol_ids[1],
                     "relation": "references", "path": file.path, "line": 1}]

        adapter = LanguageAdapter("example", Grammar("tree_sitter_typescript", "language_typescript"),
                                  extract, resolve=resolve)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "-C", directory, "init", "--quiet"], check=True)
            (root / "Example.demo").write_text("class Left {} class Right {}", encoding="utf-8")
            subprocess.run(["git", "-C", directory, "add", "--", "Example.demo"], check=True,
                           capture_output=True)
            with patch.dict(ADAPTERS, {".demo": adapter}):
                graph = build_graph(root, allow=("Example.demo",))
        nodes = {node["id"]: node for node in graph["nodes"]}
        references = [edge for edge in graph["edges"] if edge["relation"] == "references"]
        self.assertEqual([(nodes[e["source"]]["name"], nodes[e["target"]]["name"])
                          for e in references], [("Left", "Right")])
        self.assertEqual({n["language"] for n in nodes.values()}, {"example"})
