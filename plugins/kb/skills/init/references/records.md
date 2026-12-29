# Formats of the working files

The engine names each unknown, missing or inconsistent field, so use this page for the shape and the engine for the details. `packet.json` holds templates for the draft and the investigation; the latter lists only the documents, so add every other source. IDs use letters, digits, `.`, `_` and `-`.

## Draft

```json
{
  "schema": 1,
  "capability_id": "archive-notebook",
  "source_manifest_digest": "2222222222222222222222222222222222222222222222222222222222222222",
  "claims": [
    {"id": "owner-required",
     "text": "While owner enforcement is on, only the owner can archive a notebook, unless an administrator override is active.",
     "kind": "observed_implementation", "role": "prerequisite", "evidence_ids": ["code-policy"],
     "locator_refs": ["code-policy#L10-L15"], "decisive": true, "conflicts_with": []},
    {"id": "comments-block", "text": "A notebook with open comments cannot be archived.",
     "kind": "observed_implementation", "role": "blocker", "evidence_ids": ["code-policy"],
     "locator_refs": ["code-policy#L16-L16"], "decisive": true, "conflicts_with": ["comments-allowed"]},
    {"id": "comments-allowed", "text": "The rules allow archiving with open comments.",
     "kind": "intended_policy", "role": "exception", "evidence_ids": ["doc-rule"],
     "locator_refs": ["doc-rule#H3P1"], "decisive": true, "conflicts_with": ["comments-block"]}
  ],
  "question_coverage": [
    {"question_id": "who-can-archive", "status": "verified", "claim_ids": ["owner-required"], "gap_ids": []},
    {"question_id": "do-comments-block-archiving", "status": "partial",
     "claim_ids": ["comments-block", "comments-allowed"], "gap_ids": []},
    {"question_id": "how-long-is-an-archive-kept", "status": "not_covered", "claim_ids": [], "gap_ids": ["retention"]}
  ],
  "gaps": [{"id": "retention", "text": "The rules name a retention period but not its length. Settings and code name none.",
            "settled_by": "person"}]
}
```

- `kind`: `observed_implementation` for what code, tests or settings show; `intended_policy` for what a document requires; `confirmed_rationale` for a reason that a document states.
- `role`: `prerequisite`, `blocker`, `exception`, `outcome`, `runtime_dependency` or `description`.
- `decisive`: true when a wrong or missing claim would change an answer.
- `locator_refs`: `#L3-L9` names lines of a file. `#H2P1` names the first paragraph under the second heading of a document, as listed in its extract; `H0` is the text before any heading.
- `status`: `verified` needs a claim, no gap and no conflict. Otherwise `partial`, `not_covered` or `needs_reverification`.
- Readers see the text of claims and gaps and the names of questions. Use your own words, and no paths or private names.

## Investigation

```json
{
  "schema": 1,
  "capability_id": "archive-notebook",
  "source_manifest_digest": "2222222222222222222222222222222222222222222222222222222222222222",
  "draft_digest": "3333333333333333333333333333333333333333333333333333333333333333",
  "sources": [
    {"source_id": "code-policy", "disposition": "cited", "claim_ids": ["owner-required", "comments-block"],
     "reason": "Holds the checks before archiving."},
    {"source_id": "doc-rule", "disposition": "cited", "claim_ids": ["comments-allowed"], "reason": "States the policy."},
    {"source_id": "code-settings", "disposition": "inspected_no_claim", "inspected_locators": ["code-settings#L1-L12"],
     "reason": "Only defaults that the policy already names."}
  ],
  "excluded_groups": [],
  "dimensions": [
    {"dimension": "prerequisites_permissions", "status": "checked", "claim_ids": ["owner-required"], "reason": "Owner check."},
    {"dimension": "configuration_settings", "status": "checked", "inspected_locators": ["code-settings#L1-L12"], "reason": "Read."},
    {"dimension": "blockers_denied_paths", "status": "checked", "claim_ids": ["comments-block"], "reason": "One refusal."},
    {"dimension": "exceptions_bypasses", "status": "checked", "claim_ids": ["owner-required"], "reason": "Override found."},
    {"dimension": "outcomes_runtime_dependencies", "status": "not_applicable", "reason": "No further outcome."},
    {"dimension": "document_policy_rationale", "status": "checked", "claim_ids": ["comments-allowed"], "reason": "Read in full."},
    {"dimension": "cross_source_conflicts", "status": "checked", "claim_ids": ["comments-block", "comments-allowed"], "reason": "Policy and code differ."},
    {"dimension": "tests_and_verification_limits", "status": "open_gap", "gap_ids": ["retention"], "reason": "Nothing shows the period."}
  ],
  "omissions_audit": {"performed": true, "checked_all_documents": true, "checked_unmapped_sources": true,
    "checked_denied_and_exception_paths": true, "checked_conflicts": true, "open_gap_ids": ["retention"], "notes": "Done."}
}
```

- `draft_digest` is printed by `validate-draft` when you run it on the draft alone.
- `disposition`: `cited` with `claim_ids`; `inspected_no_claim` with the `inspected_locators` that you read; `unresolved` with `gap_ids`; `excluded`, which is not possible for documents. `excluded_groups` holds `{"source_ids": [...], "reason": "..."}` for several files at once.
- `dimensions` lists all eight, as `checked`, `open_gap` or `not_applicable`.
- Set a field of `omissions_audit` to true only for what you did.

## Missing rules

```json
[
  {"result": "missing", "locator_refs": ["code-policy#L20-L22"], "claim_ids": [],
   "text": "An administrator can archive a notebook without being its owner."},
  {"result": "nothing", "locator_refs": ["doc-rule#H1P1"], "claim_ids": [], "text": "Introduction only."}
]
```

## Review

```json
{
  "schema": 1,
  "draft_digest": "3333333333333333333333333333333333333333333333333333333333333333",
  "source_manifest_digest": "2222222222222222222222222222222222222222222222222222222222222222",
  "approved_claim_ids": ["owner-required", "comments-allowed"],
  "rejected_claim_ids": ["comments-block"],
  "reviewed_coverage": [
    {"question_id": "who-can-archive", "status": "verified", "claim_ids": ["owner-required"], "gap_ids": []},
    {"question_id": "do-comments-block-archiving", "status": "partial", "claim_ids": ["comments-allowed"], "gap_ids": []},
    {"question_id": "how-long-is-an-archive-kept", "status": "not_covered", "claim_ids": [], "gap_ids": ["retention"]}
  ],
  "reviewer_role": "reviewing agent",
  "reviewed_page_digest": "0000000000000000000000000000000000000000000000000000000000000000",
  "reviewed_at": "2026-12-22T09:00:00Z"
}
```

- Name every claim as approved or rejected. Keep every question and gap. `reviewed_coverage` names approved claims only, and a question that lost a claim cannot stay `verified`.
- Start with 64 zeros in `reviewed_page_digest`; `validate-draft --review` prints the value to put there.
