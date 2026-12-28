# Plan: routes and requests of .NET projects

[Spec](../specs/2026-12-28-dotnet-routes-and-requests.md). [Vietnamese companion](2026-12-28-dotnet-routes-and-requests.vi.md).

This plan delivers the links of .NET code. It does not establish answers of the knowledge base or use from the installed plugin.

## Order

| Slice | Content | Surfaces |
| --- | --- | --- |
| A | Minimal API, controllers with attributes, matching rules of ASP.NET | C# helper, `roslyn.py`, `link.py` |
| B | Default routes, Web API 2 and MVC 5 | C# helper |
| C | `HttpClient` and wrapper functions | C# helper, `roslyn.py` |
| D | Refit, gRPC, Blazor and Razor Pages | C# helper, project context, Razor readers |

For each slice: write failing tests, implement, compare with the lists for eShop, and break each rule once to see that a test notices.

## Risks

| Risk | Answer |
| --- | --- |
| A wrong address looks certain | Only settled text makes a route. Everything else has a reason. |
| Package types are missing | Library names count only with the import of their namespace. |
| The new matching changes Go or TypeScript links | The rules depend on fields that only .NET routes have. Compare joined maps byte for byte. |
| A large solution becomes slow | Index callers and assignments once. Limit steps, alternatives and visited callers. Measure on eShop. |
| An installed helper is older than the adapter | Missing lists mean that nobody looked, so an older helper keeps working without routes. |

## Checkpoint

- Accepted: the complete .NET scope of the spec. Slices A to D are implemented.
- Written before the implementation: 58 expected routes and 20 expected requests of the public repository `dotnet/eShop` at commit `f75cb1d`.

| eShop | Expected | Found |
| --- | ---: | ---: |
| Routes of servers | 58 | 58 |
| Requests | 20 | 20 |
| Pages with `@page`, compared with a text search | 13 | 13 |

- The map has two more routes than the list. Both are public methods of a controller that return no `IActionResult`. ASP.NET serves them too, so the list was wrong.
- One expected request stands at line 17 of its file and is recorded at line 14, where the message is prepared. This is the rule of the Go reader.
- The map has 17 more requests. Six belong to a mobile client with one address for each platform, so they appear twice. Three are gRPC calls of the mobile client. Eight have no settled address: six in the wrapper of the mobile client, whose addresses are joined in a loop, and two for addresses that a user supplies.
- Joined with itself, eShop links 13 of the 14 requests of its web and webhook applications. One stays `uncertain_route`, because two API versions share an address.
- Declarations, calls and relations of the eShop map did not change. The joined map of the four private Go and TypeScript repositories has the same bytes as before.
- Two scans gave identical bytes. 960 randomly damaged files in 16 scans did not stop the helper. A scan of the 547 C# files takes 5.9 seconds instead of 5.3.
- 30 new tests cover the readers and the matching. Breaking any of 39 rules of the C# reader makes at least one test fail. The complete suite, now with the C# compiler switched on, has the same failures as `main`, and the 69 Go tests pass.
- An older helper still works with the new adapter. Its maps have no routes and no `http_calls`.
- Tested on macOS arm64 with .NET SDK 11.0.101, also with the language version of C# 14. The project targets .NET 10.
- Not run: Windows, a build with the .NET 10 SDK, a real .NET Framework project, a private .NET project, a runtime comparison with Graphify, and the installed plugin. MVC 5, Web API 2 and Refit were tested only with synthetic files, without their packages.
- Next action: owner reviews the diff. A second public repository with controllers would be an independent check.
