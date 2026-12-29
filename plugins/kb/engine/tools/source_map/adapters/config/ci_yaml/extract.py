"""Bounded navigation reader for explicitly selected CI workflow profiles, not a YAML evaluator."""
from dataclasses import dataclass
import re

from tools.source_map.models import Diagnostic, FileFacts

MAX_BYTES = 256 * 1024
_KEY_CHARS = rb"[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)*"
_KEY = re.compile(rb"(?P<key>" + _KEY_CHARS + rb"|'" + _KEY_CHARS + rb"'|\"" +
                  _KEY_CHARS + rb"\"):(?=[ \t]|$)[ \t]*")
_GH_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_-]{0,127}")
_GL_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_.:-]{0,127}")
_YAML_NON_STRINGS = {b"true", b"false", b"null"}
_GITLAB_NON_STRINGS = _YAML_NON_STRINGS | {b"yes", b"no", b"on", b"off"}
_SCRIPT = re.compile(rb"(?:\./)?(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)+[A-Za-z0-9_][A-Za-z0-9_.-]*\.sh")
_HEADER = re.compile(rb"[|>](?:[1-9][+-]?|[+-][1-9]?)?")
_SHELL = re.compile(rb"(?:sh|bash)")
_CHECKOUT = re.compile(rb"actions/checkout@[A-Za-z0-9][A-Za-z0-9_./-]*", re.IGNORECASE)
_CHECKOUT_PREFIX = b"actions/checkout@"
_GITLAB_GLOBAL = {b"include", b"workflow", b"stages", b"types", b"variables", b"default",
                  b"image", b"services", b"before_script", b"after_script", b"cache", b"spec"}


@dataclass(frozen=True)
class Line:
    text: bytes
    line: int
    column: int
    bom: int = 0

    def part(self, offset: int, length: int | None = None) -> "Line":
        end = None if length is None else offset + length
        return Line(self.text[offset:end], self.line, self.column + offset, self.bom)

    @property
    def byte_column(self) -> int:
        return self.column + self.bom + 1


@dataclass(frozen=True)
class Entry:
    key: Line
    value: Line
    body: list[Line]


@dataclass(frozen=True)
class Reference:
    job: str
    kind: str
    target: str | None
    line: int
    byte_column: int
    reason: str | None = None


@dataclass(frozen=True)
class WorkflowFacts:
    references: list[Reference]


class UnsupportedShape(ValueError):
    def __init__(self, line: Line):
        self.line = line


def _trim(value: bytes) -> bytes:
    # Only the simple literals below accept trailing comments; their syntax excludes embedded hashes.
    return re.split(rb"[ \t]+#", value, maxsplit=1)[0].rstrip(b" \t")


def _dash(text: bytes) -> bool:
    return text == b"-" or text.startswith((b"- ", b"-\t"))


def _item(line: Line) -> Line:
    offset = 1
    while line.text[offset:offset + 1] in (b" ", b"\t"):
        offset += 1
    return line.part(offset)


def _closed_scalar(line: Line) -> bool:
    """Discard multiline/complex scalar forms that could disguise structural rows."""
    text = line.text
    first = text[:1]
    if first in (b"&", b"*", b"!"):
        return False
    if first not in (b"'", b'"', b"[", b"{"):
        return True
    closer: list[int] = []
    quote = None
    index = 0
    while index < len(text):
        ch = text[index]
        if quote is not None:
            if quote == 34 and ch == 92:
                index += 2
                continue
            if ch == quote:
                if quote == 39 and text[index + 1:index + 2] == b"'":
                    index += 2
                    continue
                quote = None
                if first in (b"'", b'"') and not closer:
                    rest = text[index + 1:]
                    return not rest.strip() or (rest[:1] in (b" ", b"\t") and rest.lstrip().startswith(b"#"))
        elif ch == 35 and (index == 0 or text[index - 1] in b" \t"):
            break
        elif ch in (34, 39):
            quote = ch
        elif ch in (91, 123):
            closer.append(93 if ch == 91 else 125)
        elif ch in (93, 125):
            if not closer or closer.pop() != ch:
                return False
            if not closer:
                rest = text[index + 1:]
                return not rest.strip() or (rest[:1] in (b" ", b"\t") and rest.lstrip().startswith(b"#"))
        index += 1
    return False


