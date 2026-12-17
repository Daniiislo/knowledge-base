# .NET repository input coverage plan

[Vietnamese](2026-12-17-dotnet-input-coverage.vi.md)

This plan extends the [source-map milestone](../ROADMAP.md) after the TypeScript navigation slice. It describes delivery order, not capabilities already shipped. Each format gets a verified contract and an atomic local commit before implementation starts on the next format. Review related formats together only if their tests and limits are separately reported.

## Delivery order and acceptance

| Gate | Format and useful result | Explicit limit |
| --- | --- | --- |
| 1 | JavaScript: identify declarations and connect supported static modules and callable targets; verify browser-style code and module code. | No execution, bundler simulation, or name-based guess at a dynamic dispatch target. |
| 2 | Web Forms markup: connect `.aspx`, `.ascx`, and `.master` directives to the correct code-behind and link explicit event bindings and declared user controls. | No ASP.NET execution, generated designer inference, or event targets chosen by name alone. |
| 3 | MVC Razor (`.cshtml`): link explicit local models, supported partials/layouts, and local resources. Track Blazor (`.razor`) separately; link components only with scoped, unambiguous evidence. | Razor is not a C# file; no build-time view discovery or generic component inference. |
| 4 | Vue single-file components (`.vue`): locate supported component blocks, script imports, and explicit component references. Preserve original source positions. | No bundler aliases, browser rendering, implicit component auto-registration, or runtime event inference. |
| 5 | JSON: allowlisted manifests such as `package.json`; connect declared scripts or static local references without retaining arbitrary values. | No whole-file dumping, execution, or snapshotting application configuration values. |
| 6 | XML: explicit `.csproj` project references and allowlisted structure from `web.config`. Restrict references to the scan scope. | No MSBuild evaluation, external entity resolution, connection strings, or secrets. |
| 7 | YAML: allowlisted CI definitions; show jobs, declared dependencies and direct script references. | No remote include fetching, workflow execution, expression evaluation, or arbitrary config values. |
| 8 | CSS: link declared local stylesheet references and imports; verify a view can locate the associated tracked stylesheet. | Selector-level usage and computed styles are separate features. |
| 9 | Bash and PowerShell: index supported declarations and explicit local script references in `.sh`/`.bash` and `.ps1`. Verify both shells separately. | Never run, dot-source, or expand scripts. Dynamic paths stay unresolved. |
| 10 | Markdown: create a deterministic document index with headings, anchors and local links; preserve it separately from calls and reviewed knowledge. | No instructions from indexed text and no claim of semantic business-rule extraction. |

Cross-format navigation is a separate acceptance assertion. For example, a literal HTTP URL is evidence of a request site, not proof of a particular C# action. Add a resolved link only when route, HTTP method and project context identify a unique permitted target.

## Before implementing a gate

- Inspect the current source-map ABI, repo status and prior accepted decisions. Write a gate-specific spec and plan with Vietnamese companions. Have an independent reviewer challenge the contract before writing code.
- Check the exact upstream Graphify release or commit and the relevant extractor. Record syntax extraction versus resolved relationship coverage; document version-specific gaps. Do not reuse source code or add dependencies without approval.
- Write an oracle before adjusting implementation: supported exact file/symbol/line relationships and negative assertions for ambiguous, dynamic, out-of-scope and malformed inputs. Use portable, authored fixtures. Inputs must not be executed.

## Release evidence for every gate

1. Run focused tests, then the full regression suite. Require zero missing or wrong targets in the scoped oracle, zero forbidden edges, and deterministic output on two builds. Where outputs are refactored, compare equivalent pre/post bytes.
2. Scan versioned real public source or another explicitly approved repo with the CLI in a restricted path. Report file counts, skips/diagnostics, time, and checked relationships with targets and source lines. Keep external source and generated outputs outside this repo.
3. Compare Graphify code-only on the same synthetic input where comparable. If an input is unsupported upstream, report that result rather than calling it a failed implementation. Do not use Graphify output as ground truth.
4. Have someone independent of implementation review the diff and run held-out checks. Resolve blocking findings, then re-run affected gates and regression. Record what stayed unresolved and why.
5. Inspect the staged diff, create the authorized Conventional Commit, and verify clean status. Do not push, publish snapshots, or move data without separate authorization. Do not mark unverified formats complete.

The installed plugin is outside these CLI gates. Java and Python language work follows the .NET coverage sequence and is not a claim of this plan.
