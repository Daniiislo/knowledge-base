# Milestone 1: GitHub Marketplace for Codex and Claude Code

**Status:** Direction agreed; implementation not authorized.  
**Baseline:** [Product Spec](../PRODUCT_DESIGN.md) · [Roadmap](../ROADMAP.md) · [Implementation plan](../plans/2026-12-15-m1-github-marketplace.md)

## Outcome

A maintainer can register `knowledge-base` from private GitHub, install `kb`, and explicitly invoke the installed `about` skill in both supported hosts from the approved test project. Codex CLI is tested first. Claude Code is tested later, once a working CLI and authorized account are available. There is one milestone and two independent host results.

## Approach and package contract

One private distribution repo, `<github-owner>/knowledge-base`, carries both catalog formats. Each host gets its native package metadata; one shared `SKILL.md` defines behavior. This avoids duplicate skills, a second distribution repo, and the need for a generic wrapper. Loading the plugin from disk is useful for development but bypasses the GitHub path, so it is not acceptance evidence.

| Contract | Codex CLI | Claude Code |
| --- | --- | --- |
| Catalog file (name `knowledge-base`) | `.agents/plugins/marketplace.json` | `.claude-plugin/marketplace.json` |
| Plugin ID and installer selector | `kb@knowledge-base` | `kb@knowledge-base` |
| Manifest (initial version `0.1.0`) | `plugins/kb/.codex-plugin/plugin.json` | `plugins/kb/.claude-plugin/plugin.json` |
| Catalog package path | `./plugins/kb` | `./plugins/kb` |
| Explicit invocation | Use the installed skill surfaced by Codex's skill picker; record its actual selector | `/kb:about` |

The shared file is `plugins/kb/skills/about/SKILL.md`. It identifies **Knowledge Base (kb)** and states that this build does not generate a knowledge base. It must not read project files, run a command, write files, invoke another tool, or transfer project content. Request explicit invocation only: use Claude's `disable-model-invocation` in frontmatter and Codex's policy in `skills/about/agents/openai.yaml`. Validate that both hosts read the shared file; a similar model answer is not proof.

## Target and permissions

- Use a separate, approved test project for installation and explicit invocation only. Prefer the same test project for both hosts. Do not scan or modify its source, or use it as a milestone 2 pilot without separate approval.
- Retain a verified installation only if authorized. Use project-local scope on Claude Code. For Codex, do not assume the CLI installer is project-scoped: confirm settings scope before installing. If the command would enable the plugin outside the approved test project, propose an isolated Codex profile or get separate approval for the wider scope. Do not silently change shared/tracked project configuration, grant workspace trust, or weaken existing policies. If the session would send project content beyond the agreed scope, stop before invoking.
- Use Git credentials already authorized for the private feed. Do not store or echo credentials. Keep GitHub visibility and settings unchanged. Account setup, plugin installation, and commit/push remain separate execution gates under the [working agreement](../../AGENTS.md).

## Acceptance matrix

| Gate | Pass evidence |
| --- | --- |
| P: packaging | Both catalogs resolve exactly one entry, `kb`, to `./plugins/kb`. Validate both manifests, matching version and names, shared skill and manual invocation settings, and allowed file inventory. No source scanning or tools. |
| C: Codex end to end | An authorized GitHub-backed catalog registration and install succeed. A fresh the approved test project Codex CLI session explicitly selects the installed `about` skill and returns the agreed text. Record version, revision, actual selector, and retained install scope. |
| A: Claude Code end to end | After the account and CLI are ready, separately register the GitHub marketplace, install locally for the approved test project, and invoke `/kb:about` in a fresh session. Record version, revision, actual result, and retained install scope. |

M1 is complete only when P, C, and A pass. Report each host individually as **not run**, **blocked**, **failed**, or **passed**. If Codex passes first while Claude Code is unavailable, report that exact state, not “compatible with both”. If the package changes after a host passed, repeat the affected host check on the candidate revision before claiming parity.

## Out of scope

No `init`, file inventory, scanner, source map, ingest, curator, hooks, MCP servers, scripts in the plugin, additional dependencies, registries beyond the private marketplace, GitHub visibility changes, releases, or CI. No default test access to customer data or unrelated projects.

## Official references

- OpenAI: [Package your plugin and define marketplaces](https://developers.openai.com/plugins/build/plugins) and [Build skills](https://learn.chatgpt.com/docs/build-skills).
- Anthropic: [Create a marketplace](https://code.claude.com/docs/en/plugins/create-marketplace), [Create a plugin](https://code.claude.com/docs/en/plugins/create), and [Install and manage plugins](https://code.claude.com/docs/en/plugins/install).
