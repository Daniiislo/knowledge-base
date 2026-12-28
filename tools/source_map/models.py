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


class HttpCall(NamedTuple):
    """One HTTP request that the code can send. A null value is one that the source does not settle."""

    caller_index: int | None
    line: int
    byte_column: int
    method: str | None
    base: str | None
    address: str | None
    conditional: bool = False


class Diagnostic(NamedTuple):
    reason: str
    line: int
    byte_column: int


@dataclass(frozen=True)
class CsharpMarkupFacts:
    """Backend-neutral proof used by file-exact C# framework links."""

    eligible: bool
    # Only safe instance method shapes are included; declaration indexes are file-local.
    method_shapes: dict[int, tuple[str, tuple[str, ...]]] = field(default_factory=dict)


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
    csharp_markup: CsharpMarkupFacts | None = None
    # None means that the adapter does not read requests, which differs from a file without any.
    http_calls: list[HttpCall] | None = None


@dataclass
class ResolvedFile:
    path: str
    facts: FileFacts
    symbol_ids: list[str]


@dataclass(frozen=True)
class CallTarget:
    """Adapter declaration reference; only graph assembly may assign a node ID."""

    path: str
    declaration_index: int
    target_evidence: str | None = None


class DeclarationRelation(NamedTuple):
    """One relation between two declarations of the same batch, recorded by the file whose line shows it."""

    source: CallTarget
    target: CallTarget
    relation: str
    line: int


class ModuleReference(NamedTuple):
    specifier: str
    line: int
    byte_column: int
    kind: str
    target_path: str | None
    type_only: bool = False


@dataclass(frozen=True)
class BatchFileFacts:
    """File facts with one outcome per call site, resolved against the batch."""

    facts: FileFacts
    targets: tuple[CallTarget | None, ...] = ()
    reasons: tuple[str | None, ...] = ()
    module_references: tuple[ModuleReference, ...] = ()
    relations: tuple[DeclarationRelation, ...] = ()
