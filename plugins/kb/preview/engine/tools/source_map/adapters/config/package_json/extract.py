"""Extract strict package.json script declarations without executing or publishing commands."""

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
import json
import re

from tools.source_map.models import Diagnostic, FileFacts


MAX_BYTES = 256 * 1024
_WHITESPACE = re.compile(r"[ \t\r\n]*")
_NEWLINE = re.compile(rb"\r\n|[\r\n]")
_SCRIPT_NAME = r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}"
_DECLARABLE = re.compile(_SCRIPT_NAME)
_RUN = re.compile(rf"[ \t]*npm[ \t]+run[ \t]+({_SCRIPT_NAME})[ \t]*")
_NODE = re.compile(r"[ \t]*node[ \t]+\./([A-Za-z0-9_./-]+\.(?:js|mjs|cjs))[ \t]*")


class _InvalidManifest(ValueError):
    def __init__(self, reason: str, offset: int):
        self.reason = reason
        self.offset = offset


class _DuplicateKey(ValueError):
    pass


def _strict_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey()
        result[key] = value
    return result


def _reject_constant(_: str):
    raise ValueError("not JSON")


@dataclass(frozen=True)
class Script:
    name: str
    line: int
    byte_column: int
    kind: str | None
    target: str | None
    reason: str | None


@dataclass(frozen=True)
class PackageFacts:
    scripts: tuple[Script, ...]


def _command(value: object) -> tuple[str | None, str | None, str | None]:
    if not isinstance(value, str):
        return None, None, "non_literal_script_command"
    if (call := _RUN.fullmatch(value)) is not None:
        return "npm_runs_script", call[1], None
    if (call := _NODE.fullmatch(value)) is not None:
        path = call[1]
        if all(part not in {".", "..", ""} for part in path.split("/")):
            return "npm_node_entry", path, None
    return None, None, "unsupported_script_command"


class _Reader:
    def __init__(self, source: bytes):
        self.text = source.decode("utf-8")
        self.decoder = json.JSONDecoder(object_pairs_hook=_strict_pairs, parse_constant=_reject_constant)
        self.lines = [0, *(match.end() for match in _NEWLINE.finditer(source))]
        self.offset_char = self.offset_byte = 0
        self.scripts: list[Script] = []
        self.diagnostics: list[Diagnostic] = []

    def _position(self, offset: int) -> tuple[int, int]:
        # Script keys are discovered in source order; precompute line starts once.
        if offset < self.offset_char:
            absolute = len(self.text[:offset].encode("utf-8"))
        else:
            self.offset_byte += len(self.text[self.offset_char:offset].encode("utf-8"))
            self.offset_char = offset
            absolute = self.offset_byte
        line = bisect_right(self.lines, absolute)
        return line, absolute - self.lines[line - 1] + 1

    def _space(self, pos: int) -> int:
        return _WHITESPACE.match(self.text, pos).end()

    def _value(self, pos: int) -> tuple[object, int]:
        try:
            return self.decoder.raw_decode(self.text, pos)
        except _DuplicateKey:
            raise _InvalidManifest("duplicate_json_key", pos) from None
        except json.JSONDecodeError as exc:
            raise _InvalidManifest("invalid_manifest_json", exc.pos) from None
        except (ValueError, RecursionError):
            raise _InvalidManifest("invalid_manifest_json", pos) from None

    def _object(self, pos: int, accept: Callable[[str, int, int], int]) -> int:
        # The stdlib validates values. This shallow walk preserves exact source key offsets.
        if self.text[pos:pos + 1] != "{":
            raise _InvalidManifest("invalid_manifest_json", pos)
        cursor = self._space(pos + 1)
        if self.text[cursor:cursor + 1] == "}":
            return cursor + 1
        keys = set()
        while True:
            start = cursor
            if self.text[start:start + 1] != '"':
                raise _InvalidManifest("invalid_manifest_json", start)
            name, cursor = self._value(start)
            if name in keys:
                raise _InvalidManifest("duplicate_json_key", start)
            keys.add(name)
            cursor = self._space(cursor)
            if self.text[cursor:cursor + 1] != ":":
                raise _InvalidManifest("invalid_manifest_json", cursor)
            cursor = self._space(accept(name, start, self._space(cursor + 1)))
            token = self.text[cursor:cursor + 1]
            if token == "}":
                return cursor + 1
            if token != ",":
                raise _InvalidManifest("invalid_manifest_json", cursor)
            cursor = self._space(cursor + 1)

    def _script(self, name: str, start: int, pos: int) -> int:
        value, stop = self._value(pos)
        line, column = self._position(start)
        if _DECLARABLE.fullmatch(name) is None:
            self.diagnostics.append(Diagnostic("unsupported_script_name", line, column))
            return stop
        kind, target, reason = _command(value)
        self.scripts.append(Script(name, line, column, kind, target, reason))
        return stop

    def _property(self, name: str, start: int, pos: int) -> int:
        if name == "scripts":
            if self.text[pos:pos + 1] == "{":
                return self._object(pos, self._script)
            self.diagnostics.append(Diagnostic("invalid_scripts_object", *self._position(start)))
        _, stop = self._value(pos)
        return stop

    def read(self) -> FileFacts:
        start = 1 if self.text.startswith("\ufeff") else 0
        try:
            stop = self._space(self._object(self._space(start), self._property))
            if stop != len(self.text):
                raise _InvalidManifest("invalid_manifest_json", stop)
        except _InvalidManifest as exc:
            # Never retain script facts from a partially valid or ambiguous manifest.
            return FileFacts("package_json", [], diagnostics=[Diagnostic(exc.reason, *self._position(exc.offset))])
        return FileFacts(
            "package_json",
            [("npm_script", script.name, script.line) for script in self.scripts],
            metadata={index: {"byte_column": script.byte_column} for index, script in enumerate(self.scripts)},
            resolver_data=PackageFacts(tuple(self.scripts)), diagnostics=self.diagnostics,
        )


def read_file_facts(source: bytes) -> FileFacts:
    """Read safe facts from an already-authorized npm manifest."""
    return _Reader(source).read()
