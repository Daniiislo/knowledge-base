# Blazor component navigation v1 verification

[Spec](../specs/2026-12-17-blazor-navigation-v1.md) · [Plan](../plans/2026-12-17-blazor-navigation-v1.md)

## Synthetic CLI gate and compatibility

The focused tests passed 5/5. The [synthetic fixture](../../tests/test_blazor_navigation.py) scanned 21 Blazor files and produced all 10 expected positioned component edges with no extra edge; 11 other observations remained unresolved. Two builds produced identical bytes. Separate probes reject false tags in embedded Razor arguments and using blocks, withhold direct named-slot candidates including PascalCase void/raw lookalikes, and check namespace values and malformed, conditional, oversized and DTD-bearing project markers. The shared Razor view fixture still passed 2/2.

The production CLI gave byte-identical output before and after this gate for a mixed C#/TS/JS/Web Forms/`.cshtml` fixture compared with `55f072f` (SHA-256 `be410b3560f6887b3769e5547a73a8f968d340ce0dbf22ab31bed88e38c90dda`).

## Graphify comparison

[Graphify's supported-input documentation](https://docs.graphify.com/open-source/features/languages) guided the local comparison. Graphify **0.9.130** ran `extract --code-only --no-cluster` on the same synthetic corpus. It produced 12 symbolic component-like `calls` and five namespace imports. None of those symbolic call targets was the concrete component file checked here. Some occurrences were recognized inside comments or opaque code; this gate deliberately keeps those fenced and does not equate tag-like text with a binding. This is a versioned fixture comparison, not a general ranking.

## Real public source

A static scan of the 13 allowed `.razor` files in [eShopOnWeb BlazorAdmin](https://github.com/dotnet-architecture/eShopOnWeb/tree/4da8212117e87d808d4bbc7da6286fd2147ce606/src/BlazorAdmin) verified 2/2 exact links:

| Evidence | Concrete target | Target namespace evidence |
| --- | --- | --- |
| `Shared/MainLayout.razor:9` | `Shared/NavMenu.razor` | SDK project-name convention |
| `Shared/MainLayout.razor:20` | `Shared/Toast.razor` | Explicit namespace |

Repeated public output was byte-identical. Fencing only `@code` with the existing Tree-sitter C# grammar reduced diagnostics from six to three without changing the verified links. The remaining diagnostics are in unsupported Razor control blocks (Delete, Details, List); this is not whole-project Blazor compilation. The `RedirectToLogin` markup in `App.razor:9` is inside a conditional block and intentionally remains unlinked.

## Independent review and regression

The final full regression passed **104/104** tests in 26.884 seconds. Independent review gave a go: 5/5 held-out edges and 16 adversarial probes in the second iteration; six additional opaque-code, closer, position and guard probes after the final `@code` fence. The reviewer's narrow eShop sample passed 2/2 exact edges with identical repeated output and no diagnostics; the broader 13-file scan had the three diagnostics above. All 13/13 previous Razor view probes remained green.

## Limits

No project evaluation, component rendering, route/handler/attribute binding, named child content inference, or cross-project component discovery. Default names are SDK-style evidence, not a claim about effective MSBuild values in unscanned configuration. A project marker is read only for an active Blazor scope, using the bounded namespace rule. Plugin hosts and application runtime were not exercised.
