# Razor view navigation v1

Read approved `.cshtml` files through the source-map CLI. Keep original one-based line and byte columns. Do not read Blazor `.razor` in this slice.

- Link a top-level `@model` bearing an exact qualified C# type or a unique simple name corroborated by in-file namespace `@using`. For a Razor Page (`@page` plus `@model`), a matching C# declaration in the exact `.cshtml.cs` sibling is local corroboration. Do not guess by simple name across an app or resolve generics, aliases, implicit/imported context, or directives inside code.
- Link literal top-level `<partial name="…">` via exact app-relative/local paths, or a unique candidate among documented local convention locations for an extensionless bare name in Pages/Views/Areas. Keep ambiguous candidates unresolved even when framework order might pick one. Link a single standalone `Layout = "…";` inside a plain top-level Razor block only when it names an explicit `.cshtml` path and no additional `Layout` mention in skipped Razor code puts the binding in doubt.
- Link top-level script, stylesheet and image references only for `~/` literals pointing to the same scoped app's `wwwroot` inventory. Do not infer application roots from the repository root, request URLs from file paths, or legacy content roots.
- A markup file and target must be in the same nearest authorized unique `.csproj` scope. Use marker paths only, no project/config reads, directory search outside inventory, runtime execution or network. Use exact case-sensitive identities. Keep comments, raw text, embedded commands and C# strings opaque; withhold ambiguous and conditional input. Store positions and reasons, not raw attribute/code values.
- Preserve earlier graph outputs when no `.cshtml` is present. Verify CLI fixture edges/negatives, paired local Graphify behavior, public-code examples, full regression and independent review before this gate is complete.

This is bounded static navigation, not Razor compilation, view discovery overrides, dependency injection, routing or implicit `_ViewImports`/`_ViewStart` evaluation.
