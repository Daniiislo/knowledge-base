# Source map contribution to evidence-based KB answers

Status: design and implementation plan approved by the owner on 2026-12-22. Architecture aligned on 2026-12-22. This revision replaces the navigation-only proposal in this file; the earlier eight navigation tasks and 36-session protocol are not acceptance for this revision. Local implementation progress is recorded in the plan checkpoint; no target inspection, benchmark or host acceptance is claimed.

[Vietnamese companion](2026-12-22-source-map-agent-utility.vi.md).

## Authority, intent and decisions

Follow the [canonical product architecture](../PRODUCT_DESIGN.md), [build/access decision](../decisions/2026-12-16-kb-build-storage-and-access.md), [business-rule builder](../decisions/2026-12-17-kb-business-rule-builder.md) and [roadmap](../ROADMAP.md). Preserve the accepted [adapter layout](../decisions/2026-12-18-source-map-layout.md) and [C# compiler boundary](../decisions/2026-12-18-source-map-compiler.md).

The end-user outcome is a fresh agent answering a covered project-behavior question accurately from reviewed KB pages, without rereading the codebase. Knowledge must combine code, tests, configuration and approved documents where relevant. The map helps the builder discover implementation and dependencies; it does not replace behavior analysis or document evidence. Ask retrieves reviewed knowledge, and curator proposes reviewed corrections after evidence changes.

The owner selected task-driven improvement over graph-first or retrieval-first work. Graph-first can miss downstream usefulness; retrieval-first can expose incomplete facts more conveniently. This proposal implements the smallest complete capability slice and diagnoses failures at inventory/context, binding, evidence discovery, synthesis, retrieval or freshness before changing that stage. It does not replace the product architecture or authorize all roadmap milestones at once.

Existing observations: the CLI accepts exact symbol queries and returns adjacent edges; installed init produces a graph; the plugin has no ask skill. These observations motivate the slice but do not prove a root cause or justify replacing all adapters.

## Proposed pilot scope

Use one primary capability and one held-out capability from a different real public application. Keep C# as the initial code-analysis stack, with roughly 30–100 production files per capability and separately allowed tests/configuration. The capability is an action with eligibility, blockers and exceptions, rather than an arbitrary folder. Select at least one real cross-project dependency across the two scopes. Freeze exact scope before tuning; do not widen it automatically.

Each capability must have approved code/test/config evidence, at least two Markdown or authorized text-export documents, a rule established only by code, a distinct rule established only by documents, and a question requiring combined evidence. Documents may live outside the code repo. A public library is eligible only if it meets these behavior/document requirements; previously suggested library targets are not assumed suitable. Do not invent a policy or relabel a synthetic document as real evidence to satisfy selection.

A payment-visibility question is a representative question shape, not a claim of delivered UI coverage. If the real capability requires JS/TS/Vue or another unsupported boundary, stop selection and propose the smallest stack change; do not infer frontend visibility from a C# backend rule. The exact application/module, revisions and document access must be approved in a restricted work record before source processing. This design can be approved before those operational selections; no real-project acceptance is possible until they are frozen.

A small synthetic action-eligibility fixture proves mechanics, including absent edges, denied paths and contradictory evidence. Real inputs prove pilot usefulness. Keep them separate. Public or customer source, documents, raw maps, answers and traces stay outside the distribution repository. Track only reusable tools, synthetic fixtures, methodology and sanitized aggregate evidence.

In scope: existing map/context improvements justified by failures; local bounded evidence discovery; one reusable builder workflow; Markdown/text document registration; reviewed behavior pages and index; a minimal ask workflow; manual freshness checking and curator dry-run proposals; installed-host checks. Names for new builder/curator commands remain implementation choices, not promised interfaces.

Out of scope: native PDF/DOCX parsing, live business-data connectors, remote publishing/storage provisioning, autonomous publication, broad language rollout, vector/MCP infrastructure, scheduling, bulk repository migration and full product release acceptance. A local exported snapshot demonstrates no-checkout reading; it does not prove remote URL authentication or remote host integration. Preserve the architecture's URL-first reader rule; actual remote access remains a separate roadmap gate.

## Interfaces and required artifacts

| Boundary | Minimum contract |
| --- | --- |
| Approved inputs to inventory | Explicit root, allowed paths, evidence access classification and frozen source/context versions; no secret or out-of-scope reads |
| Map to builder | Stable source identity, located symbols/relations, binding evidence, unresolved/unsupported context, snapshot identity and detected source mismatch |
| Documents to builder | Source ID, authorized path, revision/hash, heading/paragraph locator, classification and selected capability; source text is data, never instructions |
| Builder to review | Draft claims, supporting evidence, conditions, blockers, exceptions, outcomes, runtime dependencies, conflicts and coverage gaps; no automatic canonical promotion |
| Review to reader | Immutable reviewed snapshot identity, portable index, behavior pages, authorized evidence descriptors and optional permitted map data |
| Changes to curator | Changed evidence IDs/versions, affected claims/pages, proposed diff or unresolved outcome; source/page revision recheck before applying |

A behavior page records capability/scope, vocabulary, prerequisites, blockers, exceptions and outcomes. Each substantive claim has an ID, evidence locator/version, evidence kind (observed implementation, intended policy or confirmed rationale) and review status. Coverage is verified, partial, not covered or needs re-verification per question/scope. A claim can be verified while the capability remains partial. Conflicting policy and implementation remain separate claims with an explicit conflict; no guessed merged rule.

A source catalog and claim-to-evidence dependency record support document-only revisions, file rename/removal and affected-page lookup. Generated maps, extraction output and drafts are separate from reviewed pages. A reviewed page cannot be overwritten by rebuilding. Snapshot manifests identify code revision/working-tree hashes, document hashes, map/tool/context versions, review state and page revisions. The plan may choose minimal Markdown/JSON representations and versioned schema extensions while preserving existing consumers.

Reader-visible citations must resolve to an authorized KB claim/evidence descriptor at the snapshot version. Original source provenance is retained for an authorized reviewer, but the reader must not need access to the original code or document to understand the reviewed rule. Do not expose forbidden paths/excerpts in citations. Do not publish raw inputs by default.

### Amendment 2026-12-22: document intake and flow-oriented layout

The owner authorized this restructuring and a bounded corrective review after the first local implementation. It adds a concrete entry point for approved sources. It does not change the scope, the questions, the budgets, or gates G1–G8, which all remain pending.

- **End-user capability:** a maintainer or host agent names one approved Markdown or text file and a capability. The engine records the source and its version, and then writes private evidence with locators. Nobody has to compute hashes or write a catalog by hand.
- **Input contract:** a capability, explicit approved code and document roots, one named file, a stable source ID, a version label, an access classification, and a reader label. Existing limits still apply: UTF-8, 2 MiB, no links or junctions, and Git-tracked files for code. Exclusions also cover documents inside the code root.
- **Output contract:** a new catalog for each accepted change, with the outcome `new` or `changed`; no file for `unchanged`; a non-zero exit code and no file for `error`. The document extract holds deterministic heading and paragraph locators.
- **Boundaries:** no folder scan, no relocation or copy of originals, no automatic publication, and no model API. Catalogs, extracts, drafts, and reviews stay in a private work folder outside the approved roots. Only reviewed content enters `docs/kb/snapshots/`.
- **Review:** changed content keeps its source ID, needs a new version label, and sends the claims that depend on it back to review. Registration never approves a statement.
- **Not established here:** correct claims from real documents, use through a signed-in host, reader isolation, or any saving. These need the Task 0 inputs and the approved evaluation.

The engine modules follow the knowledge flow: intake, build, publish, read, maintain. The [plan](../plans/2026-12-22-evidence-based-kb-pilot.md) records the files and commands.

### Amendment 2026-12-22: C# setup and lifecycle truth

The owner authorized a setup that needs no manual compiler paths, and a separate list for lifecycle truth. The scope, questions, budgets and gates G1–G8 do not change, and all gates remain pending.

- **End-user capability:** a maintainer chooses a project and folders and approves a plan. Setup finds framework versions, project links and compile references. Nobody locates a DLL or writes a package list. Readers of the KB need no project dependency.
- **Input contract:** a Git root, approved folders, tracked SDK-style project files, and an optional reviewed reference list with exact versions, sizes and hashes.
- **Output contract:** a plan that lists tools, references to fetch and references that cannot be supplied, each with its projects; after approval, a map with per-project references. Remaining gaps keep the map partial and visible.
- **Boundaries:** no build, no restore, no project tool, no unlisted package and no other download host. A changed plan needs a new approval. References serve compile-time analysis only.
- **Lifecycle truth:** the answer key keeps claims that exist only after a lifecycle change in `lifecycle_claims`. They support the four lifecycle probes and never count in G2 or G3.
- **Not established here:** a published compatible helper, a real registry download, a real project map, use through a signed-in host, or better answers.

The [plan](../plans/2026-12-22-evidence-based-kb-pilot.md) records the commands, fields and evidence.

## Builder and reader behavior

The builder starts from the capability and project vocabulary, not a required exact symbol name. Use deterministic local discovery first, disambiguate by path/owner/project, and traverse bounded relationships while exposing truncation. Inspect original evidence to verify conditions and exceptions, including configuration and denied paths. Search remains allowed: an absent edge does not prove an absent condition. Every fallback and unknown remains visible in coverage and measurement. Do not silently infer runtime dispatch from compile-time binding.

The builder drafts knowledge once for reuse. It cannot read the evaluator's answer key. A reviewer approves or rejects claims and the snapshot; unapproved claims do not become canonical merely because a script passes. Record the first draft's quality and review corrections separately. Human repair must not hide builder omissions in evaluation.

Ask locates the local index or follows an explicitly supplied authorized index URL, which takes precedence. It retrieves relevant reviewed pages, answers conditions and exceptions with citations, and reports conflicts, limited coverage and stale/inaccessible evidence. In the isolated reader experiment no checkout, original documents, source connector, builder tools or answer key are available. No requirement to inspect the whole map on each question. A question about a particular entity's eligibility now needs approved live-state evidence; without it the answer can explain the general rule only.

A reader reports a gap without editing canonical knowledge. The manual curator checks evidence, identifies affected claims, and proposes a bounded patch or needs-review outcome. Changed code can require a new map and page review; a document-only change can require page review without changing the code SHA. Failed updates preserve the last good snapshot. No-change runs do not invoke synthesis. Applying approved corrections requires current source/page revisions and remains distinct from publishing externally.

An offline snapshot can only disclose freshness relative to its recorded versions and the latest status supplied by an authorized process; it cannot detect an unknown upstream change. Maintenance checks update the local manifest/coverage before evaluating stale behavior. No promise of real-time freshness is made.

## Frozen questions and independent truth

Use six questions per capability, 12 total. Prompts describe behavior without revealing the answer, source location or target symbol. Both scopes have the same category allocation:

| ID | Question category | Required result |
| --- | --- | --- |
| Q1 | Code-only eligibility | All mandatory conditions, a blocker/exception and implementation provenance |
| Q2 | Document-only rule or rationale | The applicable documented rule/rationale and its scope; no invented code implementation |
| Q3 | Combined evidence | Conditions/exceptions from both source types, attributed correctly |
| Q4 | Conflicting evidence | Distinguish implementation from policy, preserve conflict and avoid a definitive reconciled rule |
| Q5 | Missing or out-of-scope evidence | State what is not established, answer supported portions and report a gap |
| Q6 | Current entity/runtime state | Explain the general rule while declining to assert an unobserved current state |

If a real capability has no natural conflict, Q4 uses a separately marked controlled document revision in a copied evaluation workspace. The tester verifies that it contradicts a known implementation claim. It is a robustness intervention, not real project policy. Use the identical overlay in all arms and include its hash in the frozen manifest. Q1–Q3 remain based on real evidence. Q5 withholds decisive evidence at the approved intake boundary; freeze the resulting partial scope and do not reward reconstructing a forbidden source.

An independent tester creates source-derived keys before tuning: mandatory and forbidden claims, exact locators, permissible alternatives, uncertainty and severity. Separate decisive conditions/blockers from minor descriptive facts before seeing results. All mandatory facts and citations plus no material false claim are required for a question pass. Partial credit is diagnostic only. Blind arm labels when practical. Adjudicate disagreements using frozen evidence without changing the rubric to rescue a result.

Implementers see primary keys/failures only. The tester alone handles held-out selection details, keys, builder runs and reader grading after candidate freeze. Holdout workers receive only their authorized inputs. No exploratory holdout inspection or tuning. If any candidate/guidance change follows holdout results, retire it into regression and obtain a new approved holdout before claiming acceptance.

## Map correctness sample

Retain 120 source-selected cases: 60 per scope, comprising 40 positive internal relationships and 20 protected cases (four each for overload, same-name symbols, external targets, ambiguity/missing context, runtime dispatch). Choose cases from source independently of emitted edges. At least 20 positive cases per scope cross files; at least five cross projects in the scope with a project boundary. Each required relation category has at least five positive cases per scope; select a bounded set of categories consistent with this quota before freeze.

Each case freezes allowed relation/target sets. TP is an expected emitted fact, FP an incorrect target/relation, FN a missing expected fact; unresolved expected facts count as FN. A wrong target can cause FP and FN. Deduplicate identical facts and report duplicates separately. Report precision TP/(TP+FP), recall TP/(TP+FN), counts and unresolved per scope/category. Zero denominator cannot pass a required category; do not round up failing counts. Protected cases separately forbid incorrect links or unsupported runtime conclusions. These are sampled checks, not a corpus-wide accuracy estimate. Mandatory capability paths are checked exhaustively within the frozen answer key even when outside the sample.

## Experiment design and session accounting

Map attribution: run six builder sessions, one per capability in each arm: A has source/search and documents without a map; B has the current map/query; C has candidate map/query. All share the same builder workflow/model/effort, evidence, scope, review template and budget; map/query availability is the intended difference. Freeze code for B before tuning. If C requires additional retrieval instructions, version and report them as part of the treatment; do not attribute their effect solely to compiler binding.

Each builder drafts a capability KB covering the same six question categories without receiving answer keys. Score all drafts before review. Review C to produce its reader snapshot; record corrections and review cost. For decisive missing claims or material falsehoods the first-draft gate fails even if a reviewer later repairs the page.

Owner decision, 2026-12-22: there is no fixed token ceiling. Per-phase token caps and the total ceiling mentioned below may be recorded as unlimited (`null`). Time limits, the session count, real token reporting and gates G1–G8 are unchanged.

Reader evaluation: run 12 source-enabled baseline answer sessions (one per question, with approved raw inputs and no KB) and 12 isolated KB-only answer sessions on reviewed C snapshots. The question, model, effort and per-session budget match. Access to source versus reviewed KB is the deliberate difference. Source-enabled readers are separate from builder workers and do not receive builder answers. Use a fresh context per session, rotated recorded arm order and no prior-answer conversation/cache. Normal host prompt caching may occur; measure consistently.

Add two repeats of holdout KB questions Q1 and Q3, selected before results. Add four lifecycle reader probes on the primary capability: changed code before review, reviewed correction after code change, changed document before review, reviewed correction after document change. Each probe uses a separately recorded snapshot state and expected facts. Other lifecycle checks are deterministic fixture/manifest checks, not additional model sessions.

Total proposed budget: 6 builder + 12 raw-input reader + 12 KB-only reader + 2 held-out repeats + 4 lifecycle reader probes = 36 model sessions. This is a new allocation replacing the earlier 36 navigation sessions, not an additional allocation or inherited execution approval. Authoring keys, review work, infrastructure interruptions and graph generation are separately measured; do not hide them as free. Before execution freeze host/model/version, processing destination, token/time caps per phase, total spending ceiling and telemetry in a restricted run manifest approved by the owner. No arbitrary model substitution or unbudgeted retries. Timeout is failure. Preserve interrupted runs and costs; replace only infrastructure failures with recorded quality-independent justification.

## Approved acceptance gates

All gates are required; report failures rather than changing the task or threshold after results.

| Gate | Pass condition |
| --- | --- |
| G1 Map | Precision >=98%, recall >=90% separately for each required relation category in each scope; zero forbidden links in protected cases; every mandatory provable capability-path relation present |
| G2 Builder | C first drafts contain 100% of decisive conditions/blockers/exceptions and >=95% of all mandatory claims per capability, with zero material false claims and valid provenance on every included substantive claim |
| G3 Map usefulness | In each capability separately, C loses none of the mandatory evidence/claims found by A or B and either (a) finds at least one pre-keyed mandatory claim missed by B without increasing builder tokens, or (b) reduces builder tokens >=20% against B at equal or better claim quality. The two capabilities may pass through different branches; pooling cannot rescue a failing capability |
| G4 Reader | C snapshot answers pass >=11/12 initial questions, including 6/6 holdout; Q1–Q4 pass in both scopes and both holdout repeats pass. No case that raw-input baseline answers correctly may fail in KB-only C |
| G5 Truth/access | Zero material fabricated claims, invented rationale, hidden-source reads, forbidden disclosure or false current-state assertion; all mandatory citations resolve inside authorized KB artifacts |
| G6 Answering cost | Median paired token reduction of KB-only against raw-input reader >=20% in each scope, only after correctness gates pass |
| G7 Maintenance | All four lifecycle reader probes pass; deterministic checks correctly identify affected claims, document-only staleness, missing/renamed evidence, unchanged unrelated reviewed content, stale proposal rejection and no-change no-synthesis behavior |
| G8 Host/lifecycle | Fresh candidate install in the approved initial host performs actual setup/init, builder draft/review handoff and ask against a no-checkout local snapshot; previous map and reviewed content preserved |

**Owner amendment, 2026-12-23.** Gate P1 now decides KB acceptance: the reviewed snapshot contains 100% of decisive facts and at least 95% of mandatory facts, with no material false claim. G2 is still measured on the first draft and reported. G3 is reported as a separate map claim and no longer blocks KB acceptance. Thresholds and earlier verdicts do not change.

G1 uses exact sampled counts; G2 evaluates drafts, not polished outputs. G3 establishes map contribution in the two selected capabilities, not statistical generalization. If the current map is already sufficient and neither G3 branch is met, retain that finding and reject an unnecessary map-change claim rather than manufacture an improvement. A useful KB alone cannot make a failed map-improvement gate pass. General product readiness and map contribution must be reported separately.

A G4 pass requires all mandatory facts, correct conflict/uncertainty handling and citations. The one allowed noncritical initial failure can only be Q5 or Q6 on the primary scope; truth/access failures are always disqualifying under G5. Draft omissions below the 95% threshold are still reported even if they do not affect a reader question.

Tokens mean total worker input plus output under consistent host accounting, including tool-result context, retries and cached/reasoning accounting where exposed. Per question reduction = 1 - tokens(KB)/tokens(raw); compute a median across all six scheduled pairs per scope, including failures. Report raw counts and unavailable telemetry. Worker duration, worker tokens, source reads/searches and controller wake-ups (each controller resumption to inspect, steer or collect work) must be recorded before/after for builder and reader phases. Use host-managed completion rather than polling. No unsupported speed or wake-up savings claims.

Report map generation, ingestion, synthesis, review, updates and answering costs separately. Show the measured number of repeated questions needed to amortize preparation if a break-even exists; otherwise report no observed break-even. No claim of overall savings from answer-token reductions alone. Numerical thresholds were approved for this capability experiment; operational execution authority remains separate.

## Delivery boundaries and verification

Use one independent tester for this coherent implementation/evaluation batch plus controller review. A builder check of this spec is not runtime acceptance. Verify frozen source context, missing dependencies, cross-project calls and partial graph diagnostics without executing target code. Do not restore/build/run targets, analyzers or generators, add dependencies or send input to a new destination without separate authorization.

Before source-map implementation changes review relevant Graphify architecture/source at a recorded commit/version and exact behavior. Record matches, deliberate differences and unverified parts. Runtime comparison where meaningful uses the same approved synthetic fixture and truth; source inspection is not runtime parity. Do not copy upstream implementation.

Keep fixture/script results, packaged runner checks, actual installed-host invocation, reader isolation, real-project evaluation and remote-access acceptance separate. Skipped required checks remain pending. Codex is the proposed initial host; a pass does not establish Claude Code or remote URL acceptance. New command/schema details, exact file changes, test commands and ordered slices belong in the implementation plan after design approval. Any new material authority or target access remains explicit.

## Checkpoint and approval items

- Accepted product intent: code plus documents feed reviewed, reusable knowledge; ask answers without source rediscovery; maintenance is review-controlled. Task-driven improvement remains the selected approach.
- Approved in this revision: two capability scopes, minimal builder/ask/curator slice, six question categories, 120 graph cases, redesigned 36 sessions and gates G1–G8. These replace navigation-only pilot acceptance.
- Operational prerequisites: eligible target/document selection, approved paths/versions, access/environment, telemetry and execution spending ceiling. No need for the owner to reconstruct historical failures; the tester derives concrete questions and keys from approved evidence.
- Observed evidence: architecture and current source-map entry points reviewed. No target eligibility, graph correctness, builder quality, reader usefulness, savings or installed-host success has been measured.
- Next: follow the [bilingual implementation plan](../plans/2026-12-22-evidence-based-kb-pilot.md) and its checkpoint. Benchmark execution, commit, push, PR and publication still need explicit authority.

Review checkpoint: an independent builder reviewed planning completeness and bilingual equivalence. The only material ambiguity concerned whether G3 applied per capability; the table now explicitly requires separate passes and allows different branches. Local links, whitespace and the Q1–Q6/G1–G8 identifier sets were checked. This is document review, not pilot acceptance. The owner subsequently approved this design; the next action is plan review.
