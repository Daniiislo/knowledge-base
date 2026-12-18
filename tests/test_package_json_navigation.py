"""package.json CLI: strictly bounded literal script navigation."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


MANIFEST = (
    '{"description":"Tiếng Việt", "scripts": {"build":"node ./tools/build.js",\r\n'.encode("utf-8-sig") +
    br'''
    "verify":"npm run \u0062uild",
    "cjs":"node ./tools/helper.cjs",
    "absent":"node ./tools/missing.js",
    "skip":"node ./private/hidden.js",
    "external":"node ./../outside.js",
    "absolute":"node /etc/sensitive.js",
    "unc":"node //authority/file.js",
    "drive":"node C:/sensitive.js",
    "nested":"node ./nested/owned.js",
    "unset":"npm run missing",
    "bad-shell":"npm run build && never-publish",
    "bad-option":"npm run build --quiet",
    "bad-arg":"node ./tools/build.js quiet",
    "bad-env":"SECRET=never-publish node ./tools/build.js",
    "bad-escape":"npm\nrun build",
    "bad-query":"node ./tools/build.js?raw",
    "bad-prefix":"npm --prefix ./nested run own",
    "quoted":"node \"./tools/build.js\"",
    "object":{"secret":"never-publish"},
    "\u0063lean":"npm run build"
  }, "dependencies": {"never-publish":"1.2.3"},
  "nested":{"scripts":{"nested-decoy":"node ./tools/build.js"}}
}
'''
)
FIXTURE = {
    "project/package.json": MANIFEST,
    "project/tools/build.js": b"function main() {}",
    "project/tools/helper.cjs": b"module.exports = 1;",
    "project/private/hidden.js": b"never-publish",
    "project/nested/package.json": b'{"scripts":{"own":"node ./owned.js","build":"npm run own"}}',
    "project/nested/owned.js": b"const nested = 1;",
    "project/appsettings.json": b'{"ConnectionStrings":{"secret":"never-publish"}}',
    "project/other.json": b'{"scripts":{"nested-decoy":"node ./tools/build.js"}}',
    "broken/package.json": br'{"scripts":{"build":"node ./file.js"},"\u0073cripts":{"second":"node ./file.js"}}',
    "duplicate/package.json": br'{"scripts":{"build":"node ./file.js","\u0062uild":"node ./file.js"}}',
    "malformed/package.json": b'{"scripts":{"build":"node ./file.js"} /* comment */}',
    "unsafe/package.json": b'{"op":NaN,"scripts":{"build":"node ./file.js"}}',
    "large/package.json": b" " * (256 * 1024 + 1),
    "outside.js": b"function outside() {}",
}


def coordinates(source: bytes, token: bytes) -> tuple[int, int]:
    offset = source.index(token)
    return source.count(b"\n", 0, offset) + 1, offset - source.rfind(b"\n", 0, offset)


class PackageJsonNavigationTest(unittest.TestCase):
    def test_wrong_basename_has_no_content_read(self) -> None:
        from tools.source_map.pipeline.read import UnsupportedSourceError, read_file_facts

        with patch.object(Path, "open", side_effect=AssertionError("Unexpected source read")), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("Unexpected source read")):
            for name in ("appsettings.json", "Package.json", "package-lock.json", "tsconfig.json"):
                with self.subTest(name=name), self.assertRaises(UnsupportedSourceError):
                    read_file_facts(Path(name))

    def test_package_cli_exact_script_edges(self) -> None:
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name, content in FIXTURE.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            for args in (("init", "-q"), ("-c", "core.autocrlf=false", "add", ".")):
                subprocess.run(("git", "-C", str(root), *args), check=True, capture_output=True)
            outputs = tuple(root / name for name in ("first.json", "second.json"))
            for output in outputs:
                subprocess.run(
                    (sys.executable, "-B", "-m", "tools.source_map", "build",
                     "--repo", str(root), "--allow", "project", "--allow", "outside.js",
                     "--allow", "broken", "--allow", "duplicate", "--allow", "malformed", "--allow", "unsafe",
                     "--allow", "large", "--exclude", "project/private", "--output", str(output)),
                    check=True, capture_output=True,
                )
            raw = outputs[0].read_bytes()
            self.assertEqual(raw, outputs[1].read_bytes())
            graph = json.loads(raw)
        for raw_value in (b"never-publish", b"nested-decoy", b"node ./", b"npm run", b"ConnectionStrings"):
            self.assertNotIn(raw_value, raw)
        by_id = {node["id"]: node for node in graph["nodes"]}
        declarations = {(node["path"], node["name"]): node for node in by_id.values()
                        if node["kind"] == "npm_script"}
        sources = {node["path"]: node for node in by_id.values()
                   if node["kind"] == "file" and node.get("language") == "package_json"}
        self.assertEqual(
            (declarations["project/package.json", "build"]["line"],
             declarations["project/package.json", "build"]["byte_column"]),
            coordinates(MANIFEST, b'"build"'),
        )
        self.assertEqual(
            (declarations["project/package.json", "clean"]["line"],
             declarations["project/package.json", "clean"]["byte_column"]),
            coordinates(MANIFEST, br'"\u0063lean"'),
        )
        package_edges = [
            (edge["path"], by_id[edge["source"]]["name"], edge["relation"], by_id[edge["target"]]["path"],
             by_id[edge["target"]]["name"])
            for edge in graph["edges"] if edge["relation"] in {"npm_runs_script", "npm_node_entry"}
        ]
        self.assertCountEqual(package_edges, [
            ("project/package.json", "build", "npm_node_entry", "project/tools/build.js", "build.js"),
            ("project/package.json", "cjs", "npm_node_entry", "project/tools/helper.cjs", "helper.cjs"),
            ("project/package.json", "verify", "npm_runs_script", "project/package.json", "build"),
            ("project/package.json", "clean", "npm_runs_script", "project/package.json", "build"),
            ("project/nested/package.json", "own", "npm_node_entry", "project/nested/owned.js", "owned.js"),
            ("project/nested/package.json", "build", "npm_runs_script", "project/nested/package.json", "own"),
        ])
        state = {by_id[ref["source"]]["name"]: ref for ref in sources["project/package.json"]["script_references"]}
        self.assertEqual(state["nested"]["reason"], "outside_package_scope")
        self.assertEqual(state["skip"]["reason"], "target_not_in_scan")
        self.assertEqual(state["unset"]["reason"], "script_not_declared")
        self.assertEqual(state["object"]["reason"], "non_literal_script_command")
        for name in ("bad-option", "bad-shell", "bad-arg", "bad-env", "bad-escape", "bad-query", "bad-prefix", "quoted"):
            self.assertEqual(state[name]["reason"], "unsupported_script_command")
        self.assertEqual({(item["path"], item["reason"]) for item in graph["diagnostics"]}, {
            ("broken/package.json", "duplicate_json_key"),
            ("duplicate/package.json", "duplicate_json_key"),
            ("malformed/package.json", "invalid_manifest_json"),
            ("unsafe/package.json", "invalid_manifest_json"),
            ("large/package.json", "source_too_large"),
        })
