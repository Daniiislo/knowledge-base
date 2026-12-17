# Implement package.json script navigation v1

[Spec](../specs/2026-12-17-package-json-navigation-v1.md).

1. Confirm the exact filename/read boundary and scoped command shapes with an independent reviewer. Write a failing CLI oracle for source locations, positive links, negative commands and invalid/oversized input.
2. Register an exact filename adapter before any read. Use a capacity-limited strict standard-library JSON reader with direct script-key spans, decoded duplicate detection and deterministic diagnostics.
3. Resolve only literal same-manifest script references and exact authorized Node file targets in the same package. Keep arbitrary manifest values and commands off graph output.
4. Verify focus and full regressions, before/after bytes for unrelated formats, Graphify **0.9.130** code-only on the same fixture, and exact script edges on pinned public code. Seek independent final review.
5. Record bilingual evidence and unresolved limits, then commit locally only after all gates pass. No execution, push, dependency install or customer source.

Reference: [npm working directory for scripts](https://docs.npmjs.com/cli/v11/using-npm/scripts#working-directory-for-scripts).
