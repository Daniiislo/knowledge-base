# C# resolution repairs and shared extraction contract

Status: Local implementation and verification complete on 2026-12-16; no commit or publication.

Scope follows the [M2 design](../specs/2026-12-16-m2-source-map-design.md): repair relative qualified names/aliases, foreach shadowing, nested-type precedence and generic-parameter receiver shadowing; introduce a neutral named file-facts contract and explicit language resolver dispatch. Preserve existing identities, graph JSON fields and conservative unsupported-call limits. No dependencies, commits, publishing, release packaging or new language features.

## Implementation order and acceptance

1. Add failing regression tests using synthetic tracked files for the five confirmed cases and positive global/unshadowed controls. Require correct edges where supported; otherwise preserve evidence without a wrong edge. Check foreach visibility before/inside/after its loop and generic shadowing in caller declarations.
2. Repair C# binding and name lookup. Keep `global::` absolute; relative qualified prefixes and enclosing types precede imports. Unknown aliases/bindings and generic parameters block unrelated fallback. Reuse lookup policy across type and call paths without widening existing short-call support indiscriminately.
3. Introduce `FileFacts`/`ResolvedFile` in a language-neutral model module. Adapters provide declarations, metadata, structural edges, namespaces and call sites. C# owns using/binding/await/partial facts and its resolution pass. A small registry selects extraction and runs language passes after collection; TypeScript contributes declarations through the same contract without dummy C# structures.
4. Run focused regressions and the full unittest suite. Obtain one independent tester/reviewer for the batch, inspect final changes and record evidence and remaining limits here.

## Reference and boundaries

Graphify reference: `Graphify-Labs/graphify` commit `27692ddcecec0e183315329e8f418a7c1ff62244`. Inspected `extractors/models.py` (`LanguageConfig`), `resolver_registry.py` (ordered language passes), `extractors/csharp.py` (`CsharpNameResolver` lexical and qualified lookup), and `tests/test_csharp_foreach_loop_variable.py`. Follow the separation of generic extraction from language-specific resolution; implement independently. Keep common AST traversal outside language extractors as required locally. This is source comparison, not paired Graphify runtime verification.

## Checkpoint

- Approved decisions: fix the four correctness groups and shared contract together; retain unresolved evidence for unsupported semantics.
- Ruling: edit the current working tree in place because the reviewed implementation is untracked and the owner approved these current changes; preserve unrelated files and do not create a worktree or commit.
- Interface dependency: C# repairs need lexical metadata that the neutral contract must preserve; metadata travels by declaration index and is attached to the exact graph ID.
- Baseline: earlier suite 36/36 passed; seven review probes had five wrong edges. A compiler semantic check independently confirmed all seven expected owners.
- Implementation: the four repairs and neutral `FileFacts`/`ResolvedFile` contract are complete. Shared assembly and file reading do not interpret C# resolver state. Language registration and C#-only resolver input prevent mixed-language name collisions.
- Evidence: new scope regressions first failed on the wrong targets, then passed. Independent testing found foreach deconstruction still falling back to fields; added failing coverage and repaired simple, explicitly typed and nested deconstruction bindings. Controller also added failing generic nested-arity and awaited generic-return cases, then repaired them. A compiler semantic check confirmed the nested generic/non-generic precedence expectation.
- Final verification: `.venv/Scripts/python.exe -m unittest discover -s tests -q` passed 49 tests, including 13 added tests and their subcases. The original seven synthetic review probes produced zero wrong edges; unsupported alias, foreach and generic cases remain unresolved with call-site evidence. `git diff --check` passed for tracked changes; it does not cover the untracked implementation.
- Independent result: focused real tracked-repository probes confirmed global qualification, lexical prefix blocking, foreach scope boundaries, awaited generic safety and C#/TypeScript isolation. After the deconstruction correction, explicit and nested deconstruction and generic nested-type precedence probes passed. Controller inspected the final source and tests; no additional blocker remains in this repair batch.
- Graphify comparison: matched the separation of language configuration, neutral extraction records and post-collection language passes, and lexical-shadowing safety. Deliberately retained local allowlists, independent JSON identities, unknown-alias/element/generic unresolved results and traversal outside extractors. Paired upstream execution, broad C# semantic coverage, source snapshot provenance and installed host acceptance remain unverified or deferred; no performance claim is made.
- Next action: owner review of local changes. No dependency installation, staging, commit, push or publishing was performed.