def _lines(source: bytes) -> list[Line]:
    # Keep raw byte offsets. Block scalars never create candidate workflow keys.
    result: list[Line] = []
    block_indent: int | None = None
    for number, raw in enumerate(source.split(b"\n"), 1):
        bom = 3 if number == 1 and raw.startswith(b"\xef\xbb\xbf") else 0
        raw = raw[bom:].removesuffix(b"\r")
        visible = raw.lstrip(b" ")
        indent = len(raw) - len(visible)
        line = Line(visible, number, indent, bom)
        if re.search(rb"[\x00-\x08\x0b-\x1f\x7f]|\xc2\x85|\xe2\x80[\xa8\xa9]", raw):
            raise UnsupportedShape(line)
        if not visible.strip() or visible.startswith(b"#"):
            continue
        if block_indent is not None and indent > block_indent:
            continue
        block_indent = None
        if visible.startswith(b"\t") or (indent == 0 and visible.startswith((b"---", b"...", b"%"))):
            raise UnsupportedShape(line)
        candidate = _item(line) if _dash(line.text) else line
        key = _KEY.match(candidate.text)
        if key is not None:
            candidate = candidate.part(key.end())
        if _HEADER.fullmatch(_trim(candidate.text)):
            block_indent = candidate.column if key is None else candidate.column - key.end()
            if key is None and _dash(line.text):
                block_indent = line.column
        if not _closed_scalar(candidate):
            raise UnsupportedShape(candidate)
        result.append(line)
    return result


def _mapping(lines: list[Line]) -> dict[bytes, Entry]:
    """Read one direct mapping; all nested bodies remain scoped to their parent."""
    entries: dict[bytes, Entry] = {}
    if not lines:
        return entries
    indent = lines[0].column
    index = 0
    while index < len(lines):
        line = lines[index]
        key_match = _KEY.match(line.text)
        if line.column != indent or key_match is None:
            raise UnsupportedShape(line)
        key = key_match["key"].strip(b"'\"")
        value = line.part(key_match.end())
        start = index + 1
        index = start
        indentless = not _trim(value.text) or value.text.startswith(b"#")
        while index < len(lines) and (lines[index].column > indent or
                                       (indentless and lines[index].column == indent and _dash(lines[index].text))):
            index += 1
        if key in entries:
            raise UnsupportedShape(line)
        entries[key] = Entry(line, value, lines[start:index])
    return entries


def _sequence(lines: list[Line]) -> list[list[Line]]:
    if not lines:
        return []
    indent = lines[0].column
    items: list[list[Line]] = []
    for line in lines:
        if line.column == indent and _dash(line.text):
            head = _item(line)
            items.append([head] if head.text else [])
        elif line.column <= indent or not items:
            raise UnsupportedShape(line)
        else:
            items[-1].append(line)
    return items


def _literal(line: Line, pattern: re.Pattern[bytes]) -> tuple[str, Line] | None:
    text = _trim(line.text)
    if text[:1] in (b"'", b'"') and text[-1:] == text[:1] and len(text) >= 2:
        text = text[1:-1]
        line = line.part(1)
    return (text.decode("ascii"), line) if pattern.fullmatch(text) else None


def _empty(line: Line) -> bool:
    return not line.text or line.text.startswith(b"#")


def _children(entry: Entry) -> dict[bytes, Entry]:
    if _empty(entry.value):
        return _mapping(entry.body)
    if not entry.body and _trim(entry.value.text) == b"{}":
        return {}
    raise UnsupportedShape(entry.value)


def _job_name(line: Line, gitlab: bool) -> tuple[str, Line] | None:
    value = _trim(line.text)
    non_strings = _GITLAB_NON_STRINGS if gitlab else _YAML_NON_STRINGS
    if value.lower() in non_strings:
        return None
    return _literal(line, _GL_NAME if gitlab else _GH_NAME)


def _names(entry: Entry, *, gitlab: bool) -> list[tuple[str, Line] | None]:
    value = _trim(entry.value.text)
    if value.startswith(b"[") and value.endswith(b"]") and not entry.body:
        inner = value[1:-1]
        if not inner.strip():
            return []
        matches = []
        offset = 1
        for part in inner.split(b","):
            trimmed = part.lstrip(b" ")
            if trimmed:
                start = offset + len(part) - len(trimmed)
                matches.append(_job_name(entry.value.part(start, len(trimmed)), gitlab))
            elif offset != len(value) - 1:
                return [None]
            offset += len(part) + 1
        return matches if all(match is not None for match in matches) else [None]
    if not _empty(entry.value):
        return [None] if entry.body or gitlab else [_job_name(entry.value, gitlab)]
    matches = []
    for item in _sequence(entry.body):
        if len(item) == 1 and (value := _job_name(item[0], gitlab)):
            matches.append(value)
        elif gitlab and item:
            try:
                fields = _mapping(item)
                job = fields.get(b"job")
                matches.append(_job_name(job.value, gitlab)
                               if job and not job.body and set(fields) <= {b"job", b"artifacts", b"optional"}
                               else None)
            except UnsupportedShape:
                matches.append(None)
        else:
            matches.append(None)
    return matches


