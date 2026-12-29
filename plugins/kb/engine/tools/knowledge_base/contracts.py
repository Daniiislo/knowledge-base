"""Versioned JSON contracts shared by the build, review, read, and update steps."""

from collections.abc import Callable
import hashlib
import json
from pathlib import Path
import re


SCHEMA = 1
# Version 2 records the approved context, the source map, and full input provenance. The package was never
# released, so version 1 files of these kinds are refused rather than migrated.
CATALOG_SCHEMA = SNAPSHOT_SCHEMA = PROPOSAL_SCHEMA = 2
# Version 3 compares documents by block. A change record is always recomputed, so older ones are refused.
CHANGES_SCHEMA = 3
UNKNOWN, NOT_APPLICABLE = "unknown", "not_applicable"
MAX_JSON_BYTES = 16 * 1024 * 1024
SOURCE_KINDS = frozenset({"code", "test", "configuration", "document"})
CLASSIFICATIONS = frozenset({"private", "reader_approved"})
CLAIM_KINDS = frozenset({"observed_implementation", "intended_policy", "confirmed_rationale"})
CLAIM_ROLES = frozenset({"prerequisite", "blocker", "exception", "outcome", "runtime_dependency", "description"})
COVERAGE = frozenset({"verified", "partial", "not_covered", "needs_reverification"})
GAP_SETTLED_BY = frozenset({"person", "library_or_runtime", "outside_scope"})
MAP_COVERAGE = frozenset({"current", "partial", "uncovered", "unknown"})
SOURCE_DISPOSITIONS = frozenset({"cited", "inspected_no_claim", "excluded", "unresolved"})
DIMENSION_STATUSES = frozenset({"checked", "open_gap", "not_applicable"})
INVESTIGATION_DIMENSIONS = (
    "prerequisites_permissions",
    "configuration_settings",
    "blockers_denied_paths",
    "exceptions_bypasses",
    "outcomes_runtime_dependencies",
    "document_policy_rationale",
    "cross_source_conflicts",
    "tests_and_verification_limits",
)

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)
_REVISION = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}", re.ASCII)
_PUBLIC_EVIDENCE = re.compile(r"e[0-9]{2,6}", re.ASCII)
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", re.ASCII)
_BLOCK = re.compile(r"H\d{1,5}P\d{1,5}", re.ASCII)
_LOCATOR = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]{0,63})#(?:L([1-9]\d{0,6})-L([1-9]\d{0,6})|H(\d{1,5})P(\d{1,5}))",
                      re.ASCII)


def canonical_digest(document: object) -> str:
    """Hash sorted, compact JSON so key order and whitespace never change an identity."""
    encoded = json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def read_json(path: Path) -> dict:
    """Read one bounded JSON object. Errors never quote the file's contents."""
    with path.open("rb") as handle:
        raw = handle.read(MAX_JSON_BYTES + 1)
    return decode_json(raw)


def decode_json(raw: bytes) -> dict:
    """Decode the same bounded bytes that an immutable-response receipt hashes."""
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("JSON input exceeds the size limit")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("Expected a UTF-8 JSON object") from error
    if not isinstance(document, dict):
        raise ValueError("Expected a UTF-8 JSON object")
    return document


def fields(document: object, expected: set[str], label: str, optional: set[str] = frozenset()) -> dict:
    # Unknown fields are refused so a misspelled or smuggled value cannot be ignored.
    if not isinstance(document, dict) or not expected <= document.keys() <= expected | optional:
        missing = sorted(expected - document.keys()) if isinstance(document, dict) else []
        # Name only schema fields; an unexpected key could contain private text.
        raise ValueError(f"Invalid {label} fields" + (f": missing {', '.join(missing)}" if missing else ""))
    return document


def text(value: object, label: str, limit: int = 4096) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 and char not in "\n\t" or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise ValueError(f"Invalid {label}")
    return value


def identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"Invalid {label}")
    return value


def timestamp(value: object, label: str) -> str:
    if not isinstance(value, str) or not _TIME.fullmatch(value):
        raise ValueError(f"Invalid {label}; use YYYY-MM-DDTHH:MM:SSZ")
    return value


