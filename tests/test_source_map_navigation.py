import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.source_map.models import BatchFileFacts, FileFacts
from tools.source_map.navigation import find_nodes, search_words, tokens, walk
from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.pipeline.build import build_graph


def node(name, path, **extra):
    return {"id": f"{path}:{name}", "kind": "method", "name": name, "path": path, "line": 1, **extra}


def edge(source, target, relation="calls", line=1):
    return {"source": source, "target": target, "relation": relation, "path": source.split(":")[0], "line": line}


def cycle():
    names = [node(name, "src/a.cs") for name in ("A", "B", "C", "D")]
    ids = [entry["id"] for entry in names]
    return {"nodes": names, "edges": [edge(ids[0], ids[1]), edge(ids[1], ids[2]), edge(ids[2], ids[0]),
                                      edge(ids[2], ids[3]), edge(ids[0], ids[1], line=9)],
            "skipped": [], "diagnostics": [], "call_sites": []}


class FindTest(unittest.TestCase):
    def test_exact_names_rank_before_token_overlap_and_ties_use_path(self):
        graph = {"nodes": [node("CanArchiveNotebook", "src/z.cs"), node("Archive", "src/b.cs"),
                           node("Archive", "src/a.cs"), node("Unrelated", "src/archive.cs"),
                           node("Other", "src/c.cs")], "edges": []}
        found = find_nodes(graph, "Archive")
        self.assertEqual([(m["node"]["name"], m["node"]["path"]) for m in found["matches"]],
                         [("Archive", "src/a.cs"), ("Archive", "src/b.cs"), ("CanArchiveNotebook", "src/z.cs"),
                          ("Unrelated", "src/archive.cs")])
        self.assertEqual([m["match"] for m in found["matches"]], ["exact", "exact", "name", "path"])

    def test_vocabulary_finds_a_symbol_without_its_exact_name(self):
        graph = {"nodes": [node("CanArchive", "src/p.cs"), node("Save", "src/p.cs")], "edges": []}
        self.assertEqual(find_nodes(graph, "who may archive a notebook")["matches"][0]["node"]["name"], "CanArchive")

    def test_owner_name_disambiguates_duplicate_members(self):
        owners = [node("Invoice", "src/a.cs"), node("Report", "src/b.cs")]
        members = [node("Build", "src/a.cs"), node("Build", "src/b.cs")]
        graph = {"nodes": owners + members, "edges": [edge("src/a.cs:Invoice", "src/a.cs:Build", "method"),
                                                       edge("src/b.cs:Report", "src/b.cs:Build", "method")]}
        found = find_nodes(graph, "build report")["matches"]
        self.assertEqual((found[0]["node"]["path"], found[0]["owners"]), ("src/b.cs", ["Report"]))

    def test_limit_is_visible(self):
        graph = {"nodes": [node("Run", f"src/{i}.cs") for i in range(5)], "edges": []}
        found = find_nodes(graph, "Run", limit=2)
        self.assertEqual((len(found["matches"]), found["total"], found["truncated"]), (2, 5, True))
        for limit in (0, -1, True):
            with self.assertRaises(ValueError):
                find_nodes(graph, "Run", limit=limit)

    def test_old_graph_reports_unknown_freshness(self):
        self.assertEqual(find_nodes({"nodes": [], "edges": []}, "Run")["scope"]["freshness"], "unknown")


