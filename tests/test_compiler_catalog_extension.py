"""An extra compiler can be registered without changing the graph pipeline."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.source_map.adapters import catalog
from tools.source_map.models import BatchFileFacts, CallSite, CallTarget, FileFacts
from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.pipeline.build import build_graph


class CompilerCatalogExtensionTest(unittest.TestCase):
    def test_new_compiler_only_needs_a_catalog_entry(self):
        suffixes = frozenset({".example"})
        def compiler(sources):
            self.assertEqual(set(sources), {"Caller.example", "Target.example"})
            caller = FileFacts("example", [("method", "Run", 1)], call_sites=[
                CallSite(0, None, "Target", 1, 1, 0),
            ])
            return {
                "Caller.example": BatchFileFacts(caller, (CallTarget("Target.example", 0),), (None,)),
                "Target.example": BatchFileFacts(FileFacts("example", [("method", "Target", 1)])),
            }

        def explicit(_options):
            return BatchAdapter("example", suffixes, compiler)

        profile = catalog.CompilerProfile(suffixes, explicit, lambda opts, _: explicit(opts), "compiler required")
        with tempfile.TemporaryDirectory() as folder, patch.dict(catalog.PROFILES, {"example": profile}):
            repo = Path(folder)
            for name in ("Caller.example", "Target.example"):
                (repo / name).write_text("fixture", encoding="utf-8")
            subprocess.run(["git", "-C", folder, "init", "-q"], check=True)
            subprocess.run(["git", "-C", folder, "add", "--", "Caller.example", "Target.example"], check=True)
            graph = build_graph(repo, allow=("Caller.example", "Target.example"))
        nodes = {node["id"]: node["name"] for node in graph["nodes"]}
        self.assertEqual([(nodes[e["source"]], nodes[e["target"]]) for e in graph["edges"]
                          if e["relation"] == "calls"], [("Run", "Target")])
