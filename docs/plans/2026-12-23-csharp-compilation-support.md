# C# compilation-support scope and metapackage context: implementation plan

Target-metadata correction: reproduce imported and unknown-condition target compiler items before changing `collect` in `context_discovery.py`. Report possible target-scoped compiler contributions as `build_target` / `unevaluated_target_items` plus a warning without executing targets or adding generated inputs. Preserve definitely false conditions and execution-only target compatibility. Verify focused discovery/reference tests and one independent synthetic recheck; do not reuse frozen candidate identities or describe the resulting partial context as closed. The Graphify v0.9.130 architectural comparison in the linked spec remains applicable: KB reports bounded compiler-context omissions; no upstream runtime comparison or code copying is claimed.

Direct-leaf correction: reproduce a direct DLL package with a versioned cached child/grandchild before changing `context_discovery.py`; route its `.nuspec` through the existing per-project bounded traversal. Check cached child resolution, missing version preservation, missing-version refusal and unrelated-project isolation. Update the prior test that intentionally ignored direct-leaf version metadata: the accepted contract now consumes verified stated constraints, while still refusing unstated ones. Run the focused dependency/context/reference batch; the helper protocol does not change, and no new runtime build is needed. Preserve previous candidate packages and benchmark results; freeze a successor engine identity before further acceptance.

