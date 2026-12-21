"""Adapt trusted Vue compiler facts to the existing SFC graph contract."""

from collections.abc import Mapping
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Thread
from time import monotonic

from tools.source_map.adapters.web.vue.extract import Block, ModuleImport, Registration, Tag, VueFacts, _NATIVE
from tools.source_map.models import BatchFileFacts, Diagnostic, FileFacts
from tools.source_map.pipeline.batch import BatchAdapter


SUFFIXES = frozenset({".vue"})
_MAX_OUTPUT = 32 * 1024 * 1024
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,255}")
_BLOCK_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,255}")
_BINDING = re.compile(r"[\w$]{1,320}")
_TAG_REASONS = {None, "dynamic_component_selector", "template_local_binding_or_unknown_scope"}
_ERRORS = {"unsupported_vue_sfc_boundary", "unsupported_vue_script_syntax"}
_STATUSES = {"observed", "unsupported_template", "unsupported_script"}


def _need(condition):
    if not condition:
        raise ValueError("Vue compiler returned invalid source-map facts")


def _positions(source: bytes, requested: set[int]) -> dict[int, tuple[int, int]]:
    # Roslyn/TS/Vue positions count UTF-16 code units. Graph columns count UTF-8 bytes.
    text = source.decode("utf-8")
    offsets = iter(sorted(requested))
    wanted = next(offsets, None)
    result = {}
    utf16, line, column = 0, 1, 1
    for index, char in enumerate(text):
        if wanted is None:
            break
        _need(wanted >= utf16)
        if wanted == utf16:
            result[wanted] = line, column
            wanted = next(offsets, None)
        utf16 += 1 + (ord(char) > 0xFFFF)
        if char == "\n" or char == "\r" and (index + 1 == len(text) or text[index + 1] != "\n"):
            line, column = line + 1, 1
        else:
            column += len(char.encode("utf-8"))
    if wanted is not None:
        _need(wanted == utf16 and next(offsets, None) is None)
        result[wanted] = line, column
    return result


def _rows(row, key, size):
    value = row[key]
    _need(isinstance(value, list) and all(isinstance(item, list) and len(item) == size for item in value))
    return value


def _named(value):
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def _binding(value):
    return value is None or isinstance(value, str) and _BINDING.fullmatch(value) is not None


def _decode(raw, sources, version):
    _need(len(raw) <= _MAX_OUTPUT)
    try:
        rows = json.loads(raw)
        _need(isinstance(rows, dict) and rows.keys() == sources.keys())
        result = {}
        for path, row in rows.items():
            _need(isinstance(row, dict)
                  and row.keys() == {"blocks", "imports", "registrations", "tags", "diagnostics"})
            blocks = _rows(row, "blocks", 3)
            imports = _rows(row, "imports", 4)
            registrations = None if row["registrations"] is None else _rows(row, "registrations", 3)
            tags = _rows(row, "tags", 5)
            errors = _rows(row, "diagnostics", 2)
            requested = ([i[1] for i in blocks] + [i[0] for i in imports]
                         + [i[2] for i in registrations or ()] + [i[1] for i in tags + errors])
            _need(all(type(index) is int and 0 <= index <= len(sources[path]) for index in requested))
            locations = _positions(sources[path], set(requested))
            facts = VueFacts(registrations=None if registrations is None else {},
                             malformed=bool(errors), compiler_version=version)
            for kind, at, status in blocks:
                _need(isinstance(kind, str) and _BLOCK_NAME.fullmatch(kind) and status in _STATUSES)
                facts.blocks.append(Block(kind, locations[at], status))
            for at, specifier, binding, type_only in imports:
                _need(isinstance(type_only, bool) and (binding is None or isinstance(binding, str))
                      and (specifier is None or isinstance(specifier, str) and len(specifier) <= 4096))
                if specifier and any(ord(char) < 32 or char == "\\" for char in specifier):
                    specifier = None
                facts.imports.append(ModuleImport(locations[at], specifier,
                                                 binding if _binding(binding) else None, type_only))
            for name, binding, at in registrations or ():
                _need(_named(name) and (binding is None or isinstance(binding, str))
                      and name not in {"constructor", "prototype", "__proto__"})
                facts.registrations.setdefault(name, []).append(
                    Registration(name, binding if _binding(binding) else None, locations[at]))
            for name, at, conditional, reason, official in tags:
                _need(_named(name) and isinstance(conditional, bool) and reason in _TAG_REASONS
                      and official is (version == 3))
                if official or name.lower() not in _NATIVE or reason is not None:
                    facts.tags.append(Tag(name, locations[at], conditional, reason))
            _need(all(reason in _ERRORS for reason, _ in errors))
            result[path] = BatchFileFacts(FileFacts("vue", [],
                diagnostics=[Diagnostic(reason, *locations[at]) for reason, at in errors],
                resolver_data=facts))
        return result
    except (TypeError, ValueError, IndexError, KeyError, RecursionError) as exc:
        raise ValueError("Vue compiler returned invalid source-map facts") from exc


