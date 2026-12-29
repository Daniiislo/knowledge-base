"""Prepare a builder's work packet and check a draft before human review."""

from collections import Counter

from tools.knowledge_base.build.evidence import prepare_evidence
from tools.knowledge_base.contracts import (
    INVESTIGATION_DIMENSIONS, SCHEMA, canonical_digest, claim_digest, validate,
)
from tools.knowledge_base.sources.catalog import read_source
from tools.knowledge_base.sources.ingest import block_digests, blocks, locate


# Each kind of claim needs evidence that is able to establish it.
_NEEDS_DOCUMENT = {"intended_policy": "unsupported_policy", "confirmed_rationale": "unsupported_rationale"}


def prepare_draft(catalog: dict, graph: dict | None, capability: str, *, view: str = "full") -> dict:
    """Return located evidence, deterministic inventory, and compact templates; the host writes claims."""
    if capability != catalog["capability_id"]:
        raise ValueError("The catalog was approved for a different capability")
    packet = prepare_evidence(
        catalog, graph, capability.replace("-", " ").replace("_", " ").replace(".", " "), view=view,
    )
    # Keep the template compact: pre-list first-class documents individually and point bulk non-documents to excluded_groups.
    doc_rows = [
        {"source_id": item["source_id"], "disposition": "", "reason": ""}
        for item in packet["investigation_inventory"] if item["kind"] == "document"
    ]
    investigation_template = {
        "schema": SCHEMA,
        "capability_id": capability,
        "source_manifest_digest": packet["source_manifest_digest"],
        "draft_digest": "0" * 64,
        "sources": doc_rows,
        "excluded_groups": [],
        "dimensions": [
            {"dimension": name, "status": "", "reason": ""}
            for name in INVESTIGATION_DIMENSIONS
        ],
        "omissions_audit": {
            "performed": False,
            "checked_all_documents": False,
            "checked_unmapped_sources": False,
            "checked_denied_and_exception_paths": False,
            "checked_conflicts": False,
            "open_gap_ids": [],
            "notes": "",
        },
    }
    return {**packet,
            "draft_template": {
                "schema": SCHEMA, "capability_id": capability,
                "source_manifest_digest": packet["source_manifest_digest"],
                "claims": [], "question_coverage": [], "gaps": []},
            "investigation_template": investigation_template}


def split_builder_envelope(envelope: dict) -> tuple[dict, dict]:
    """Extract an unmodified draft and hash-bound investigation ledger from one immutable builder response."""
    validate(envelope, "builder_envelope")
    draft = envelope["draft"]
    investigation = dict(envelope["investigation"])
    if investigation["draft_digest"] == "pending_envelope_binding":
        # Bind deterministically to the frozen draft bytes without altering any claim or field of draft.
        investigation["draft_digest"] = canonical_digest(draft)
    return draft, investigation


def _claim_findings(claim: dict, sources: dict[str, dict]) -> list[str]:
    unknown = [name for name in claim["evidence_ids"] if name not in sources]
    if unknown:
        return ["unknown_source"]
    codes = []
    for reference in claim["locator_refs"]:
        try:
            locate(sources[reference.split("#")[0]], reference)
        except ValueError:
            codes.append("stale_locator")
            break
    documents = [sources[name]["kind"] == "document" for name in claim["evidence_ids"]]
    if claim["kind"] in _NEEDS_DOCUMENT and not any(documents):
        codes.append(_NEEDS_DOCUMENT[claim["kind"]])
    if claim["kind"] == "observed_implementation" and all(documents):
        codes.append("unsupported_implementation")
    return codes