def digest(value: object, label: str) -> str:
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise ValueError(f"Invalid {label}")
    return value


def revision(value: object) -> str:
    if not isinstance(value, str) or not _REVISION.fullmatch(value):
        raise ValueError("Invalid code revision")
    return value


def choice(value: object, allowed: frozenset[str], label: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"Invalid {label}")
    return value


def items(value: object, label: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"Invalid {label}")
    return value


def identifiers(value: object, label: str) -> list[str]:
    names = [identifier(item, label) for item in items(value, label)]
    if len(set(names)) != len(names):
        raise ValueError(f"Duplicate {label}")
    return names


def relative_path(value: object, label: str = "relative path") -> str:
    if (not isinstance(value, str) or any(char in value for char in "\\:\0")
            or any(part in ("", ".", "..") for part in value.split("/"))):
        raise ValueError(f"Invalid {label}")
    return value


def require_schema(document: dict, version: int = SCHEMA) -> None:
    if type(document["schema"]) is not int or document["schema"] != version:
        raise ValueError("Unsupported schema version")


def parse_locator(reference: object) -> tuple[str, str, int, int]:
    """Return (source ID, lines|block, first, second) for a stable evidence locator."""
    match = _LOCATOR.fullmatch(reference) if isinstance(reference, str) else None
    if match is None:
        raise ValueError("Invalid evidence locator")
    source, first, last, heading, paragraph = match.groups()
    if first is not None:
        if int(last) < int(first):
            raise ValueError("Invalid evidence locator")
        return source, "lines", int(first), int(last)
    return source, "block", int(heading), int(paragraph)


def _map_record(value: object) -> None:
    """Identify the source map behind the code evidence. Null marks a fact that the map does not record."""
    fields(value, {"digest", "coverage", "code_revision", "dirty", "compiler_context", "tool_digest"}, "map record")
    digest(value["digest"], "map digest")
    choice(value["coverage"], MAP_COVERAGE, "map coverage")
    if value["code_revision"] is not None:
        revision(value["code_revision"])
    if value["dirty"] is not None:
        if not isinstance(value["dirty"], dict):
            raise ValueError("Invalid working-tree hashes")
        for path, changed in value["dirty"].items():
            relative_path(path)
            digest(changed, "working-tree hash")
    for label in ("compiler_context", "tool_digest"):
        if value[label] is not None:
            digest(value[label], label)


def _catalog(document: dict) -> dict:
    fields(document, {"schema", "capability_id", "vocabulary", "roots", "code_root", "allow", "exclude",
                      "sources", "context", "map", "tool_identity"}, "catalog")
    require_schema(document, CATALOG_SCHEMA)
    identifier(document["capability_id"], "capability ID")
    for word in items(document["vocabulary"], "vocabulary"):
        text(word, "vocabulary", 128)
    if not isinstance(document["roots"], dict) or not document["roots"]:
        raise ValueError("Invalid roots")
    for name, root in document["roots"].items():
        identifier(name, "root ID")
        text(root, "root path")
    if document["code_root"] not in document["roots"]:
        raise ValueError("The code root must name an approved root")
    for label in ("allow", "exclude"):
        for path in items(document[label], label):
            relative_path(path, f"{label} path")
    # Null means that nobody supplied a context. An empty object would look like one.
    if document["context"] is not None and (not isinstance(document["context"], dict) or not document["context"]):
        raise ValueError("The approved context must be a non-empty object, or null when it is unknown")
    if document["map"] is not None:
        _map_record(document["map"])
    text(document["tool_identity"], "tool identity")

    seen, locations, documents = set(), set(), set()
    for source in items(document["sources"], "sources"):
        fields(source, {"id", "kind", "root_id", "relative_path", "sha256", "version", "classification",
                        "reader_label"}, "source")
        name = identifier(source["id"], "source ID")
        choice(source["kind"], SOURCE_KINDS, "source kind")
        if source["root_id"] not in document["roots"]:
            raise ValueError("A source uses an unapproved root")
        if source["kind"] != "document" and source["root_id"] != document["code_root"]:
            raise ValueError("Code, test, and configuration sources must use the code root")
        location = (source["root_id"], relative_path(source["relative_path"]).casefold())
        if name in seen or location in locations:
            raise ValueError("Duplicate source registration")
        seen.add(name)
        locations.add(location)
        digest(source["sha256"], "source hash")
        if source["kind"] == "document":
            # Registering the same document twice would make one rule look independently confirmed.
            if source["sha256"] in documents:
                raise ValueError("Duplicate document content")
            documents.add(source["sha256"])
        text(source["version"], "source version", 256)
        choice(source["classification"], CLASSIFICATIONS, "classification")
        text(source["reader_label"], "reader label", 256)
    return document


