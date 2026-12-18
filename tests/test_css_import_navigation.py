import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.web.css.extract import read_file_facts
from tools.source_map.pipeline.build import build_graph


SOURCES = {
    "web/css/start.css": (
        b'\xef\xbb\xbf@charset "UTF-8";\r\n'
        b'/* @import "ghost.css"; */\r\n'
        b'@layer baseline, design.theme;\r\n'
        b'@IMPORT "parts/theme.css";\r\n'
        b'@import url(../root.css) layer(base) screen;\r\n'
        b'@import url("parts/theme.css") supports(display: flex);\r\n'
        b'@import "https://secret.invalid/tracker.css";\r\n'
        b'@import "./ghost.css?private=secret";\r\n'
        b'@import "../../../outside.css";\r\n'
        b'@import "untracked.css";\r\n'
        b'@import "/absolute.css";\r\n'
        b'@import "parts/theme.css" layer(bad) supports(;);\r\n'
        b'.widget::before { content: "@import ghost"; }\r\n'
        b'@import "ghost.css";\r\n'
    ),
    "web/css/parts/theme.css": b"@import '../../root.css';\n",
    "web/root.css": b".root { color: black; background-image: url('css/ghost.css'); }\n",
    "web/css/ghost.css": b"",
    "web/css/blocked.css": b'@layer theme { @import "ghost.css"; }\n@import "ghost.css";\n',
    "web/css/malformed.css": b'@import "ghost.css"\n@import "ghost.css";\n',
    "web/css/namespace.css": b'@namespace svg url(http://www.w3.org/2000/svg);\n@import "ghost.css";',
    "web/css/ignored.scss": b'@import "ghost.css";',
}


class CssNavigationTests(unittest.TestCase):
    def test_exact_tracked_edges_and_opaque_boundaries(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            for rel, source in SOURCES.items():
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source)
            (root / "web/css/untracked.css").write_text("")
            subprocess.run(["git", "-C", tmp, "-c", "core.autocrlf=false", "add", "--", *SOURCES], check=True)
            graph = build_graph(root, allow=tuple(SOURCES) + ("web/css/untracked.css",))
        paths = {node["id"]: node["path"] for node in graph["nodes"]}
        matches = [(e["path"], e["line"], e["byte_column"], paths[e["target"]], e["conditional"])
                   for e in graph["edges"] if e["relation"] == "css_import"]
        self.assertCountEqual(matches, [
            ("web/css/start.css", 4, 10, "web/css/parts/theme.css", False),
            ("web/css/start.css", 5, 13, "web/root.css", True),
            ("web/css/start.css", 6, 14, "web/css/parts/theme.css", True),
            ("web/css/parts/theme.css", 1, 10, "web/root.css", False),
        ])
        self.assertEqual(sum(n.get("language") == "css" for n in graph["nodes"]), 7)
        self.assertNotIn("secret", json.dumps(graph))
        self.assertEqual(graph["skipped"], [{"path": "web/css/ignored.scss", "reason": "unsupported_language"}])


    def test_well_fenced_unsupported_imports_do_not_hide_later_literals(self):
        cases = [b'@import "other.css?token=secret";',
                 b'@import url(foo/**/bar.css);',
                 b'@import "ab\\63 .css";',
                 b'@import "https://example.invalid/xx.css";',
                 b'@import "x.css" supports(wrong);',
                 b'@import url(var(--untrusted));',
                 b'@import url("quoted/*private*/path.css");',
                 b'@import url(/*not-a-trivia-token*/"other.css");']
        for data in cases:
            with self.subTest(data=data):
                facts = read_file_facts(data + b'\n@import "allowed.css";')
                refs = facts.resolver_data
                self.assertEqual([(r.target, r.line) for r in refs], [(None, 1), ("allowed.css", 2)])

    def test_initial_scope_and_absolute_byte_columns(self):
        start = b'\xef\xbb\xbf/* Vi\xe1\xbb\x87t */@IMPORT/**/URL("valid.css");\r\n'
        facts = read_file_facts(start)
        self.assertEqual([(r.target, r.line, r.byte_column) for r in facts.resolver_data],
                         [("valid.css", 1, start.index(b"valid") + 1)])
        fixtures = [
            b'@im/**/port "ghost.css";\n@import "ghost.css";',
            b'@im\\70 ort "ghost.css";\n@import "ghost.css";',
            b' /* comment */ @charset "UTF-8";\n@import "ghost.css";',
            b'@charset "windows-1252";\n@import "ghost.css";',
            b'@layer ;\n@import "ghost.css";',
            b'@media screen { @import "ghost.css"; }\n@import "ghost.css";',
            b'@import "bad.css"\n@import "ghost.css";',
            b'/* unfinished @import "ghost.css";',
        ]
        for source in fixtures:
            with self.subTest(source=source):
                self.assertEqual(read_file_facts(source).resolver_data, [])
        late = read_file_facts(b'@import "good.css"; @layer theme; @import "ghost.css";')
        self.assertEqual([r.target for r in late.resolver_data], ["good.css"])


    def test_css_whitespace_and_layer_names_are_token_specific(self):
        positive = read_file_facts(b'@layer alpha.beta, -fallback;\n@import "target.css" layer(alpha.beta);')
        self.assertEqual([r.target for r in positive.resolver_data], ["target.css"])
        default = read_file_facts(b'@layer default; @import "default.css" layer(default);')
        self.assertEqual([r.target for r in default.resolver_data], ["default.css"])
        tails = (b"\x0bscreen", b"layer(base) \x0b screen", b"layer(inherit)",
                 b"layer(group.REVERT-LAYER)", b"layer(-)", b"layer(-1)")
        for tail in tails:
            with self.subTest(tail=tail):
                facts = read_file_facts(b'@import "ghost.css" ' + tail + b';\n@import "right.css";')
                self.assertEqual([r.target for r in facts.resolver_data], [None, "right.css"])
        for names in (b"base.initial", b"BASE.unset", b"-", b"base\x0b"):
            facts = read_file_facts(b'@layer ' + names + b';\n@import "ghost.css";')
            self.assertEqual(facts.resolver_data, [])
