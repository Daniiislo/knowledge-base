import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.documents.markdown.extract import read_file_facts
from tools.source_map.pipeline.build import build_graph

SOURCES = {
    "README.md": b"\xef\xbb\xbf" + br"""---
secret: '[Ghost](docs/ghost.md)'
---
# Project
[Start](#installation) and [Guide](docs/guide.md) and [Advanced](docs/guide.md#more).
[Code](lib/real.cs) [Outside](../outside.md) [Missing](untracked.md).
[External](https://secret.invalid/a) [Query](docs/guide.md?secret=true).
![Image](docs/ghost.md) ![A [decoy](docs/ghost.md)](docs/guide.md)
[[TICK]][Faux](docs/ghost.md)
hidden across lines[[TICK]] and [[TICK]][Hidden](docs/ghost.md)[[TICK]].
[[FENCE]]markdown
# Ghost
[ghost](docs/ghost.md)
~~~
[[FENCE]]
    [Indented](docs/ghost.md)

- code
  [[FENCE]]
  [ghost](docs/ghost.md)

  [ghost](docs/ghost.md)
  [[FENCE]]

> [Quoted](docs/ghost.md)

[Escaped]\(docs/ghost.md) \[Ghost](docs/ghost.md)
[Ref]: docs/ghost.md

# Installation ##
[Guide](docs/guide.md)
""".replace(b"[[FENCE]]", b"\x60\x60\x60").replace(b"[[TICK]]", b"\x60").replace(b"\n", b"\r\n"),
    "docs/guide.md": b"# Guide\n[Home](../README.md)\n\n## More\n",
    "docs/ghost.md": b"# Ghost\n",
    "docs/bad.md": b"# Duplicate\n# Duplicate\n[Skip](#duplicate)\n",
    "docs/html.md": b'<!-- [ghost](ghost.md)\n-->\n<pre>\n\n[ghost](ghost.md)\n</pre>\n\n[Next](guide.md)',
    "lib/real.cs": b"class C { }",
    "private.md": b"# Private\n",
}


class MarkdownNavigationTest(unittest.TestCase):
    def test_local_links_fragments_and_fences(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            for path, data in SOURCES.items():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (root / "untracked.md").write_text("untracked")
            subprocess.run(["git", "-C", tmp, "-c", "core.autocrlf=false", "add", "--", *SOURCES], check=True)
            graph = build_graph(root, allow=tuple(k for k in SOURCES if k != "private.md") + ("untracked.md",))
        nodes = {n["id"]: n for n in graph["nodes"] if "path" in n}
        links = [(e["path"], e["line"], nodes[e["target"]]["path"], nodes[e["target"]]["name"])
                 for e in graph["edges"] if e["relation"] == "markdown_links_to"]
        self.assertCountEqual(links, [
            ("README.md", 5, "README.md", "Installation"),
            ("README.md", 5, "docs/guide.md", "guide.md"),
            ("README.md", 5, "docs/guide.md", "More"),
            ("README.md", 6, "lib/real.cs", "real.cs"),
            ("README.md", 31, "docs/guide.md", "guide.md"),
            ("docs/guide.md", 2, "README.md", "README.md"),
            ("docs/html.md", 8, "docs/guide.md", "guide.md"),
        ])
        self.assertNotIn("secret.invalid", json.dumps(graph))
        self.assertNotIn("secret=true", json.dumps(graph))
        self.assertNotIn("private.md", json.dumps(graph))


    def test_code_inside_alt_text_and_html_raw_closers(self):
        fixtures = [
            b'![\x60x] [Ghost](ghost.md)\x60](img.png) [Real](guide.md)',
            b'<script>\n</script >\n\n[Ghost](ghost.md)\n</script>\n[Real](guide.md)',
            b'<!DOCTYPE html\n\n[Ghost](ghost.md)\n>\n[Real](guide.md)',
            b'<?note\n\n[Ghost](ghost.md)\n?>\n[Real](guide.md)',
            b'<![CDATA[\n[Ghost](ghost.md)\n]]>\n[Real](guide.md)',
            b'[Unsupported](first([Ghost](ghost.md)).md) [Real](guide.md)',
        ]
        for source in fixtures:
            with self.subTest(source=source):
                facts = read_file_facts(source).resolver_data
                self.assertEqual([link.path for link in facts.links if link.path], ["guide.md"])

    def test_headings_positions_and_anchor_collisions(self):
        cases = [
            b'# Install\n# Install\n[Ref](#install)',
            b'# Install\n# **Install**\n[Ref](#install)',
            b'# Install\n\nInstall\n=======\n[Ref](#install)',
            b'# Install\n\n> # Install\n\n[Ref](#install)',
            b'# Install\n\n[<a id="install">label</a>](doc.md)\n',
        ]
        for source in cases:
            with self.subTest(source=source):
                facts = read_file_facts(source)
                self.assertFalse(facts.resolver_data.anchors_verified)
                self.assertTrue(all("anchor" not in m for m in facts.metadata.values()))
        source = b"\xef\xbb\xbf  ### Setup ##\r\n#NoSpace\r\n####### Too Many\r\n"
        facts = read_file_facts(source)
        self.assertEqual(facts.declarations, [("markdown_heading", "Setup", 1)])
        self.assertEqual(facts.metadata[0]["byte_column"], source.index(b"Setup") + 1)


    def test_unsupported_angle_destinations_do_not_leak_inner_links(self):
        for decoy in (b'[Label](<path)[Ghost](ghost.md)>)',
                      b'![Image](<path)[Ghost](ghost.md)>)',
                      br'[Label]( <path[\>)[Ghost](ghost.md)> )'):
            facts = read_file_facts(decoy + b" [Real](guide.md)").resolver_data
            self.assertEqual([link.path for link in facts.links if link.path], ["guide.md"])
        broken = read_file_facts(b"[Label](<path)[Ghost](ghost.md)").resolver_data
        self.assertEqual(broken.links, ())

    def test_plain_unicode_heading_display_not_slug_inference(self):
        text = "\ufeff## Tài liệu dự án\r\n\n# Project\r\n"
        source = text.encode()
        facts = read_file_facts(source)
        self.assertEqual(facts.declarations,
                         [("markdown_heading", "Tài liệu dự án", 1), ("markdown_heading", "Project", 3)])
        self.assertEqual(facts.metadata[0]["byte_column"], source.index(b"T") + 1)
        self.assertFalse(facts.resolver_data.anchors_verified)
        self.assertTrue(all("anchor" not in meta for meta in facts.metadata.values()))


    def test_reference_lookalikes_are_not_later_inline_links(self):
        for label in (b"[Label][ref](ghost.md)", b"![Label][ref](ghost.md)",
                      b"[Label [with nested text]][ref](ghost.md)", b"[ref][](ghost.md)"):
            source = label + b" [Real](guide.md)\n\n[ref]: guide.md\n"
            facts = read_file_facts(source).resolver_data
            self.assertEqual([link.path for link in facts.links if link.path], ["guide.md"])
        source = b"[One](guide.md)[Two](notes.md)\n"
        self.assertEqual([link.path for link in read_file_facts(source).resolver_data.links],
                         ["guide.md", "notes.md"])