def _claim(document: dict) -> dict:
    fields(document, {"id", "text", "kind", "role", "evidence_ids", "locator_refs", "decisive",
                      "conflicts_with"}, "claim")
    name = identifier(document["id"], "claim ID")
    text(document["text"], "claim text")
    choice(document["kind"], CLAIM_KINDS, "claim kind")
    choice(document["role"], CLAIM_ROLES, "claim role")
    if type(document["decisive"]) is not bool:
        raise ValueError("Invalid decisive flag")
    evidence = identifiers(document["evidence_ids"], "evidence ID")
    locators = items(document["locator_refs"], "evidence locators")
    # Each cited source needs a location, and each location needs a cited source.
    if not evidence or {parse_locator(ref)[0] for ref in locators} != set(evidence):
        raise ValueError("Claim evidence IDs and locators must name the same sources")
    if len(set(locators)) != len(locators):
        raise ValueError("Duplicate evidence locator")
    if name in identifiers(document["conflicts_with"], "conflict reference"):
        raise ValueError("A claim cannot conflict with itself")
    return document


def validate_coverage(coverage: object, claim_ids: set[str], gap_ids: set[str]) -> list[dict]:
    questions = set()
    for entry in items(coverage, "question coverage"):
        fields(entry, {"question_id", "status", "claim_ids", "gap_ids"}, "coverage")
        question = identifier(entry["question_id"], "question ID")
        if question in questions:
            raise ValueError("Duplicate question coverage")
        questions.add(question)
        status = choice(entry["status"], COVERAGE, "coverage status")
        claims = identifiers(entry["claim_ids"], "coverage claim")
        gaps = identifiers(entry["gap_ids"], "coverage gap")
        if not set(claims) <= claim_ids or not set(gaps) <= gap_ids:
            raise ValueError("Coverage refers to an unknown claim or gap")
        # An open gap or an empty answer cannot be presented as complete.
        if status == "verified" and (gaps or not claims):
            raise ValueError("Verified coverage needs supporting claims and no open gap")
    return coverage


def _draft(document: dict) -> dict:
    fields(document, {"schema", "capability_id", "source_manifest_digest", "claims", "question_coverage", "gaps"},
           "draft")
    require_schema(document)
    identifier(document["capability_id"], "capability ID")
    digest(document["source_manifest_digest"], "source manifest digest")
    claims = {}
    for entry in items(document["claims"], "claims"):
        if _claim(entry)["id"] in claims:
            raise ValueError("Duplicate claim ID")
        claims[entry["id"]] = entry
    for name, entry in claims.items():
        for other in entry["conflicts_with"]:
            if other not in claims or name not in claims[other]["conflicts_with"]:
                raise ValueError("Conflicting claims must reference each other")
    gaps = set()
    for entry in items(document["gaps"], "gaps"):
        # Drafts from earlier versions do not say who or what can settle a gap.
        fields(entry, {"id", "text", *({"settled_by"} & entry.keys())}, "gap")
        if "settled_by" in entry:
            choice(entry["settled_by"], GAP_SETTLED_BY, "settled_by value")
        if identifier(entry["id"], "gap ID") in gaps:
            raise ValueError("Duplicate gap ID")
        gaps.add(entry["id"])
        text(entry["text"], "gap text")
    validate_coverage(document["question_coverage"], claims.keys(), gaps)
    return document


