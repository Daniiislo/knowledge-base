# Source map adapter review and resolution reporting proposal

[Vietnamese companion](2026-12-27-source-map-adapter-review.vi.md).

Status: review completed; implementation scope proposed, awaiting owner approval. Baseline: `feat/whole-repo-kb`, commit `6451f0bbf2ffc015265b32f833b57b34d52b7570`. No product code or existing graph was changed.

## Product boundary

Follow [product architecture](../PRODUCT_DESIGN.md), [adapter layout](../decisions/2026-12-18-source-map-layout.md), [compiler boundary](../decisions/2026-12-18-source-map-compiler.md), [project-aware acceptance](../decisions/2026-12-21-project-aware-source-map-acceptance.md) and [roadmap](../ROADMAP.md). The end-user capability is finding relevant implementation and understanding where navigation evidence is incomplete. The builder must still read code, tests and documents to establish business knowledge. Better reporting alone establishes neither better resolution nor better KB answers.

The review covers every registered format and compiler profile in `tools/source_map/adapters/catalog.py`. Python and Java have no registered adapter; they must remain unsupported rather than inherit claims about the implemented adapters.

## Findings

1. **High: the current unresolved total combines different meanings.** `__main__._query`, `navigation.walk`, `view.create_view` and `build/evidence.prepare_evidence` consume the binary `resolution` flag. A library call, missing context, unsupported dynamic operation and missing declaration index can all appear as an unresolved call or navigation gap. None of these totals measures accuracy or internal-call recall.
2. **High: existing helper output cannot recover distinctions it never recorded.** C# `ResolveTarget` combines metadata and implicit symbols as `external_or_implicit_target`. The JS/TS compiler emits only `compiler_diagnostic` or `no_scoped_compiler_target` for unsuccessful calls. Go `external_target` can mean a real standard-library function or an unverified member of an empty stand-in package. A statistics-only change cannot truthfully split these cases.
3. **Medium: reference coverage is separate from call coverage.** Imports, templates, script sources, document links and CI dependencies live in adapter-specific node arrays, not `call_sites`. Reporting zero unresolved calls says nothing about those references. Unsupported/skipped files and diagnostics also need separate totals.
4. **Medium: denominators and analysis modes differ.** Go intentionally omits built-ins and type conversions. JS/TS compiler traversal omits expressions without a recognized call name. Vue primarily resolves SFC/component links. Plain JS/TS may use lexical rules or the explicit compiler profile. These outputs cannot support a fair cross-language ranking by one percentage.

## Adapter recommendations

These are recommendations, not authorization to implement all compiler changes.

