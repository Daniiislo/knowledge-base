# Builder Investigation Inventory and Omissions Audit

> Feature specification · 2026-12-23 · Bounded completeness correction for the Knowledge Builder workflow. [Vietnamese companion](2026-12-23-builder-completeness-audit.vi.md).

Status: local implementation authorized under owner's practical KB completeness directive; preserves existing G1–G8 acceptance gates, thresholds, frozen harness/evaluator, and review boundaries.

## Architecture authority and scope

This specification follows [the canonical product design](../PRODUCT_DESIGN.md#architecture-authority-and-reading-order), [building business-rule knowledge from source code](../decisions/2026-12-17-kb-business-rule-builder.md), and [the approved pilot specification](2026-12-22-source-map-agent-utility.md).

- **End-user capability supported:** Maintainers and coding agents who rely on reviewed capability pages receive drafts backed by a compact, traceable record of which approved code, test, configuration, and document sources were inspected, cited, excluded, or left as open gaps before review, reducing silent omissions of decisive conditions, exceptions, and document-only rules.
- **In scope:** Additive deterministic source inventory in `prepare_evidence` / `prepare_draft`, optional `prepare --view overview` navigation mode (default `full` preserved), an additive compact private `investigation` contract, an immutable single-response `builder_envelope` producer contract (`split_builder_envelope` / `--envelope`) and `unpack-builder` handoff for read-only builders, omissions-audit validation in `validate_draft` / `validate-draft`, and required workflow stages and claim-field clarity in the installed `build-knowledge` skill and record reference.
- **Out of scope:** Changing G1–G8 gates or thresholds, modifying frozen evaluation harnesses/evaluators, modifying compiler adapters, changing source-map schemas, adding a multi-agent builder pipeline, adding language-specific regex logic to prove semantic completeness, changing snapshot or reader schemas, or altering support-only source exclusions.

## Problem statement

Observed builder runs and code inspection show three structural gaps in the current builder workflow:

1. **Silent omission of approved sources:** `validate_draft(draft, catalog)` checks schema validity, locator resolution, claim-kind evidence matching, conflict symmetry, and gap linkage, but accepts a draft that cites a small subset of approved sources while silently ignoring remaining approved documents, tests, configuration files, or unmapped code files.
2. **Large flat evidence packets without source-level inventory or document-truncation flags:** `prepare_evidence` emits a flat list of line/block hits (over 5,000 lines on a 94-source capability) capped at `TEXT_LIMIT = 20` per source without mapped/unmapped status, per-source unit counts, or an explicit per-document truncation gap.
3. **No durable omissions-audit stage or read-only producer contract:** The `build-knowledge` skill mentions permissions, configuration, denied paths, exceptions, and tests in prose, but defines no required investigation ledger, decision-dimension checklist, final omissions audit, or single-response envelope binding for read-only no-shell builder hosts.

## Component input and output contracts

### 1. Deterministic `investigation_inventory` and compact `investigation_template` (`prepare_evidence`, `prepare_draft`)

- **Producer:** `tools/knowledge_base/build/evidence.py` (`prepare_evidence`) and `tools/knowledge_base/build/drafts.py` (`prepare_draft`), exposed via `prepare` CLI and installed `build-knowledge/run.py`.
- **Consumer:** The `build-knowledge` host skill and private builder work folder.
- **Backward compatibility:** All existing packet fields (`schema`, `capability_id`, `query`, `source_manifest_digest`, `map`, `sources`, `evidence`, `gaps`, `truncated`, `draft_template`) are preserved unchanged.
- **Bounded packet size & document visibility:** Retains `TEXT_LIMIT = 20` for all sources rather than arbitrarily expanding the packet cap; when an approved `document` source has more matching blocks than `TEXT_LIMIT`, `prepare_evidence` emits an explicit `{"code": "document_text_truncated", "source_id": ..., "detail": ...}` gap so the builder must read the document extract directly.
- **Additive packet fields:**
  - `investigation_inventory`: one compact entry per registered approved source (catalog order): `{source_id, kind, sha256, version, map_status, map_hits, text_hits, text_matches_total, text_truncated, unit_count, priority_reason}`.
    - `map_status` is `not_applicable` for documents, `mapped` for covered code/test/config files, `unmapped` when the map is absent or skips/omits the file, and `unknown` when a legacy map lacks provenance.
    - Contains no raw source text, no root paths, and no `verified` coverage assertions.
  - `investigation_template` (added by `prepare_draft`): compact schema-1 skeleton pre-listing first-class approved documents in `sources`, an empty `excluded_groups` list for bulk non-document exclusions, all eight decision dimensions, and `omissions_audit`.
- **Optional navigation view (`view="overview"`, CLI `prepare --view overview`, default `full`):**
  - Default `view="full"` (or omitted `--view`) preserves the exact existing packet dictionary, pretty-printed JSON serialization, and CLI stdout contract for full backward compatibility.
  - `view="overview"` runs the exact same source reads, race re-reads, map traversal, text matching, gap collection, and inventory computation as `full`, and preserves `schema`, `capability_id`, `query`, `source_manifest_digest`, `map`, all uncapped `gaps` (including `document_text_truncated` and `source_not_mapped`), `truncated`, complete `investigation_inventory` (retaining every source's `sha256`, `version`, `map_status`, hit counts, and truncation flags), `draft_template`, and `investigation_template`.
  - `overview` explicitly records `"view": "overview"`, `"navigation_only": true`, `"evidence_omitted": true`, and `"omitted_evidence_count": <int>` (equal to `len(full["evidence"])`), while omitting bulky raw `"evidence"` rows and the duplicate `"sources"` array already represented by `investigation_inventory`.
  - CLI `prepare --view overview` uses a local compact one-entry-per-line JSON writer option (retaining exclusive creation, UTF-8/LF, sorted keys, and short line lengths safe for line-bounded readers) without changing `canonical_digest`, security checks, or other commands' JSON output.
  - `overview` is strictly navigation metadata—never a completeness assertion; builders still resolve evidence source IDs/locators via approved source/extract reads and targeted map/text queries, and request `--view full` only on demand. Documents are never dropped and gaps are never capped.

### 2. Compact private `investigation` record and `builder_envelope` (`contracts.py`, `drafts.py`)

- **Producers (dual-mode, identical workflow rules):**
  1. **Installed interactive `build-knowledge` workflow (file-write capable):** writes private `draft.json` and `investigation.json` (with exact 64-hex `draft_digest`) and runs `validate-draft --catalog ... --draft ... --investigation ... --output ...`.
  2. **Read-only single-response builder host (e.g., future benchmark harness executing the same revised workflow without shell writes):** returns ONE immutable JSON object matching `builder_envelope`: `{"schema": 1, "draft": <draft>, "investigation": <investigation>}` where `investigation.draft_digest` may be `"pending_envelope_binding"` (accepted **only** inside an immutable `builder_envelope`, refused in standalone `investigation.json`).
     - **Immutability & evaluator binding contract (for future benchmark runners, without changing frozen harness/evaluator now):** Lock the raw response bytes verbatim (`raw_sha256`), bind session `output_digest` to that locked raw response (or exact locked `draft` digest per runner contract), extract `(draft, investigation)` deterministically via `split_builder_envelope(envelope)` (which computes `investigation["draft_digest"] = canonical_digest(draft)` without modifying a single byte of `draft`, performing zero hidden repairs), and run `validate-draft --catalog ... --envelope <raw-response> --output ...`.
- **Compact `investigation` schema (`schema: 1`, strictly private, never exported to snapshots):**
  - Top-level: `schema`, `capability_id`, `source_manifest_digest` (cryptographically binds every registered source's `sha256`), `draft_digest`, `sources`, optional `excluded_groups`, `dimensions`, `omissions_audit`.
  - `sources[]`: `{source_id, disposition, reason}` with optional `sha256` (verified if present), `claim_ids`, `gap_ids`, `inspected_locators` (empty arrays omitted for compact output). `disposition` is `cited`, `inspected_no_claim`, `excluded`, or `unresolved`.
  - `excluded_groups[]` (optional): compact `{source_ids: [...], reason}` grouping non-document sources excluded for a shared reason (avoids bloating output tokens across dozens of irrelevant DTO/project files). Approved `document` sources are **forbidden** in `excluded_groups` and cannot be `excluded`.
  - `dimensions[]`: all eight required capability decision dimensions (`prerequisites_permissions`, `configuration_settings`, `blockers_denied_paths`, `exceptions_bypasses`, `outcomes_runtime_dependencies`, `document_policy_rationale`, `cross_source_conflicts`, `tests_and_verification_limits`), each `{dimension, status, reason}` (`checked`, `open_gap`, `not_applicable`) with optional `claim_ids`, `gap_ids`, `inspected_locators`.
  - `omissions_audit`: `{performed, checked_all_documents, checked_unmapped_sources, checked_denied_and_exception_paths, checked_conflicts, open_gap_ids, notes}`.

### 3. Investigation-bound validation (`validate_draft`, `validate-draft --investigation | --envelope`)

- **Backward compatibility without silent skipping:** `--investigation` / `--envelope` remain optional for existing callers, but `validate_draft` always emits `investigation_status` (`"checked"` or `"not_provided"`) and CLI stdout always emits `"investigation_checked": true|false`. The installed `build-knowledge` skill requires `investigation_checked: true` for every new draft handoff so a missing ledger cannot pass silently to review.
- **Validation findings when checked (`eligible_for_review: false`, `status: "invalid"`):**
  - `investigation_stale_manifest`, `investigation_draft_mismatch`, `missing_source_disposition` (any source omitted from `sources ∪ excluded_groups`), `unknown_investigation_source` (blocks unregistered or support-only sources), `stale_source_hash` (when per-row `sha256` disagrees), `cited_source_mismatch`, `unknown_investigation_claim`, `unknown_investigation_gap`, `stale_investigation_locator` (verified via `locate`), `document_not_inspected` (any document marked `excluded` or placed in `excluded_groups`), `document_dimension_contradiction`, and `omissions_audit_incomplete`.
- **Additive summary:** `investigation_summary` reports `{investigation_digest, sources_total, by_disposition, excluded_groups_count, dimensions_by_status, open_gap_ids, omissions_audit_performed, proves_semantic_completeness: false}` (no raw source text or root paths).
- **Epistemic invariant:** Passing validation proves traceable disposition and locator binding only; it **never** proves semantic completeness and **never** upgrades `question_coverage` to `verified`.

- When code/test/configuration sources exist and the catalog lacks complete current map coverage, `checked_unmapped_sources` must be true. A false flag invalidates the omissions audit rather than silently accepting an unfinished source check.

### 4. Practical scoped intake, conditional guide reads, and claim-field clarity in `build-knowledge`

- Clarifies `plugins/kb/skills/build-knowledge/SKILL.md` so registration accepts explicitly named files or files within user-approved code/document folders (never discovering outside the approved scope), asks for one scoped classification decision per approved collection only when authority is missing (never guessing exposure), and reuses pinned Git/document versions plus deterministic stable technical IDs and path-free reader labels instead of interviewing the owner file by file.
- Makes reading `references/intake.md` conditional on actual catalog/registration/ingestion work so sessions working from an existing prepared catalog do not incur unnecessary guide reads.
- Directs the installed `build-knowledge` workflow to prepare `--view overview` first (using `--view full` only on demand), avoid duplicate read instructions, and avoid re-reading files or extracts already returned in full.
- Explicitly enumerates all eight required claim fields (`id`, `text`, `kind`, `role`, `evidence_ids`, `locator_refs`, `decisive`, `conflicts_with`) in both `SKILL.md` and `references/records.md`, adds a non-conflicting claim example with `"conflicts_with": []` in `records.md`, and states explicitly that `Investigation`'s optional-empty-array shorthand never applies to `Draft` claim fields. Strict claim validation in `contracts.py` is unchanged (no default insertion, schema weakening, or repair of historical responses).
- **Choice A amendment (2026-12-23, conditional ledger clarity and bounded author validation loop):**
  - Preserves the strict mandatory source, 8-dimension, and omissions-audit contract in `contracts.py` and `drafts.py` without default insertion or threshold relaxation.
  - Explicitly documents all conditional `Investigation` invariants in `SKILL.md` and `references/records.md` (plus an `inspected_no_claim` example with resolved `inspected_locators` in `records.md`): `cited` requires `claim_ids` (and only `cited` may list `claim_ids`), `inspected_no_claim` requires resolved `inspected_locators` from actual reads, `unresolved` requires `gap_ids`, `checked` dimensions require `claim_ids` or `inspected_locators`, `open_gap` dimensions require `gap_ids`, `not_applicable` dimensions forbid `claim_ids`, and `omissions_audit.checked_unmapped_sources` must be `true` whenever non-document sources lack `current` map coverage. Optional empty-array omission applies only when an array is not conditionally required.
  - Signed-in hosts keep existing Option 1 (`python -I -S "<installed>/run.py" validate-draft` in a private work folder) for a bounded author structural self-check loop (`<= 3` validation checks inside one builder session before locking the first valid draft for review). Never fabricate locators for unread files, flip audit flags without inspecting evidence, or retry a semantic review outcome. Tool validity never proves evidence was read; source-receipts auditing remains required.
  - Read-only benchmark parity uses a separate private scoped `kb_validate_envelope` MCP sidecar outside product scope (no product engine/schema changes), wrapping the exact frozen `split_builder_envelope` and `validate_draft` functions with prebound catalog/source hash verification, `<= 3` calls inside one `600s` session, append-only immutable attempt logs, exact sanitized error/findings output, and preserved historical failed runs.
- **Doc/prompt-only semantic-scope and document-delivery clarity amendment (2026-12-23, zero schema/engine/threshold changes):**
  - Every independently publishable condition claim (`prerequisite`, `blocker`, `exception`, or `outcome`) must remain true on its own by retaining its enabling guards/toggles and applicable bypasses inside the claim text, even when a sibling `exception` claim also describes the bypass (illustrated in `references/records.md` with a synthetic general example only).
  - Approved document extracts (`extracts/<id>.json`) must be read in bounded windows through the final extract block and closing metadata, checking delivered blocks against `unit_count` in `investigation_inventory`. If a read hits a character cap (e.g., 40,000 chars) before the requested end line, the next read must advance from the last complete **delivered** line rather than the requested end line. Citing a single paragraph does not establish whole-document verification; if any approved document extract remains partially delivered or truncated, do not claim document scope covered or set `checked_all_documents: true`—record `unresolved` and an explicit coverage gap instead.
  - No new serialized table, schema field, packet hit cap expansion, all-code-read requirement, or validator/harness change is introduced.

### 5. Missing-rule check before review (owner-approved, 2026-12-23)

Seven mandatory facts were missing from the candidate-map drafts of the two retired holdouts. Their read logs show that the builder had read the main source of five and did not record them fully. It never opened the file for the other two and did not report that. Most of the losses were document paragraphs: once one paragraph was cited, the whole document counted as handled. None was caused by a missing map edge.

- `validate_draft` always returns `uncited_evidence`: `documents` lists each paragraph no claim cites, and `sources` lists each non-document file no claim cites. It contains locators and IDs only. It never changes `status`, and an empty list does not prove completeness. All seven missing facts had at least one locator on this list.
- The skill gives the list to a fresh agent, which returns `missing`, `too_broad`, `unknown` or `nothing` for every entry. The author checks the results and writes a new draft and ledger. A third agent or a person reviews. There is one round, and the first draft stays unchanged.
- The change adds no command, input schema or dependency.

A regression run on those two drafts found five of the seven facts in full and a sixth in part. It used a different model from the original builders and known cases, so it is not blind acceptance.

### 6. Compact pages and claims inside approved sources (owner-approved, 2026-12-23)

The first blind capability exposed two problems. Answering from the KB cost more than reading the code, because the skill had the reader open the page, `coverage.json`, the evidence files and the manifest, which repeated the same statements. One published claim also inferred a result that depends on code outside the approved sources.

- The page holds each statement once, on one line, with its basis, evidence IDs and conflicts. Question status, gaps and evidence links follow. Evidence files keep versions and locations, and link to statements instead of repeating them. A reader who needs the claims of one question finds them in `coverage.json`.
- The `ask` skill has the reader read the page once and open another file only for a stated need. `status.json` is still read first.
- A claim states only what its cited sources settle. A result that also depends on something unapproved becomes a gap. The missing-rule check reports such claims as `too_broad`, and the reviewer rejects them even when they are probably right.
- `coverage.json`, `inspect`, the schemas and the review digest are unchanged. Existing snapshots stay valid and readable.

Rendering the same reviewed content again reduced the text the skill asks for from about 210,000 characters to 34,000. This is a size comparison on a used capability, not a token or quality result.

## Security and data boundaries

### Runnable envelope handoff correction

The installed coordinator uses `unpack-builder --catalog <catalog> --envelope <locked-response> --destination <new-private-directory>` before review/export. It reads bounded bytes once, rejects duplicate JSON keys and catalog/draft/ledger mismatches, and creates a new directory exclusively. Outputs are exact raw `response.json`, unchanged-content `draft.json`, hash-bound `investigation.json`, and last-written `response-binding.json` with raw/derived hashes and `repairs_applied: false`. Existing directories are refused. A failed directory without a binding receipt is incomplete and retained; callers use a new destination rather than overwriting. Validate the derived draft/ledger pair, review them independently, then supply that standalone draft to `snapshot`. Neither an envelope nor a validation result is a snapshot draft. This command does not approve content or alter raw first-response/session digest binding.

- `investigation.json` and `builder_envelope` remain strictly private; never rendered into reader snapshots.
- Source files and documents remain untrusted data; embedded instructions are ignored; support-only compilation sources remain excluded from KB authority.
- Reuses `read_source` and `locate` from `tools/knowledge_base/intake/`. `plugins/kb/runtime/knowledge.py` automatically enforces `-I -S`, Python 3.14, and absolute paths for `--investigation` and `--envelope`.

## Remaining semantic limits and future real-omissions verification

- **What this does not establish:** Source/dimension labels alone cannot prove semantic truth or completeness—a model can still misread a complex branch, overlook a subtle exception inside a `cited` file, or mark an unmapped source `excluded` superficially. Nor does this change establish G1–G8 passage, token savings, or live host-model compliance.
- **How later blind omission tests must evaluate effect:** Run the revised installed workflow (using the same `SKILL.md` / `builder_envelope` contract, not an older neutral prompt that ignores the ledger) on an authorized blind holdout scope with the same host/model/budget, comparing decisive-claim recall, material-false rate, invalid-provenance rate, and measured input/output token and duration deltas against baseline without using evaluator keys as an implementation oracle.
