# Source map: complete links and honest unresolved counts

Status: approved by the owner on 2026-12-28. [Vietnamese companion](2026-12-28-source-map-resolution.vi.md). [Plan](../plans/2026-12-28-source-map-resolution.md).

This spec acts on the [adapter review](../reports/2026-12-27-source-map-adapter-review.md). It follows the [product architecture](../PRODUCT_DESIGN.md), the [layout decision](../decisions/2026-12-18-source-map-layout.md) and the [acceptance rules for project-aware maps](../decisions/2026-12-21-project-aware-source-map-acceptance.md).

## Problem and end-user capability

A map reports thousands of unresolved calls. Most of them call a library, so the number does not tell a maintainer whether links inside the repository are missing.

**End-user capability:** a maintainer sees how many calls reach source, how many leave the repository, and how many the adapter could not settle, each with a reason. Links that the source does settle are present.

## Measurement before and after

The public repository `dotnet/eShop` was scanned at commit `f75cb1d`. An answer key was made with a separate Roslyn program that used the complete NuGet result for each project. It lists every call and object creation whose target is declared in the scanned C# files. Nothing of eShop was built or run.

| C# | Before | After |
| --- | ---: | ---: |
| Calls in the answer key | 7,486 | 7,486 |
| Calls that reach eShop source | 1,270 | 1,270 |
| Linked correctly | 1,055 (83.1%) | 1,267 (99.8%) |
| Linked to a wrong target | 0 | 0 |
| Blazor tags that name an eShop component, linked | 0 of 18 | 17 of 18 |
| Razor view models that name an eShop class, linked | 0 of 10 | 10 of 10 |
| Methods passed as a value, such as route handlers | 0 of 49 | 49 of 49 |
| Pairs of a type and an eShop interface | 0 of 102 | 102 of 102 |
| Pairs of a method and the interface method that it implements | 0 of 139 | 139 of 139 |
| Overrides of an eShop method | 0 of 28 | 28 of 28 |

Of the 184 calls that end at an interface method, 183 now have code behind them. A text search of the class declarations found 71 pairs of a class and an interface; all of them are in the map.

Before the change, 132 calls were missing because a class has no written constructor, and 63 because it has a primary constructor. The others lacked references or generated types. The answer key contains the gRPC types that the public `protoc` tool generates from the `.proto` file. An independent text search gave the Blazor and Razor numbers.

What is still missing, with its cause:

- `new Program()` in a mobile project that compiles several `Program` classes for different platforms together.
- Two calls whose arguments come from members of a generated gRPC type. Only the names of these types are known.
- One Blazor tag inside a child of a library component, which could also name a parameter of that component.

The answer key itself cannot settle 16 more calls that name eShop code, because they depend on generated code for mobile projects or tests that it does not have.

## Behavior

### Reporting

- Every query, walk and code map page gets the same `resolution_summary`, for its own scope. It is computed from the saved graph, so older maps work without a new scan.
- Each call is counted once: `resolved_source`, `resolved_declaration_only` or `unresolved`. Unresolved calls are divided into `external_known`, `external_reference_unverified`, `external_or_implicit_legacy`, `outside_scope`, `dynamic`, `ambiguous`, `analysis_error`, `missing_context`, `adapter_limit` and `unknown`.
- A reason that the table does not know counts as `unknown`. Nothing is guessed from a function name.
- Counts are also given for each language, call kind and original reason. Imports, component tags, document links and other references have their own counts and are never added to the calls.
- A map without a call inventory reports the calls as unavailable, not as zero.
- Existing fields, reasons, node IDs and edges of a saved map stay as they are.

### C#

- `new X()` links to the constructor when one is written, and otherwise to the class, struct or record that declares it. This covers implicit and primary constructors. A type that is split over several declarations stays unresolved when none of them holds the constructor.
- A base type with arguments, such as `class A(int x) : B(x)`, is a constructor call.
- `nameof(...)` is not a call and is left out.
- New reasons replace the combined one: `external_metadata_target` for a member that a referenced library declares, `implicit_member` for a member that the compiler adds to a source type, `dynamic_call` for a delegate or late-bound call, and `missing_type_information` when the receiver, the created type or an argument has an unknown type.
- An error blocks a link only when it lies in the called name or in its arguments, outside the body of a lambda. An error elsewhere in a chain of calls does not.
- Discovery follows up to 512 packages for one project instead of 64. When a project names a version itself, that version is used, as NuGet does, and the plan shows a warning instead of reporting the package as missing.
- Unconditional global usings that a referenced package declares in its own metadata are applied.
- `IsTargetFrameworkCompatible` is evaluated for platform frameworks such as `net11.0-windows`.
- For each `Protobuf` item, the names of the types that the gRPC tool will generate are read from the `.proto` file, if that file is in the approved scope. Without them, `new BasketItem()` in a gRPC service was linked to another class with the same name. The tool itself is never run.

### Implementations and passed methods in C#

- `implements` leads from a type to each source interface that it implements, directly or through a base type or another interface, and from its method to the interface method. A method that a base type supplies is linked too. Interfaces are not listed as implementations of other interfaces.
- `overrides` leads from a method to the source method that it replaces. Members that the compiler adds to a record take no part.
- When a type has several parts, the part that names the base type shows the relation.
- Naming a method without calling it, for example `MapGet("/items", GetItems)` or `Changed += OnChanged`, is a call site of the kind `method_reference`. Its edge has the relation `calls` and the same kind, so a reader can tell it from a call. A name that can mean several methods stays unresolved. Library methods, `nameof` and `-=` are left out.
- The code map page shows overrides like implementations. It says that a method is passed to other code, not that it is called.
- These links mean that the code can run there. They do not say which implementation runs.

### Razor and Blazor

- A `Directory.Build.props` or `Directory.Build.targets` above a project blocks component names only when it sets something that can change them.
- `@using static` adds no component namespace and no longer hides the others.
- A component tag can reach a component of a project that this project references.
- Component tags inside code blocks such as `@if` and `@foreach` are recorded. They used to be left out without a sign.
- Literal `@using` lines in `_ViewImports.cshtml` apply to the views below it.

### Go

- `standard_library_target` marks a function that the loaded standard library declares. `external_target` stays for a package that was not loaded.

## Boundaries

- No target is guessed. A wrong link is worse than a missing one.
- Never restore, build or run the inspected repository, or download a package during a scan.
- An older C# helper still works. Its combined reason counts as `external_or_implicit_legacy`.

**Graphify comparison:** the source review of C# in the [compilation support spec](2026-12-23-csharp-compilation-support.md#upstream-graphify-reference-check) (v0.9.130) and of Go in the [Go spec](2026-12-27-go-source-map.md#graphify-reference-check) (v0.9.129) still apply. Graphify links by syntax and names; this design keeps compiler binding. No runtime comparison was made.

## Acceptance

1. Every category and new reason has a synthetic fixture, with negative cases.
2. On eShop, no C# link differs from the answer key, and every missing one is listed with its cause.
3. Every Blazor tag and view model that names a class or component of eShop is linked, or listed with its cause.
4. Existing tests give the same result as before, except where they asserted the old reasons.
5. The same input gives identical bytes.

## Not established by this work

- C# inside `.razor` and `.cshtml` files.
- The method and path of a route. The map links the handler, but does not name `GET /items`.
- Links that a library makes at run time by type, such as from `mediator.Send(command)` to the handler of that command.
- Other repositories. eShop was used to find these gaps, so it is not an independent test of the result.
- Reasons of the TypeScript compiler profile, which needs a TypeScript package to test.
