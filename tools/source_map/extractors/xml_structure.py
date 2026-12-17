"""Inspect only allowlisted XML project and Web.config structure; no evaluation."""

from bisect import bisect_right
from dataclasses import dataclass
import re
from xml.parsers import expat

from ..models import Diagnostic, FileFacts


MAX_BYTES = 256 * 1024
_MAX_DEPTH = 128
_LEGACY_MSBUILD = "http://schemas.microsoft.com/developer/msbuild/2003"
_SEPARATOR = "\x1f"
_SECTIONS = frozenset({
    "configSections", "appSettings", "connectionStrings", "location", "runtime", "startup",
    "system.web", "system.webServer", "system.web.extensions", "system.net",
    "system.diagnostics", "system.serviceModel",
})
_SEGMENT = re.compile(r"[\w. -]+")
_NEWLINE = re.compile(rb"\r\n|[\r\n]")


class _BlockedXml(ValueError):
    pass


@dataclass(frozen=True)
class ProjectReference:
    line: int
    byte_column: int
    path: str | None
    condition_scopes: tuple[str, ...]
    reason: str | None = None


@dataclass(frozen=True)
class ProjectFacts:
    references: tuple[ProjectReference, ...]


@dataclass(frozen=True)
class _Element:
    namespace: str
    name: str
    conditional: bool


def _split_name(name: str) -> tuple[str, str]:
    namespace, _, local = name.rpartition(_SEPARATOR)
    return namespace, local


def _path(value: str) -> str | None:
    if value != value.strip():
        return None
    normalized = value.replace("\\", "/")
    parts = normalized.split("/")
    if (not all(_SEGMENT.fullmatch(part) for part in parts)
            or not parts[-1].lower().endswith(".csproj")):
        return None
    return normalized


class _Reader:
    def __init__(self, source: bytes, language: str):
        self.source = source
        self.language = language
        self.lines = [0, *(m.end() for m in _NEWLINE.finditer(source))]
        self.stack: list[_Element] = []
        self.references: list[ProjectReference] = []
        self.sections: list[tuple[str, str, int]] = []
        self.metadata: dict[int, dict] = {}
        parser = self.parser = expat.ParserCreate("UTF-8", namespace_separator=_SEPARATOR)
        parser.StartElementHandler = self.start
        parser.EndElementHandler = self.end
        parser.XmlDeclHandler = self.declaration
        parser.StartDoctypeDeclHandler = self.unsafe
        parser.EntityDeclHandler = self.unsafe
        parser.UnparsedEntityDeclHandler = self.unsafe
        parser.NotationDeclHandler = self.unsafe
        parser.ExternalEntityRefHandler = self.unsafe
        parser.SkippedEntityHandler = self.unsafe
        parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def position(self, offset: int) -> tuple[int, int]:
        offset = max(offset, 0)
        line = bisect_right(self.lines, offset)
        return line, offset - self.lines[line - 1] + 1

    @staticmethod
    def declaration(_version: str, encoding: str | None, _standalone: int) -> None:
        if encoding is not None and encoding.casefold() not in {"utf-8", "utf8"}:
            raise _BlockedXml("unsupported_xml_encoding")

    @staticmethod
    def unsafe(*_args) -> None:
        raise _BlockedXml("unsafe_xml_declaration")

    def start(self, name: str, attrs: dict[str, str]) -> None:
        if len(self.stack) >= _MAX_DEPTH:
            raise _BlockedXml("xml_depth_limit")
        namespace, local = _split_name(name)
        item = _Element(namespace, local, "Condition" in attrs)
        self.stack.append(item)
        if len(self.stack) == 1:
            valid = ((local == "Project" and namespace in {"", _LEGACY_MSBUILD})
                     if self.language == "msbuild_project" else (local == "configuration" and not namespace))
            if not valid:
                raise _BlockedXml("unsupported_xml_root")
        elif self.language == "web_config":
            if len(self.stack) == 2 and not namespace and local in _SECTIONS:
                line, column = self.position(self.parser.CurrentByteIndex)
                self.metadata[len(self.sections)] = {"byte_column": column}
                self.sections.append(("web_config_section", local, line))
        elif len(self.stack) == 3 and local.casefold() == "projectreference":
            project, group, reference = self.stack
            if group.name == "ItemGroup" and group.namespace == namespace == project.namespace:
                self.project_reference(attrs, (project, group, reference))

    def end(self, _name: str) -> None:
        self.stack.pop()

    def project_reference(self, attrs: dict[str, str], levels: tuple[_Element, ...]) -> None:
        if "Include" not in attrs:
            return
        line, column = self.position(self.parser.CurrentByteIndex)
        scopes = tuple(label for label, item in zip(
            ("project", "item_group", "project_reference"), levels, strict=True,
        ) if item.conditional)
        if any(key.casefold() in {"remove", "exclude", "update"} for key in attrs):
            path, reason = None, "unsupported_reference_operation"
        else:
            path = _path(attrs["Include"])
            reason = None if path is not None else "non_literal_project_reference"
        self.references.append(ProjectReference(line, column, path, scopes, reason))

    def read(self) -> FileFacts:
        try:
            self.parser.Parse(self.source, True)
        except _BlockedXml as exc:
            return FileFacts(self.language, [], diagnostics=[
                Diagnostic(str(exc), *self.position(self.parser.CurrentByteIndex)),
            ])
        except expat.ExpatError:
            return FileFacts(self.language, [], diagnostics=[
                Diagnostic("invalid_xml", *self.position(self.parser.ErrorByteIndex)),
            ])
        if self.language == "web_config":
            return FileFacts(self.language, self.sections, metadata=self.metadata)
        return FileFacts(self.language, [], resolver_data=ProjectFacts(tuple(self.references)))


def read_project(source: bytes) -> FileFacts:
    """Read actual project-level literal item declarations, never evaluate MSBuild."""
    return _Reader(source, "msbuild_project").read()


def read_web_config(source: bytes) -> FileFacts:
    """Read only fixed root-section names, never attribute or text values."""
    return _Reader(source, "web_config").read()