def _investigation_findings(draft: dict, catalog: dict, sources: dict[str, dict],
                            draft_digest: str, manifest: str, investigation: dict) -> tuple[list[dict], dict]:
    """Verify traceable source, locator, dimension, and omissions-audit bindings.

    Passing records investigation coverage only; it never proves semantic completeness.
    """
    validate(investigation, "investigation")
    findings = []
    if (investigation["capability_id"] != catalog["capability_id"]
            or investigation["source_manifest_digest"] != manifest):
        findings.append({"code": "investigation_stale_manifest"})
    if investigation["draft_digest"] != draft_digest:
        findings.append({"code": "investigation_draft_mismatch"})

    claim_ids = {claim["id"] for claim in draft["claims"]}
    gap_ids = {gap["id"] for gap in draft["gaps"]}
    cited_claims_by_source: dict[str, set[str]] = {}
    for claim in draft["claims"]:
        for sid in claim["evidence_ids"]:
            cited_claims_by_source.setdefault(sid, set()).add(claim["id"])

    inv_sources = {row["source_id"]: row for row in investigation["sources"]}
    grouped_excluded: dict[str, str] = {}
    for group in investigation.get("excluded_groups", []):
        for sid in group["source_ids"]:
            grouped_excluded[sid] = group["reason"]

    accounted = inv_sources.keys() | grouped_excluded.keys()
    for sid in sorted(sources.keys() - accounted):
        findings.append({"code": "missing_source_disposition", "source_id": sid})
    for sid in sorted(accounted - sources.keys()):
        findings.append({"code": "unknown_investigation_source", "source_id": sid})

    unresolved_doc_sources = False
    for sid, row in inv_sources.items():
        if sid not in sources:
            continue
        source = sources[sid]
        if "sha256" in row and row["sha256"] != source["sha256"]:
            findings.append({"code": "stale_source_hash", "source_id": sid})
        # Approved documents are first-class inputs and cannot be excluded without inspection or gap linkage.
        if source["kind"] == "document" and row["disposition"] == "excluded":
            findings.append({"code": "document_not_inspected", "source_id": sid})
        if source["kind"] == "document" and row["disposition"] == "unresolved":
            unresolved_doc_sources = True
        row_claims = row.get("claim_ids", [])
        row_gaps = row.get("gap_ids", [])
        row_locators = row.get("inspected_locators", [])
        expected_claims = cited_claims_by_source.get(sid, set())
        if expected_claims:
            if row["disposition"] != "cited" or set(row_claims) != expected_claims:
                findings.append({"code": "cited_source_mismatch", "source_id": sid})
        elif row["disposition"] == "cited":
            findings.append({"code": "cited_source_mismatch", "source_id": sid})
        if not set(row_claims) <= claim_ids:
            findings.append({"code": "unknown_investigation_claim", "source_id": sid})
        if not set(row_gaps) <= gap_ids:
            findings.append({"code": "unknown_investigation_gap", "source_id": sid})
        for reference in row_locators:
            try:
                locate(source, reference)
            except ValueError:
                findings.append({"code": "stale_investigation_locator", "source_id": sid})
                break

    for sid in sorted(grouped_excluded):
        if sid not in sources:
            continue
        if sources[sid]["kind"] == "document":
            findings.append({"code": "document_not_inspected", "source_id": sid})
        if sid in cited_claims_by_source:
            findings.append({"code": "cited_source_mismatch", "source_id": sid})

    has_documents = any(source["kind"] == "document" for source in sources.values())
    dims_by_name = {row["dimension"]: row for row in investigation["dimensions"]}
    for dim, row in dims_by_name.items():
        if dim == "document_policy_rationale" and has_documents and row["status"] == "not_applicable":
            findings.append({"code": "document_dimension_contradiction", "dimension": dim})
        if not set(row.get("claim_ids", [])) <= claim_ids:
            findings.append({"code": "unknown_investigation_claim", "dimension": dim})
        if not set(row.get("gap_ids", [])) <= gap_ids:
            findings.append({"code": "unknown_investigation_gap", "dimension": dim})
        for reference in row.get("inspected_locators", []):
            ref_sid = reference.split("#")[0]
            if ref_sid not in sources:
                findings.append({"code": "unknown_investigation_source", "source_id": ref_sid, "dimension": dim})
                break
            try:
                locate(sources[ref_sid], reference)
            except ValueError:
                findings.append({"code": "stale_investigation_locator", "source_id": ref_sid, "dimension": dim})
                break

    audit = investigation["omissions_audit"]
    if not set(audit["open_gap_ids"]) <= gap_ids:
        findings.append({"code": "unknown_investigation_gap"})
    audit_incomplete = (
        not audit["performed"]
        or set(audit["open_gap_ids"]) != gap_ids
        # Without complete recorded map coverage, the builder must explicitly account for
        # investigating unmapped inputs; a present but false audit flag is not an audit.
        or (any(source["kind"] != "document" for source in sources.values())
            and (catalog["map"] or {}).get("coverage") != "current"
            and not audit["checked_unmapped_sources"])
        or (has_documents and not audit["checked_all_documents"] and not unresolved_doc_sources)
        or (not audit["checked_denied_and_exception_paths"]
            and dims_by_name["blockers_denied_paths"]["status"] != "open_gap"
            and dims_by_name["exceptions_bypasses"]["status"] != "open_gap")
        or (not audit["checked_conflicts"]
            and dims_by_name["cross_source_conflicts"]["status"] != "open_gap")
    )
    if audit_incomplete:
        findings.append({"code": "omissions_audit_incomplete"})

    disposition_counts = Counter(row["disposition"] for row in investigation["sources"])
    if grouped_excluded:
        disposition_counts["excluded"] += len(grouped_excluded)
    summary = {
        "investigation_digest": canonical_digest(investigation),
        "sources_total": len(sources),
        "by_disposition": dict(sorted(disposition_counts.items())),
        "excluded_groups_count": len(investigation.get("excluded_groups", [])),
        "dimensions_by_status": dict(sorted(Counter(row["status"] for row in investigation["dimensions"]).items())),
        "open_gap_ids": sorted(audit["open_gap_ids"]),
        "omissions_audit_performed": audit["performed"],
        # Process evidence never upgrades coverage or proves semantic completeness.
        "proves_semantic_completeness": False,
    }
    return findings, summary


