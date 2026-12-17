# Razor view navigation v1 verification

[Spec](../specs/2026-12-17-cshtml-navigation-v1.md) · [Plan](../plans/2026-12-17-cshtml-navigation-v1.md)

## CLI fixture and compatibility

The targeted tests passed 2/2. The [CLI fixture](../../tests/test_cshtml_navigation.py) produced 10 exact relationships across 18 Razor views, no unexpected Razor edges, and 10 explicit unresolved observations. Repeated builds were byte-identical. A separate probe test covers Razor/HTML comments, nested markup and braces, raw text, C# literals and layout text, quoted implicit arguments, `await`, `do/while`, and comment-separated branches. It does not promote conditional view markup to an unconditional link.

Comparing the production CLI with baseline `0698bbf` on a mixed C#/TS/JS/Web Forms synthetic inventory produced identical bytes: SHA-256 `fb207b37773635e456122bddca067085ba01f7f0daa5786dafcefe54b5284e71`.

## Paired Graphify check

The same view corpus was scanned locally by Graphify **0.9.130** with `extract --code-only --no-cluster`, guided by [its supported-input documentation](https://docs.graphify.com/open-source/features/languages), and by this CLI. Graphify emitted six symbolic model references and five namespace/import edges. None of its six model targets was a concrete C# file declaration in this fixture. It did not emit the checked partial/layout/asset relations. Both recognize Razor directive evidence, but Graphify's symbolic references and this gate's concrete target edges serve different purposes. This is a versioned fixture observation, not a claim about all Razor projects.

## Public-code check

A restricted static scan of [eShopOnWeb](https://github.com/dotnet-architecture/eShopOnWeb/tree/4da8212117e87d808d4bbc7da6286fd2147ce606/src/Web) confirmed 3/3 exact references:

| Evidence | Concrete target |
| --- | --- |
| `Pages/Basket/Index.cshtml:2`, model | `Pages/Basket/Index.cshtml.cs:11`, `IndexModel` |
| `Views/Manage/ExternalLogins.cshtml:6`, partial | `Views/Manage/_StatusMessage.cshtml` |
| `Views/Shared/_Layout.cshtml:9`, stylesheet | `wwwroot/css/app.css` |

Repeated outputs were byte-identical. The checked corpus was not executed, and no configuration, customer files, package restoration or view compilation were required.

## Independent review

The final full regression passed **99/99** tests in 25.107 seconds.

The independent reviewer gave a go for this CLI scope: 7/7 exact links on a held-out 21-path fixture, no extra edges, diagnostics or synthetic value leakage; 3/3 exact eShop links with repeatable build bytes; and 13/13 opaque-transition probes including nested `await`. The public-source spot check introduced no new C# diagnostics.

## Intentional limits

Scoped evidence only: no compiler validation, partial resolution inside conditional regions, implicit imports or layout discovery, aliases, Tag Helper execution, subproject traversal, legacy static content root, or plugin-host acceptance. `.razor` remains a separate gate.
