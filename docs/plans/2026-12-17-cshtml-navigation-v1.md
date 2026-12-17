# Implement Razor view navigation v1

[Spec](../specs/2026-12-17-cshtml-navigation-v1.md).

1. Record accepted shape and independently review the evidence contract. Write a failing synthetic CLI oracle with explicit model/partial/layout/asset edges and false-edge traps around embedded C#, scoped lookup, duplicate candidates and fences.
2. Add a bounded raw Razor reader, reuse existing markup-aware fences where appropriate, and retain original byte positions. Keep syntax observation separate from graph linking.
3. Resolve only authorized targets using unique project markers and the existing C# type nodes. Use [Microsoft Razor syntax](https://learn.microsoft.com/en-us/aspnet/core/mvc/views/razor) and [partial discovery](https://learn.microsoft.com/en-us/aspnet/core/mvc/views/partial#partial-view-discovery) as references, not as claims of full runtime parity.
4. Verify focused and full regressions, compare earlier format outputs byte-for-byte, run Graphify 0.9.130 code-only on identical fixtures and spot-check pinned public eShop sources. Record mismatches and deliberately unsupported forms.
5. Obtain independent review and fix blockers before local commit. No push, customer source or plugin-host claims.
