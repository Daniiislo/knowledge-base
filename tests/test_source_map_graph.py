"""Exercise shared graph behavior using the existing TypeScript adapter."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.source_map.pipeline.build import build_graph


class SourceGraphTest(unittest.TestCase):
    def test_stable_declaration_identity_and_scope_diagnostics(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            tracked = {
                "one.ts": "function Run() {}",
                "two.ts": "function Run() {}",
                "note.txt": "not a supported source file",
                "missing.ts": "function Gone() {}",
            }
            for name, source in tracked.items():
                (root / name).write_text(source, encoding="utf-8")
            (root / "local.ts").write_text("function Private() {}", encoding="utf-8")
            subprocess.run(["git", "-C", folder, "init", "-q"], check=True)
            subprocess.run(["git", "-C", folder, "add", "--", *tracked],
                           check=True, capture_output=True)
            (root / "missing.ts").unlink()

            def names_by_path(graph):
                return {n["path"]: (n["id"], n["line"]) for n in graph["nodes"] if n["name"] == "Run"}

            allow = (*tracked, "local.ts")
            first = build_graph(root, allow=allow)
            (root / "one.ts").write_text("\nfunction Run() {}", encoding="utf-8")
            second = build_graph(root, allow=allow)
            before, after = names_by_path(first), names_by_path(second)
            self.assertEqual(set(before), {"one.ts", "two.ts"})
            self.assertNotEqual(before["one.ts"][0], before["two.ts"][0])
            self.assertEqual(after["one.ts"], (before["one.ts"][0], 2))
            self.assertEqual(set((r["path"], r["reason"]) for r in first["skipped"]),
                             {("note.txt", "unsupported_language"), ("missing.ts", "missing")})
            self.assertNotIn("local.ts", {n.get("path") for n in first["nodes"]})