def _review(document: dict) -> dict:
    """A review is a process record. It cannot prove who reviewed or that they were independent."""
    fields(document, {"schema", "draft_digest", "source_manifest_digest", "approved_claim_ids",
                      "rejected_claim_ids", "reviewed_coverage", "reviewer_role", "reviewed_page_digest",
                      "reviewed_at"}, "review")
    require_schema(document)
    for label in ("draft_digest", "source_manifest_digest", "reviewed_page_digest"):
        digest(document[label], label)
    approved = identifiers(document["approved_claim_ids"], "approved claim")
    if set(approved) & set(identifiers(document["rejected_claim_ids"], "rejected claim")):
        raise ValueError("The review both approves and rejects a claim")
    items(document["reviewed_coverage"], "reviewed coverage")
    text(document["reviewer_role"], "reviewer role", 256)
    timestamp(document["reviewed_at"], "review time")
    return document


def _locators(value: object, label: str, *, expected_source: str | None = None) -> list[str]:
    refs = items(value, label)
    seen = set()
    for ref in refs:
        source_id = parse_locator(ref)[0]
        if expected_source is not None and source_id != expected_source:
            raise ValueError(f"Locator must belong to {expected_source}")
        if ref in seen:
            raise ValueError(f"Duplicate {label}")
        seen.add(ref)
    return refs


def _investigation(document: dict, *, allow_envelope_digest: bool = False) -> dict:
    """Validate a private builder investigation ledger and omissions audit.

    This proves traceable investigation coverage, never semantic truth or completeness.
    """
    fields(document, {"schema", "capability_id", "source_manifest_digest", "draft_digest",
                      "sources", "dimensions", "omissions_audit"}, "investigation", {"excluded_groups"})
    require_schema(document)
    identifier(document["capability_id"], "capability ID")
    digest(document["source_manifest_digest"], "source manifest digest")
    if not (allow_envelope_digest and document["draft_digest"] == "pending_envelope_binding"):
        digest(document["draft_digest"], "draft digest")

    source_rows = items(document["sources"], "investigation sources")
    excluded_groups = items(document.get("excluded_groups", []), "excluded groups")
    if not source_rows and not excluded_groups:
        raise ValueError("Investigation must record at least one approved source")
    seen_sources = set()
    for row in source_rows:
        fields(row, {"source_id", "disposition", "reason"}, "investigation source",
               {"sha256", "claim_ids", "gap_ids", "inspected_locators"})
        sid = identifier(row["source_id"], "source ID")
        if sid in seen_sources:
            raise ValueError("Duplicate investigation source")
        seen_sources.add(sid)
        if "sha256" in row:
            digest(row["sha256"], "source hash")
        disposition = choice(row["disposition"], SOURCE_DISPOSITIONS, "source disposition")
        claim_ids = identifiers(row.get("claim_ids", []), "investigation claim")
        gap_ids = identifiers(row.get("gap_ids", []), "investigation gap")
        locators = _locators(row.get("inspected_locators", []), "inspected locator", expected_source=sid)
        text(row["reason"], "investigation reason", 512)
        if disposition == "cited" and not claim_ids:
            raise ValueError("A cited source disposition must name at least one claim")
        if disposition != "cited" and claim_ids:
            raise ValueError("Only a cited source disposition may list claim IDs")
        if disposition == "unresolved" and not gap_ids:
            raise ValueError("An unresolved source disposition must link at least one gap")
        if disposition == "inspected_no_claim" and not locators:
            raise ValueError("An inspected_no_claim source must cite at least one inspected locator")

    for group in excluded_groups:
        fields(group, {"source_ids", "reason"}, "excluded group")
        group_ids = identifiers(group["source_ids"], "excluded source")
        if not group_ids:
            raise ValueError("An excluded group must list at least one source ID")
        if seen_sources & set(group_ids):
            raise ValueError("Duplicate investigation source")
        seen_sources.update(group_ids)
        text(group["reason"], "excluded group reason", 512)

    dim_rows = items(document["dimensions"], "investigation dimensions")
    seen_dims = set()
    for row in dim_rows:
        fields(row, {"dimension", "status", "reason"}, "investigation dimension",
               {"claim_ids", "gap_ids", "inspected_locators"})
        dim = choice(row["dimension"], frozenset(INVESTIGATION_DIMENSIONS), "investigation dimension")
        if dim in seen_dims:
            raise ValueError("Duplicate investigation dimension")
        seen_dims.add(dim)
        status = choice(row["status"], DIMENSION_STATUSES, "dimension status")
        claim_ids = identifiers(row.get("claim_ids", []), "dimension claim")
        gap_ids = identifiers(row.get("gap_ids", []), "dimension gap")
        locators = _locators(row.get("inspected_locators", []), "dimension locator")
        text(row["reason"], "dimension reason", 512)
        if status == "checked" and not (claim_ids or locators):
            raise ValueError("A checked dimension must cite at least one claim or inspected locator")
        if status == "open_gap" and not gap_ids:
            raise ValueError("An open_gap dimension must link at least one gap")
        if status == "not_applicable" and claim_ids:
            raise ValueError("A not_applicable dimension cannot list claims")
    if seen_dims != set(INVESTIGATION_DIMENSIONS):
        raise ValueError("Investigation must cover every required capability dimension")

    audit = fields(document["omissions_audit"], {
        "performed", "checked_all_documents", "checked_unmapped_sources",
        "checked_denied_and_exception_paths", "checked_conflicts", "open_gap_ids", "notes",
    }, "omissions audit")
    for flag in ("performed", "checked_all_documents", "checked_unmapped_sources",
                 "checked_denied_and_exception_paths", "checked_conflicts"):
        if type(audit[flag]) is not bool:
            raise ValueError(f"Invalid {flag} flag")
    identifiers(audit["open_gap_ids"], "open gap")
    text(audit["notes"], "omissions audit notes", 1024)
    return document


