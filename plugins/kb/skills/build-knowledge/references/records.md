# Record formats

The engine refuses unknown or missing fields. IDs use letters, digits, `.`, `_`, and `-`. Replace every example value. Store these files in the private work folder.

## Catalog

`start-catalog`, `register-source`, and `record-map` write this file; see [the intake guide](intake.md). The maintainer approves its roots and sources. Paths under `sources` are relative to their root, and hashes are lowercase SHA-256.

```json
{
  "schema": 2,
  "capability_id": "archive-notebook",
  "vocabulary": ["archive", "notebook"],
  "roots": {"code": "C:\\work\\project", "documents": "C:\\work\\approved-documents"},
  "code_root": "code",
  "allow": ["src"],
  "exclude": [],
  "sources": [
    {"id": "code-policy", "kind": "code", "root_id": "code", "relative_path": "src/Policy.cs",
     "sha256": "0000000000000000000000000000000000000000000000000000000000000000", "version": "commit or date",
     "classification": "private", "reader_label": "Archive policy implementation"},
    {"id": "code-settings", "kind": "configuration", "root_id": "code", "relative_path": "src/Settings.json",
     "sha256": "9999999999999999999999999999999999999999999999999999999999999999", "version": "commit or date",
     "classification": "private", "reader_label": "Archive configuration"},
    {"id": "doc-rule", "kind": "document", "root_id": "documents", "relative_path": "rules.md",
     "sha256": "1111111111111111111111111111111111111111111111111111111111111111", "version": "2026-12-01",
     "classification": "reader_approved", "reader_label": "Archive rules"}
  ],
  "context": {"language": "csharp"},
  "map": {
    "digest": "5555555555555555555555555555555555555555555555555555555555555555", "coverage": "current",
    "code_revision": "6666666666666666666666666666666666666666", "dirty": {},
    "compiler_context": "7777777777777777777777777777777777777777777777777777777777777777",
    "tool_digest": "8888888888888888888888888888888888888888888888888888888888888888"
  },
  "tool_identity": "kb preview"
}
```

- Each accepted change produces a new catalog file. Keep the earlier one, because `curate` compares the two.
- `context`: the approved build context as a non-empty object, or `null` when nobody supplied one.
- `map`: written by `record-map`, or `null`. A `null` value inside it means that the map does not record that fact. Do not edit it by hand.
- Catalogs with `"schema": 1` came from an unreleased build. Create them again.
- `exclude` also applies to documents inside the code root.
- `kind`: `code`, `test`, `configuration`, or `document`. Documents are `.md` or `.txt`. Other kinds use the code root and must be tracked by Git.
- `classification`: `private` hides the original location from readers. `reader_approved` lets readers see section and line numbers.
- `reader_label` and `version` are shown to readers, so do not put a path or private name in them.

## Draft

Copy `source_manifest_digest` from the packet's `draft_template`.

```json
{
  "schema": 1,
  "capability_id": "archive-notebook",
  "source_manifest_digest": "2222222222222222222222222222222222222222222222222222222222222222",
  "claims": [
    {"id": "owner-required",
     "text": "When owner-enforcement is enabled and admin-override is inactive, only the notebook owner can archive a notebook.",
     "kind": "observed_implementation", "role": "prerequisite", "evidence_ids": ["code-policy"],
     "locator_refs": ["code-policy#L10-L15"], "decisive": true, "conflicts_with": []},
    {"id": "owner-override",
     "text": "Admin-override or disabled owner-enforcement bypasses the notebook-owner prerequisite.",
     "kind": "observed_implementation", "role": "exception", "evidence_ids": ["code-policy"],
     "locator_refs": ["code-policy#L10-L15"], "decisive": true, "conflicts_with": []},
    {"id": "comments-block", "text": "A notebook with open comments cannot be archived.",
     "kind": "observed_implementation", "role": "blocker", "evidence_ids": ["code-policy"],
     "locator_refs": ["code-policy#L16-L16"], "decisive": true, "conflicts_with": ["comments-allowed"]},
    {"id": "comments-allowed", "text": "The rules allow archiving with open comments.",
     "kind": "intended_policy", "role": "exception", "evidence_ids": ["doc-rule"],
     "locator_refs": ["doc-rule#H3P1"], "decisive": true, "conflicts_with": ["comments-block"]}
  ],
  "question_coverage": [
    {"question_id": "Q1", "status": "partial",
     "claim_ids": ["owner-required", "owner-override", "comments-block", "comments-allowed"],
     "gap_ids": ["which-rule"]}
  ],
  "gaps": [{"id": "which-rule", "text": "No source says which comment rule is current."}]
}
```