class WalkTest(unittest.TestCase):
    def test_cycle_is_visited_once_and_parallel_evidence_is_kept(self):
        result = walk(cycle(), ["src/a.cs:A"], "out", ["calls"])
        self.assertEqual([(n["node"]["name"], n["depth"]) for n in result["nodes"]],
                         [("A", 0), ("B", 1), ("C", 2), ("D", 3)])
        self.assertEqual(len(result["edges"]), 5)
        self.assertFalse(result["truncated"])

    def test_direction_and_relation_filters(self):
        self.assertEqual([n["node"]["name"] for n in walk(cycle(), ["src/a.cs:D"], "in", [], depth=1)["nodes"]],
                         ["D", "C"])
        self.assertEqual(walk(cycle(), ["src/a.cs:A"], "out", ["defines"])["edges"], [])

    def test_every_cap_is_reported(self):
        for limits, reason in (({"depth": 1}, "depth"), ({"max_nodes": 2}, "nodes"), ({"max_edges": 1}, "edges")):
            with self.subTest(reason):
                result = walk(cycle(), ["src/a.cs:A"], "out", [], **limits)
                self.assertTrue(result["truncated"])
                self.assertIn(reason, result["truncated_by"])
        self.assertLessEqual(len(walk(cycle(), ["src/a.cs:A"], "out", [], max_nodes=2)["nodes"]), 2)

    def test_unknown_seed_and_direction_are_errors(self):
        for seeds, direction in ((["missing"], "out"), ([], "out"), (["src/a.cs:A"], "sideways")):
            with self.assertRaises(ValueError):
                walk(cycle(), seeds, direction, [])

    def test_missing_endpoint_is_reported_not_dropped(self):
        graph = cycle()
        graph["edges"].append(edge("src/a.cs:A", "src/gone.cs:X"))
        result = walk(graph, ["src/a.cs:A"], "out", [], depth=1)
        self.assertEqual(result["missing_endpoints"], ["src/gone.cs:X"])
        self.assertIn("src/gone.cs:X", [e["target"] for e in result["edges"]])

    def test_unresolved_context_of_visited_code_is_visible(self):
        graph = cycle()
        graph["call_sites"] = [{"caller": "src/a.cs:B", "name": "Save", "path": "src/a.cs", "line": 4,
                                "resolution": "unresolved", "reason": "external_or_implicit_target"}]
        graph["diagnostics"] = [{"path": "src/a.cs", "reason": "unknown_build_configuration", "line": 1}]
        result = walk(graph, ["src/a.cs:A"], "out", [])
        self.assertEqual(result["unresolved"][0]["reason"], "external_or_implicit_target")
        self.assertEqual(result["scope"]["diagnostics"][0]["reason"], "unknown_build_configuration")


class WordTest(unittest.TestCase):
    def test_accented_words_stay_whole_and_common_words_are_dropped(self):
        self.assertEqual(tokens("ho\u00e0n ti\u1ec1n CanArchive_30"), {"ho\u00e0n", "ti\u1ec1n", "can", "archive", "30"})
        self.assertEqual(search_words("When can the owner archive it?"), {"owner", "archive"})


class ProvenanceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "src").mkdir()
        self.source = self.root / "src/a.ts"
        self.source.write_text("function Hint() {}\nfunction Run() { Hint(); }\n", encoding="utf-8", newline="\n")
        (self.root / "src/logo.bin").write_bytes(b"\0\1")
        self.git("init", "--quiet")
        self.git("add", "--", "src")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "core.autocrlf=false", *args], check=True, capture_output=True)

    def provenance(self, **options):
        return build_graph(self.root, allow=("src",), **options)["provenance"]

    def test_records_scope_hashes_and_revision_without_a_clock(self):
        first = self.provenance()
        self.assertEqual(first, self.provenance())
        self.assertEqual(first["schema"], 2)
        self.assertEqual(first["scope"], {"allow": ["src"], "exclude": []})
        self.assertEqual(first["sources"], {
            "src/a.ts": hashlib.sha256(self.source.read_bytes()).hexdigest(), "src/logo.bin": None})
        self.assertEqual((first["code_revision"], first["dirty"]), (None, None))
        self.assertRegex(first["tool"]["digest"], "^[0-9a-f]{64}$")
        self.git("commit", "--quiet", "-m", "x")
        committed = self.provenance()
        self.assertRegex(committed["code_revision"], "^[0-9a-f]{40}")
        self.assertEqual(committed["dirty"], {})

    def test_same_size_edit_is_detected_as_dirty(self):
        self.git("commit", "--quiet", "-m", "x")
        before = self.provenance()
        self.source.write_text(self.source.read_text().replace("Hint", "Tint"), encoding="utf-8", newline="\n")
        after = self.provenance()
        self.assertEqual(before["code_revision"], after["code_revision"])
        self.assertEqual(after["dirty"], {"src/a.ts": after["sources"]["src/a.ts"]})
        self.assertNotEqual(before["sources"], after["sources"])

    def test_line_ending_checkout_is_not_reported_as_an_edit(self):
        self.git("commit", "--quiet", "-m", "x")
        self.source.write_bytes(self.source.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.provenance()["dirty"], {})

    def test_repository_filter_command_never_runs(self):
        self.git("commit", "--quiet", "-m", "x")
        marker = self.root / "ran.txt"
        self.git("config", "filter.trap.clean", f"echo ran > '{marker.as_posix()}'; cat")
        (self.root / ".gitattributes").write_text("*.ts filter=trap\n", encoding="utf-8")
        self.source.write_text("function Other() {}\n", encoding="utf-8")
        self.assertIn("src/a.ts", self.provenance()["dirty"])
        self.assertFalse(marker.exists())

    def test_partial_clone_never_fetches_through_a_repository_command(self):
        self.git("commit", "--quiet", "-m", "x")
        clone, marker = self.root / "clone", self.root / "fetched.txt"
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("clone", "--quiet", "--filter=tree:0", "--no-checkout", self.root.as_uri(), str(clone))
        subprocess.run(["git", "-C", str(clone), "config", "remote.origin.uploadpack",
                        f"echo ran > '{marker.as_posix()}'; git-upload-pack"], check=True)
        (clone / "src").mkdir()
        (clone / "src/a.ts").write_bytes(self.source.read_bytes())
        # Add the file without reading the missing tree, as the map build itself does.
        subprocess.run(["git", "-C", str(clone), "add", "--", "src/a.ts"], check=True, capture_output=True)
        marker.unlink(missing_ok=True)
        provenance = build_graph(clone, allow=("src",))["provenance"]
        self.assertFalse(marker.exists())
        head = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True)
        # The reference names the revision. The missing tree leaves the working-tree state unknown, not clean.
        self.assertEqual((provenance["code_revision"], provenance["dirty"]), (head.stdout.strip(), None))
        self.assertEqual(provenance["sources"]["src/a.ts"], hashlib.sha256(self.source.read_bytes()).hexdigest())

    def test_edit_during_a_build_aborts(self):
        def extract(sources):
            self.source.write_text("function Changed() {}\n", encoding="utf-8")
            return {path: BatchFileFacts(FileFacts("example", [])) for path in sources}

        adapter = BatchAdapter("example", frozenset({".ts"}), extract)
        with self.assertRaisesRegex(ValueError, "changed during"):
            self.provenance(batch_adapters=(adapter,))

    def test_compiler_identity_is_recorded_or_shown_as_unknown(self):
        def extract(sources):
            return {path: BatchFileFacts(FileFacts("example", [])) for path in sources}

        unknown = self.provenance(batch_adapters=(BatchAdapter("example", frozenset({".ts"}), extract),))
        self.assertEqual(unknown["context"]["adapters"], [{"language": "example", "identity": None}])
        known = [self.provenance(batch_adapters=(BatchAdapter("example", frozenset({".ts"}), extract,
                                                              identity=lambda value=value: value),))
                 for value in ("one", "two")]
        self.assertEqual(known[0]["context"]["adapters"][0]["identity"], "one")
        self.assertNotEqual(known[0]["context"]["digest"], known[1]["context"]["digest"])


class NavigationCliTest(unittest.TestCase):
    def test_find_and_walk_read_a_saved_graph(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "graph.json"
            path.write_text(json.dumps(cycle()), encoding="utf-8")

            def run(*args):
                return subprocess.run([sys.executable, "-B", "-m", "tools.source_map", *args, "--graph", str(path)],
                                      capture_output=True, text=True)

            found = run("find", "--text", "B", "--limit", "1")
            self.assertEqual(json.loads(found.stdout)["matches"][0]["node"]["id"], "src/a.cs:B")
            walked = run("walk", "--seed", "src/a.cs:A", "--depth", "2")
            self.assertEqual([n["node"]["name"] for n in json.loads(walked.stdout)["nodes"]], ["A", "B", "C"])
            self.assertEqual(run("walk", "--seed", "missing").returncode, 1)


if __name__ == "__main__":
    unittest.main()