def _builder_envelope(document: dict) -> dict:
    """Validate one immutable single-response builder output containing draft plus investigation."""
    fields(document, {"schema", "draft", "investigation"}, "builder envelope")
    require_schema(document)
    _draft(document["draft"])
    _investigation(document["investigation"], allow_envelope_digest=True)
    return document


def _provenance(value: object) -> None:
    """Name every input version. An input that was not recorded says so instead of being left out."""
    fields(value, {"code_revision", "working_tree", "source_map", "compiler_context", "approved_context",
                   "tool_identity", "engine_digest", "sources"}, "provenance")

    def known(label: str) -> bool:
        return value[label] not in (UNKNOWN, NOT_APPLICABLE)

    if known("code_revision"):
        revision(value["code_revision"])
    if known("working_tree"):
        tree = fields(value["working_tree"], {"changed_files", "digest"}, "working tree")
        if type(tree["changed_files"]) is not int or tree["changed_files"] < 0:
            raise ValueError("Invalid working tree")
        digest(tree["digest"], "working-tree digest")
    if known("source_map"):
        recorded = fields(value["source_map"], {"digest", "coverage", "tool_digest"}, "source map")
        digest(recorded["digest"], "map digest")
        choice(recorded["coverage"], MAP_COVERAGE, "map coverage")
        if recorded["tool_digest"] != UNKNOWN:
            digest(recorded["tool_digest"], "map tool digest")
    for label in ("compiler_context", "approved_context"):
        if known(label):
            digest(value[label], label)
    text(value["tool_identity"], "tool identity")
    digest(value["engine_digest"], "engine digest")
    if not isinstance(value["sources"], dict) or not value["sources"]:
        raise ValueError("Invalid source versions")
    for name, source in value["sources"].items():
        if not _PUBLIC_EVIDENCE.fullmatch(name):
            raise ValueError("Invalid snapshot evidence ID")
        fields(source, {"kind", "version", "sha256", *({"location"} & source.keys())}, "source version")
        if "location" in source:
            digest(source["location"], "source location")
        choice(source["kind"], SOURCE_KINDS, "source kind")
        text(source["version"], "source version", 256)
        digest(source["sha256"], "source hash")
        if source["kind"] != "document" and NOT_APPLICABLE in (value["code_revision"], value["source_map"]):
            raise ValueError("A snapshot that cites code must state its code revision and map, even as unknown")


def unknown_provenance(manifest: dict) -> list[str]:
    """List the inputs that a snapshot cannot identify. A provenance check passes only when this is empty."""
    provenance = manifest["provenance"]
    source_map = provenance["source_map"]
    missing = [label for label, value in provenance.items() if value == UNKNOWN]
    if isinstance(source_map, dict) and UNKNOWN in (source_map["coverage"], source_map["tool_digest"]):
        missing.append("source_map")
    return sorted(missing)