def _uncited_evidence(draft: dict, sources: dict[str, dict]) -> dict:
    """List what no claim cites, so a second reader can look for rules the draft never mentions.

    An entry is a place to check, not an error. A cited file can still contain an unrecorded rule.
    """
    cited = {reference for claim in draft["claims"] for reference in claim["locator_refs"]}
    cited_sources = {reference.split("#")[0] for reference in cited}
    documents = []
    for name, source in sources.items():
        if source["kind"] == "document":
            # Paragraph 0 is the heading itself. Paragraphs are listed one by one because citing
            # one of them says nothing about the others.
            documents += [reference for block in blocks(source) if block["paragraph"]
                          and (reference := f"{name}#H{block['heading']}P{block['paragraph']}") not in cited]
    return {"documents": documents,
            "sources": [name for name, source in sources.items()
                        if source["kind"] != "document" and name not in cited_sources]}


def validate_draft(draft: dict, catalog: dict, *, investigation: dict | None = None) -> dict:
    """Check structure, locators, and optional investigation bindings. Cannot certify semantic truth."""
    validate(draft, "draft")
    manifest = canonical_digest(catalog)
    findings = []
    if draft["capability_id"] != catalog["capability_id"] or draft["source_manifest_digest"] != manifest:
        findings.append({"code": "stale_manifest"})
    sources = {source["id"]: read_source(catalog, source["id"]) for source in catalog["sources"]}
    claims = {claim["id"]: claim for claim in draft["claims"]}
    for name, claim in claims.items():
        findings += [{"code": code, "claim_id": name} for code in _claim_findings(claim, sources)]
    for entry in draft["question_coverage"]:
        if entry["status"] != "verified":
            continue
        for name in entry["claim_ids"]:
            # A question is not settled while a cited claim conflicts with another one.
            if claims[name]["conflicts_with"]:
                findings.append({"code": "hidden_conflict", "claim_id": name, "question_id": entry["question_id"]})
    # A reader sees gaps only through a question, so an unlinked gap would silently disappear.
    linked = {name for entry in draft["question_coverage"] for name in entry["gap_ids"]}
    findings += [{"code": "unlinked_gap", "gap_id": gap["id"]} for gap in draft["gaps"] if gap["id"] not in linked]
    if not draft["question_coverage"]:
        findings.append({"code": "no_coverage"})
    if not claims:
        findings.append({"code": "no_claims"})
    digest = canonical_digest(draft)
    investigation_summary = None
    if investigation is not None:
        inv_findings, investigation_summary = _investigation_findings(
            draft, catalog, sources, digest, manifest, investigation,
        )
        findings += inv_findings
    result = {
        "schema": SCHEMA, "status": "invalid" if findings else "awaiting_review",
        "eligible_for_review": not findings, "draft_digest": digest, "source_manifest_digest": manifest,
        "findings": findings, "uncited_evidence": _uncited_evidence(draft, sources),
        "investigation_status": "checked" if investigation_summary is not None else "not_provided",
        "dependencies": {"schema": SCHEMA, "capability_id": draft["capability_id"],
                         "source_manifest_digest": manifest, "draft_digest": digest,
                         "claims": {name: sorted(claim["evidence_ids"]) for name, claim in claims.items()},
                         # A later version can then be compared by block, even when this file is gone.
                         "locators": {name: claim["locator_refs"] for name, claim in claims.items()},
                         "blocks": {name: block_digests(source) for name, source in sources.items()
                                    if source["kind"] == "document"},
                         "claim_digests": {name: claim_digest(claim) for name, claim in claims.items()}},
    }
    if investigation_summary is not None:
        result["investigation_summary"] = investigation_summary
    return result
