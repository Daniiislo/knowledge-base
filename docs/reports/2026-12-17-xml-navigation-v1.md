# XML navigation v1 verification

[Spec](../specs/2026-12-17-xml-navigation-v1.md) · [Plan](../plans/2026-12-17-xml-navigation-v1.md)

## Synthetic CLI and compatibility

The [focused XML tests](../../tests/test_xml_navigation.py) passed 2/2. The synthetic inventory included eight project manifests and five Web.config files. Five project declaration edges matched exact file, line, byte column and condition evidence; 11 other observed sites stayed unresolved. Six fixed direct configuration sections matched exact positions, with no nested/custom setting nodes or value leakage. Repeat output was byte-identical. The fixtures cover UTF-8 BOM and Unicode byte positions, legacy XML namespaces, lower-case MSBuild item names, unsafe path shapes, exclude/update/remove, generated items, malformed XML, DTD, unapproved files, encoding rejection and bounded reads.

The existing-format projection before and after `e4d554e` stayed byte-identical (SHA-256 `7ce164ebfc1145eb32d0c1d0129518f35ad9d9403f5dcff5d3ac1e23ebd5c5eb`), including ten Blazor component-use edges. The projection excludes .csproj-origin nodes, edges, diagnostics and skip entries because handling those files is the intended change.

## Paired Graphify check

Graphify **0.9.130** ran locally on the same synthetic files using `extract --code-only --no-cluster`. It produced 11 project-origin `imports` and one SDK reference, without original source locations on those project import edges. It also represented wildcard, escaped, symbolic or nonmatching namespace cases outside this gate's scope. Graphify did not classify the Web.config inputs in this fixture. This is a version-specific comparison, not a claim about all Graphify XML support.

## Real public code

The CLI found **7/7** exact project reference declarations across five approved project files in [eShopOnWeb](https://github.com/dotnet-architecture/eShopOnWeb/tree/4da8212117e87d808d4bbc7da6286fd2147ce606/src): Web lines 43–46 to ApplicationCore, BlazorAdmin, BlazorShared and Infrastructure; ApplicationCore line 17 to BlazorShared; BlazorAdmin line 15 to BlazorShared; Infrastructure line 16 to ApplicationCore. The same CLI found **1/1** expected direct section (`system.web`, line 3, column 3) in the pinned [Wingtip Toys Admin Web.config](https://github.com/CoreForms/WingtipToys-Demo/blob/3acf5d406cd6f0b31d7d80bb7d17b802dd6034cc/CSharp/WingtipToys/Admin/Web.config), without nested authorization or values. Both repeated scans produced identical graphs and no skips or diagnostics.

## Independent review and regression

The final full regression passed **110/110** tests in 29.181 seconds. Independent review gave a go: four exact held-out project references, four safe configuration sections, seven exact public eShop links and one Wingtip section, plus four casing and ten safety/fence probes.

## Boundaries

The project edges are literal source declarations, not actual evaluated assembly/build dependencies. No conditions, imports, reference metadata, runtime, or configuration inheritance were evaluated. Web.config covers fixed direct labels only; other XML/config files remain unopened.