def snapshot_identity(manifest: dict) -> str:
    # Review time is recorded but does not change what the reader receives.
    return canonical_digest({key: value for key, value in manifest.items()
                             if key not in ("snapshot_id", "reviewed_at")})[:32]


def _snapshot(document: dict) -> dict:
    fields(document, {"schema", "snapshot_id", "capability_id", "source_manifest_digest", "provenance",
                      "draft_digest", "dependencies_digest", "review_digest", "reviewed_page_digest",
                      "reviewer_role", "reviewed_at", "files"}, "snapshot manifest")
    require_schema(document, SNAPSHOT_SCHEMA)
    identifier(document["capability_id"], "capability ID")
    for label in ("source_manifest_digest", "draft_digest", "dependencies_digest", "review_digest",
                  "reviewed_page_digest"):
        digest(document[label], label)
    _provenance(document["provenance"])
    text(document["reviewer_role"], "reviewer role", 256)
    timestamp(document["reviewed_at"], "review time")
    if not isinstance(document["files"], dict):
        raise ValueError("Invalid snapshot files")
    for path, value in document["files"].items():
        relative_path(path, "snapshot path")
        digest(value, "snapshot file hash")
    return document


def _content(document: dict) -> dict:
    """Validate the reader-visible claims, so a crafted snapshot cannot point outside itself."""
    fields(document, {"schema", "capability_id", "vocabulary", "questions", "gaps", "claims"}, "snapshot content")
    require_schema(document)
    identifier(document["capability_id"], "capability ID")
    for word in items(document["vocabulary"], "vocabulary"):
        text(word, "vocabulary", 128)
    if not isinstance(document["gaps"], dict):
        raise ValueError("Invalid snapshot gaps")
    for name, value in document["gaps"].items():
        identifier(name, "gap ID")
        text(value, "gap text")
    claims = set()
    for entry in items(document["claims"], "claims"):
        fields(entry, {"id", "text", "kind", "role", "evidence", "conflicts_with"}, "snapshot claim")
        claims.add(identifier(entry["id"], "claim ID"))
        text(entry["text"], "claim text")
        choice(entry["kind"], CLAIM_KINDS, "claim kind")
        choice(entry["role"], CLAIM_ROLES, "claim role")
        identifiers(entry["conflicts_with"], "conflict reference")
        if not entry["evidence"] or any(not isinstance(ref, str) or not _PUBLIC_EVIDENCE.fullmatch(ref)
                                        for ref in items(entry["evidence"], "evidence")):
            raise ValueError("Invalid snapshot evidence ID")
    validate_coverage(document["questions"], claims, document["gaps"].keys())
    return document


_STATUS_FIELDS = {"snapshot_id", "checked_at", "source_manifest_digest", "affected_claim_ids"}


def status_entries(document: dict) -> list[dict]:
    """Return one freshness entry per capability. The pilot stored a single entry without its capability."""
    if "capabilities" in document:
        return document["capabilities"]
    return [{"capability_id": None, **{key: document[key] for key in _STATUS_FIELDS}}]


def _status(document: dict) -> dict:
    """A freshness overlay names public claims only; it never contains source IDs or paths."""
    if isinstance(document, dict) and "capabilities" in document:
        fields(document, {"schema", "capabilities"}, "status overlay")
        for entry in items(document["capabilities"], "status entries"):
            fields(entry, {"capability_id", *_STATUS_FIELDS}, "status entry")
        identifiers([entry["capability_id"] for entry in document["capabilities"]], "status capability")
    else:
        fields(document, {"schema", *_STATUS_FIELDS}, "status overlay")
    require_schema(document)
    for entry in status_entries(document):
        identifier(entry["snapshot_id"], "snapshot ID")
        timestamp(entry["checked_at"], "check time")
        digest(entry["source_manifest_digest"], "source manifest digest")
        identifiers(entry["affected_claim_ids"], "affected claim")
    return document


