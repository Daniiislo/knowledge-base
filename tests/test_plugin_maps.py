"""The map commands of an assembled plugin run without a parser package, and say only what an agent needs."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "plugins/kb/skills"


def node(name, kind="function", path="src/a.go", line=1, **more):
    return {"id": json.dumps(["declaration", path, kind, name, 1], separators=(",", ":")), "kind": kind, "name": name,
            "path": path, "line": line, "language": "go", **more}


def saved_map(nodes, edges=(), **more):
    return {"nodes": nodes, "edges": list(edges), "call_sites": [], **more,
            "skipped": [{"path": f"img/{number}.svg", "reason": "unsupported_language"} for number in range(200)],
            "diagnostics": [{"path": "src/a.go", "line": 1, "byte_column": 1, "reason": "dynamic_route"}] * 50}


class PluginMapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.plugin = Path(folder.name).resolve() / "kb"
        ignore = shutil.ignore_patterns("__pycache__", "bin", "obj")
        shutil.copytree(ROOT / "plugins/kb", cls.plugin, ignore=ignore)
        shutil.copytree(ROOT / "tools/source_map", cls.plugin / "preview/engine/tools/source_map", ignore=ignore)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name).resolve()
        send, route, pay = node("send", path="src/web.go"), node("GET /v1/a", "route"), node("Pay", "method", qualified_name="m/shop.Client.Pay")
        self.web = self.save("web.json", saved_map([send], http_calls=[{
            "caller": send["id"], "path": "src/web.go", "line": 1, "byte_column": 1, "method": "GET", "base": "API_URL", "address": "/v1/a"}]))
        self.shop = self.save("shop.json", saved_map([route, pay], [
            {"source": route["id"], "target": pay["id"], "relation": "calls", "path": "src/a.go", "line": 1}]))

    def save(self, name, value):
        (self.work / name).write_text(json.dumps(value), encoding="utf-8")
        return self.work / name

    def run_skill(self, skill, *arguments, plugin=None, flags=("-I", "-S")):
        return subprocess.run([sys.executable, *flags, str((plugin or self.plugin) / "skills" / skill / "run.py"), *map(str, arguments)],
                              capture_output=True, text=True, timeout=60, cwd=self.work)

    def answer(self, skill, *arguments):
        result = self.run_skill(skill, *arguments)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return json.loads(result.stdout)

    def test_trace_gives_names_places_and_counts_only(self):
        limits = {"diagnostics": {"dynamic_route": 50}, "skipped": {"unsupported_language": 200}}
        self.assertEqual(self.answer("trace", "find", "--graph", self.shop, "--text", "pay"), {
            "matches": [{"name": "shop.Client.Pay", "at": "src/a.go:1", "kind": "method", "match": "name"}],
            "total": 1, "truncated": False, "code_revision": None, **limits})
        self.assertEqual(self.answer("trace", "query", "--graph", self.shop, "--symbol", "Client.Pay"), {
            "matches": [{"name": "shop.Client.Pay", "at": "src/a.go:1", "kind": "method", "outgoing": [], "incoming": [
                {"name": "GET /v1/a", "defined": "src/a.go:1", "relation": "calls", "at": "src/a.go:1"}]}],
            "unresolved_call_sites": 0, **limits})
        self.assertEqual(self.answer("trace", "walk", "--graph", self.shop, "--seed", "Client.Pay", "--direction", "in"), {
            "nodes": [{"name": "shop.Client.Pay", "at": "src/a.go:1", "depth": 0}, {"name": "GET /v1/a", "at": "src/a.go:1", "depth": 1}],
            "edges": [{"from": "GET /v1/a", "to": "shop.Client.Pay", "relation": "calls", "at": "src/a.go:1"}],
            "missing_endpoints": 0, "unresolved": {}, "truncated": False, "truncated_by": [], "code_revision": None, **limits})
        # The file that holds a function says nothing about its use, so it is shown only when asked for.
        file, run = node("a.go", "file", path="src/a.go"), node("Run", path="src/a.go")
        held = self.save("held.json", saved_map([file, run], [
            {"source": file["id"], "target": run["id"], "relation": "contains", "path": "src/a.go", "line": 1}]))
        for more, expected in (((), []), (("--relation", "contains"), ["a.go"])):
            answer = self.answer("trace", "query", "--graph", held, "--symbol", "Run", *more)
            self.assertEqual([entry["name"] for entry in answer["matches"][0]["incoming"]], expected)

    def test_trace_shows_the_line_of_each_step_only_when_it_is_the_mapped_one(self):
        first, second = node("Run", path="a.go", line=1), node("<anonymous>", path="b.go", line=2)
        third, fourth = node("<anonymous>", path="b.go", line=3, id='["declaration","b.go","function","<anonymous>",2]'), node("Stop", path="a.go", line=9)
        files = {"a.go": "func Run() {\n\tstep(" + "x" * 300 + ")\n}\n", "b.go": "one\n\tother()\n  last()\n"}
        for path, text in files.items():
            (self.work / "project" / path).parent.mkdir(exist_ok=True)
            (self.work / "project" / path).write_text(text, encoding="utf-8", newline="\n")
        graph = self.save("lines.json", saved_map([first, second, third, fourth], [
            {"source": source["id"], "target": target["id"], "relation": "calls", "path": path, "line": line}
            for source, target, path, line in ((first, second, "a.go", 2), (second, third, "b.go", 2), (third, fourth, "b.go", 99))],
            provenance={"sources": {path: hashlib.sha256(text.encode()).hexdigest() for path, text in files.items()}}))
        command = ("trace", "walk", "--graph", graph, "--seed", "Run", "--repo", self.work / "project")
        walked = self.answer(*command)
        # Two functions without a name stay apart by their place.
        self.assertEqual([(edge["from"], edge["to"]) for edge in walked["edges"]], [
            ("Run", "<anonymous> b.go:2"), ("<anonymous> b.go:2", "<anonymous> b.go:3"), ("<anonymous> b.go:3", "Stop")])
        self.assertEqual([edge.get("code") for edge in walked["edges"]], ["step(" + "x" * 155, "other()", None])
        self.assertEqual(walked["changed_files"], 0)
        (self.work / "project/b.go").write_text("changed\n", encoding="utf-8")
        walked = self.answer(*command)
        self.assertEqual([edge.get("code") for edge in walked["edges"]], ["step(" + "x" * 155, None, None])
        self.assertEqual(walked["changed_files"], 1)
        asked = self.answer("trace", "query", "--graph", graph, "--symbol", "Run", "--direction", "out", "--repo", self.work / "project")
        self.assertEqual(asked["matches"][0]["outgoing"][0]["code"], "step(" + "x" * 155)
        # A map of one repository needs no name, but a name does no harm.
        self.assertEqual(self.answer(*command[:-1], f"shop={self.work / 'project'}"), walked)
        (self.work / "a=b").mkdir()
        self.assertEqual(self.answer(*command[:-1], self.work / "a=b")["changed_files"], 2)
        whole = subprocess.run([sys.executable, "-m", "tools.source_map", *map(str, command[1:])], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual((whole.returncode, "--brief" in whole.stderr), (1, True))
        missing = self.run_skill(*command[:-1], self.work / "nowhere")
        self.assertEqual((missing.returncode, "nowhere" in missing.stderr), (1, True))

    def test_walk_passes_through_an_interface_in_both_directions(self):
        names = ("Run", "Store", "Disk", "Write", "Base", "Child")
        nodes = {name: node(name, "method", qualified_name=f"m.{name}") for name in names}
        edges = [{"source": nodes[source]["id"], "target": nodes[target]["id"], "relation": relation, "path": "src/a.go", "line": 1}
                 for source, target, relation in (("Run", "Store", "calls"), ("Disk", "Store", "implements"), ("Disk", "Write", "calls"),
                                                  ("Run", "Base", "calls"), ("Child", "Base", "overrides"))]
        graph = self.save("interface.json", saved_map(list(nodes.values()), edges))
        for seed, direction, expected in (("Run", "out", ["Run", "Store", "Base", "Disk", "Child", "Write"]), ("Write", "in", ["Write", "Disk", "Store", "Run"]),
                                          ("Child", "in", ["Child", "Base", "Run"]), ("Disk", "out", ["Disk", "Write"])):
            with self.subTest(seed=seed, direction=direction):
                walked = self.answer("trace", "walk", "--graph", graph, "--seed", seed, "--direction", direction, "--relation", "calls", "--behind-interfaces")
                self.assertEqual([entry["name"].removeprefix("m.") for entry in walked["nodes"]], expected)
        plain = self.answer("trace", "walk", "--graph", graph, "--seed", "Run", "--relation", "calls")
        self.assertEqual([entry["name"] for entry in plain["nodes"]], ["m.Run", "m.Store", "m.Base"])

    def test_walk_starts_from_a_name_when_it_means_one_thing(self):
        walked = self.answer("trace", "walk", "--graph", self.shop, "--seed", "GET /v1/a")
        self.assertEqual([entry["name"] for entry in walked["nodes"]], ["GET /v1/a", "shop.Client.Pay"])
        twice = self.save("twice.json", saved_map([node("Pay", path="src/a.go"), node("Pay", path="src/b.go")]))
        for seed, reason in (("Pay", "Pay src/a.go:1; Pay src/b.go:1"), ("Payment", "no node")):
            result = self.run_skill("trace", "walk", "--graph", twice, "--seed", seed)
            self.assertEqual(result.returncode, 1)
            self.assertIn(reason, result.stderr)

    def test_every_printed_name_means_one_node(self):
        nodes = [node("Read", path="contracts/disk/a.go", qualified_name="m.org/app/contracts/disk.File.Read"),
                 node("Read", path="disk/b.go", qualified_name="m.org/app/disk.File.Read"),
                 node("Read", path="disk/c.go", qualified_name="m.org/app/disk.Tape.Read"),
                 node("save", path="web/a.ts"), node("save", path="web/b.ts"), node("send", path="web/b.ts", line=2),
                 node("each", path="web/c.ts"), node("each", path="web/c.ts", id='["declaration","web/c.ts","function","each",2]')]
        graph = self.save("names.json", saved_map(nodes))
        printed = []
        for entry in nodes:
            query = self.answer("trace", "query", "--graph", graph, "--symbol", entry["id"])
            printed.append(query["matches"][0]["name"])
        self.assertEqual(printed, ["contracts/disk.File.Read", "app/disk.File.Read", "disk.Tape.Read",
                                   "save web/a.ts:1", "save web/b.ts:1", "send", nodes[6]["id"], nodes[7]["id"]])
        for name, entry in zip(printed, nodes):
            with self.subTest(name=name):
                walked = self.answer("trace", "walk", "--graph", graph, "--seed", name)
                self.assertEqual([(step["name"], step["at"]) for step in walked["nodes"]], [(name, f"{entry['path']}:{entry['line']}")])

    def test_link_suggests_first_and_writes_only_when_asked(self):
        config = self.save("links.json", {"repositories": {"web": "web.json", "shop": "shop.json"}})
        before = sorted(path.name for path in self.work.iterdir())
        summary = self.answer("link", "--config", config)
        self.assertEqual((summary["status"], summary["not_connected"][0]["suggestion"]), ("checked", {"to": "shop", "prefix": "", "would_link": 1}))
        self.assertEqual(sorted(path.name for path in self.work.iterdir()), before)
        self.save("links.json", {"repositories": {"web": "web.json", "shop": "shop.json"},
                                 "connections": [{"from": "web", "base": "API_URL", "to": "shop"}]})
        joined = self.work / "joined.json"
        self.assertEqual(self.answer("link", "--config", config, "--output", joined)["status"], "created")
        reached = self.answer("trace", "query", "--graph", joined, "--symbol", "GET /v1/a", "--relation", "requests")
        self.assertEqual((reached["matches"][0]["incoming"][0]["name"], reached["matches"][0]["incoming"][0]["at"]), ("send", "web/src/web.go:1"))
        # A repository without a folder is no changed file.
        (self.work / "project").mkdir()
        walked = self.answer("trace", "walk", "--graph", joined, "--seed", "send", "--repo", f"shop={self.work / 'project'}")
        self.assertEqual([edge["at"] for edge in walked["edges"]], ["web/src/web.go:1", "shop/src/a.go:1"])
        self.assertEqual((walked["changed_files"], walked["files_without_folder"]), (1, 1))

    def test_view_writes_one_private_page(self):
        (self.work / "project").mkdir()
        page = self.work / "page.html"
        created = self.answer("view", "--graph", self.shop, "--repo", self.work / "project", "--output", page, "--language", "vi")
        self.assertEqual(created["functions"], 2)
        self.assertIn('<html lang="vi">', page.read_text(encoding="utf-8"))

    def test_shared_page_uses_the_trusted_git_of_the_host(self):
        project = self.work / "project"
        (project / "docs/kb").mkdir(parents=True)
        for command in (["init", "-q"], ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Start", "--allow-empty"]):
            subprocess.run(["git", "-C", str(project), *command], check=True)
        result = self.run_skill("view", "--graph", self.shop, "--repo", project, "--output", project / "docs/kb/code-map.html")
        # Git answered, so the refusal is about the project and not about a missing program.
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not track", result.stderr)

    def test_each_skill_refuses_other_operations_and_relative_paths(self):
        for skill, arguments, reason in (
                ("trace", ["build", "--repo", self.work], "find, query, walk"), ("trace", ["--help"], "with --help"), ("trace", [], "find, query, walk"),
                ("trace", ["view", "--graph", self.shop], "find, query, walk"),
                ("trace", ["find", "--graph", "shop.json", "--text", "pay"], "absolute"),
                ("trace", ["walk", "--graph", self.shop, "--seed", "Pay", "--repo", "project"], "absolute"),
                ("link", ["--config", "links.json"], "absolute"), ("view", ["--graph", self.shop, "--repo", "project", "--output", self.work / "p.html"], "absolute"),
                ("view", ["--graph", self.shop, "--repo", "shop=project", "--output", self.work / "p.html"], "absolute")):
            with self.subTest(skill=skill, arguments=arguments):
                result = self.run_skill(skill, *arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)

    def test_start_without_isolation_or_engine_explains_itself(self):
        for skill in ("trace", "link", "view"):
            with self.subTest(skill):
                self.assertIn("-I -S", self.run_skill(skill, "find", flags=()).stderr)
                self.assertIn("engine is missing", self.run_skill(skill, "find", plugin=ROOT / "plugins/kb").stderr)

    def test_skill_texts_name_real_options_and_about_lists_every_skill(self):
        about = (SKILLS / "about/SKILL.md").read_text(encoding="utf-8")
        for folder in sorted(path for path in SKILLS.iterdir() if path.is_dir()):
            with self.subTest(folder.name):
                text = (folder / "SKILL.md").read_text(encoding="utf-8")
                self.assertRegex(text, rf"^---\nname: {folder.name}\ndescription: .+\ndisable-model-invocation: true\n---\n")
                self.assertIn(f"`kb:{folder.name}`", about)
        for skill, commands in (("trace", ("find", "query", "walk")), ("link", ("link",)), ("view", ("view",))):
            text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
            known = "".join(self.run_skill(skill, *([command] if skill == "trace" else []), "--help").stdout for command in commands)
            self.assertEqual(set(re.findall(r"(--[a-z][a-z-]+)", text)) - set(re.findall(r"(--[a-z][a-z-]+)", known)), set(), skill)


if __name__ == "__main__":
    unittest.main()