| Adapter / format | Observed boundary | Proposed improvement and verification |
| --- | --- | --- |
| C# / Roslyn | Project-scoped compilation; metadata and implicit targets combined; unavailable references remain partial. | Split proven metadata targets, implicit members, dynamic/delegate calls, missing declaration indexing and generic unknown binding. Attach a missing-context cause only when diagnostics support it. Fix an indexing defect only after a focused constructor/record fixture reproduces it. Compare the same cross-project, overload, implicit, delegate and external cases before/after. |
| JS/TS lexical | Scoped bindings, mutation guards and relative imports; non-relative imports return `external_or_unconfigured_module`. | Preserve this bounded mode. Distinguish configured aliases from verified packages using approved literal project metadata, rather than guessing from spelling. Test shadowing, reassignment, barrels and duplicate candidates. Report its backend separately from compiler analysis. |
| JS/TS/JSX/TSX compiler | One virtual program with fixed compiler options; no target tsconfig or package discovery; `.d.ts` targets already carry `declaration_only`. | First distinguish standard-library signatures, approved declaration-only targets, dynamic/any calls, diagnostics and unsupported declaration indexing. Later add reviewed per-project tsconfig/alias/reference inputs with an in-memory host restricted to approved files. Retain declaration-only evidence; do not promote it to implementation. |
| Vue | Bounded SFC/template analysis and Vue 2 local registration; compiler SFC support does not provide a complete JS/TS project call graph. | Report script calls, component references and imports separately. Add literal aliases or version-specific registration forms only with paired positive/negative fixtures. Computed components and global registration stay unknown unless approved configuration proves a target. |
| Go / go-types | Standard library and approved local modules; other packages are empty stand-ins; interface calls target the interface; `implements` is separate. | Distinguish proven external symbols from missing dependency members and missing local scope. Preserve module/test/platform boundaries and expose incomplete-context diagnostics. Consider approved local dependency metadata only after evidence shows a lost internal path; do not start downloading packages. Test interfaces, function variables, generics, nested modules and missing imports. |
| Blazor | Components bind through approved markup, namespaces, imports and minimal project metadata. | Expose missing project/namespace, ambiguous component and dynamic markup separately. Reuse approved project context where sufficient; never infer event-handler execution from a component link. Test same-name components in different applications and conditional namespace metadata. |
| Razor `.cshtml` | Literal views, layouts/assets and model links in one application; C# facts verify eligible model identities. | Classify unavailable view/model context separately from dynamic expressions and missing scoped files. Extend literal `_ViewImports`/project support only against fixtures; do not claim compiled Razor execution. |
| Web Forms | Exact code-behind, control registration and bounded handler-shape checks. | Separate unavailable code-behind, ambiguous registrations and unsupported handler signatures. Keep delegate-shape checks distinct from full compiler compatibility. Test same-name handlers and multiple applications. |
| Bash | Function declarations and bounded literal `source` links; no general command/function call resolver. | Report `source`-reference coverage, not function-call coverage. Preserve anchoring assumptions; dynamic paths, CWD-dependent paths and substitutions stay explicit. General shell call analysis is separate scope. |
| PowerShell | Function declarations and literal script-root dot-source links. | Report dot-source coverage and distinguish dynamic paths, missing scope and unsupported invocation. Never import a module or execute a script to resolve it. |
| CSS | Literal local imports with conditional evidence. | Separate external URLs, dynamic/unsupported syntax and missing local imports. This is asset-reference coverage, not call resolution. |
| Markdown | Literal local file/heading links with verified anchors. | Separate external URLs, missing scoped files and unverified headings. Preserve document knowledge as a first-class builder input; link resolution does not establish document semantics. |
| MSBuild / Web.config | Literal project metadata/references; no evaluated build graph; Web.config is structural. | Separate conditional/property-dependent references from missing files. Reuse approved context without evaluating targets. Do not report structural extraction as resolved execution behavior. |
| package.json | Exact package-local script references and bounded Node entry paths. | Separate undeclared scripts, missing files, package-scope boundaries and unsupported shell command forms. Workspace expansion needs reviewed metadata and its own fixtures. |
| GitHub / GitLab CI | Exact registered workflow paths, same-workflow job links and bounded script paths. | Separate external actions/includes, expressions, unknown working directories and missing local jobs/files. Never fetch or execute an action to resolve a reference. |

## Proposed statistics change: first implementation batch

**Recommended:** correct reporting first, then improve helper evidence in separate verified slices. The alternative is a broad compiler/context rewrite, which changes more contracts and needs dependency decisions before its effect can be measured.