def _capability_plan(document: dict) -> dict:
    """The public list of approved capabilities. File assignments stay in private records."""
    fields(document, {"schema", "capabilities"}, "capability plan")
    require_schema(document)
    for entry in items(document["capabilities"], "planned capabilities"):
        fields(entry, {"id", "summary"}, "planned capability")
        text(entry["summary"], "capability summary", 512)
    if not identifiers([entry["id"] for entry in document["capabilities"]], "capability ID"):
        raise ValueError("A capability plan needs at least one capability")
    return document


def _document_blocks(value: object) -> None:
    """Check the ordered block identities of each document."""
    if not isinstance(value, dict):
        raise ValueError("Invalid document blocks")
    for name, entries in value.items():
        identifier(name, "source ID")
        for entry in items(entries, "document blocks"):
            if (not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str)
                    or not _BLOCK.fullmatch(entry[0])):
                raise ValueError("Invalid document block")
            digest(entry[1], "block digest")
        if len({label for label, _ in entries}) != len(entries):
            raise ValueError("Duplicate document block")


def _dependencies(document: dict) -> dict:
    """Map each claim to the source IDs whose change makes it stale."""
    fields(document, {"schema", "capability_id", "source_manifest_digest", "draft_digest", "claims",
                      "claim_digests"}, "dependencies", {"locators", "blocks"})
    require_schema(document)
    identifier(document["capability_id"], "capability ID")
    digest(document["source_manifest_digest"], "source manifest digest")
    digest(document["draft_digest"], "draft digest")
    if not isinstance(document["claims"], dict):
        raise ValueError("Invalid dependency claims")
    for name, sources in document["claims"].items():
        identifier(name, "claim ID")
        if not identifiers(sources, "source ID"):
            raise ValueError("A claim needs at least one source dependency")
    _claim_digests(document["claim_digests"])
    if document["claim_digests"].keys() != document["claims"].keys():
        raise ValueError("Every claim needs one digest and its source dependencies")
    # A record from before block comparison has neither field and keeps the whole-document rule.
    if ("locators" in document) != ("blocks" in document):
        raise ValueError("Block identities and claim locators belong together")
    if "blocks" in document:
        _document_blocks(document["blocks"])
        if not isinstance(document["locators"], dict) or document["locators"].keys() != document["claims"].keys():
            raise ValueError("Every claim needs its evidence locators")
        for name, references in document["locators"].items():
            if {parse_locator(entry)[0] for entry in items(references, "evidence locators")} != set(
                    document["claims"][name]):
                raise ValueError("Claim dependencies and locators must name the same sources")
    return document


def claim_digest(claim: dict) -> str:
    """Identify a claim with its evidence. Conflict links are compared separately."""
    return canonical_digest({key: value for key, value in claim.items() if key != "conflicts_with"})


def _claim_digests(value: object) -> None:
    if not isinstance(value, dict):
        raise ValueError("Invalid claim digests")
    for name, entry in value.items():
        identifier(name, "claim ID")
        digest(entry, "claim digest")


def _changes(document: dict) -> dict:
    fields(document, {"schema", "status", "synthesis_required", "capability_id", "previous_manifest_digest",
                      "current_manifest_digest", "draft_digest", "context_changed", "changed", "removed", "renamed",
                      "added", "reclassified", "possible_renames", "affected_claim_ids", "affected_pages",
                      "document_blocks", "relocated", "nearby_claim_ids", "claim_digests", "inputs"}, "changes")
    require_schema(document, CHANGES_SCHEMA)
    # The compared records travel with the result, so a later step can repeat the comparison.
    inputs = fields(document["inputs"], {"previous", "current", "dependencies", "current_blocks", "recheck"},
                    "change inputs")
    _document_blocks(inputs["current_blocks"])
    identifiers(inputs["recheck"], "recheck")
    _catalog(inputs["previous"])
    _catalog(inputs["current"])
    _dependencies(inputs["dependencies"])
    choice(document["status"], frozenset({"no_change", "changed"}), "change status")
    identifier(document["capability_id"], "capability ID")
    for label in ("previous_manifest_digest", "current_manifest_digest", "draft_digest"):
        digest(document[label], label)
    for label in ("changed", "removed", "renamed", "added", "reclassified", "affected_claim_ids", "affected_pages",
                  "nearby_claim_ids"):
        identifiers(document[label], label)
    if document["synthesis_required"] is not bool(document["affected_claim_ids"]):
        raise ValueError("The synthesis marker does not match the affected claims")
    if not isinstance(document["relocated"], dict) or not isinstance(document["document_blocks"], dict):
        raise ValueError("Invalid document comparison")
    for pair in document["relocated"].items():
        if parse_locator(pair[0])[0] != parse_locator(pair[1])[0]:
            raise ValueError("A citation can move only inside its document")
    for name, entry in document["document_blocks"].items():
        fields(entry, {"added", "removed"}, "document comparison")
        if any(parse_locator(reference)[0] != name for side in entry.values() for reference in items(side, "blocks")):
            raise ValueError("A changed block belongs to another document")
    _claim_digests(document["claim_digests"])
    return document


