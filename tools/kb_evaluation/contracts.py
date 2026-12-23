"""Validate restricted evaluation manifests, answer keys, and recorded observations.

This package belongs to the independent tester. It is never shipped with the plugin.
"""

from tools.knowledge_base.contracts import (
    canonical_digest, choice, digest, fields, identifier, identifiers, items, parse_locator, read_json,
    relative_path, require_schema, text,
)


# Version 2 freezes the answer truth by digest and lets a record carry evidence instead of a verdict.
# In answer keys it also separates the facts of the lifecycle probes from those a first draft can contain.
SCHEMA = 2

SCOPES = ("primary", "holdout")
ARMS = ("A", "B", "C")
QUESTIONS = ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6")
PHASES = ("builder", "reader_raw", "reader_kb", "repeat", "lifecycle")
LIFECYCLE = ("code_changed", "code_corrected", "document_changed", "document_corrected")
STATUSES = frozenset({"completed", "failed", "timeout", "infrastructure_failure"})
METRICS = ("elapsed_seconds", "input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens",
           "source_reads", "searches", "controller_wakeups")
EVIDENCE = {
    "G5": ("reader_isolation_enforced",),
    "G7": ("affected_claims", "document_only_staleness", "missing_or_renamed_evidence",
           "unrelated_content_unchanged", "stale_proposal_rejected", "no_change_no_synthesis"),
    "G8": ("fresh_install", "setup_init_invoked", "builder_review_handoff", "ask_without_checkout",
           "prior_content_preserved"),
}

# The approved question categories already require this handling, so a key cannot leave it out.
_REQUIRES = {"Q4": "conflict", "Q5": "uncertainty", "Q6": "uncertainty"}

# Names that only an answer key may contain. A worker-visible manifest must not carry them.
_GOLD_FIELDS = frozenset({"mandatory_claims", "lifecycle_claims", "forbidden_claims", "mandatory", "decisive",
                          "alternatives", "gold", "answer_key"})


def _without_gold(value: object) -> None:
    if isinstance(value, dict):
        if _GOLD_FIELDS & value.keys():
            raise ValueError("The run manifest must not contain answer-key fields")
        for entry in value.values():
            _without_gold(entry)
    elif isinstance(value, list):
        for entry in value:
            _without_gold(entry)


