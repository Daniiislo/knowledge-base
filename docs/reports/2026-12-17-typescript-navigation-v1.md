# TypeScript source-map v1: verification report

**Decision: GO for local CLI navigation within the documented v1 scope.** This is not TypeScript compiler parity or a runtime call graph. Verification used invented repositories and known source targets; no customer project or plugin host was exercised. No dependency was added, and no commit or push was made.

## Implemented

- Parse `.ts`, `.tsx`, `.mts` and `.cts` with the installed Tree-sitter grammars. Keep source locations, ownership, observed use sites and syntax diagnostics. Top-level calls are owned by the file.
- Extract common declarations and links: classes and members, functions and closures, interfaces, type aliases, enums, namespaces, supported inheritance, and relative imports/re-exports. The TSX parser keeps ordinary calls inside JSX expressions.
- Resolve supported calls through scoped declarations, explicit imports and common re-exports, and directly evidenced receivers. Reject a link on ambiguous modules/exports, type-only bindings, unsupported computed targets or detected reassignment. A call edge is `INFERRED` from source, not evidence of execution.

## Measurements

| Gate | Verified result |
| --- | --- |
| Full regression | **94/94** after cleanup (48.741 s in the final run); baseline before the change **70/70**. |
| TypeScript acceptance suite | **14/14**. The primary fixture checked **17/17** declarations, **7/7** relative module links, and **9/9** exact calls. Negative tests cover shadowing, type-only bindings, conflicting barrel exports and computed calls. Also verifies four file suffixes, TSX, parser recovery, file-owned calls, repeatable JSON and CLI query. |
| Independent oracle | **9/9** exact positive call sites and **8/8** negative sites unresolved with a reason and no false edge. The reviewer also rechecked static blocks, named class expressions, object-method binding, abstract signatures, prototype and namespace writes, and escaped imports. |
| Synthetic CLI scale | **80/80** files, **60/60** exact calls; **800/800** files, **600/600** exact calls. Both sizes had 0 wrong, missing or duplicate calls, 0 skipped files, 0 diagnostics, and byte-identical JSON across each pair of runs. On the Windows test machine, the 800-file CLI builds took **10.336 s** then **2.002 s**; these are two observed runs, not a performance guarantee. |
| Stack and cycles | The CLI resolved a call through **1,200** chained re-export files with no skipped files or diagnostics; 1,300 nested blocks also completed with the expected target. Cyclic-barrel coverage is in the acceptance suite. |
| Compatibility and refactor | Root compared four C# files against HEAD, including a syntax diagnostic; the reviewer separately compared six C# fixtures. Both comparisons were byte-identical. Actual CLI graphs from the primary and adversarial TypeScript fixtures were byte-identical before and after behavior-preserving cleanup. `git diff --check` produced no whitespace errors. |

## Graphify 0.9.130 comparison

Graphify ran locally in code-only mode on exactly the same small synthetic corpora. Reviewed upstream [dispatch](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extract.py) and [resolution](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extractors/resolution.py). Both use Tree-sitter and separate extraction from cross-file linking. Our Git-bounded lookup and explicit uncertainty are deliberate design choices.

| Corpus | This implementation | Graphify |
| --- | --- | --- |
| Primary fixture | **9/9** exact positive sites | **9/9** exact positive sites; one additional, source-verified wrong target at a shadowed parameter. A link to an interface signature was excluded by our policy, not scored as a wrong runtime implementation. |
| Independent adversarial corpus | **9/9** exact positives; **8/8** intentional negatives stayed unresolved | Correct target present at **6/9** positive sites; **5/9** exact-only because one also had a wrong edge. **9 wrong-target edges** across all measured sites. |

These are fixture counts, not population accuracy or a claim of greater overall coverage. Graphify also emits JSX component-use relations that this v1 does not. No `tsc` compiler oracle was available; expected targets were source-reviewed.

## Boundaries and reproduction

Toolchain-specific `tsconfig` aliases, package exports and ambient/global cross-file inference are outside the model. JSX component tags are not linked (ordinary calls inside JSX are). Inherited, structural, computed and runtime dispatch, and indirect receiver mutations through aliases are not fully resolved. In particular, a detected direct write can suppress a call link, but an indirect alias-mediated write may still leave a link to the original declaration. Do not use this as the only authority for impact analysis.

Repository-root checks, using the normal development interpreter:

```text
python -B -m unittest discover -s tests
python -B tests/measure_typescript_source_map.py --files 80 800
git diff --check
```

See the [scope](../specs/2026-12-17-typescript-navigation-v1.md) and [CLI behavior](../SOURCE_MAP_CLI.md). Next integration gate: with approval, scan a representative real TypeScript repository locally and verify the plugin host calls the adapter end to end.
