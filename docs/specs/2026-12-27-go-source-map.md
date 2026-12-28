# Go source map

Status: approved by the owner on 2026-12-27, including both owner decisions. Slices 1 to 3 are implemented; see the plan's checkpoint. Slices 2 and 3 clarified the accepted text; see [Refinements from slice 2](#refinements-from-slice-2) and [Refinements from slice 3](#refinements-from-slice-3). [Vietnamese companion](2026-12-27-go-source-map.vi.md). [Plan](../plans/2026-12-27-go-source-map.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md), the [compiler adapter decision](../decisions/2026-12-18-source-map-compiler.md) and the [layout decision](../decisions/2026-12-18-source-map-layout.md).

## Problem and end-user capability

A `.go` file currently becomes one file node with the reason `unsupported_language`. A maintainer who builds knowledge for a Go server must find handlers, services and implementations by text search.

**End-user capability:** a maintainer scans approved Go folders and follows a capability from an HTTP route to its handler, through the services it calls, and across an interface to the types that implement it. The knowledge builder uses this to find the code to read. The map does not explain a rule and is not evidence of one.

## Component contracts

| | Contract |
| --- | --- |
| Input | Approved, Git-tracked `.go` and `go.mod` files, read as bytes by the existing batch pipeline. A trusted Go installation outside the inspected repository supplies the standard library source. |
| Output | Existing node, edge, call-site and diagnostic records, plus the `route` declaration kind and the `implements` relation. |
| Consumers | `query`, `find`, `walk`, `record-map` and `prepare`, without a command change. |

## Approach

A small helper written in Go parses the approved files and checks their types with `go/parser` and `go/types` from the standard library. It has no third-party dependency. Python starts it as a batch adapter, as it does for the TypeScript compiler, and validates everything it returns.

Third-party packages are not loaded. The helper replaces each one with a stand-in package and continues past the resulting type errors. The stand-in holds only the names of the types that approved methods, structs and interfaces use.

### Alternatives considered

| Option | Result |
| --- | --- |
| **`go/types`, without third-party packages** | Recommended. Exact targets, no download and no new package. Needs a trusted Go installation. |
| `go/types`, with third-party packages | The same in-repository calls in the measurement below. Slower, and depends on a module cache that matches the project. |
| Tree-sitter with name and receiver rules | Needs no Go installation. Adds a grammar dependency and duplicates type rules that the Go library already implements. |

### Feasibility measurement

A throwaway probe compared both `go/types` options on two private Goravel servers on 2026-12-27. Test files were excluded. A call matches when its position and its target are the same in both runs.

| | Server A | Server B |
| --- | ---: | ---: |
| Non-test Go files | 527 | 156 |
| Calls to in-repository functions, with third-party packages | 8,684 | 1,915 |
| The same calls found without them | 8,683 | 1,915 |
| Different targets | 0 | 0 |
| Time without / with third-party packages | 10.5 s / 50.7 s | 7.9 s / 42.9 s |
| Literal route registrations with a resolved handler | 322 of 323 | 91 of 92 |

This shows that omitting third-party packages costs almost nothing on these two projects. It does not measure other projects, test files, route prefixes or `implements` edges. The baseline is the static type checker, not runtime behavior.

## Behavior

### Declarations and calls

- Emit functions, methods, structs, interfaces, other named types, type aliases, struct fields, interface methods, package-level variables and constants, each with its owner.
- Emit a `calls` edge only when the type checker identifies a function or method declared in the approved files. A call through an interface points to the interface method.
- Omit type conversions and built-in functions, because they are not calls to source code.
- Keep every other call as unresolved with one reason: `standard_library_target`, `external_target` for a package that was not loaded, `dynamic_call`, `missing_type_information` or `outside_scope`.
- Attribute a call inside a function literal to the enclosing declaration. A call in a package-level initializer belongs to the variable, or to the file when there is no variable.
- Emit `imports` as namespaces, as C# does.

### Modules, tests and build constraints

