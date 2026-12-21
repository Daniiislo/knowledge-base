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

## Installation

**v0.1.0 preview:** Install the `kb` plugin and run `about` to verify setup. The knowledge-building workflow is on the [roadmap](docs/ROADMAP.md).

**Prerequisites:** A signed-in Codex CLI or Claude Code session and Git access to the private repository. Run the commands from the target project once the package is available on the default branch.

### Codex CLI

Codex installs the plugin in the active configuration. Use a dedicated configuration if the plugin must be limited to one project.

```powershell
codex plugin marketplace add Daniiislo/knowledge-base
codex plugin add kb@knowledge-base
```

Start a new Codex session, type `$` to open the skill picker, and select `about` from `kb`.

### Claude Code

```powershell
claude plugin marketplace add Daniiislo/knowledge-base
claude plugin install kb@knowledge-base --scope local
```

Start a new Claude Code session and run `/kb:about`. The plugin is enabled for the current project; the marketplace is registered in user settings.

**Expected result:** The skill identifies **Knowledge Base (kb)** and confirms that this build does not generate a knowledge base.

## Uninstallation

Run the matching command from the same project and configuration used for installation.

```powershell
codex plugin remove kb@knowledge-base
claude plugin uninstall kb@knowledge-base --scope local
```

## Contributing

See the [contribution guide](CONTRIBUTING.md) and the [source map build flow](docs/decisions/2026-12-18-source-map-layout.md#end-to-end-build-flow).
