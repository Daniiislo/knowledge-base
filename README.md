# Knowledge Base

**Give AI coding agents a map of your code and the reasons behind it.**

When a task touches an unfamiliar feature, an agent needs to know where the behavior lives, why it exists, and how to verify it. Those answers are often split across source code, tests, and project documents. Knowledge Base is designed to bring them together in a shared reference that agents can use across sessions, with links back to the evidence.

[Get started](#install-the-windows-preview) · [User guide](docs/GUIDE.md) · [Product design](docs/PRODUCT_DESIGN.md) · [Roadmap](docs/ROADMAP.md)

For design and planning, start with the [canonical product architecture](docs/PRODUCT_DESIGN.md#architecture-authority-and-reading-order). It connects source maps, knowledge built from code and documents, cited answers, and reviewed maintenance; a component preview does not establish the complete KB outcome.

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
codex plugin marketplace add Daniiislo/knowledge-base
codex plugin add kb@knowledge-base
```

The default marketplace installs the packaged preview. If you previously
added a marketplace with an explicit branch, remove the old entry using the
commands below, then install again.

Start a new session, type `$` to open the skill picker, and choose `kb:setup`.
Specify the Git-tracked folders to scan. If tools are missing, review the
package list and approve only the packages you want installed. Setup then
creates `docs/kb/source-map.json` in the project (`kb-source-map.json` in the
project root with v0.2.0). It reuses verified cached
packages on later runs and replaces an existing map only when you ask for it.

For C#, the unreleased version of setup also finds target frameworks, project
links and package references. You choose the project and folders and approve one
plan. You never look for a DLL or write a package list. References that setup
cannot supply are listed, and the map stays partial for those projects. The
published v0.2.0 helper does not support this yet. People who only read a
knowledge base need none of these tools.

Roslyn, Node and TypeScript are separate [release assets](https://github.com/Daniiislo/knowledge-base/releases/tag/v0.2.0). The plugin never downloads them without approval. This preview does not create business-knowledge pages.

To remove the plugin or switch marketplace refs:

```powershell
codex plugin remove kb@knowledge-base
codex plugin marketplace remove knowledge-base
```

See the [runtime setup design](docs/specs/2026-12-21-runtime-setup.md) for
approval and cache behavior. Claude Code manifests are included; host
invocation in Claude Code was not verified for this preview.

## Commands

| Command | Use it to |
| --- | --- |
| `kb:setup`, `kb:init` | create the source map of a project |
| `kb:trace` | find a function or route, see who calls it and follow what it reaches |
| `kb:link` | join the maps of a user interface and its servers |
| `kb:view` | draw a map as one private page |
| `kb:build-knowledge`, `kb:ask`, `kb:curate` | build, read and maintain reviewed knowledge |

The published preview contains `kb:setup`, `kb:init` and `kb:about`. The others
come with the next release; until then, use them from a clone. The
[user guide](docs/GUIDE.md) explains each command, how to map Go projects and
how to work on macOS and Linux.

In four private repositories, the map had at least 99.9 percent of the calls of
each Go server and at least 99.5 percent of those of each TypeScript interface,
and one wrong call in total. A scan takes 2 to 10 seconds. See the
[measurement](docs/reports/2026-12-28-source-map-measurement.md).

## Try the unreleased knowledge workflow

The repository contains a candidate for building and reading reviewed knowledge.
It is not part of the published v0.2.0 preview and is not accepted yet. In the
latest test, all 14 answers from the KB were correct, but the token reduction
missed its goal. See the
[acceptance report](docs/reports/2026-12-27-whole-repository-kb.md) for
the measurements and limits, and the [plan](docs/plans/2026-12-27-whole-repository-kb.md)
for the remaining work. To try the local candidate, stage
a plugin with `tools/stage_init_preview.py`; this does not install a released product.

| Skill | What it does |
| --- | --- |
| `build-knowledge` | Lists the capabilities of a repository and builds a reviewed page for each one in a run that can be interrupted, or adds one capability or document. |
| `ask` | Answers from a reviewed local snapshot, with citations, gaps, and freshness. |
| `curate` | Finds claims whose evidence changed and applies a correction after review. |

To add a document, give `build-knowledge` one approved Markdown or text file and
a capability. The [intake guide](plugins/kb/skills/build-knowledge/references/intake.md)
shows the folder layout and a complete synthetic example. The original file stays
where it is.

Source maps, catalogs, extracts, and drafts are generated and stay private. Only
approved claims are exported to `docs/kb/snapshots/<id>/`, and rebuilding a map
never changes them. Reading a knowledge base from a remote URL depends on the
host's own tools and has not been verified.

## Contributing

See the [contribution guide](CONTRIBUTING.md) and the [source map build flow](docs/decisions/2026-12-18-source-map-layout.md#end-to-end-build-flow).
