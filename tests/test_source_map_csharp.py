from pathlib import Path
import unittest

from tools.source_map.extractors.csharp import extract_declarations


class CSharpDeclarationsTest(unittest.TestCase):
    def test_reads_real_declarations_with_one_based_lines(self):
        fixture = Path(__file__).parent / "fixtures" / "source-map" / "Session.cs"

        self.assertEqual(
            extract_declarations(fixture.read_bytes()),
            [("class", "Session", 1), ("method", "Hint", 3)],
        )

    def test_only_extracts_top_level_plain_namespace_usings(self):
        source = b"""using Demo . Coaching;
using System;
// using Comment.Fake;
global using Global.Project;
using static Demo.Tools;
using Alias = Demo.Target;
using global::Demo.Other;
namespace Inner { using Nested.Project; class Session {} }
#if FEATURE
using Conditional.Project;
#endif
class Runner { void Run() { using var file = Open(); } }
"""
        from tools.source_map.extractors.csharp import extract_file

        declarations, imports = extract_file(source)
        self.assertEqual(imports, [("Demo.Coaching", 1), ("System", 2)])
        self.assertIn(("class", "Session", 8), declarations)

    def test_reads_file_scoped_namespace_and_its_top_level_classes(self):
        from tools.source_map.extractors import csharp

        fixture = Path(__file__).parent / "fixtures" / "source-map" / "NamespacedCoach.cs"
        self.assertEqual(
            csharp.extract_file_scoped_namespace(fixture.read_bytes()),
            ("Demo.Coaching", 2, [("Coach", 4), ("Mentor", 9)]),
        )

    def test_does_not_mistake_using_for_namespace_declaration(self):
        from tools.source_map.extractors import csharp

        self.assertIsNone(
            csharp.extract_file_scoped_namespace(b"using Demo.Coaching;\nclass Coach {}")
        )


    def test_reads_same_named_classes_in_separate_namespace_blocks(self):
        from tools.source_map.extractors import csharp

        fixture = Path(__file__).parent / "fixtures" / "source-map" / "BlockNamespaces.cs"
        self.assertEqual(
            csharp.extract_namespaces(fixture.read_bytes()),
            [("Demo.Live", 1, [("Coach", 3)]), ("Demo.Archive", 6, [("Coach", 8)])],
        )

    def test_reads_file_scoped_namespace_in_the_same_result_shape(self):
        from tools.source_map.extractors import csharp

        self.assertEqual(
            csharp.extract_namespaces(b"namespace Demo.Live;\nclass Coach {}"),
            [("Demo.Live", 1, [("Coach", 2)])],
        )
