# TypeScript navigation v1 implementation plan

Spec: [TypeScript navigation graph v1](../specs/2026-12-17-typescript-navigation-v1.md). Graphify preflight: commit `27692ddcecec0e183315329e8f418a7c1ff62244`, `graphify/extract.py`, `graphify/extractors/resolution.py`. Compare installed Graphify on synthetic sources only.

1. Baseline. Record the full existing regression and the installed Graphify version. Have an independent reviewer check the precision-first decision and release gate.
2. Extraction. Write red tests for each file suffix, declarations, ownership, and recoverable syntax. Add the TypeScript grammar dispatch and extractor facts. Use bounded extraction with source positions; run targeted and full regression.
3. Relationships. Write red graph tests for static relative module forms, alias visibility, re-exports, positive and negative call sites. Add a separate TypeScript resolver using only tracked facts. Run regressions after each slice.
4. Measure. Exercise the checked-in synthetic suite via build/query; count assertions by category, run an optional authorized compiler oracle if already available, and compare Graphify on identical sources. Check determinism and a larger synthetic repository. Record exact denominators, wrong links, intentional unresolved cases and limitations.
5. Independent review and cleanup. Reviewer audits tests, correctness and code organization, then reruns measurements. Fix confirmed blockers with regressions first. During behavior-preserving cleanup, compare graph output before and after. Update the CLI reference and record the final evidence. Do not commit or publish as part of implementation.