def _trusted_file(value, label):
    path = Path(value)
    if (not path.is_absolute() or str(path).startswith(("//", "\\\\"))
            or path.resolve() != path or not path.is_file()):
        raise ValueError(f"Vue compiler {label} must be a trusted local absolute file")
    return path


def _run(command, directory, env, payload):
    # Drain output concurrently, stopping before an oversized result can fill memory.
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, cwd=directory, env=env)
    except OSError as exc:
        raise ValueError("Vue compiler helper could not start") from exc
    output, errors = [], []

    def send():
        try:
            with child.stdin:
                child.stdin.write(payload)
        except OSError as exc:
            errors.append(exc)

    def receive():
        try:
            with child.stdout:
                output.append(child.stdout.read(_MAX_OUTPUT + 1))
        except OSError as exc:
            errors.append(exc)

    writer = Thread(target=send, daemon=True)
    reader = Thread(target=receive, daemon=True)
    deadline = monotonic() + 120
    writer.start()
    reader.start()
    try:
        reader.join(max(0, deadline - monotonic()))
        if reader.is_alive() or not output or len(output[0]) > _MAX_OUTPUT:
            raise ValueError("Vue compiler helper exceeded its time or output limit")
        code = child.wait(timeout=max(0, deadline - monotonic()))
        writer.join(max(0, deadline - monotonic()))
        if code or errors or writer.is_alive():
            raise ValueError("Vue compiler helper could not complete with the approved runtime and source")
        return output[0]
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Vue compiler helper exceeded its time limit") from exc
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


def explicit_adapter(options):
    if options.keys() != {"node", "vue", "typescript", "version"} or options["version"] not in {"2", "3"}:
        raise ValueError("Vue compiler requires node, vue, typescript and version (2 or 3)")
    version = int(options["version"])
    node = _trusted_file(options["node"], "node")
    vue = _trusted_file(options["vue"], "entry")
    ts = _trusted_file(options["typescript"], "TypeScript")
    expected = "index.js" if version == 2 else "compiler-sfc.cjs.js"
    if node.name.lower() not in {"node", "node.exe"} or vue.name != expected or ts.name != "typescript.js":
        raise ValueError("Vue compiler requires Node and the approved Vue and TypeScript entry files")
    helper = Path(__file__).with_name("helper.cjs").resolve()

    def extract(sources: Mapping[str, bytes]) -> dict[str, BatchFileFacts]:
        payload = json.dumps({path: source.decode("utf-8") for path, source in sources.items()},
                             ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
        command = [str(node), "--max-old-space-size=512", str(helper), str(version), str(vue), str(ts)]
        return _decode(_run(command, helper.parent, env, payload), sources, version)

    return BatchAdapter("vue", SUFFIXES, extract, max_batch_bytes=16 * 1024 * 1024)
