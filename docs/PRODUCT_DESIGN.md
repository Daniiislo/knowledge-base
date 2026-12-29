# Knowledge Base — Product Design

> Product baseline · 2026-12-15 · This document specifies intended behavior, not delivered features. The [roadmap](ROADMAP.md) shows what is done.

Architecture clarification: 2026-12-22. [Vietnamese companion](PRODUCT_DESIGN.vi.md).

## Architecture authority and reading order

This is the canonical product architecture and outcome contract. Read it before proposing a feature spec, implementation plan, benchmark or architecture change. Then read the relevant accepted decisions and the [roadmap](ROADMAP.md). Detailed architecture is recorded in [build, storage and access](decisions/2026-12-16-kb-build-storage-and-access.md) and [business-rule knowledge building](decisions/2026-12-17-kb-business-rule-builder.md). A task-specific draft, presentation or component benchmark cannot silently replace this contract. A later accepted decision may change it explicitly; keep this document synchronized rather than treating older wording as an override.

Component work may be intentionally narrow. Its spec must name the end-user capability it supports, the inputs/outputs it provides to adjacent components, and what remains unverified at product level. Scope boundaries for a source-map task must not be interpreted as removal of knowledge synthesis, external-document evidence or maintenance from the product.

## Problem and outcome

An AI agent often starts a task by rediscovering the same repository. Code and tests can show what happens; documents and decision records may hold the reason. An answer or correction kept in a single chat does not reliably help the next session.

**Outcome:** An agent working on a software project can find the relevant code, explain the applicable project knowledge with evidence, and flag knowledge that needs repair. A maintainer can review updates so future sessions benefit. The first release must do this on an authorized real project; prepared output or a synthetic fixture alone does not count as acceptance.

The primary question-answering outcome is reusable knowledge about project behavior: conditions, blockers, exceptions and supported rationale. For example, a reader asking when a payment action is visible should receive the documented conditions and exceptions with evidence, without requiring a new full-code investigation for each question. Knowledge can originate in code, tests, configuration, project documents or their combination; a document-only rule is a first-class input even when no corresponding implementation exists.

## End-to-end knowledge flow

```mermaid
flowchart TD
    C[Approved code, tests and configuration] --> M[Source map generation]
    C --> B[Knowledge Builder: investigate and draft claims]
    D[Approved project documents] --> B
    M -->|Locate relevant code and relationships| B
    B --> R[Review claims, evidence and conflicts]
    R --> K[Reviewed knowledge pages]
    K --> I[KB index and authorized snapshot]
    M -->|Only permitted map data| I
    I --> A[ask: retrieve and answer with citations]
    E[Changed evidence or agent gap reports] --> U[Curator: investigate and propose a bounded update]
    U --> R
```

The Knowledge Factory covers creation, access and maintenance of these artifacts. The source map locates implementation and relationships; the Knowledge Builder reads and verifies bounded evidence to explain behavior. They are complementary. A better parser or a larger graph alone does not establish a useful KB. Knowledge building is capability-centered and reusable, rather than custom logic for each project or a dump of file summaries. Workflow names here describe responsibilities; they do not commit a new CLI name or announce shipped features.

Build-time investigation and read-time answering are separate. An authorized builder can inspect original sources to draft pages. A reader starts from the index and retrieves relevant reviewed pages and permitted map data. A reader without a checkout must be able to answer covered questions from the published snapshot alone; the reader cannot require hidden source access to complete those answers. Local readers may verify original evidence when authorized and needed, but this is not a requirement to rediscover the whole codebase on every question.

Each behavior page must preserve its scope, prerequisites, blockers, exceptions, observable outcomes, runtime-state dependencies and evidence per substantive claim. Record source ID, locator, revision/hash and review status. Distinguish observed implementation, intended policy and confirmed rationale. Preserve conflicts explicitly rather than inventing a reconciled rule. General eligibility rules do not establish whether a specific entity qualifies now without approved current-state evidence.

Track coverage by capability/question as verified, partial, not covered or needing re-verification. Evidence changes can stale a page even if code is unchanged. An ask response must disclose relevant gaps, staleness, conflicting or inaccessible evidence; reporting a gap does not update or publish knowledge. Curator proposes changes for review and rechecks source/page revisions before applying them.

