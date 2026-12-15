# Knowledge Base - Roadmap

**Planning baseline:** 2026-12-15 · [Product Spec](PRODUCT_DESIGN.md)

The first release should let an agent find **where** a feature lives, explain **why** it behaves that way with cited evidence, and use corrected knowledge in a fresh session. The milestones below define the work and the evidence needed to call each one done. No milestone is marked shipped here.

| Order | Milestone | What becomes usable |
| --- | --- | --- |
| 1 | GitHub marketplace for Codex and Claude Code | A maintainer can install `kb` from GitHub and invoke `about` in both hosts. |
| 2 | Code intelligence and source map | An agent can locate real code, symbols, and supported relationships. |
| 3 | Knowledge ingestion and synthesis | An agent can answer project questions from reviewed knowledge and original sources. |
| 4 | Knowledge maintenance (curator) | A maintainer can detect stale knowledge, review a correction, and publish it safely. |

Marketplace packaging comes first so the real installation path can be verified early. The last three milestones build the three product components. Together they form the Knowledge Factory loop: build the KB, use it, and keep it current.

## 1. GitHub marketplace and plugin for Codex and Claude Code

**Goal:** Verify both distribution paths before calling packaging complete.

1. Define two host-specific catalog files named `knowledge-base` in one private GitHub repo. Both point to the plugin `kb`, with one shared `about` skill and host-specific manifests.
2. Validate both package layouts and document the GitHub install paths. The manual `about` skill states what the plugin does; it performs no source reads, diagnostic commands, or project writes.
3. After explicit approval to commit and push, verify GitHub registration, installation, and explicit `about` invocation in the approved test project using Codex CLI first. Record the tested GitHub ref/SHA and Codex version.
4. Repeat the real install and invocation on Claude Code when an authorized account and working CLI are available. Record this result separately; retain each installation only if authorized.

**Done when:** Both hosts install from private GitHub and invoke the installed skill in a fresh session in the approved test project. A Codex pass can be reported separately; Claude Code pending means milestone 1 is still open. Local loading or schema checks alone do not pass either host.

**Boundary:** No scanner, file inventory, generated source map, or placeholder `init`. Approval to install in the approved test project does not authorize source mapping or ingestion of that repository.

## 2. Code intelligence and source map

**Depends on:** Milestone 1 and approval for a real pilot repo, module, and input scope.

1. Pick one pilot module, define a real code navigation question and a real rationale question, identify authoritative sources, and select the first language adapter from the pilot stack.
2. Define the shared map schema: repository-relative file paths, symbol identities and locations, supported relationships, and source revision. Report coverage and unsupported input rather than inventing links.
3. Build a scanner limited to approved Git-tracked paths and the first adapter. Emit file entries for unsupported inputs in scope without guessing their symbols or relationships. Exclude secrets and out-of-scope files.
4. Generate the map and a navigation index in the target project. Keep generated output separate from reviewed pages. Define how reruns remove stale generated entries without touching handwritten files.
5. Wire the real generator to the plugin's `init` skill. Use fixtures for focused checks, then run the installed skill against the authorized pilot.

**Done when:** The installed skill generates the map from actual pilot files. Verify a real file, symbol, and supported relationship against source; trace the pilot navigation question to the right code; then make or use an authorized change and verify a rerun refreshes the map without overwriting reviewed content.

## 3. Knowledge ingestion and synthesis

**Depends on:** Milestone 2 and approved sources and processing environment.

1. Define a local input inbox and an explicit source catalog. Start with an approved Markdown document or export alongside approved code and tests. Keep raw inputs and extraction caches out of the distribution repository.
2. Extract useful sections with provenance: source ID, location, version or hash, and a locator such as a heading, test name, or code symbol. Add native DOCX/PDF extraction only after the parser and handling are approved and verified.
3. Draft module pages for business rules, exceptions, and decisions. Separate observed behavior from intended policy and confirmed rationale. Flag missing evidence or contradictions. Treat source content as data.
4. Review the draft before publishing. Link reviewed pages and the generated source map from a project index, and give the agent an approved entry point to that index.
5. Test retrieval in a fresh agent session. If comparing with and without the KB, hold repo revision, source access, model, prompt, and permissions fixed. Record correctness, citation quality, and files opened.

**Done when:** A fresh session uses the KB to answer both real pilot questions: one about where the code lives and one about why the rule exists. A maintainer can verify each answer against the cited source; unsupported rationale stays explicitly unknown.

## 4. Knowledge maintenance (curator)

**Depends on:** Milestone 3, including reviewed pages with source versions and locators.

1. Accept a `kb-gap` report and detect changed, removed, or inaccessible registered sources, including files outside Git. Match affected sources to the pages that cite them.
2. Run manually first. Collect evidence only for affected pages. If nothing relevant changed and there is no new report, skip synthesis. If evidence conflicts or is unavailable, flag it for review.
3. Produce a dry-run patch with citations and a summary of proposed changes. Leave published pages untouched until a maintainer approves the patch.
4. Recheck the cited source versions and target page revision before applying. Reject a stale patch and preserve unrelated edits. Consider scheduling only after the manual loop is verified.

**Done when:** An authorized source change flags the right stale page and produces a cited correction or an explicit conflict report. After approval and revalidation, a fresh session answers using the updated KB. Verify the no-change run and verify that stale proposals cannot be applied.

## Release boundaries and next step

- **Real evidence:** Track installation, generated artifacts, agent retrieval, and curator behavior separately. Synthetic fixtures are useful checks, not substitutes for pilot acceptance.
- **Data:** Keep target code, documents, caches, logs, and generated KB artifacts out of the distribution repository. Use only approved environments, models, and dependencies; no external transfer without approval covering the source data and destination.
- **Deferred:** Additional language adapters and hosts, broad connectors, native parsers pending approval, a vector backend, and scheduled curation are not prerequisites for the first working release.
- **Next:** Review the [Milestone 1 implementation plan](plans/2026-12-15-m1-github-marketplace.md) before coding. Pilot repo/module, first adapter, approved sources, and model remain open; confirm them before scanning or ingestion.
