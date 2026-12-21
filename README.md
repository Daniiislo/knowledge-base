# Knowledge Base

**Give AI coding agents a map of your code and the reasons behind it.**

When a task touches an unfamiliar feature, an agent needs to know where the behavior lives, why it exists, and how to verify it. Those answers are often split across source code, tests, and project documents. Knowledge Base is designed to bring them together in a shared reference that agents can use across sessions, with links back to the evidence.

[Get started](#installation) · [Product design](docs/PRODUCT_DESIGN.md) · [Roadmap](docs/ROADMAP.md)

## How it works

| Component | What it gives your agent |
| --- | --- |
| **Code Intelligence** | A source map that points to the relevant files and symbols and shows how they connect. |
| **Knowledge Ingestion & Synthesis** | Reviewed explanations of business rules and technical decisions, backed by approved documents, tests, and code. |
| **Knowledge Factory** | Proposed updates when the underlying sources change, so maintainers can review them before they become shared knowledge. |

## Install the Windows preview

**Requirements:** Windows x64, Git for Windows, 64-bit Python 3.14, and a signed-in Codex session.

From the project where you will use Knowledge Base:

```powershell
codex plugin marketplace add Daniiislo/knowledge-base --ref release/v0.2.0
codex plugin add kb@knowledge-base
```

Use the packaged release branch above, not the source branch. If an older
marketplace entry with the same name points to another ref, remove that
marketplace entry before adding this one.

Start a new session, type `$` to open the skill picker, and choose `kb:setup`.
Specify the Git-tracked folders to scan. If tools are missing, review the
package list and approve only the packages you want installed. Setup then
creates `kb-source-map.json` in the project root. It reuses verified cached
packages on later runs and never overwrites an existing map.

Roslyn, Node and TypeScript are separate [release assets](https://github.com/Daniiislo/knowledge-base/releases/tag/v0.2.0). The plugin never downloads them without approval. This preview does not create business-knowledge pages.

To remove the plugin or switch marketplace refs:

```powershell
codex plugin remove kb@knowledge-base
codex plugin marketplace remove knowledge-base
```

See the [runtime setup design](docs/specs/2026-12-21-runtime-setup.md) for
approval and cache behavior. Claude Code manifests are included; host
invocation in Claude Code was not verified for this preview.

## Contributing

See the [contribution guide](CONTRIBUTING.md) and the [source map build flow](docs/decisions/2026-12-18-source-map-layout.md#end-to-end-build-flow).
