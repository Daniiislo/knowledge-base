from pathlib import Path
import unittest

from tools.source_map.extract import read_declarations


FIXTURES = Path(__file__).parent / "fixtures" / "source-map"


class DeclarationDispatchTest(unittest.TestCase):
    def test_reads_csharp_through_the_shared_entry_point(self):
        self.assertEqual(
            read_declarations(FIXTURES / "Session.cs"),
            [("class", "Session", 1), ("method", "Hint", 3)],
        )

    def test_reads_typescript_with_the_same_record_shape(self):
        self.assertEqual(
            read_declarations(FIXTURES / "Session.ts"),
            [("class", "Session", 1), ("method", "hint", 3)],
        )

    def test_rejects_unsupported_extension_before_reading_the_file(self):
        with self.assertRaisesRegex(ValueError, r"Unsupported source extension: \.txt"):
            read_declarations(FIXTURES / "not-a-source-file.txt")