def _proposal(document: dict) -> dict:
    fields(document, {"schema", "status", "capability_id", "base_snapshot_id", "base_page_digest",
                      "base_manifest_digest", "current_manifest_digest", "draft_digest", "draft", "changed_claims",
                      "changed_coverage", "unresolved_claim_ids", "changes"}, "proposal")
    require_schema(document, PROPOSAL_SCHEMA)
    status = choice(document["status"], frozenset({"needs_review", "unresolved", "no_change"}), "proposal status")
    identifier(document["base_snapshot_id"], "base snapshot ID")
    for label in ("base_page_digest", "base_manifest_digest", "current_manifest_digest"):
        digest(document[label], label)
    if (status == "needs_review") != (document["draft"] is not None):
        raise ValueError("Only a proposal that needs review carries a replacement draft")
    if document["draft"] is not None and canonical_digest(_draft(document["draft"])) != document["draft_digest"]:
        raise ValueError("The proposal's draft does not match its recorded digest")
    return document


def _repository_plan(document: dict) -> dict:
    """The private plan that assigns every approved file to a capability or to an exclusion."""
    fields(document, {"schema", "code_root", "allow", "exclude", "document_root", "capabilities", "excluded"},
           "repository plan")
    require_schema(document)
    text(document["code_root"], "code root")
    if document["document_root"] is not None:
        text(document["document_root"], "document root")

    def patterns(entry: dict) -> int:
        for label in ("files", "documents"):
            for path in items(entry[label], label):
                relative_path(path, f"{label} path")
        if entry["documents"] and document["document_root"] is None:
            raise ValueError("Documents need an approved document root")
        return len(entry["files"]) + len(entry["documents"])

    for label in ("allow", "exclude"):
        for path in items(document[label], label):
            relative_path(path, f"{label} path")
    if not document["allow"]:
        raise ValueError("A repository plan needs at least one allowed path")
    for entry in items(document["capabilities"], "capabilities"):
        fields(entry, {"id", "summary", "vocabulary", "files", "documents"}, "capability")
        text(entry["summary"], "capability summary", 512)
        if not items(entry["vocabulary"], "vocabulary"):
            raise ValueError("A capability needs vocabulary, because readers choose pages by it")
        for word in entry["vocabulary"]:
            text(word, "vocabulary", 128)
        patterns(entry)
    identifiers([entry["id"] for entry in document["capabilities"]], "capability ID")
    for entry in items(document["excluded"], "exclusions"):
        fields(entry, {"files", "documents", "reason"}, "exclusion")
        text(entry["reason"], "exclusion reason", 512)
        if not patterns(entry):
            raise ValueError("An exclusion must name at least one path")
    return document


_VALIDATORS: dict[str, Callable[[dict], dict]] = {
    "catalog": _catalog, "claim": _claim, "draft": _draft, "dependencies": _dependencies,
    "investigation": _investigation, "builder_envelope": _builder_envelope, "review": _review,
    "snapshot": _snapshot, "status": _status, "content": _content, "changes": _changes, "proposal": _proposal,
    "capability_plan": _capability_plan, "repository_plan": _repository_plan,
}


def validate(document: dict, kind: str) -> dict:
    """Return the document when it satisfies the named contract; otherwise raise ValueError."""
    validator = _VALIDATORS.get(kind)
    if validator is None:
        raise ValueError("Unsupported contract kind")
    return validator(document)