- Keep graph `resolution`, original `reason`, call edges and node identities unchanged. Compute an additive, versioned `resolution_summary` from existing facts. Old graphs remain readable without regeneration.
- Put aggregation in a language-neutral helper. Adapter-owned classifiers interpret their own reason vocabulary; the catalog registers them. Unrecognized or missing reasons remain `unknown`, never silently omitted or guessed from function names.
- Partition emitted call sites into `resolved_source`, `resolved_declaration_only`, and `unresolved`. Partition unresolved records into `external_known`, `external_reference_unverified`, `external_or_implicit_legacy`, `outside_scope`, `dynamic`, `ambiguous`, `analysis_error`, `missing_context`, `adapter_limit`, and `unknown`. `analysis_error` means a diagnostic blocked binding; it does not establish that the inspected source is broken rather than its analysis context being incomplete.
- **Evidence rules:** historical C# `external_or_implicit_target` stays combined; historical Go `external_target` stays externally referenced but symbol-unverified; JS/TS `no_scoped_compiler_target` and C# `no_compiler_target` stay unknown. Do not infer missing dependency from an unresolved binding alone. Future helpers may supply stronger evidence.
- Group counts by language, call kind and original reason. Record analysis backend only when provenance proves it; otherwise show `unknown`. Do not infer the backend solely from the extension.
- Report reference families independently: `module_references`, `vue_imports`, `vue_components`, `component_references`, `markup_references`, `source_references`, `dot_source_references`, `stylesheet_imports`, `document_links`, `project_references`, `script_references` and `ci_references`. Each gets its own total/resolved/unresolved/reason counts. Do not add these records to the call denominator or count edges as extra call sites.
- Expose the same summary through exact query, bounded walk and the code-map page in English/Vietnamese. Query totals are corpus-wide; walk totals describe visited callers/files; the view respects exclusions. Preserve existing unresolved details and legacy counts. Builder gaps keep their original evidence and reasons; avoid changing claim eligibility in this batch.
- With no observed calls, show a zero count and no percentage. If a legacy graph has no call/reference inventory, show availability as unknown. Always label the ratio as **source-target binding among emitted call sites**, never accuracy, recall or runtime completeness.

## Contracts, checks and delivery boundary

Input: an existing authorized graph, optionally with scoped caller/file selection. Output: deterministic summary counters and display data, with schema version and availability. No source reads, package downloads or source execution are needed for summarization.

Acceptance for the proposed batch:

1. Every emitted call site contributes once; resolved partitions plus all unresolved partitions equal the observed total. Every family and per-language grouping reconciles independently.
2. Mixed-reason legacy records remain visibly mixed/unknown. New reason codes have explicit safe fallback. Declaration-only targets remain separate from implementation.
3. Fixtures cover known libraries, unknown dependency members, implicit constructors, interface/delegate/dynamic calls, overloaded names, syntax errors, missing scope, omitted inventories and same-line calls.
4. Existing target identities, edge sets, facts and ordering do not change. A new build may change only the expected tool-identity provenance digest; unchanged inputs under the same new version remain byte-repeatable. CLI and viewer summaries agree for the same scope; UI exclusions and bounded-walk scope are checked.
5. One independent tester checks this coherent batch, followed by controller review. Run focused adapter/CLI/navigation/view/packaging checks. A passing fixture does not establish installed-host, real-project resolution or KB acceptance.
6. Any later resolver change requires frozen source-selected cases with correct/wrong/unresolved results. Performance or KB-saving claims additionally require worker duration, worker tokens and controller wake-ups before/after; no such improvement is claimed here.

Graphify architecture reference: the accepted compiler decision records v0.9.130, commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`, extraction/assembly separation; the Go spec records v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`, `graphify/extractors/go.py`, `graphify/go_dispatch.py`, and `graphify/extractors/resolution.py`. This review checked those repository decisions, not a fresh upstream checkout or runtime parity. Inspect relevant upstream behavior before implementing a resolver change; do not copy code.

## Checkpoint

- Reviewed the named branch HEAD, adapter catalog, helper/resolver paths, statistics consumers and accepted boundaries. The existing eShop artifact provides diagnostic counts, not a new adapter benchmark.
- One independent tester checked the review against the registered adapters, helper/resolver contracts, consumer paths and English/Vietnamese equivalence, with no material issue found. This was static verification only, followed by controller review; it does not replace independent testing of the proposed implementation.
- Existing focused tests: the combined attempt ran 197 tests, with 25 Git-configuration errors and 65 skips. The 16 modules affected by those errors were rerun in separate processes: 126 tests, zero failures/errors, 61 skips. This also exercised the two classes whose setup had failed in the combined attempt. These are overlapping runs, not additive coverage. Optional compiler/runtime and staged-plugin checks remain unverified; static review does not establish installed-host acceptance. Detailed logs stay in the restricted work record.
- No product implementation, dependency installation, target scan, commit, push or publication occurred.
- Next decision: approve the statistics-only batch above. After approval, persist its bilingual spec/plan, implement it, and retain the per-language improvements as separate proposals.