- Each approved `go.mod` starts a separate module at its folder. Two modules in one repository may use the same module path, and their packages must never mix.
- Without an approved `go.mod`, resolve calls inside one package only and report `module_context_missing`.
- `go.work`, `vendor` and `replace` are not followed. Affected calls stay unresolved.
- Check `_test.go` files together with their package. Their calls can reach production code, but production code never points to a test declaration.
- Evaluate build constraints for one stated platform: `linux/amd64` with cgo off by default, with optional settings for another platform or tags. A file outside that platform keeps its file node and gets the diagnostic `excluded_by_build_constraint`. The map identity records these settings.
- A damaged or unfinished file gets `syntax_error` at its real position and does not stop the scan. Its valid parts are kept. Without a package name, it keeps only its file node. A module or import path that is empty, unprintable or longer than 1,024 bytes is ignored. An identifier longer than 4,096 characters is still refused.

### Interface implementations

- Emit `implements` from a type to an interface, and from its method to the interface method, when `types.Implements` confirms it. Both must be declared in the approved files.
- Skip empty interfaces and interfaces used only as type constraints. If a type or an interface embeds something that was not loaded, emit no edge and report it.
- An `implements` edge means that a type can be used there. It does not say which type runs.
- Compare types and interfaces of one module only, or of one package when no `go.mod` is approved. Test types can implement production interfaces, but no edge leads from production code to a test declaration.
- A missing package's type matches only the same import path and name. If a signature still contains an unknown type, emit no edge.
- Report `implementation_context_missing` for an embedded type or a signature that was not loaded, and `generic_implementation_unsupported` for a generic type or interface. Compare a type or interface that embeds one instance, such as `Repo[int]`, normally.
- Link a method to its type with `method` even when they are in different files.
- Do not compare a type, an interface or a method signature that contains a syntax error, or a type that takes methods from one. Report `implementation_context_missing`. An error inside a function body does not matter.

### Refinements from slice 2

The first three bullets above were accepted before the implementation. Slice 2 kept them and added the last five. Details:

- **Names of missing types.** The type checker treats every unknown type as the same type. With empty packages, `Save(a.X)` therefore matched `Save(b.Y)`. The table shows the effect on the two private servers. The baseline loads all third-party packages.

| Type and interface pairs, test files excluded | Server A | Server B |
| --- | ---: | ---: |
| Baseline | 117 | 30 |
| Empty packages: found / wrong | 2,411 / 2,294 | 111 / 81 |
| Empty packages, signatures with unknown types skipped: found / wrong | 106 / 0 | 30 / 0 |
| Stand-in packages with type names: found / wrong | 117 / 0 | 30 / 0 |

- **Generics.** `types.Implements` does not define a result for a generic type without type arguments.
- **"Interfaces used only as type constraints"** means interfaces that Go allows only as constraints, such as `interface{ ~int }`. An interface with methods only is compared, even if the project uses it as a constraint.
- **Interfaces are not listed as implementations of other interfaces.** A type that satisfies both gets an edge to each.
- **Types declared inside a function** have no declaration in the map, so they get no edge.
- **A test type in package `p` whose methods use types of `p`** gets no edge to an interface in a package that imports `p`. Go does not let the tests inside `p` import that package.

### Goravel routes

- Recognize route calls by the import path `github.com/goravel/framework/contracts/route` and the `facades.Route()` call, never by a method name alone.
- Emit a `route` declaration named with the method and full path, for example `POST /v1/orders/{id}/pay`. Its call site has the kind `route_handler` and points to the handler.
- Combine prefixes through `Prefix`, `Middleware`, `Group` and functions that receive the router as an argument. A function called with two prefixes yields two routes.
- Accept string literals and constants. When a method, path or handler is computed, emit no route and report `dynamic_route`.
- Middleware is recorded as call sites, not as an authorization rule.

### Refinements from slice 3

The five bullets above were accepted before the implementation. Slice 3 kept them. Details:

