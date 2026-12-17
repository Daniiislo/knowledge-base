# Implement Blazor component navigation v1

[Spec](../specs/2026-12-17-blazor-navigation-v1.md).

1. Confirm exact evidence contract with independent review; add a failing synthetic fixture for scoped namespaces, qualified use, default/explicit metadata, duplicate and excluded candidates, dynamic source, and rendering-slot ambiguity.
2. Reuse the existing Razor byte fences and add only declaration/markup observations for Blazor. Preserve all prior format outputs.
3. Resolve against the unique already-approved project scope and ordered ancestor imports. Read narrow project metadata only with the Blazor resolver; never evaluate the project.
4. Compare byte-stable output, complete regression, the same synthetic corpus with Graphify 0.9.130, and exact links on pinned public Blazor code. Record deliberately withheld cases.
5. Obtain independent final review; fix blockers and update bilingual verification before local commit. Do not push.

Reference: [Blazor component name and namespace rules](https://learn.microsoft.com/en-us/aspnet/core/blazor/components/#namespaces) and [Razor imports namespace semantics](https://learn.microsoft.com/en-us/aspnet/core/mvc/views/razor#namespace).
