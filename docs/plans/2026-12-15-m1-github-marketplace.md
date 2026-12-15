# Milestone 1: GitHub Marketplace for Codex and Claude Code Implementation Plan

> **Execution:** Use Superpowers `executing-plans` after the owner approves implementation; delegate only if the owner explicitly requests it. This checklist does not grant permission to install, publish, or change settings.

**Goal:** Install `kb` from private GitHub and invoke `about` in both hosts in the approved test project.  
**Architecture:** Two host-specific catalog/manifest pairs in one repository. One shared, text-only skill. One milestone with separate host gates.  
**Spec:** [Milestone 1 design](../specs/2026-12-15-m1-github-marketplace-design.md).  
**Tech stack:** GitHub, Git, Windows PowerShell, Codex CLI, Claude Code, JSON and Markdown/YAML metadata.

## File map

| Create | Responsibility |
| --- | --- |
| `.agents/plugins/marketplace.json` | Codex catalog: name `knowledge-base`, one local source relative to the Git snapshot. |
| `.claude-plugin/marketplace.json` | Claude Code catalog: same name and plugin entry, Claude Code schema. |
| `plugins/kb/.codex-plugin/plugin.json` | Codex manifest: `kb`, `0.1.0`, explicitly reference `./skills/`. |
| `plugins/kb/.claude-plugin/plugin.json` | Claude Code manifest: `kb`, same version, default skills location. |
| `plugins/kb/skills/about/SKILL.md` | Canonical description, manual Claude invocation metadata, and no-tools instructions. |
| `plugins/kb/skills/about/agents/openai.yaml` | Codex manual-only policy: `allow_implicit_invocation: false`. |
| `README.md` | Two install paths, scope, private Git access, invocation, troubleshooting, and safe removal. |

Keep the approved test project outside the distribution checkout and never include its config or data in the distribution diff. Do not add `init`, code readers, hooks, executables, or separate copies of the skill.

## Review focus

- Both catalogs must resolve the same existing folder, independent of current directory. Matching JSON schema alone does not prove this.
- Keep the package manifest versions and plugin ID aligned. A stale catalog, old plugin cache, or a standalone skill called `about` must not satisfy acceptance.
- Prove Codex and Claude Code explicitly load the shared skill; do not depend on identical invocation syntax or an answer inferred from a plain-text prompt.
- Confirm Codex installation scope before using it. Claude Code test is local to the approved test project. Neither may inspect or transmit project content for this test.
- GitHub private auth and host account readiness are independent. Recheck both; do not make the repo public or replace the GitHub flow with a local path.

## Task 1: Readiness and safe scope

- [ ] Confirm implementation approval and execution scope. Inspect `git status --short --branch`, `git remote get-url origin`, and `git log -1 --oneline` from the distribution checkout; preserve unrelated changes.
- [ ] Reconfirm `codex --version` and `codex login status`. Record the current version and verify `codex plugin marketplace add --help` and `codex plugin add --help` before relying on the commands below.
- [ ] Preflight the authorized Git transport against the private origin with `git ls-remote` (non-interactive in the test shell). Record success/failure, not credentials. This does not prove either host can fetch.
- [ ] Confirm approved scope before writing any host configuration. For Codex, prefer an approved isolated profile if needed to avoid enablement elsewhere. Do not copy auth files to it; let the owner sign in if required. If Codex requires trusted project settings or would write globally, stop and get scope approval rather than changing trust or enabling the plugin elsewhere.
- [ ] Track Claude Code separately. If an authorized account or working CLI is missing, mark acceptance as blocked. Any host installation or repair needs separate authorization. Codex work need not wait.

## Task 2: Build and validate the shared package

- [ ] Before authoring, define and run the package checks: both catalogs parse; exact names are present; both paths resolve inside the distribution repo; both plugin manifests exist with the same version; one shared skill and Codex policy exist; no unexpected package files or path escapes. Expect failures for absent package files.
- [ ] Create both catalogs and manifests. In the Codex catalog use a `source` object with `source: local` and `path: ./plugins/kb` (local to the fetched Git snapshot), `category: Productivity`, and explicit `AVAILABLE` / `ON_INSTALL` policies. Set Claude's entry `source` to the relative string `./plugins/kb` and give the catalog its owner metadata. Do not duplicate version declarations in either catalog.
- [ ] Create the single `about` skill using `name: about`, description `Show what the Knowledge Base plugin provides.`, and Claude frontmatter `disable-model-invocation: true`. Add the Codex metadata policy under `agents/openai.yaml`. Instruct the skill to say `Knowledge Base (kb)` and that this build does not generate a knowledge base. It must not read project files or use tools.
- [ ] Parse manifests using PowerShell `ConvertFrom-Json` and run the exact package consistency checks. Confirm the skill's YAML, intended response, and file allowlist. Confirm the package files are tracked or visible to Git with `git ls-files --cached --others --exclude-standard -- plugins/kb`.
- [ ] When the Claude Code CLI is available, run `claude plugin validate .` and `claude plugin validate ./plugins/kb`. If it is unavailable, record the native check as pending; PowerShell validation does not replace it. Any local client smoke test must be labeled local only.