**Spec:** [C# compilation-support scope and metapackage context](../specs/2026-12-23-csharp-compilation-support.md). [Vietnamese companion](2026-12-23-csharp-compilation-support.vi.md).

Status: implementation plan for one bounded product correction batch under existing owner authority. Preserves all frozen benchmark runs, keys, thresholds, baseline payloads, and existing default authorization.

## Ordered implementation slices and affected surfaces

1. **Roslyn helper protocol and isolation (`tools/source_map/adapters/dotnet/csharp/compiler/Program.cs`, `roslyn.py`):**
   - Extend `Request` with optional `support_files`, `ProjectInput` with optional `support_paths`, and `Response` with optional `support_file_count`.
   - Enforce strict disjointness between `files` and `support_files`, project-mode requirement when `support_files` is present, per-project compilation/defines/usings/reference closure, and exact-output-path responses (`Response.Files` contains `request.Files` only).
   - Mark calls whose resolved declaration resides only in `supportTrees` as unresolved with reason `outside_output_scope` (no support paths, symbols, or diagnostics emitted).
   - Fail closed in `_decode` when `support_files` is supplied and `support_file_count` does not match. Add `accepts_compilation_support(options)` capability probe.
2. **Language-neutral pipeline and provenance (`pipeline/inventory.py`, `pipeline/batch.py`, `pipeline/build.py`, `pipeline/provenance.py`, `__main__.py`, `adapters/dotnet/csharp/profile.py`):**
   - Add `list_support_paths` enforcing tracked regular files, relative-path validation, `exclude`, and disjointness from emitted `allow`.
   - Extend `BatchAdapter` with optional `extract_with_support` and `prepare_batches` with `support_paths` (failing closed on symlink/junction, outside-root, missing, non-UTF-8, oversize, or adapter without support capability; keeping exact-output-path assertion).
   - Extend `build_graph` and CLI `build` with optional `--support-allow` (default empty), pre/post hashing of both scopes, and path-free support provenance (`compilation_support` counts/digests + support scope/ownership/hashes in adapter identity).
3. **Metapackage `.nuspec` traversal and version-range matching (`adapters/dotnet/csharp/package_references.py`, `context_discovery.py`):**
   - Support optional `metapackage: true` with `assets: []` in `references.json` (preserving rejection of empty `assets` on regular pins), `declared_dependency_specs`, NuGet SemVer range parsing/matching (`version_satisfies`), and local/verified version enumeration.
   - When a verified cached package has zero compile DLL assets for the project TFM, traverse its compile `.nuspec` dependencies recursively with cycle detection, depth/node limits, `PrivateAssets`/`ExcludeAssets`, TFM selection, framework-reference propagation, and per-project isolation. Never guess an uncached parent package.
4. **Support-scope discovery, proposal, and metadata completeness (`adapters/dotnet/csharp/project_context.py`, `context_discovery.py`):**
   - Accept optional `support_paths` and `support_hashes` in reviewed `ProjectContext`.
   - Extend `discover_project_context` with optional `support_sources` and `tracked_sources`: assign approved support files to their owning projects (including support-only referenced projects), hash support bytes with symlink/size checks, propose unapproved tracked supporting project folders without reading their bytes, support bounded literal `GetPathOfFileAbove` parent `.props`/`.targets` imports, and record `omitted_metadata` explicitly.
5. **Setup runtime wiring and skill guidance (`plugins/kb/runtime/{requirements.py,workflow.py}`, `plugins/kb/skills/setup/SKILL.md`, `tools/build_runtime_packages.py`):**
   - Add `csharp_compilation_support` runtime capability validation and fail-closed gating when support files are requested on an older helper.
   - Wire `--support-allow`, support hashing in approval fingerprint and pre-build recheck, and structured `support_proposals` / `omitted_metadata` / `compilation_support` plan fields into `workflow.py`.
   - Update `plugins/kb/skills/setup/SKILL.md` to explain compilation support in product terms without asking users for DLL paths.

## Relevant risks and boundaries

- **Support leakage:** Any support path, filename, symbol name, source text, or warning leaking into graph JSON, KB intake, snapshots, or reader output is a release blocker; covered by explicit assertions across graph JSON and KB snapshot export.
- **Silent fallback or broadening:** Old helpers ignoring `support_files`, or discovery reading untracked/unapproved files, must fail closed.
- **Unmodified surfaces:** Do not modify `tools/kb_evaluation/`, `plugins/kb/skills/ask/`, published snapshots, frozen benchmark runs/keys, or frozen helper binaries.

## Verification plan (red/green focused batch)

1. Write failing synthetic tests first covering:
   - Missing support type/extension breaking an in-scope -> in-scope call, repaired only after explicit approval of `--support-allow` (both in-project and cross-project/transitive project chains).
   - Support-only targets staying unresolved (`outside_output_scope`) with zero support paths/names/text in graph JSON and KB export.
   - Approval invalidation when support bytes or support paths change; rejection of unauthorized, outside-root, excluded, symlinked, or oversized support paths; bounds and default-empty backward compatibility; old-helper fail-closed rejection.
   - Metapackage cached leaf propagation per real project without unrelated-project leakage, framework-reference propagation, `PrivateAssets`/`ExcludeAssets`, cycle detection, incompatible version rejection, depth limits, and uncached parent non-guessing/download proposal.
   - Ancestor literal `GetPathOfFileAbove` `.props` import and explicit `omitted_metadata` reporting.
2. Build `RoslynHelper.dll` offline into a new worker-owned directory (without modifying the frozen helper) and run at least one real Roslyn fixture exercising support-repaired cross-project binding, support-only non-emission, and old-helper protocol rejection.
3. Run the focused C#/setup/pipeline unittest batch plus a local staged setup smoke check if feasible. Leave independent review to the controller; do not claim self-review as independent or claim real-project G1–G8 pass.

## Contract clarifications (review-fix amendment, 2026-12-23)

- **Two-phase manifest authorization:** `load_project_context(..., allowed_support_paths=None)` validates JSON structure, case-folded disjointness, and case-folded unique primary ownership across projects before checking `support_paths` against explicitly authorized Git-tracked support inventory; mismatches fail uniformly before opening or hashing any repository file, and `ProjectContext.digest` binds approved support bytes even when optional `support_hashes` is omitted.
- **Mixed-language support routing & bounds:** `build_graph` routes `--support-allow` strictly to suffixes of adapters implementing `extract_with_support` (leaving adjacent TS/TSX/JS/Vue files unread as support); `hash_support_inputs` enforces `4096`-file / `2 MiB`-per-file / `16 MiB`-total bounds and NTFS hardlink rejection (`st_nlink == 1`) before reads; `explicit_adapter` verifies actual compiler-input support bytes against approved `support_hashes` before helper execution.
- **Project metadata, metapackages & private project references:** `discover_project_context` honors `EnableDefaultCompileItems=false` / `EnableDefaultItems=false` and `<Compile Include/Remove>` for support items (`linked_support_paths` for deliberate shared links), traverses leaf compile dependencies reached through metapackages while enforcing every diamond version constraint, and emits `private_dependencies` for `PrivateAssets` project references (verified against local .NET SDK `10.0.402` direct-vs-transitive behavior) with fail-closed `private_dependency_count` / `csharp_private_dependencies` gating.
- **Packaging caveat:** A DLL-spliced self-contained bundle is a local experiment only; a clean self-contained `dotnet publish` remains required before any release candidate.