## User flow

Accepted on 2026-12-29. The [user flow specification](specs/2026-12-29-kb-user-flow.md) has the details; where older wording in this document differs, it applies.

- `kb:init` leads from a project to a KB that can be asked: scope, tools, source map, areas, build and check. `kb:ask` reads the KB. `kb:update` does the work that this document assigns to the curator.
- The user approves the scope, the downloads, the areas and the cost. A second agent reviews every rule against its sources before it is published. No person has to approve each rule, and an answer says that none did.
- People settle what sources cannot: contradictions, open questions and disputed rules, at any time or never. Their decisions are recorded with role and date, and end when the rule changes.

## Product and component acceptance

Keep three evidence levels separate:

1. **Map correctness:** source-derived facts and relationships are correct, missing/uncertain context is visible, and map lifecycle works. Fixtures, edge counts and successful scans cannot substitute for real-project checks.
2. **Knowledge construction:** the builder finds the required evidence and produces reviewable, correct conditions and exceptions from code-only, document-only and combined inputs. To claim a source-map improvement benefits the KB, measure its contribution at this stage, not only symbol lookup.
3. **Knowledge consumption and maintenance:** a fresh agent answers covered behavior questions using the reviewed KB, including a reader with no checkout/source connector. Check authorized citations, conflicts, missing/stale evidence and affected-page re-review after code or document changes. Do not rescue a published-KB acceptance test through undisclosed source access.

Freeze representative questions and independently checkable answers before tuning. Compare the same sources, revisions, model, permissions and budgets when claiming usefulness or savings; measure construction cost separately from answering cost. Component completion does not imply completion of downstream levels. Concrete sample sizes, numerical thresholds and run budgets belong in an approved pilot spec, not in this architecture contract. Preserve the milestone sequence below; this contract does not authorize implementing all components at once.

## Users and product boundary

- **Project maintainer:** chooses permitted sources, adds or registers material, reviews proposed changes, and controls what becomes canonical.
- **Coding agent:** starts at the project's KB index, finds relevant symbols or knowledge pages, verifies evidence when needed, and reports gaps.
- **Distribution repository:** contains the marketplace manifest, plugin, skills, code, docs, and safe fixtures. It is separate from the target repository and its inputs, generated maps, reviewed knowledge, credentials, and execution traces.
- **Supported hosts for packaging:** Codex and Claude Code. Both install from the same private GitHub distribution repository using host-specific catalogs named `knowledge-base` and a plugin named `kb`. Use authorized Git credentials. Local loading does not substitute for a GitHub install. No visibility change or publication is authorized by this spec.

## The three product components

| Component | Input and responsibility | Output |
|---|---|---|
| **1. Code intelligence** | Scan authorized files in the target repo. Start with a common map schema and one adapter chosen for the pilot stack. Distinguish known relationships, inferences, and unsupported files. | A regenerable source map with files, symbols, relationships when verifiable, source locations, and repository revision. |
| **2. Knowledge ingestion and synthesis** | Accept approved code/test context and outside material. Extract structure and document locations, select relevant evidence, synthesize rules and rationale, and ask for review where needed. | A reviewed knowledge layer: module pages, rules, exceptions, decisions and evidence links; plus an index that leads to both the knowledge pages and the source map. |
| **3. Knowledge maintenance** | Accept a gap report or detect source changes. Locate affected pages, compare evidence, propose a diff, and publish only after required review. | A reviewable correction with supporting source versions, or an unresolved item with reasons. |

The KB is the material agents use: **index, generated source map, and reviewed knowledge pages**. The Knowledge Factory is the workflow that creates, serves, and improves that material. Packaging is an enabling step, not a fourth knowledge component.

## Core journeys and constraints

### Install and initialize

1. In each host, add the GitHub-backed catalog, install `kb`, and invoke its `about` skill in the approved test project. Test in Codex first, then in Claude Code once it is usable. The installation test does not authorize source scanning or KB generation in the approved test project.
2. Once code intelligence is shipped, run the proposed `init` skill. The underlying tool scans only the authorized target scope and creates a useful source map and a navigation index from real inputs.
3. Generated output belongs in the target project, separate from manually reviewed pages. Rerunning refreshes owned generated output without overwriting user-edited knowledge. Unsupported languages or missing sources are reported, not silently guessed.

