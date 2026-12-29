"""Register approved sources and split documents into located evidence."""

import hashlib
from pathlib import Path

from tools.knowledge_base.contracts import (
    CATALOG_SCHEMA, SCHEMA, canonical_digest, parse_locator, relative_path, validate,
)
from tools.knowledge_base.sources.catalog import (
    approved_root, check_scope, contained_file, decode_text, read_bounded, read_source,
)
from tools.knowledge_base.sources.readers import markdown, text


_READERS = {".md": markdown.blocks, ".txt": text.blocks}
_DESCRIPTION = ("version", "classification", "reader_label")


def blocks(evidence: dict) -> list[dict]:
    """Split a document with the reader for its format."""
    return _READERS[evidence["format"]](evidence["text"])


def locate(evidence: dict, reference: str) -> str:
    """Return the cited excerpt, or fail when the locator does not exist at this version."""
    source, form, first, second = parse_locator(reference)
    if source != evidence["id"] or (form == "block") != (evidence["kind"] == "document"):
        raise ValueError("The locator does not match its source")
    lines = evidence["text"].splitlines()
    if form == "lines":
        if second > len(lines):
            raise ValueError("The locator is outside its source")
        return "\n".join(lines[first - 1:second])
    for block in blocks(evidence):
        if (block["heading"], block["paragraph"]) == (first, second):
            return "\n".join(lines[block["start"] - 1:block["end"]])
    raise ValueError("The locator is outside its source")


def block_digests(evidence: dict) -> list[list[str]]:
    """Identify each block by its text, the headings above it, and the lead-in that introduces it.

    Without that context, a rule under a reversed heading or lead-in would still look unchanged.
    """
    lines, result = evidence["text"].splitlines(), []
    headings: list[tuple[int, str]] = []
    lead = ""
    for block in blocks(evidence):
        body = "\n".join(lines[block["start"] - 1:block["end"]])
        if block["paragraph"] == 0:
            level = len(body.lstrip()) - len(body.lstrip().lstrip("#"))
            headings, lead = [*(entry for entry in headings if entry[0] < level), (level, body)], ""
        introduces = block["paragraph"] > 0 and body.rstrip(" *_").endswith(":")
        result.append([f"H{block['heading']}P{block['paragraph']}", canonical_digest(
            [[text for _, text in headings], "" if introduces else lead, body])])
        if introduces:
            lead = body
    return result


def document_blocks(catalog: dict) -> dict[str, list[list[str]]]:
    """Read every registered document and identify its blocks."""
    return {source["id"]: block_digests(read_source(catalog, source["id"])) for source in catalog["sources"]
            if source["kind"] == "document"}


def start_catalog(capability: str, vocabulary: list[str], *, code_root: Path | None = None, allow: list[str] = (),
                  exclude: list[str] = (), document_root: Path | None = None,
                  context: dict | None = None, tool_identity: str = "kb preview") -> dict:
    """Fix the capability, approved roots, and build context once. Registration cannot add a root.

    Without a context the catalog says null, and every snapshot built from it reports that context as unknown.
    """
    roots = {name: str(approved_root(str(root))) for name, root in (("code", code_root), ("documents", document_root))
             if root is not None}
    if not roots:
        raise ValueError("Name an approved code root, document root, or both")
    if (code_root is None) != (not allow):
        raise ValueError("A code root needs at least one allowed folder, and an allowed folder needs a code root")
    # Without a code root the document root fills that field; the empty allow list still refuses all code.
    return validate({"schema": CATALOG_SCHEMA, "capability_id": capability, "vocabulary": list(vocabulary),
                     "roots": roots, "code_root": "code" if code_root is not None else "documents", "allow": list(allow),
                     "exclude": list(exclude), "sources": [], "context": context, "map": None,
                     "tool_identity": tool_identity}, "catalog")


def _inside_root(catalog: dict, root_id: str, file: Path) -> tuple[str, Path]:
    if root_id not in catalog["roots"]:
        raise ValueError("The catalog has no such approved root")
    root = approved_root(catalog["roots"][root_id])
    if not file.is_absolute() or not file.is_relative_to(root):
        raise ValueError("The file must be inside its approved root")
    path = contained_file(root, relative_path(file.relative_to(root).as_posix()))
    # Record the name as stored on disk, because Git paths are case-sensitive.
    return path.relative_to(root).as_posix(), path


