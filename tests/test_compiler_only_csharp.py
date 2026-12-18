"""Ensure C# cannot use the single-file Tree-sitter path."""

from pathlib import Path
import unittest

from tools.source_map.pipeline.read import UnsupportedSourceError, read_file_facts
from tools.source_map.adapters.catalog import select_adapter


class CompilerOnlyCSharpTest(unittest.TestCase):
    def test_cs_extensions_are_not_registered_as_single_file_extractors(self):
        for suffix in (".cs", ".CS"):
            with self.subTest(suffix=suffix):
                path = Path("NotRead" + suffix)
                self.assertIsNone(select_adapter(path))
                with self.assertRaises(UnsupportedSourceError):
                    read_file_facts(path)