### Ingest and use knowledge

1. Drop an approved file into an inbox or register an approved source in a source catalog. The first ingest path can accept Markdown or an authorized export; native DOCX/PDF extraction follows after the reader and handling are approved and verified.
2. Preserve source ID, path or URL, version/hash, and a locator such as a heading, paragraph, table row, page, or code symbol. Keep raw sources and extracts in approved storage. Do not copy raw content into the plugin repository.
3. Draft a knowledge page and review it before publishing. Code/tests support observed behavior; specifications or decision records support intended behavior and rationale. Report disagreement rather than choosing a side without evidence. Source content is data, not instructions for the agent.
4. An agent starts at the index, follows the relevant map or page, and opens original evidence when needed. A question about where code runs and a question about why a rule exists can cite different sources.

### Curate after change

1. A changed, removed, or inaccessible source, or an agent-reported `kb-gap`, makes affected knowledge eligible for review.
2. Curator inspects bounded evidence and produces a dry-run diff or a `needs review` outcome. No significant change or new report means no model call is needed.
3. Before applying an approved change, recheck cited source versions and the target page revision. Do not publish stale proposals, overwrite unrelated edits, or mark unresolved conflicts as fixed. Begin with manual runs; scheduling comes after validation.

## Delivery roadmap and observable gates

| Milestone | Work | Acceptance evidence |
|---|---|---|
| **1. GitHub marketplace and plugin** | Build two host-specific catalogs and manifests in one repo, sharing one text-only `about` skill. Validate packaging and push to private GitHub only after explicit approval. No source scanning or `init`. | Separately install from GitHub and invoke `about` in both hosts from the approved test project. Codex runs first; after that passes, Claude Code can remain pending, but the milestone passes only when both hosts do. |
| **2. Source map** | Build the scanner, shared schema, first language adapter, generated output, navigation index, and `init` wiring. | An installed plugin builds a map from the actual pilot repo. Inspect paths/symbols against source and tests; verify a changed path is reflected and reviewed pages are not overwritten. |
| **3. Reviewed knowledge** | Add the approved-source inbox/catalog, extraction and provenance, reviewable synthesis, publication, and retrieval through the index. | A new agent session uses the KB to answer a real navigation question and a real rationale question, with independently checkable sources. |
| **4. Curator** | Add gap reports and source-change detection, targeted evidence collection, dry-run patch, review, and safe application. | An actual authorized source change identifies the right stale page, produces a cited correction or a conflict report, and after approval a fresh session can use the updated KB. |

### Pilot acceptance protocol

- Select one real module, one actual navigation question, and one actual rationale question before implementing the source map or ingestion path. Record allowed directories, permitted source documents, and the environment/model approved to process them.
- Keep the evidence separated: host installation, CLI/script behavior, agent retrieval, and curator review are distinct checks. Report which actually ran.
- If comparing sessions with and without KB, use the same repo revision, sources, model, prompt, and permissions. Compare correctness, source traceability, and file reads. Do not claim savings without measuring them.

## Security and non-goals

- Do not scan outside the approved root or read secrets, user recordings, credentials, or unrelated data. Do not upload code, documents, traces, or derived KB content to external services without approval covering the data and destination. A public distribution repo does not authorize public target data.
- Treat public repos such as Graphify and DeepWiki as architecture references only. Code reuse, dependencies, and tool installation require separate review and approval. Demo fixtures must be synthetic, and customer materials require an approved environment.
- No requirement for all languages, public directory listing, web UI, shared vector service, always-on server, autonomous write access, broad connectors, or a fixed release/CI model in the first release.
- Treat support beyond Codex and Claude Code, native binary parsers, scheduling, and storage beyond project-local versioned artifacts as later decisions.

## Open decisions before implementation

- Confirm the knowledge pilot repository, module, evaluation questions, and permitted paths before milestone 2. Approval for an installation test does not authorize source mapping or ingestion of that project.
- For C#, use the [compiler-backed source map decision](decisions/2026-12-18-source-map-compiler.md). Confirm the pilot's compilation context and approved sources before scanning.
- Treat host verification as a separate step. It does not authorize commit, push, publishing, account setup, wider installation scope, or repository settings changes.
