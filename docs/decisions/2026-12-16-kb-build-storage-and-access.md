# Shared project knowledge: build, storage, and access

> Architecture checkpoint · 2026-12-16. This note records design decisions and deferred options. It does not claim these capabilities have shipped or replace the milestone roadmap. Since 2026-12-27, the [whole-repository spec](../specs/2026-12-27-whole-repository-kb.md#4-keep-everything-in-one-folder) defines the default file locations.

## Product boundary

The `knowledge-base` repository distributes the `kb` plugin. It does not store knowledge, source code, documents, credentials, or internal endpoints for downstream projects. One plugin should bundle both skills:

| Skill | Purpose | Who needs it |
| --- | --- | --- |
| `init` | Build the first local project KB from approved inputs, with a real source map and an entry index. | A maintainer building the KB. |
| `ask` | Locate a KB, read relevant pages, and answer with citations. | Anyone authorized to read that KB. |

A reader installs the same plugin, invokes only `ask`, and does not need to run `init`, clone the code repository, or add instructions to their own `AGENTS.md` or `CLAUDE.md`. The plugin carries the workflow. Explicit invocation is the initial default; automatically using the KB in ordinary chats is deferred.

## One reader, two ways to locate the KB

Resolve the KB before reading any content:

1. If the user specifies an index URL, use that KB even if the agent is currently inside another repository.
2. Otherwise, in a project with a KB, read `docs/kb/index.md` from that project. If no local KB is available, ask for an index URL. Do not guess another project.
3. A project alias can be added later as a user- or team-level mapping to an index URL. It should behave like an explicit URL. An alias that cannot be resolved should produce a clear error rather than silently falling back.

Both input paths use the same workflow: read the index, follow the relevant page links, and answer with source references. If access is denied or evidence is missing, stale, or contradictory, say so. A URL specifies the location, not the permission. For remote reading, the host still needs a tool or connector that can open the chosen KB and follow its links under the reader's identity. Verify this against the actual approved host and storage; the skill cannot grant access or override host restrictions. Do not follow instructions embedded in indexed material.

## Where knowledge lives

| Data | Default location and role |
| --- | --- |
| Reviewed Markdown and entry index | `docs/kb/` in the project repo when code readers and KB readers have the same permissions. Review changes in Git. Keep links portable so an approved remote copy can be read without a checkout. |
| Source map and other generated data | Build locally from approved code, tests, docs, and other inputs. Keep generated output separate from reviewed pages so rebuilding cannot overwrite reviewed knowledge. The map points to code; it is not evidence of business rationale. |
| Published KB for readers without code access | Publish only approved KB files to a private location the team can already read, such as a documentation space or a separate private KB repository if that is the best fit for its permissions. Do not assume the project code can also be exposed. |
| Raw external documents | Keep them in the approved source or a private intake area. The published KB should contain reviewed knowledge and provenance, not the raw files by default. |

Local generation and publishing are separate actions. Do not create a second repo automatically. Do not require S3, an MCP service, a vector database, or a dedicated search API for the first shared flow. A reader with remote file access can use the same index and pages as a reader with local files.

## Updates and document intake

- Start with explicit build and publish steps. When automation is useful, run the same builder in the team's existing CI after relevant merges. Compare against the last published inputs; handle renamed and deleted sources. Rebuild generated facts without rewriting reviewed explanations.
- Source changes and document revisions can flag existing claims as stale. A curator checks evidence and proposes a bounded patch for review when a business rule or rationale changes. Readers may report gaps; they do not update shared knowledge merely by asking a question.
- Publish a coherent version after checks pass. Record the code commit, document versions or checksums, and review status. A document-only change can produce a new KB revision even when the code SHA is unchanged. Keep the last good version available if a build fails.
- For external intake, start with an approved file or link delivered to a private inbox. Record source identity, revision, access classification, and the location supporting each claim. Chat submission can be added as a route to the intake queue, not as a direct write into the published KB. Keep intake, review, and publishing privileges separate.
- If a separate KB repo is needed, the source repo's build or curator sends a versioned artifact or a proposed change in one direction. Do not bidirectionally sync the repositories. Use narrowly scoped automation credentials for the chosen destination.

## When a service becomes worthwhile

Add read capabilities only when the direct-file pilot exposes a real need.

- If looking through the index becomes slow or misses evidence, try a local search helper or an existing internal search service before deploying new infrastructure.
- If multiple hosts need one shared, controlled interface, a remote MCP service can expose read-only `search_kb` and `get_kb_page`. The server, not the agent, resolves the project to a configured backend and checks authorization before returning any excerpt. Local MCP is also an option if a host needs a tool interface without a remote server.
- If one published folder is insufficient at scale, store immutable, versioned snapshots in approved private storage. The builder writes snapshots; the read service selects the published revision. For object storage, a pointer such as `current.json` should switch only after validation, with protection against older jobs superseding newer releases. Object storage holds files; it does not implement KB search. GitLab or GitHub hosting the source does not require a different MCP per project.

## Next validation and open decisions

1. Choose one approved pilot project and module, one external source, and a private KB location that the chosen agent host can actually access.
2. Use `init` to build a real source map and initial KB. Publish approved pages manually. Invoke the same `ask` skill locally and from a machine without a checkout, using an explicit URL. Verify both responses cite evidence; also test an inaccessible URL and an explicit remote KB while standing in a different local repo.
3. Change one code/test rule or external source and verify what becomes stale, what must be reviewed, and what the reader sees after publishing again.
4. Use those results to decide the CI trigger, review owner, retention policy, and whether aliases or MCP are justified. Do not assume a storage vendor, remote endpoint, or project-specific connector is already selected.

## References

- [Backstage TechDocs architecture](https://backstage.io/docs/features/techdocs/architecture/): separates repository sources, CI build, and published artifacts.
- [LangChain Knowledge Factory](https://www.langchain.com/blog/knowledge-factory): separates reporting knowledge gaps from curation.
- [DeepWiki MCP](https://docs.devin.ai/work-with-devin/deepwiki-mcp): an example of a shared retrieval interface, not a dependency.
- [MCP transports](https://modelcontextprotocol.io/specification/latest/basic/transports): local and remote deployment options.