def hash_text(path: Path) -> str:
    data = read_bounded(path)
    body = decode_text(data)
    reader = _READERS.get(path.suffix.lower())
    if not (reader(body) if reader else body.strip()):
        raise ValueError("The file contains no text")
    return hashlib.sha256(data).hexdigest()


def register_source(catalog: dict, file: Path, source_id: str, *, kind: str | None = None, root_id: str | None = None,
                    version: str | None = None, classification: str | None = None, reader_label: str | None = None,
                    moved: bool = False) -> dict:
    """Return a new catalog that records one approved file; the given catalog is never modified.

    The outcome is `new`, `changed`, or `unchanged`. For a known source, an omitted option keeps its value.
    """
    known = next((source for source in catalog["sources"] if source["id"] == source_id), None)
    if known is not None and kind not in (None, known["kind"]):
        raise ValueError("A source ID cannot change its kind; register a new ID")
    kind = known["kind"] if known else kind or "document"
    root_id = root_id or (known["root_id"] if known else "documents" if kind == "document" else catalog["code_root"])
    relative, path = _inside_root(catalog, root_id, file)
    place = (root_id, relative.casefold())
    if any((source["root_id"], source["relative_path"].casefold()) == place and source["id"] != source_id
           for source in catalog["sources"]):
        raise ValueError("This file is already registered under another source ID")
    described = {key: value for key, value in zip(_DESCRIPTION, (version, classification, reader_label))
                 if value is not None}
    if known is None and len(described) < len(_DESCRIPTION):
        raise ValueError("A new source needs a version, classification, and reader label")
    if known is not None and (known["root_id"], known["relative_path"].casefold()) != place and not moved:
        raise ValueError("This source ID belongs to another file; confirm that the file moved, or use a new ID")
    entry = {**(known or {"id": source_id, "kind": kind}), "root_id": root_id, "relative_path": relative,
             **described}
    # Refuse an excluded or untracked file before any of its bytes are read.
    check_scope({**catalog, "sources": [entry]})
    entry["sha256"] = hash_text(path)
    if known is not None and entry["sha256"] != known["sha256"] and entry["version"] == known["version"]:
        # One label for two contents would make a published citation ambiguous.
        raise ValueError("The content changed, so give it a new version label")
    changed = sorted(key for key in entry if known is not None and entry[key] != known[key])
    sources = ([entry if source["id"] == source_id else source for source in catalog["sources"]] if known
               else [*catalog["sources"], entry])
    # A map describes exact code versions, so new or changed code needs a newly recorded map.
    outdated = kind != "document" and (known is None or bool({"sha256", "relative_path"} & set(changed)))
    return {"outcome": "new" if known is None else "changed" if changed else "unchanged", "source_id": source_id,
            "changed_fields": changed, "map_cleared": outdated and catalog["map"] is not None,
            "catalog": validate({**catalog, "sources": sources, "map": None if outdated else catalog["map"]},
                                "catalog")}


def ingest_document(catalog: dict, source_id: str) -> dict:
    """Split one registered document into located blocks. The result holds source text and stays private."""
    evidence = read_source(catalog, source_id)
    if evidence["kind"] != "document":
        raise ValueError("Only a registered document can be ingested; a source map covers code")
    lines, result = evidence["text"].splitlines(), []
    for block in blocks(evidence):
        locator = f"{source_id}#H{block['heading']}P{block['paragraph']}"
        parse_locator(locator)
        result.append({"locator": locator, "type": "paragraph" if block["paragraph"] else "heading",
                       "lines": [block["start"], block["end"]],
                       "text": "\n".join(lines[block["start"] - 1:block["end"]])})
    return {"schema": SCHEMA, "capability_id": catalog["capability_id"], "source_id": source_id,
            "source_manifest_digest": canonical_digest(catalog), "sha256": evidence["sha256"],
            "version": evidence["version"], "blocks": result}
