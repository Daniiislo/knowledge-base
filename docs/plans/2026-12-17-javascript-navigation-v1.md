# Implement JavaScript navigation v1

[Spec](../specs/2026-12-17-javascript-navigation-v1.md).

1. Establish baseline coverage in the existing TypeScript tests. Probe the TSX grammar for JavaScript/JSX, script and ESM modes, and TypeScript ambiguities such as `f<T>(x)` being ordinary comparisons in JavaScript.
2. Add executable graph fixtures before implementation. Exercise JavaScript file labels, lexical calls, ESM, mixed JS/TS resolution, JSX embedded expressions, excluded files and false-target traps.
3. Register supported extensions and share the extraction/resolution context without changing TypeScript module semantics. Add a conservative syntax guard and keep all resolution local.
4. Run focused and full regressions. Compare graph behavior with locally installed Graphify 0.9.130 on the same fixture, then run a static-only graph build and exact edge spot check on pinned public code. Measure diagnostics and determinism.
5. Obtain independent review. Report limitations and test counts before the authorized commit; do not push.

Reference: Graphify [supported inputs](https://docs.graphify.com/open-source/features/languages) and dispatcher/resolver at commit `27692ddcecec0e183315329e8f418a7c1ff62244`. Both separate structural extraction and linking; matching a source file suffix does not guarantee equivalent resolution.
