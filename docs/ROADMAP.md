# Knowledge Base Roadmap

[Product design](PRODUCT_DESIGN.md) · [Architecture decisions](decisions/2026-12-16-kb-build-storage-and-access.md) · [Vietnamese](ROADMAP.vi.md)

**Status, 2026-12-29:** version 0.3.0 is published as a preview for Windows. It contains `kb:init`, `kb:ask` and `kb:update`, which cover the engine work of milestones 2 to 4 for a KB inside its repository. They were tested with a [synthetic project](reports/2026-12-29-kb-user-flow-part-2.md) and, for building and asking, with a [public repository](reports/2026-12-27-whole-repository-kb.md). It installs from GitHub in both hosts, and `about` and `ask` ran in Claude Code. Still open: running the commands of this version in a Codex session, reading a KB by URL, and acceptance on a real project. The [user flow specification](specs/2026-12-29-kb-user-flow.md) replaces the separate entry point for documents in milestone 3 and the approval of every page by a person.

The first release should let an agent locate code, explain a rule from cited evidence, and answer from an updated KB in a fresh session. One plugin bundles `init` to build the KB and `ask` to read it. The four milestones below specify what to build and how to verify it.

| Order | Milestone | Acceptance outcome |
| --- | --- | --- |
| 1 | Marketplace and plugin | Install `kb` from GitHub and invoke `about` in Codex and Claude Code. |
| 2 | Source map and in-repo questions | Run `init` on a real project and use `ask` to locate code from the local KB. |
| 3 | External document ingestion and remote questions | Import a business rule that lives outside the code, publish it after review, and answer from it through `ask` without cloning the repo. |
| 4 | Knowledge maintenance | Detect stale knowledge, review a correction, publish it, and verify what a reader sees. |

## 1. Marketplace and plugin

**Status:** The distribution repository is public. Codex installation and `about` invocation have been verified. Version 0.3.0 was also installed from GitHub in Claude Code, and `about` ran there.

1. Maintain both marketplace entries and host manifests in the same GitHub repo, pointing to one `kb` package and its shared `about` skill.
2. Validate both package layouts and document the two installation paths. `about` performs no source reads, commands, or project writes.
3. For each host, verify registration from GitHub, installation, and explicit `about` invocation in a fresh session in the approved test project. Record the host and tested revision separately.

**Done when:** Both hosts pass the real install and invocation check. Local loading or schema validation alone does not count. This milestone does not include `init`, `ask`, or source scanning.

## 2. Source map and in-repo questions

**Depends on:** Milestone 1 and approval for a real pilot repo, module, and input scope.

1. Define one real navigation question and one real rationale question for the pilot. For C#, follow the [Roslyn adapter decision](decisions/2026-12-18-source-map-compiler.md).
2. Define the shared map schema: relative paths, symbol identities and locations, supported relationships, and source revision. Scan approved Git-tracked paths only. Report unsupported inputs without guessing symbols or relationships.
3. Wire `init` to the real scanner. Generate the map and `docs/kb/index.md`, separating generated output from reviewed pages. Reruns should remove stale generated entries without overwriting reviewed content.
4. Bundle `ask` in the same plugin. When explicitly invoked in the repo without a different KB specified, it reads the local index, follows relevant links, and cites the evidence. No hand-written `AGENTS.md` or `CLAUDE.md` setup is required.

**Done when:** The installed `init` skill builds a real map from the approved pilot. Verify a file, symbol, and supported relationship against source. In a fresh session, invoke `ask` and answer the pilot navigation question with a correct source reference. An authorized change must appear on rerun without overwriting reviewed content.

## 3. External document ingestion and remote questions

**Depends on:** Milestone 2, approved external sources, and an approved publication location and agent host.

1. **Build an ingestion entry point separate from `init`.** A maintainer places an approved file in a private inbox, registers it in a source catalog, and explicitly runs ingestion. Support local Markdown and authorized text exports first so a team can add business rules, exception tables, or policy decisions that are not in the code. Add native DOCX/PDF readers only after the parser and data handling are approved.
2. **Build extraction and drafting.** Read the registered file, extract rule candidates, and write a reviewable draft linked to the source ID, version or checksum, and exact section or page. Re-importing an unchanged source must not duplicate rules. A revised document should produce a proposed change, not overwrite reviewed pages.
3. **Review before adding to the KB.** Separate observed behavior, intended policy, and confirmed rationale. If a policy and a test disagree, retain both citations and flag the conflict rather than silently choosing one.
4. Manually publish only approved KB files, with portable links, to a location readers can access. If readers may not see the code, use a separate private location for the approved KB. Keep raw inputs out of the published copy by default.
5. Extend the same `ask` skill to open an explicit index URL with an existing authorized tool or connector. An explicit URL takes priority over any local KB. If no local KB or URL is provided, ask for the URL. Report inaccessible or insufficient evidence clearly.

**Done when:** A maintainer imports an approved document containing a rule absent from the code, reviews the resulting draft, and publishes it. From a machine without the repo checkout, a reader invokes `ask` with the index URL and gets the right answer citing the exact document section. Test that an inaccessible URL does not yield a fabricated answer and that an explicit URL overrides a different local KB. No MCP service or new storage platform is required.

Future architecture: [Business rules from source code](decisions/2026-12-17-kb-business-rule-builder.md). Keep a code-only rule acceptance test separate from the external-document test above.

## 4. Knowledge maintenance

**Depends on:** Milestone 3, including reviewed pages with versioned sources.

1. Accept a `kb-gap` report and detect changed, moved, deleted, or inaccessible sources, including external documents. Identify which generated facts and reviewed pages are affected.
2. Run manually first. Regenerate affected machine-produced output; have the curator propose a cited patch or flag a conflict for review. Skip work if nothing changed.
3. Recheck source and page revisions before applying an approved patch. Reject stale patches, preserve unrelated edits, and keep the last good published version when an update fails.
4. After the manual flow passes, use the project's existing CI or scheduler if needed. Run the same checks in automation and publish only after they pass.

**Done when:** An approved source change flags the right page, results in a reviewed correction or explicit conflict, and a fresh reader sees the approved update after republishing. Verify that a no-change run is a no-op and that a stale proposal cannot be applied.

## Release boundaries and next step

- Verify installation, generation, local and remote retrieval, and curation separately. Fixtures support focused checks, not pilot acceptance.
- Keep downstream source, documents, credentials, logs, and KB artifacts out of the public distribution repository. Use only approved inputs, destinations, tools, and models.
- Project aliases, a shared MCP service, S3 or other object storage, vector search, and scheduled curation are optional extensions. A second Git repo is not required.
- Next: run `init`, `ask` and `update` of the published version in both hosts. Before any scanning or ingestion, confirm the pilot project, module, language adapter, sources, permissions, and host.