def _run_defaults(fields: dict[bytes, Entry]) -> tuple[bool, Entry | None]:
    if b"defaults" not in fields:
        return False, None
    try:
        default = _children(fields[b"defaults"]).get(b"run")
        if default is not None:
            run = _children(default)
            return bool(set(run) - {b"shell"}), run.get(b"shell")
        return False, None
    except UnsupportedShape:
        return True, None


def _checkout_ok(fields: dict[bytes, Entry]) -> bool:
    if b"with" not in fields:
        return True
    try:
        options = _children(fields[b"with"])
        return not set(options).intersection({b"path", b"repository"})
    except UnsupportedShape:
        return False


def _scripts(job: str, fields: dict[bytes, Entry], root: dict[bytes, Entry]) -> list[Reference]:
    steps = fields.get(b"steps")
    if steps is None or not _empty(steps.value):
        return []
    root_block, root_shell = _run_defaults(root)
    job_block, job_shell = _run_defaults(fields)
    checkout = False
    references = []
    for item in _sequence(steps.body):
        try:
            step = _mapping(item)
        except UnsupportedShape:
            # Unsupported step could move the checkout or hide execution settings.
            checkout = False
            continue
        use = step.get(b"uses")
        run = step.get(b"run")
        if use and _trim(use.value.text).lstrip(b"'\\\"").lower().startswith(_CHECKOUT_PREFIX):
            # A checkout-shaped step can replace the active repository even with an unsupported ref.
            checkout = (_literal(use.value, _CHECKOUT) is not None and not use.body and
                        run is None and _checkout_ok(step) and
                        not set(step).intersection({b"if", b"continue-on-error"}))
        if run is None or run.body or _empty(run.value):
            continue
        literal = _literal(run.value, _SCRIPT)
        if literal is None:
            continue
        path, at = literal
        shell = step.get(b"shell") or job_shell or root_shell
        supported_shell = shell is None or (not shell.body and _literal(shell.value, _SHELL) is not None)
        runner = fields.get(b"runs-on")
        runner_values = [runner.value, *runner.body] if runner is not None else []
        windows_default = shell is None and any(b"windows" in token.text.lower() for token in runner_values)
        permitted = (checkout and not root_block and not job_block and use is None and
                     b"working-directory" not in step and supported_shell and not windows_default)
        references.append(Reference(job, "ci_runs_script", path.removeprefix("./") if permitted else None,
                                    at.line, at.byte_column,
                                    None if permitted else "unsupported_script_context"))
    return references


def _read(source: bytes, gitlab: bool) -> FileFacts:
    facts = FileFacts("gitlab_ci_yaml" if gitlab else "github_actions_yaml", [])
    try:
        lines = _lines(source)
        if lines and lines[0].column:
            raise UnsupportedShape(lines[0])
        root = _mapping(lines)
        jobs = root if gitlab else (_children(root[b"jobs"]) if b"jobs" in root else {})
        declarations, metadata, references = [], {}, []
        for key, entry in jobs.items():
            if gitlab and (key in _GITLAB_GLOBAL or key.startswith(b".")):
                continue
            key_token = _KEY.match(entry.key.text)
            assert key_token is not None
            identifier = _job_name(entry.key.part(0, key_token.end("key")), gitlab)
            if identifier is None:
                raise UnsupportedShape(entry.key)
            job, _ = identifier
            metadata[len(declarations)] = {"byte_column": entry.key.byte_column}
            declarations.append(("ci_job", job, entry.key.line))
            fields = _children(entry)
            if (needs := fields.get(b"needs")) is not None:
                for match in _names(needs, gitlab=gitlab):
                    name, pos = match if match is not None else (None, needs.key)
                    references.append(Reference(job, "ci_needs_job", name, pos.line, pos.byte_column,
                                                None if name is not None else "unsupported_needs"))
            if not gitlab:
                references.extend(_scripts(job, fields, root))
    except UnsupportedShape as exc:
        facts.diagnostics.append(Diagnostic("unsupported_ci_yaml_structure", exc.line.line, exc.line.byte_column))
        return facts
    facts.declarations = declarations
    facts.metadata = metadata
    facts.resolver_data = WorkflowFacts(references)
    return facts


def read_github(source: bytes) -> FileFacts:
    return _read(source, gitlab=False)


def read_gitlab(source: bytes) -> FileFacts:
    return _read(source, gitlab=True)