- Every claim requires all eight fields: `id`, `text`, `kind`, `role`, `evidence_ids`, `locator_refs`, `decisive`, and `conflicts_with`. Always emit `"conflicts_with": []` on non-conflicting claims—optional empty-array omission in `Investigation` never applies to `Draft` claim fields.
- Every independently publishable condition claim (`prerequisite`, `blocker`, `exception`, or `outcome`) must remain true on its own: state its enabling guards/toggles and applicable bypasses in the claim text even when a sibling `exception` claim also describes that bypass (as in `owner-required` alongside `owner-override` above).
- `kind`: `observed_implementation`, `intended_policy`, or `confirmed_rationale`.
- `role`: `prerequisite`, `blocker`, `exception`, `outcome`, `runtime_dependency`, or `description`.
- `status`: `verified`, `partial`, `not_covered`, or `needs_reverification`. `verified` needs at least one claim, no gap, and no conflicting claim.
- `locator_refs`: `#L3-L9` names code lines. `#H2P1` names the first paragraph under the second heading of a document; `H0` is the text before any heading.
- Link every gap to a question. A gap without one would never reach a reader.

## Investigation

The builder writes this compact private ledger from `investigation_template` and passes it to `validate-draft --investigation` (or emits one immutable `builder_envelope` containing `schema`, `draft`, and `investigation` with `draft_digest: "pending_envelope_binding"` for `validate-draft --envelope`). Never export it to a reader snapshot.

For an envelope, the coordinator runs `unpack-builder --catalog <catalog> --envelope <locked-response> --destination <new-private-directory>`. The result contains the exact original `response.json`, derived `draft.json` and `investigation.json`, and a last-written `response-binding.json` with raw/derived hashes and `repairs_applied: false`. Validate the derived pair before review; supply its draft to snapshot after review. No receipt means an interrupted, unusable handoff; preserve it and use a new directory. Existing directories are never overwritten.

```json
{
  "schema": 1,
  "capability_id": "archive-notebook",
  "source_manifest_digest": "2222222222222222222222222222222222222222222222222222222222222222",
  "draft_digest": "3333333333333333333333333333333333333333333333333333333333333333",
  "sources": [
    {"source_id": "code-policy", "disposition": "cited", "claim_ids": ["owner-required", "owner-override", "comments-block"],
     "reason": "Cited for guarded owner prerequisite, bypass, and open-comments blocker."},
    {"source_id": "code-settings", "disposition": "inspected_no_claim",
     "inspected_locators": ["code-settings#L1-L12"],
     "reason": "Inspected configuration defaults; toggle behavior lives in policy code."},
    {"source_id": "doc-rule", "disposition": "cited", "claim_ids": ["comments-allowed"],
     "reason": "Cited for the documented exception."}
  ],
  "excluded_groups": [],
  "dimensions": [
    {"dimension": "prerequisites_permissions", "status": "checked", "claim_ids": ["owner-required"],
     "inspected_locators": ["code-policy#L10-L15"], "reason": "Checked guarded owner prerequisite."},
    {"dimension": "configuration_settings", "status": "checked", "claim_ids": ["owner-required", "owner-override"],
     "inspected_locators": ["code-settings#L1-L12"], "reason": "Checked owner-enforcement toggle and defaults."},
    {"dimension": "blockers_denied_paths", "status": "checked", "claim_ids": ["comments-block"],
     "reason": "Recorded open-comments blocker."},
    {"dimension": "exceptions_bypasses", "status": "checked", "claim_ids": ["owner-override", "comments-allowed"],
     "reason": "Recorded admin-override and documented exceptions."},
    {"dimension": "outcomes_runtime_dependencies", "status": "open_gap", "gap_ids": ["which-rule"],
     "reason": "Conflict leaves governing rule unresolved."},
    {"dimension": "document_policy_rationale", "status": "checked", "claim_ids": ["comments-allowed"],
     "reason": "Inspected all approved documents."},
    {"dimension": "cross_source_conflicts", "status": "open_gap", "claim_ids": ["comments-block", "comments-allowed"],
     "gap_ids": ["which-rule"], "reason": "Preserved code-versus-document disagreement."},
    {"dimension": "tests_and_verification_limits", "status": "open_gap", "gap_ids": ["which-rule"],
     "reason": "No test settles the rule conflict."}
  ],
  "omissions_audit": {
    "performed": true,
    "checked_all_documents": true,
    "checked_unmapped_sources": true,
    "checked_denied_and_exception_paths": true,
    "checked_conflicts": true,
    "open_gap_ids": ["which-rule"],
    "notes": "Rechecked all approved sources and decision dimensions before locking the draft."
  }
}
```

