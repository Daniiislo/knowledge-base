"""Run the optional TypeScript compiler against an approved in-memory batch."""

from collections.abc import Mapping
import json
import os
from pathlib import Path
import re
import subprocess

from tools.source_map.models import (
    BatchFileFacts, CallSite, CallTarget, Diagnostic, FileFacts, HttpCall, ModuleReference,
)
from tools.source_map.pipeline.batch import BatchAdapter

SUFFIXES = frozenset({".jsx", ".tsx", ".js", ".ts", ".mjs", ".mts", ".cjs", ".cts"})
LANGUAGES = frozenset({"typescript", "javascript"})
_MAX_OUTPUT = 64 * 1024 * 1024
_NAME = re.compile(r"[\w$#\u0080-\U0010ffff]{1,320}")
_KINDS = {"class", "interface", "type_alias", "function", "method", "constructor", "variable", "field", "property", "enum", "enum_member", "namespace"}
_SITE_KINDS = {"invocation", "constructor", "jsx_component"}
_REASONS = {"compiler_diagnostic", "no_scoped_compiler_target"}
_METHODS = {"DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"}


def _require(condition):
    if not condition:
        raise ValueError("TypeScript helper returned invalid source-map facts")


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _name(value):
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def _read_results(raw: bytes, sources: Mapping[str, bytes]) -> dict[str, BatchFileFacts]:
    _require(len(raw) <= _MAX_OUTPUT)
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("TypeScript helper did not return valid JSON") from exc
    _require(isinstance(rows, dict) and rows.keys() == sources.keys())
    result = {}
    for path, record in rows.items():
        _require(isinstance(record, dict)
                 and set(record) == {"language", "declarations", "members", "sites", "diagnostics", "modules", "requests"})
        language = "typescript" if Path(path).suffix.lower() in {".ts", ".tsx", ".cts", ".mts"} else "javascript"
        _require(record["language"] == language)
        lines = re.split(rb"\r\n|\r|\n|\xe2\x80[\xa8\xa9]", sources[path])
        declarations = []
        members = []
        sites = []
        targets = []
        reasons = []
        diagnostics = []

        for row in record["declarations"]:
            kind, name, line = row
            _require(kind in _KINDS and (_name(name) or kind == "function" and name == "<anonymous>")
                     and _integer(line, 1, len(lines)))
            declarations.append((kind, name, line))
        for owner, member, relation in record["members"]:
            _require(relation in {"defines", "method", "field", "property"}
                     and all(_integer(i, 0, len(declarations) - 1) for i in (owner, member)))
            members.append((owner, member, relation))

        def location(line, column):
            _require(_integer(line, 1, len(lines)) and _integer(column, 1, len(lines[line - 1]) + 1))
        for line, column in record["diagnostics"]:
            location(line, column)
            diagnostics.append(Diagnostic("syntax_error", line, column))
        for caller, name, line, column, count, kind, target, reason in record["sites"]:
            location(line, column)
            _require(_name(name) and _integer(count, 0, 200_000) and kind in _SITE_KINDS)
            _require(caller is None or _integer(caller, 0, len(declarations) - 1))
            if target is not None:
                _require(isinstance(target, list) and len(target) in {2, 3} and isinstance(target[0], str)
                         and target[0] in sources and type(target[1]) is int and target[1] >= 0
                         and reason is None)
                if len(target) == 3:
                    _require(target[2] == "declaration_only"
                             and target[0].lower().endswith((".d.ts", ".d.mts", ".d.cts")))
                target = CallTarget(*target)
            else:
                _require(reason in _REASONS)
            sites.append(CallSite(caller, None, name, line, column, count, kind))
            targets.append(target)
            reasons.append(reason)
        modules = []
        for spelling, line, column, kind, target, type_only in record["modules"]:
            location(line, column)
            _require(isinstance(spelling, str) and re.fullmatch(r"\.{1,2}/[\w./@-]{1,240}", spelling, re.ASCII)
                     and kind in {"import", "reexport"} and isinstance(type_only, bool))
            _require(target is None or isinstance(target, str) and target in sources)
            modules.append(ModuleReference(spelling, line, column, kind, target, type_only))
        requests = []
        for caller, line, column, method, base, address, conditional in record["requests"]:
            location(line, column)
            _require(caller is None or _integer(caller, 0, len(declarations) - 1))
            _require((method is None or method in _METHODS) and isinstance(conditional, bool)
                     and (base is None) == (address is None))
            if address is not None:
                _require(isinstance(base, str) and len(base) <= 200
                         and isinstance(address, str) and re.fullmatch(r"/[^?#]{0,1999}", address) is not None)
                # A person has to copy the base, so one with invisible characters is as good as unknown.
                if not base.isprintable():
                    base = address = None
            requests.append(HttpCall(caller, line, column, method, base, address, conditional))
        result[path] = BatchFileFacts(
            FileFacts(language, declarations, relationships=members,
                      call_sites=sites, diagnostics=diagnostics, http_calls=requests),
            tuple(targets), tuple(reasons), tuple(modules),
        )
    return result


def _trusted_file(value: str, label: str) -> Path:
    path = Path(value)
    if (not path.is_absolute() or str(path).startswith(("//", "\\\\"))
            or path.resolve() != path or not path.is_file()):
        raise ValueError(f"TypeScript compiler {label} must be a trusted local absolute file")
    return path


def explicit_adapter(options: dict[str, str]) -> BatchAdapter:
    if options.keys() != {"node", "compiler"}:
        raise ValueError("jsx-tsx-compiler requires node and compiler adapter options")
    node = _trusted_file(options["node"], "node")
    compiler = _trusted_file(options["compiler"], "compiler")
    if compiler.name != "typescript.js":
        raise ValueError("TypeScript compiler must point at the official typescript.js module")
    helper = Path(__file__).with_name("helper.cjs").resolve()

    def extract(sources: Mapping[str, bytes]) -> dict[str, BatchFileFacts]:
        payload = json.dumps({path: source.decode("utf-8") for path, source in sources.items()},
                             ensure_ascii=False).encode("utf-8")
        # The target repo cannot inject a Node preload, module path, or working directory.
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
        try:
            result = subprocess.run(
                [str(node), "--max-old-space-size=768", str(helper), str(compiler)],
                input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=env, cwd=helper.parent, timeout=180, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("TypeScript compiler helper could not complete") from exc
        if result.returncode:
            raise ValueError("TypeScript compiler helper could not complete")
        try:
            return _read_results(result.stdout, sources)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("TypeScript helper returned invalid source-map facts") from exc

    return BatchAdapter("typescript", SUFFIXES, extract, output_languages=LANGUAGES)
