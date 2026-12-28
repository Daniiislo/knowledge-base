"""Focused tests of the opt-in Roslyn wire boundary without invoking source code."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.source_map.adapters.dotnet.csharp import roslyn
from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.pipeline.build import build_graph


def _file(path, *, declarations=(), members=(), calls=(), diagnostics=()):
    return {"path": path, "declarations": list(declarations), "members": list(members),
            "calls": list(calls), "diagnostics": list(diagnostics)}


def _named(kind, name, line=1, column=1, **extra):
    return {"kind": kind, "name": name, "line": line, "byte_column": column, **extra}


def _call(name, line=1, column=1, **extra):
    return {"caller": None, "name": name, "line": line, "byte_column": column,
            "argument_count": 0, **extra}


def _response(*rows):
    return json.dumps({"files": list(rows)}, ensure_ascii=False).encode("utf-8")


class RoslynAdapterTest(unittest.TestCase):
    def test_normalizes_approved_utf8_batch_and_preserves_call_ownership(self):
        sources = {"b.cs": "class Mé {}\n".encode(), "a.cs": b"class A {}\n"}
        response = _response(
            _file("b.cs", declarations=[_named("method", "Mé", column=7, unknown="secret")]),
            _file("a.cs", declarations=[_named("class", "A", namespace="Demo"),
                  _named("method", "entry", qualified_name="Demo.A.entry")],
                  members=[{"owner": 0, "member": 1, "relation": "method"}],
                  calls=[_call("Mé", target_path="b.cs", target_index=0,
                               receiver="other", conditional=True) | {"caller": 1},
                         _call("External", reason="external_or_implicit_target")],
                  diagnostics=[{"reason": "syntax_error", "line": 2, "byte_column": 1,
                                "message": "not for the graph"}]),
        )

        def transport(request):
            self.assertEqual(json.loads(request), {
                "files": [{"path": "a.cs", "text": "class A {}\n"},
                          {"path": "b.cs", "text": "class Mé {}\n"}],
                "references": [],
            })
            return response

        result = roslyn.extract_roslyn(sources, transport=transport)
        self.assertEqual(list(result), ["a.cs", "b.cs"])
        alpha, beta = result["a.cs"], result["b.cs"]
        self.assertEqual(beta.facts.metadata, {0: {"byte_column": 7}})
        self.assertEqual(alpha.facts.declarations, [("class", "A", 1), ("method", "entry", 1)])
        self.assertEqual(alpha.facts.relationships, [(0, 1, "method")])
        self.assertEqual(alpha.facts.metadata[1]["qualified_name"], "Demo.A.entry")
        self.assertEqual(alpha.facts.call_sites[0].caller_index, 1)
        self.assertTrue(alpha.facts.call_sites[0].conditional)
        self.assertEqual(alpha.targets[0].path, "b.cs")
        self.assertEqual(alpha.targets[0].declaration_index, 0)
        self.assertEqual(alpha.targets[1], None)
        self.assertEqual(alpha.reasons, (None, "external_or_implicit_target"))
        self.assertEqual(alpha.facts.diagnostics, [("syntax_error", 2, 1)])

    def test_relations_and_method_references_reach_the_graph(self):
        sources = {"Port.cs": b"interface IPort { void Open(); }\n", "Door.cs": b"class Door { void Open() {} void Map() { Use(Open); } }\n"}
        port = _file("Port.cs", declarations=[_named("interface", "IPort"), _named("method", "Open")],
                     members=[{"owner": 0, "member": 1, "relation": "method"}])
        relations = [{"relation": "implements", "source": 0, "target_path": "Port.cs", "target_index": 0},
                     {"relation": "implements", "source": 1, "target_path": "Port.cs", "target_index": 1}]
        door = _file("Door.cs", declarations=[_named("class", "Door"), _named("method", "Open"), _named("method", "Map")],
                     calls=[_call("Open", kind="method_reference", target_path="Door.cs", target_index=1) | {"caller": 2}])

        def scan(rows):
            return roslyn.extract_roslyn(sources, transport=lambda request: _response(port, {**door, "relations": rows}))

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for name, body in sources.items():
                (root / name).write_bytes(body)
            for command in (["init", "-q"], ["add", "."]):
                subprocess.run(["git", "-C", str(root), *command], check=True, capture_output=True)
            graph = build_graph(root, allow=tuple(sources), batch_adapters=(
                BatchAdapter("csharp", frozenset({".cs"}), lambda approved: scan(relations)),))
        nodes = {node["id"]: f"{node['path']}:{node['name']}" for node in graph["nodes"]}
        self.assertEqual([(edge["relation"], nodes[edge["source"]], nodes[edge["target"]], edge.get("kind"))
                          for edge in graph["edges"] if edge["relation"] in ("calls", "implements")], [
            ("calls", "Door.cs:Map", "Door.cs:Open", "method_reference"),
            ("implements", "Door.cs:Door", "Port.cs:IPort", None), ("implements", "Door.cs:Open", "Port.cs:Open", None)])
        for wrong in ({"relation": "replaces"}, {"relation": ["implements"]}, {"source": 9}, {"source": 2, "target_index": 0},
                      {"target_path": "Gone.cs"}, {"target_index": -1}, {"relation": "overrides"}):
            with self.subTest(wrong), self.assertRaisesRegex(roslyn.RoslynAdapterError, "relation"):
                scan([{**relations[0], **wrong}])
        # An older helper reports no relations, and its map stays valid.
        self.assertEqual(roslyn.extract_roslyn(sources, transport=lambda request: _response(port, door))["Door.cs"].relations, ())

    def test_explicit_empty_defines_and_global_usings_cross_wire(self):
        def transport(payload):
            request = json.loads(payload)
            self.assertEqual(request["defines"], [])
            self.assertEqual(request["global_usings"], ["Demo.Storage"])
            return _response(_file("a.cs"))

        roslyn.extract_roslyn({"a.cs": b""}, transport=transport, defines=(),
                              global_usings=("Demo.Storage",))

    def test_rejects_nonliteral_context_before_helper_starts(self):
        for options in (
            {"defines": ("DEBUG=1",)},
            {"defines": ("A", "A")},
            {"defines": ("x" * 257,)},
            {"global_usings": ("A.B; using C",)},
            {"global_usings": ("A..B",)},
        ):
            with self.subTest(options=options), self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.extract_roslyn({"a.cs": b""}, transport=lambda _: self.fail("unexpected transport"),
                                      **options)

    def test_optional_multiline_or_long_receiver_is_omitted(self):
        response = _response(_file("a.cs", calls=[
            _call("Run", receiver="nested.\r\nExpression", reason="no_compiler_target"),
            _call("Run", receiver="x" * 4097, reason="no_compiler_target"),
        ]))
        facts = roslyn.extract_roslyn({"a.cs": b""}, transport=lambda _: response)["a.cs"]
        self.assertEqual([site.receiver for site in facts.facts.call_sites], [None, None])

    def test_rejects_unapproved_and_duplicate_file_paths(self):
        for response in (_response(_file("../a.cs")), _response(_file("a.cs"), _file("a.cs")),
                         _response(), _response(_file("A.cs"))):
            with self.subTest(response=response), self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.extract_roslyn({"a.cs": b""}, transport=lambda _: response)

    def test_rejects_invalid_target_and_index(self):
        for target in ({"target_path": "hidden.cs", "target_index": 0},
                       {"target_path": "a.cs", "target_index": 1},
                       {"target_path": "a.cs", "target_index": True},
                       {"target_path": "a.cs"}, {"target_index": 0},
                       {"target_path": "a.cs", "target_index": 0, "reason": "no_compiler_target"}):
            response = _response(_file("a.cs", declarations=[_named("method", "Run")],
                                       calls=[_call("Run", **target)]))
            with self.subTest(target=target), self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.extract_roslyn({"a.cs": b"Run"}, transport=lambda _: response)

    def test_rejects_invalid_utf8_locations_and_unsanctioned_diagnostic_codes(self):
        variants = [
            _file("a.cs", declarations=[_named("method", "X", column=2)]),
            _file("a.cs", declarations=[_named("method", "X", line=0)]),
            _file("a.cs", diagnostics=[{"reason": "secret", "line": 1, "byte_column": 1}]),
        ]
        for response in variants:
            with self.subTest(response=response), self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.extract_roslyn({"a.cs": "é".encode()}, transport=lambda _: _response(response))

    def test_invalid_input_never_crosses_transport_boundary(self):
        for sources in ({"../a.cs": b""}, {"a.cs": b"\xff"}, {"a.js": b""}):
            with self.subTest(sources=sources), self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.extract_roslyn(sources, transport=lambda _: self.fail("unexpected transport"))
        with patch.object(roslyn, "_BATCH_BYTES", 12), self.assertRaises(roslyn.RoslynAdapterError):
            roslyn.extract_roslyn({"a.cs": b""}, transport=lambda _: self.fail("unexpected transport"))

    def test_reference_discovery_and_fixed_explicit_helper_command(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            helper = root / "RoslynHelper.dll"
            helper.touch()
            refs = root / "ref"
            refs.mkdir()
            first = refs / "A.dll"
            first.touch()
            (refs / "ignore.xml").touch()
            host = root / "dotnet.exe"
            host.touch()
            with patch.object(roslyn, "_run", return_value=_response(_file("a.cs"))) as run:
                factory = roslyn.create_roslyn_extractor(helper, refs, host)
                factory({"a.cs": b""})
                args, cwd, payload = run.call_args.args
                self.assertEqual(args, (str(host), str(helper)))
                self.assertEqual(cwd, helper.parent)
                self.assertEqual(json.loads(payload)["references"], [str(first)])
                factory({})
                run.assert_called_once()
            with self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.create_roslyn_extractor(helper, refs, Path("dotnet.exe"))

    def test_native_helper_is_invoked_directly_without_dotnet(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            native = root / ("RoslynHelper.exe" if os.name == "nt" else "RoslynHelper")
            native.touch()
            dll = root / "RoslynHelper.dll"
            dll.touch()
            refs = root / "ref"
            refs.mkdir()
            (refs / "A.dll").touch()
            with patch.object(roslyn, "_run", return_value=_response(_file("a.cs"))) as run:
                roslyn.create_roslyn_extractor(native, refs, None)({"a.cs": b""})
                self.assertEqual(run.call_args.args[0], (str(native),))
                self.assertEqual(run.call_args.args[1], root)
            with self.assertRaises(roslyn.RoslynAdapterError):
                roslyn.create_roslyn_extractor(dll, refs, None)

    def test_minimal_child_environment(self):
        with patch.dict(roslyn.os.environ, {
            "SYSTEMROOT": "system", "TEMP": "temp", "PATH": "untrusted",
            "DOTNET_STARTUP_HOOKS": "ignore", "CUSTOM_SECRET": "ignore",
        }, clear=True):
            self.assertEqual(roslyn._host_environment(), {"SYSTEMROOT": "system", "TEMP": "temp"})

    def test_rejects_over_limit_or_malformed_responses(self):
        for invalid in (b"[]", b"{invalid", b"\xff", b" " * 33):
            with (self.subTest(response=invalid), patch.object(roslyn, "_OUTPUT_BYTES", 32),
                  self.assertRaises(roslyn.RoslynAdapterError)):
                roslyn.extract_roslyn({"a.cs": b""}, transport=lambda _: invalid)
