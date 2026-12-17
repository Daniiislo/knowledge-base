"""Language-neutral extraction records; declaration indexes are local to one file."""

from dataclasses import dataclass, field
from typing import NamedTuple


class CallSite(NamedTuple):
    caller_index: int | None
    receiver: str | None
    name: str
    line: int
    byte_column: int
    argument_count: int
    kind: str = "invocation"
    conditional: bool = False


class Diagnostic(NamedTuple):
    reason: str
    line: int
    byte_column: int


@dataclass
class FileFacts:
    language: str
    declarations: list[tuple[str, str, int]]
    metadata: dict[int, dict] = field(default_factory=dict)
    relationships: list[tuple[int, int, str]] = field(default_factory=list)
    namespace_imports: list[tuple[str, int]] = field(default_factory=list)
    namespace_memberships: list[tuple[str, int, list[int]]] = field(default_factory=list)
    call_sites: list[CallSite] = field(default_factory=list)
    # Opaque to shared assembly; only the owning language resolver interprets this payload.
    resolver_data: object | None = None
    diagnostics: list[Diagnostic] = field(default_factory=list)


@dataclass
class ResolvedFile:
    path: str
    facts: FileFacts
    symbol_ids: list[str]
