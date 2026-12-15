# Knowledge Base — Product Design

> Product baseline · 2026-12-15 · This document specifies intended behavior, not delivered features. The pilot repository and module are not yet selected.

## Problem and outcome

An AI agent often starts a task by rediscovering the same repository. Code and tests can show what happens; documents and decision records may hold the reason. An answer or correction kept in a single chat does not reliably help the next session.

**Outcome:** An agent working on a software project can find the relevant code, explain the applicable project knowledge with evidence, and flag knowledge that needs repair. A maintainer can review updates so future sessions benefit. The first release must do this on an authorized real project; prepared output or a synthetic fixture alone does not count as acceptance.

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
- Select the first language adapter after the pilot is chosen. Decide which approved parser/model, if any, may access the pilot's inputs.
- Review the [Milestone 1 implementation plan](plans/2026-12-15-m1-github-marketplace.md) before coding. Its split host checks do not authorize commit, push, publishing, account setup, wider installation scope, or repository settings changes.
