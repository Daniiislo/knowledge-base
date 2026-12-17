# Web Forms navigation v1 verification

[Spec](../specs/2026-12-17-webforms-navigation-v1.md) · [Plan](../plans/2026-12-17-webforms-navigation-v1.md)

## Synthetic CLI gate and backward compatibility

Two focused tests passed. The [CLI fixture](../../tests/test_webforms_navigation.py) indexed 12 markup files across all three formats, resolved all 15 expected relationships and recorded 22 unresolved references. No extra markup edges were emitted. Two builds produced identical bytes. One intentionally truncated directive produced an unterminated-markup diagnostic. The fixture checks original byte locations with BOM and CRLF, exact-inventory and nested-root behavior, signature and overload negatives, ambiguous registrations, unsafe values, and nested inert-template/comment/CDATA/ASP fences.

A source-only comparison against pre-change commit `41e42e6` produced identical graph bytes for a mixed tracked C#/JS/TS fixture (SHA-256 `56cde6d1041346d867bc28477ad13e737c4f95aeb7bd9e3111c38e4826e83277`). The Web Forms adapter does not change C# reader or resolver behavior.

## Graphify comparison

Reviewed [upstream supported formats](https://docs.graphify.com/open-source/features/languages), then ran installed Graphify **0.9.130** locally using `extract --code-only --no-cluster` on the same synthetic inputs. Graphify categorized all 12 Web Forms files as unsupported and produced no Web Forms nodes or relationships. It extracted neighboring C#/JavaScript separately; it also discovered project manifest names, which our gate uses only as inventory markers without reading contents. This is a version-specific format-coverage observation, not a general comparison of graph quality.

## Real public source

The same CLI scanned the exact approved paths from [Wingtip Toys public sample](https://github.com/CoreForms/WingtipToys-Demo/tree/3acf5d406cd6f0b31d7d80bb7d17b802dd6034cc/CSharp/WingtipToys). The scan read five markup files and five C# code-behind files. The one project manifest was used by filename only. It produced 17 markup edges, and all seven source-checked relationships matched; examples were `AdminPage.aspx` → exact C# type, its add/remove server-button handlers, a master page, and the registered control path. No builds, framework execution, dependencies, or application configurations were read or run. Three C# diagnostics were already present before this gate.

## Independent review

The final full regression passed **97/97** tests in 25.796 seconds. The independent reviewer gave a go for the scoped CLI behavior.

A separate review passed 11/11 exact synthetic links across 17 paths, 5/5 exact public-code links on a nine-path Wingtip scope, and 12 additional targeted probes (three positives and nine negatives). It checked original BOM/byte coordinates as well as comments, raw script, CDATA and unsupported declarations inside nested templates. Root verification and independent counts use different input scopes.

## Boundaries

This is declarative navigation, not ASP.NET rendering, MSBuild evaluation, delegate binding validation or a designer generation model. Event links require exact owner evidence and a supported declared method shape; inherited/overloaded handlers and framework automatic wiring remain outside scope. Master/control client-relative asset paths need more rendering context, and unavailable or ambiguous roots remain unresolved. Plugin-host integration was not tested.