- **How a path is found.** The helper follows the statements of each function in order and carries the prefix along. It also carries constants that a caller passes, so `register(router, false)` does not get the routes after `if !all { return }`. It never runs the code.
- **Which router counts.** The router comes from `facades.Route()` of the framework, or from any value of the type `Route` in the contracts package, such as a project's own `facades.Route()`. A value of the type `Router` can already carry a prefix, so its routes stay unknown until a caller supplies it.
- **Paths** follow the Gin driver of the framework: one slash between parts, repeated slashes removed and a slash at the end kept.
- **Conditions.** A route inside a condition, a loop or a function value, or after an early return, is marked `conditional`.
- **Handlers.** A handler written at the route has no declaration, so the route stays without a target and with the reason `inline_handler`, which the resolution summary counts as `adapter_limit`. A handler that was not loaded keeps its route and gets the reason of an unresolved call. A handler held by a variable or returned by a call is computed.
- **`Resource`** becomes its six routes: `GET`, `POST`, `GET /{id}`, `PUT /{id}`, `PATCH /{id}` and `DELETE /{id}`.
- **A function with a syntax error** makes no routes, because the parser can move a statement into another group. Its registrations are reported as `dynamic_route`.
- **Not covered.** Test files, static files and `Fallback` make no routes. A router passed to code outside the approved files is not followed and not reported. The map does not check that something calls the function that registers a route. It lists a middleware call under the function that contains it, not per route.

## Safety limits

- Never run, build, restore, test or generate the inspected project, and never run its toolchain directive.
- Start the helper from a trusted absolute path with a stripped environment, no network settings and no inherited Go settings. The helper reads source from its input and opens files only under the trusted Go installation.
- Refuse a helper or a Go installation inside the inspected repository.
- Apply the existing file and batch size limits, a time limit and strict validation of the helper's output. If the helper fails, write no graph.
- Without the Go adapter, `.go` files keep today's `unsupported_language` result, so existing mixed scans do not start failing.
- The same input, settings and Go version produce identical bytes.

## Graphify reference check

Source reviewed at Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`: `graphify/extractors/go.py`, `graphify/go_dispatch.py` and the Go helpers in `graphify/extractors/resolution.py`. This is a source review, not a runtime comparison.

| Topic | Graphify | This design |
| --- | --- | --- |
| Separate extraction and assembly | Yes | Same |
| Call targets | Tree-sitter plus rules for receivers, fields and imports | The Go type checker |
| Interface implementations | Compares method names; confidence falls as candidates grow | Compares full signatures; no edge when types are incomplete |
| Interface with more than 10 matching types | Skipped, because name matches say little by then | Kept, because every match is checked |
| Method that comes from an embedded type | Not matched | Matched; the edge starts at the method that is promoted |
| Interface that embeds an unknown interface, is empty or has a type set | Skipped | Same; the unknown one is also reported |
| Recorded result | `dispatches_to` between methods only | `implements` between the types and between the methods |
| Method values passed as arguments | Recorded as indirect calls | Only for route handlers in this version |
| Goravel routes | An indirect call from the registering function to a method value such as `s.Handle`; no method or path | Route declarations with the method, the full path and the handler |

## Acceptance

1. Synthetic fixtures cover every rule above, including negative cases: same-named methods, shadowed names, two modules with one path, missing `go.mod`, test-only declarations, excluded platforms and dynamic routes.
2. No fixture produces a wrong target. An unresolved result with the right reason is acceptable where this spec allows it.
3. On the two private servers, at least 99% of the in-repository calls found with third-party packages are present, with no different target. Test files are included this time.
4. On each private server, 20 routes chosen before the run match the source by method, full path and handler.
5. Existing graph output for other languages stays byte-identical, except for the tool digest.
6. Two runs on unchanged input produce identical bytes.
7. The same synthetic fixture runs through Graphify, and both outputs are compared with the source.

Only sanitized counts from private projects may be published here.

## Not established by this work

- Edges between a UI and a server, or between two servers, over HTTP.
- One map that combines Go with a second explicitly selected compiler, such as the one that TSX requires. The command accepts one explicit adapter today.
- Several repositories in one scan.
- Other Go web frameworks.
- Packaging in the installed plugin and its `setup` flow, which support Windows x64 only.
- A measured benefit for knowledge building. That needs a comparison with and without the map on the same capability.

## Decisions for the owner

1. Use the Go standard library type checker and require a trusted Go installation.
2. Allow one additive, language-neutral record for cross-file `implements` edges in the shared model and assembly. The layout decision says that a new adapter does not modify assembly, so this is an explicit exception.