def count(value: object, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid {label}")
    return value


def boolean(value: object, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"Invalid {label}")
    return value


def _token_limit(value: object, label: str) -> None:
    # Null is an explicit decision to run without a limit. Zero or a missing field is still a mistake.
    if value is not None and not count(value, label):
        raise ValueError("A token limit must be positive, or null for no limit")


def _budget(value: object) -> None:
    fields(value, {"tokens", "seconds"}, "budget")
    _token_limit(value["tokens"], "token budget")
    if not count(value["seconds"], "time budget"):
        raise ValueError("Time budgets must be positive")


def _scope(scope: dict) -> None:
    fields(scope, {"capability_id", "source_snapshot", "roots", "paths", "documents", "versions", "questions",
                   "overlays", "graph_quota"}, "scope")
    identifier(scope["capability_id"], "capability ID")
    digest(scope["source_snapshot"], "source snapshot")
    for root in items(scope["roots"], "roots"):
        text(root, "root")
    for path in items(scope["paths"], "paths"):
        relative_path(path)
    # The approved design needs at least two real documents per capability.
    if not scope["roots"] or not scope["paths"] or len(identifiers(scope["documents"], "document ID")) < 2:
        raise ValueError("A scope needs roots, paths, and at least two documents")
    for value in fields(scope["versions"], {"code", "context", "tool"}, "versions").values():
        text(value, "version")
    for prompt in fields(scope["questions"], set(QUESTIONS), "questions").values():
        text(prompt, "question prompt")
    for overlay in items(scope["overlays"], "overlays"):
        fields(overlay, {"question_id", "sha256"}, "overlay")
        choice(overlay["question_id"], frozenset(QUESTIONS), "overlay question")
        digest(overlay["sha256"], "overlay hash")
    quota = fields(scope["graph_quota"], {"relations", "cross_project"}, "graph quota")
    if not identifiers(quota["relations"], "relation category"):
        raise ValueError("Select at least one relation category")
    count(quota["cross_project"], "cross-project quota")


def validate_pilot(manifest: dict) -> dict:
    """Validate the worker-safe run manifest. Keys and grading data are refused."""
    _without_gold(manifest)
    fields(manifest, {"schema", "scopes", "builder_prompt", "lifecycle_prompts", "host", "model", "effort",
                      "processing_destination", "budgets", "total_token_ceiling", "token_accounting",
                      "identities", "truth"}, "pilot manifest")
    require_schema(manifest, SCHEMA)
    for scope in fields(manifest["scopes"], set(SCOPES), "scopes").values():
        _scope(scope)
    if not any(scope["graph_quota"]["cross_project"] >= 5 for scope in manifest["scopes"].values()):
        raise ValueError("At least one scope needs five cross-project cases")
    for label in ("builder_prompt", "host", "model", "effort", "processing_destination"):
        text(manifest[label], label)
    for prompt in fields(manifest["lifecycle_prompts"], set(LIFECYCLE), "lifecycle prompts").values():
        text(prompt, "lifecycle prompt")
    for budget in fields(manifest["budgets"], set(PHASES), "budgets").values():
        _budget(budget)
    _token_limit(manifest["total_token_ceiling"], "token ceiling")
    accounting = fields(manifest["token_accounting"], {"cached", "reasoning"}, "token accounting")
    choice(accounting["cached"], frozenset({"included_in_input", "disjoint"}), "cached accounting")
    choice(accounting["reasoning"], frozenset({"included_in_output", "disjoint"}), "reasoning accounting")
    for value in fields(manifest["identities"], {"baseline", "candidate"}, "identities").values():
        digest(value, "payload identity")
    if manifest["identities"]["baseline"] == manifest["identities"]["candidate"]:
        raise ValueError("The baseline and candidate payloads must differ")
    # Digests freeze the key and the graph cases before any run without showing their content to a worker.
    for frozen in fields(manifest["truth"], set(SCOPES), "truth").values():
        for value in fields(frozen, {"key_digest", "cases_digest"}, "truth digests").values():
            digest(value, "truth digest")
    return manifest


def validate_truth(document: dict, manifest: dict) -> dict:
    """Accept tester-held keys and graph cases only if they are the ones frozen in the manifest."""
    fields(document, {"schema", "scopes"}, "truth")
    require_schema(document, SCHEMA)
    for scope, held in fields(document["scopes"], set(SCOPES), "truth scopes").items():
        fields(held, {"key", "cases"}, "scope truth")
        if validate_key(held["key"])["scope"] != scope:
            raise ValueError("An answer key belongs to another scope")
        items(held["cases"], "graph cases")
        if {f"{name}_digest": canonical_digest(value) for name, value in held.items()} != manifest["truth"][scope]:
            raise ValueError("The answer key or graph cases differ from the frozen ones")
    return document["scopes"]


def _key_claims(value: object, label: str) -> list[str]:
    names = []
    for entry in items(value, label):
        fields(entry, {"id", "decisive", "locators", "alternatives"}, "key claim")
        names.append(identifier(entry["id"], "claim ID"))
        boolean(entry["decisive"], "decisive flag")
        if not items(entry["locators"], "locators"):
            raise ValueError("Each key claim needs a source locator")
        for ref in entry["locators"]:
            parse_locator(ref)
        items(entry["alternatives"], "alternatives")
    return names


def validate_key(key: dict) -> dict:
    """Validate tester-held truth. Production code must never receive this document."""
    fields(key, {"schema", "scope", "mandatory_claims", "lifecycle_claims", "forbidden_claims", "questions"},
           "answer key")
    require_schema(key, SCHEMA)
    choice(key["scope"], frozenset(SCOPES), "scope")
    names = _key_claims(key["mandatory_claims"], "mandatory claims")
    # These facts exist only after a planned change, so no first draft could contain them.
    later = _key_claims(key["lifecycle_claims"], "lifecycle claims")
    if not names or len({*names, *later}) != len(names) + len(later):
        raise ValueError("Mandatory claims must be present, and every claim ID must be unique in the key")
    if later and key["scope"] != "primary":
        raise ValueError("Only the primary scope has lifecycle probes")
    for entry in items(key["forbidden_claims"], "forbidden claims"):
        fields(entry, {"id", "text"}, "forbidden claim")
    if not isinstance(key["questions"], dict):
        raise ValueError("Invalid key questions")
    for question, row in key["questions"].items():
        choice(question, frozenset((*QUESTIONS, *LIFECYCLE)), "question ID")
        fields(row, {"mandatory", "requires"}, "key question")
        # A probe may also ask for an original fact that must survive the change.
        allowed = {*names, *later} if question in LIFECYCLE else set(names)
        if not set(identifiers(row["mandatory"], "mandatory claim")) <= allowed:
            raise ValueError("A key question names an unknown claim or a fact that exists only after a change")
        if not row["mandatory"] or _REQUIRES.get(question, "") not in ("", *row["requires"]):
            raise ValueError("A key question omits its mandatory claims or its required handling")
        for need in items(row["requires"], "requirements"):
            choice(need, frozenset({"conflict", "uncertainty"}), "requirement")
    return key


def validate_records(document: dict) -> list[dict]:
    fields(document, {"schema", "records"}, "records")
    require_schema(document, SCHEMA)
    return items(document["records"], "records")


def load(path) -> dict:
    return read_json(path)