## Task 3: Document and push the private GitHub candidate

- [ ] Write the README for the two-step GitHub install on both hosts and their different selectors. Explain no account credentials or customer data should be shared. Document expected config scope, manual skill invocation, conflict handling and targeted removal. Do not promise unchanged Codex user config or guess its displayed skill selector.
- [ ] Review the full candidate diff for allowed files, package identity, absence of secrets, source reads, and unexpected artifacts. Run `git diff --check`; after separately authorized staging, run `git diff --cached --check` and inspect staged paths.
- [ ] Obtain explicit approval for commit and push to a named ref on the existing private repo. Suggested message: `feat(plugin): package kb for Codex and Claude Code`. Do not change repository settings or create tags/releases.
- [ ] Verify the intended GitHub branch/ref and SHA with `git ls-remote --exit-code origin refs/heads/<approved-branch>`. Record the candidate SHA. Use a fresh or verified catalog for that ref; if it advances during tests, identify the actual revision before accepting either result.

## Task 4: Codex CLI acceptance in the approved test project

- [ ] Record project status and approved Codex profile/settings scope without inspecting project source. Check installed and available catalog entries; avoid an existing plugin or local skill masking the result. Do not remove or modify unrelated entries.
- [ ] Set `$MarketplaceSource` to the authorized GitHub `owner/repo` or Git URL. Register the approved ref and install. Replace `<approved-branch>` with the authorized branch and record exit codes and effective scope. Stop for approval if a wider scope is required.

```powershell
codex plugin marketplace add $MarketplaceSource --ref '<approved-branch>'
codex plugin marketplace list
codex plugin add kb@knowledge-base
codex plugin list
```

- [ ] Start a fresh Codex CLI session in the approved test project, without a local plugin override or development marketplace. Select the installed `about` through Codex's explicit skill picker, verify its association with plugin `kb`, then invoke it. Record actual selector and outcome; a matching answer without evidence of skill selection is a failure. Do not direct Codex to explore the repo.
- [ ] Recheck test project Git status and agreed config boundaries. Expect no source or KB changes. Retain the verified installation only if authorized and record where to launch it. If this passes while Claude Code is pending, report **Codex passed; Claude Code pending; M1 open**.

## Task 5: Claude Code acceptance in the approved test project

- [ ] Once an authorized account and functioning CLI are available, record `claude --version` and run any pending native package validation from Task 2. Check for existing catalog or plugin conflicts and missing access before changing anything.
- [ ] For Claude Code, set `$MarketplaceSource` to the same authorized GitHub source, appending `#<approved-branch>` for a non-default candidate ref. Register it and install in the test project's local scope.

```powershell
claude plugin marketplace add $MarketplaceSource
claude plugin install kb@knowledge-base --scope local
```

- [ ] In a fresh session in the approved test project without `--plugin-dir`, confirm plugin `kb@knowledge-base` and its component `about` in `/plugin`. Invoke `/kb:about` and verify the agreed response and no observed project reads/writes by the skill.
- [ ] Confirm only approved local config changed. Retain the verified installation only if authorized. Do not remove pre-existing registrations or caches.

## Task 6: Record the result and close only after both pass

- [ ] Record the candidate SHA, host version, install source, profile/scope, selector, observed invocation, and allowed project changes for each host. Redact credentials, project data, and full transcripts.
- [ ] Apply the [spec acceptance matrix](../specs/2026-12-15-m1-github-marketplace-design.md#acceptance-matrix): P = package consistency and validation, C = Codex GitHub install and invocation, A = Claude Code GitHub install and invocation. A failure or unavailable host stays open; a manifest check does not replace a host run.
- [ ] If a fix changes the shared package after one host passed, retest that affected host on the new candidate before closing. No scanner or `init` work is included here.

## Execution record

Record each host's status and sanitized evidence in the task record. Keep the selected test project, local paths, account state, and personal handoff notes outside the shared repository. Record the tested revision and close the milestone only after both hosts pass.
