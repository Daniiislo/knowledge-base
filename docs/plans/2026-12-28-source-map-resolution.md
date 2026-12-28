# Source map resolution plan

Status: approved by the owner on 2026-12-28. Implements the [resolution spec](../specs/2026-12-28-source-map-resolution.md). [Vietnamese companion](2026-12-28-source-map-resolution.vi.md).

| Step | Surfaces | Done when |
| --- | --- | --- |
| 1. Reporting | `tools/source_map/resolution.py`, `__main__.py`, `navigation.py`, `view.py`, `view.html` | Query, walk and page give the same summary for the same scope, and an older map works. |
| 2. C# links and reasons | `compiler/Program.cs`, `roslyn.py` | Constructor, base call, `nameof`, delegate, library and missing type cases pass. |
| 3. C# context | `context_discovery.py` | Package limit, own version, package usings and platform condition cases pass. |
| 4. Blazor and Razor | `razor/blazor`, `razor/cshtml` | Build props, `@using static`, project reference and `_ViewImports` cases pass. |
| 5. Go reason | `golang/compiler/main.go`, `adapter.py` | Standard library and unloaded package have different reasons. |
| 6. Implementations and passed methods | `compiler/Program.cs`, `roslyn.py`, `assemble.py`, `view.py`, `view.html` | Interface, override, part, project and handler cases pass, and the page shows both. |
| 7. eShop again | Scratch folder only | The spec's acceptance items 2 and 3 have a result. |

- Write failing tests first. Test through existing entry points.
- Keep single-use logic inline.
- The .NET SDK, the NuGet packages and eShop stay in a scratch folder outside the repository.

| Risk | Response |
| --- | --- |
| A link to a class is mistaken for a written constructor. | The target node keeps its kind, such as `class`. |
| More packages make the compiler input too large. | The helper keeps a limit on references for one project. |
| A new reason is missing in the table. | A test compares the table with the reasons that each adapter may return. |

## Checkpoint

- Decided: scope of this spec, a scratch copy of eShop, the .NET SDK and its public packages.
- Steps 1 to 7 are done locally. Step 6 was added after the first measurement, with the owner's approval. The [spec](../specs/2026-12-28-source-map-resolution.md#measurement-before-and-after) has the numbers. No link that existed before is gone, and two scans with the same tool gave identical bytes.
- Found while measuring and added to the scope: a wrong link caused by missing gRPC types, and component tags inside code blocks.
- Tests on macOS arm64 with Python 3.13, .NET SDK 11.0.101 and Go 1.26.0: the C# compiler tests ran for the first time on this platform and pass. The suite has the same 6 failures and 3 collection errors as before the change; they come from the platform or the Python version.
- Go: two private servers were scanned again. Nodes, edges and call sites did not change, only the reasons.
- Not run: Windows, Python 3.14, the packaged self-contained C# helper and the installed plugin. The packaged helper must be built again before an installed plugin has the new C# links; an older helper keeps working without them.
- Not changed: reasons of the TypeScript compiler profile, because no TypeScript package was available to test them.
- Next, in order of value for following a request through eShop: commands and events that a library delivers by type, such as `mediator.Send`; C# inside 23 of 40 `.razor` files; a second repository as an independent test.