- `disposition`: `cited`, `inspected_no_claim`, `excluded`, or `unresolved`. Approved `document` sources cannot be marked `excluded` or placed in `excluded_groups`. Conditional requirements are strictly enforced:
  - `cited` requires non-empty `claim_ids` matching the draft (only `cited` rows may list `claim_ids`).
  - `inspected_no_claim` requires non-empty `inspected_locators` belonging to that `source_id` from files actually read—never fabricate locators for unread files.
  - `unresolved` requires non-empty `gap_ids` matching `draft.gaps`.
  - Optional empty arrays (`claim_ids`, `gap_ids`, `inspected_locators`) and per-source `sha256` may be omitted in `Investigation` entries only when not conditionally required (never on `Draft` claims), because `source_manifest_digest` already binds every source hash; if `sha256` is supplied, it is verified.
- `excluded_groups`: optional compact list of `{"source_ids": [...], "reason": "..."}` for non-document files excluded for a shared reason.
- `status` (dimensions): `checked` (requires non-empty `claim_ids` or `inspected_locators`), `open_gap` (requires non-empty `gap_ids`), or `not_applicable` (forbids `claim_ids`).
- `omissions_audit`: `performed` must be `true`, `open_gap_ids` must match `draft.gaps`, `checked_all_documents` may be `true` only after observing complete block delivery through the final block and closing metadata of every approved document extract (matching `unit_count`; citing one paragraph is not whole-document verification, and if a read hits a character cap such as 40,000 characters before the requested end line, advance after the last complete delivered line rather than the requested end line—otherwise mark that document `unresolved` with a linked coverage gap), and `checked_unmapped_sources` must be `true` whenever non-document sources exist and the catalog lacks complete `current` map coverage (never set `true` without checking unmapped sources).
- Passing `validate-draft --investigation` (or `--envelope`) is evidence of structural/ledger binding only; it never proves evidence was actually read, proves semantic completeness, or upgrades `question_coverage` to `verified`.

## Uncited evidence

`validate-draft` always reports `uncited_evidence` with two lists of locators and source IDs, never source text. `documents` names each paragraph that no claim cites, even when the document has other citations. `sources` names each code, test, or configuration file that no claim cites. The lists do not affect `status`. They tell the fresh agent in the "Find missing rules" step where to look. An empty list does not prove that the draft is complete, because a cited file can still contain an unrecorded rule.

## Missing rules

The agent that looks for missing rules writes this list. The engine only checks that it is JSON, so an interrupted write does not count as finished.

```json
[
  {"result": "missing", "locator_refs": ["code-policy#L20-L22"], "claim_ids": [],
   "text": "An administrator can archive a notebook without being its owner."},
  {"result": "too_broad", "locator_refs": ["code-settings#L4-L4"], "claim_ids": ["owner-required"],
   "text": "The rule does not apply when the setting is off."},
  {"result": "nothing", "locator_refs": ["doc-rule#H1P1"], "claim_ids": [], "text": "Introduction only."}
]
```

`result` is `missing`, `too_broad`, `unknown`, or `nothing`. When a documented defect belongs to another capability, use `nothing` and say so.

## Review

The reviewer writes this file after checking the evidence.

```json
{
  "schema": 1,
  "draft_digest": "3333333333333333333333333333333333333333333333333333333333333333",
  "source_manifest_digest": "2222222222222222222222222222222222222222222222222222222222222222",
  "approved_claim_ids": ["owner-required", "owner-override", "comments-block", "comments-allowed"],
  "rejected_claim_ids": [],
  "reviewed_coverage": [
    {"question_id": "Q1", "status": "partial",
     "claim_ids": ["owner-required", "owner-override", "comments-block", "comments-allowed"],
     "gap_ids": ["which-rule"]}
  ],
  "reviewer_role": "project maintainer",
  "reviewed_page_digest": "4444444444444444444444444444444444444444444444444444444444444444",
  "reviewed_at": "2026-12-22T09:00:00Z"
}
```

- Approve or reject every claim. Coverage may cite approved claims only, and a question that lost a claim cannot stay `verified`.
- Keep every question and gap. To settle a gap, revise the draft and review it again.
- `reviewed_page_digest` comes from `validate-draft --review`. Put 64 zeros there first, run the command, then copy `review_page_digest` from its output file.
- `reviewer_role` and `reviewed_at` are published. The record does not prove who reviewed the draft.
