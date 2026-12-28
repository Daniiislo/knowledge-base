# Routes and requests of .NET projects

Status: approved by the owner on 2026-12-28, then extended by the owner to the complete .NET scope below. [Vietnamese companion](2026-12-28-dotnet-routes-and-requests.vi.md). [Plan](../plans/2026-12-28-dotnet-routes-and-requests.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md), the [compiler decision](../decisions/2026-12-18-source-map-compiler.md) and the [layout decision](../decisions/2026-12-18-source-map-layout.md). It adds C# to the [links between repositories](2026-12-28-cross-repository-links.md), whose rules stay valid.

## Problem and end-user capability

The C# reader knows functions, calls and interfaces. It does not know which address reaches a function, or which address a function calls. A .NET server therefore cannot be joined to its user interface or to another server.

**End-user capability:** a maintainer or an agent follows a request into a .NET server and out of it again, across repositories, with the commands that exist today.

The map locates code. It does not explain a rule and is not evidence of one.

## Component contracts

| | Contract |
| --- | --- |
| Input | The approved C# files, and the project context when there is one. No project code, analyzer or generator runs. |
| Output | `route` declarations with a call of the kind `route_handler`, and the list `http_calls`, as the Go reader produces them. |
| New on a route node | `ignore_case`, and `accepts` for each route parameter with a constraint: `integer`, `guid`, `boolean`, `letters`, `version` or `other`. |
| Adjacent components | `find`, `query`, `walk`, `link` and `view` keep their options. |
| Unchanged | Declarations, calls and relations of C#. Maps of Go and TypeScript. |

## Routes

A route is named with its method and full path, for example `GET /api/items/{id}`. Constraints and default values leave the name: `{id:int?}` becomes `{id?}` and `{*path}` stays. A slash at the end is dropped, because ASP.NET ignores it.

| Source | What is read |
| --- | --- |
| Minimal API | `MapGet`, `MapPost`, `MapPut`, `MapDelete`, `MapPatch`, `MapMethods` and `Map` on a router, with the prefixes of `MapGroup` |
| ASP.NET Core controllers | `[Route]`, `[HttpGet]` and the other method attributes, `[AcceptVerbs]`, `[NonAction]`, `[ActionName]`, `[Area]`, and the tokens `[controller]`, `[action]` and `[area]` |
| Default routes of ASP.NET Core | `MapControllerRoute`, `MapDefaultControllerRoute` and `MapAreaControllerRoute` |
| Web API 2 (.NET Framework) | `[RoutePrefix]`, `[Route]`, `MapHttpRoute`, and the method names that start with `Get`, `Post` and so on |
| MVC 5 (.NET Framework) | `[RoutePrefix]`, `[Route]`, `[RouteArea]`, `MapRoute`, and areas |
| gRPC | The methods of a service class that overrides a generated base class, as `POST /package.Service/Method`. The address comes from an approved `.proto` file of the project, or from generated code in the repository. |
| Blazor and Razor Pages | `@page`, as an address of the file for any method. The place below `Pages`, and an area, give a Razor Page its path. |

Rules:

- **Which router counts.** A `WebApplication` has no prefix. A group adds its own. A router that a function receives has the prefix of each caller; without a caller in the approved files its routes are reported as `dynamic_route`. A method of a library that returns its own router type keeps the prefix. Any other source of a router is unknown.
- **Only settled text.** A path or method that is computed makes no route and is reported as `dynamic_route`.
- **Handlers.** A named method and a function written at the route are both linked. A handler that a variable holds stays open with its reason.
- **Default routes.** Each action without its own route gets the addresses that the pattern gives it, including the short ones, such as `/`, `/Home` and `/Home/Index/{id?}`. A controller without any address in the approved files is reported as `dynamic_route`.
- **Missing library types.** The packages of .NET Framework projects are often absent. An attribute or base type then counts by its name only when the file, or a global import, names the library's namespace and the project does not declare that name itself.
- **Conditions.** A route inside a condition, a loop or after an early return is marked `conditional`.

## Requests

Two rules of the links between repositories hold here too: a request is recorded at the caller that supplies fixed text, and test code sends none. Here test code is every file of a project, or every single file without project context, that declares a test of xUnit, NUnit or MSTest.

| Source | What is read |
| --- | --- |
| `HttpClient` | The methods for each verb, the JSON extensions, `Send` and `SendAsync` with a `HttpRequestMessage` |
| Refit | Each method of an interface with `[Get]`, `[Post]` and so on. The interface method sends the request. |
| gRPC | Each call of a generated client |

The address follows constants, joined and interpolated text, `string.Format`, `Uri`, trimmed slashes, functions with one result, and variables, fields and properties that get a value in exactly one place.

The base is the first of these that the source settles:

1. the origin of a full address;
2. the `BaseAddress` of the client, from `AddHttpClient`, `AddRefitClient` or `AddGrpcClient`, or from an assignment;
3. the name of the setting, for example `CatalogUrl` for `configuration["CatalogUrl"]`;
4. the full name of the client class, field or variable.

A path in `BaseAddress` is joined as `HttpClient` does it: an address that starts with a slash replaces it.

## Matching in `link`

- Fixed text of a route with `ignore_case` fits text in any case.
- `{id?}` fits with and without the last part. `{*path}` fits any number of parts and loses against every other route.
- A part such as `v{version}` fits text with the same fixed characters.
- Fixed text that a parameter cannot accept does not fit, for example `items/new` and `{id:int}`. When the rule cannot be checked, the outcome is `uncertain_route`.
- Routes without these fields match as before.

## Safety limits

- Read only the approved files. Never read settings files, because they hold secrets.
- Limits: 8 steps from one value to the next, 16 alternatives for one request, and 200,000 visited callers. What is left open counts as unknown.
- The helper returns positions and short texts. The adapter checks every row against the source, as for calls.

## Not included

- RestSharp, Flurl, `WebClient`, `WebRequest`, OData, SignalR, WCF, Carter and FastEndpoints.
- Requests in the code of `.razor` and `.cshtml` files.
- Conventions that rewrite routes at run time. A project that uses `IOutboundParameterTransformer` gets `dynamic_route` for routes with tokens.
- Middleware, `UsePathBase` and reverse proxies.

## Graphify reference check

Reviewed at Graphify v0.9.130, commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`: `extractors/csharp.py`, `extractors/razor.py`, `extractors/engine.py`, `extract.py` and `cross_repo_calls.py`. This is a source review, not a runtime comparison.

| Topic | Graphify | This design |
| --- | --- | --- |
| Attributes of a C# method | Their names are collected | Read as routes, with their arguments |
| Routes of ASP.NET, and requests | A search for `MapGet`, `MapGroup`, `HttpGet`, `RoutePrefix`, `HttpClient` and `BaseAddress` finds no such rule | Included |
| How a name is bound | By name after parsing | By the compiler; by name only for a missing library that the file imports |

## Acceptance

1. Synthetic projects cover each source and rule above, with negative cases.
2. On the public repository `dotnet/eShop` at commit `f75cb1d`, the routes and requests equal two lists that were written by hand from the source before the implementation. Every difference is explained.
3. Declarations, calls and relations of the eShop map do not change. Maps of Go and TypeScript projects are byte for byte the same.
4. A second scan gives identical bytes, and randomly damaged files do not stop the helper.
5. The existing suite has the same result as before.

## Not established by this work

- A real .NET Framework project, a private .NET project, and the installed plugin on Windows. eShop was used by earlier work, so it is not an independent test.
