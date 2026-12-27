from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.pipeline.build import build_graph
from tools.source_map.models import BatchFileFacts, CallSite, CallTarget, DeclarationRelation, FileFacts


class BatchAdapterTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("a.example", "b.example", "hidden.example"):
            (self.root / name).write_text("call target\n")
        subprocess.run(["git", "-C", temp.name, "init", "-q"], check=True)
        subprocess.run(["git", "-C", temp.name, "add", "--", "a.example", "b.example"], check=True)

    def test_batch_adapter_reuses_default_graph_and_only_receives_tracked_input(self):
        def extract(sources):
            self.assertEqual(tuple(sources), ("a.example", "b.example"))
            caller = FileFacts("example", [("method", "caller", 1)], call_sites=[
                CallSite(0, None, "target", 1, 6, 0),
            ])
            return {
                "a.example": BatchFileFacts(caller, (CallTarget("b.example", 0),), (None,)),
                "b.example": BatchFileFacts(FileFacts("example", [("method", "target", 1)])),
            }

        adapter = BatchAdapter("example", frozenset({".example"}), extract)
        args = dict(allow=("a.example", "b.example", "hidden.example"), batch_adapters=(adapter,))
        graph = build_graph(self.root, **args)
        self.assertEqual(graph, build_graph(self.root, **args))
        nodes = {n["id"]: n for n in graph["nodes"]}
        calls = [e for e in graph["edges"] if e["relation"] == "calls"]
        self.assertEqual([(e["path"], nodes[e["target"]]["path"]) for e in calls],
                         [("a.example", "b.example")])
        self.assertEqual(graph["call_sites"][0]["resolution"], "resolved")

    def test_outside_target_is_rejected_before_graph_output(self):
        def extract(sources):
            facts = FileFacts("example", [], call_sites=[CallSite(None, None, "target", 1, 6, 0)])
            return {"a.example": BatchFileFacts(facts, (CallTarget("hidden.example", 0),), (None,))}

        adapter = BatchAdapter("example", frozenset({".example"}), extract)
        with self.assertRaisesRegex(ValueError, "outside"):
            build_graph(self.root, allow=("a.example",), batch_adapters=(adapter,))

    def test_relation_links_declarations_in_two_files(self):
        def extract(sources):
            relation = DeclarationRelation(CallTarget("a.example", 0), CallTarget("b.example", 1), "implements", 1)
            return {
                "a.example": BatchFileFacts(FileFacts("example", [("class", "Store", 1)]), relations=(relation,)),
                "b.example": BatchFileFacts(FileFacts("example", [("class", "Order", 1), ("interface", "Port", 1)])),
            }

        adapter = BatchAdapter("example", frozenset({".example"}), extract)
        graph = build_graph(self.root, allow=("a.example", "b.example"), batch_adapters=(adapter,))
        names = {node["id"]: node["name"] for node in graph["nodes"]}
        edge = next(edge for edge in graph["edges"] if edge["relation"] == "implements")
        self.assertEqual((names[edge["source"]], names[edge["target"]]), ("Store", "Port"))
        self.assertEqual({key: value for key, value in edge.items() if key not in ("source", "target")},
                         {"relation": "implements", "path": "a.example", "line": 1, "confidence": "INFERRED"})

    def test_invalid_relation_is_rejected_before_graph_output(self):
        good = CallTarget("a.example", 0)
        for relation, message in {
            DeclarationRelation(good, CallTarget("hidden.example", 0), "implements", 1): "outside",
            DeclarationRelation(CallTarget("a.example", 1), good, "implements", 1): "declaration index",
            DeclarationRelation(good, None, "implements", 1): "relation",
            DeclarationRelation(good, good, "not a name", 1): "relation",
            DeclarationRelation(good, good, "implements", 0): "relation",
        }.items():
            def extract(sources):
                return {"a.example": BatchFileFacts(FileFacts("example", [("class", "Store", 1)]), relations=(relation,))}

            adapter = BatchAdapter("example", frozenset({".example"}), extract)
            with self.subTest(relation=relation), self.assertRaisesRegex(ValueError, message):
                build_graph(self.root, allow=("a.example",), batch_adapters=(adapter,))

    def test_batch_facts_pass_to_shared_registry_as_context_only(self):
        def extract(sources):
            return {path: BatchFileFacts(FileFacts("example", [])) for path in sources}

        adapter = BatchAdapter("example", frozenset({".example"}), extract)
        with patch("tools.source_map.pipeline.build.resolve_graph") as resolve:
            build_graph(self.root, allow=("a.example",), batch_adapters=(adapter,))
        self.assertEqual(resolve.call_args.args[1], [])
        self.assertEqual([file.path for file in resolve.call_args.kwargs["context_files"]], ["a.example"])

    def test_single_file_limit_omits_content_before_adapter_and_reports_diagnostic(self):
        adapter = BatchAdapter("example", frozenset({".example"}), self.fail, max_source_bytes=3)
        graph = build_graph(self.root, allow=("a.example",), batch_adapters=(adapter,))
        self.assertEqual(graph["diagnostics"], [
            {"path": "a.example", "reason": "source_too_large", "line": 1, "byte_column": 1},
        ])
