# Links between repositories

Status: approved by the owner on 2026-12-28. Slices A to C are implemented; see the plan's checkpoint. [Vietnamese companion](2026-12-28-cross-repository-links.vi.md). [Plan](../plans/2026-12-28-cross-repository-links.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md) and the [layout decision](../decisions/2026-12-18-source-map-layout.md). It builds on the routes of the [Go source map](2026-12-27-go-source-map.md).

## Problem and end-user capability

A project often has a user interface and several servers in separate repositories. Each has its own source map, and each map ends where the code sends an HTTP request. Nobody can follow a button to the server code behind it, or see which screens use a route.

**End-user capability:** a maintainer or an agent follows a request from the function that sends it to the route that receives it, in either direction, across the repositories of one project. The same step lists requests for which no route exists.

The links locate code. They do not explain a rule and are not evidence of one.

## Component contracts

| | Contract |
| --- | --- |
| Input | One map for each repository, built separately, and one file that says which address belongs to which repository. |
| Output | One new map that holds all of them, with a `requests` edge from the sending function to the route. |
| Command | `link --config FILE --output MAP` |
| Adjacent components | `query`, `find` and `walk` read the joined map without a change. |
| Unchanged | The scope and approval of each repository. No repository is read again. |

## Behavior

### Requests in a map

An adapter that reads HTTP requests adds the list `http_calls` to the map. A map without the list says that nobody looked, which differs from an empty list. Each entry has the calling function, the position, and:

- `method`, or null when the source does not settle it;
- `base`, a name for the server address: the source text such as `window.backendUrl`, or the name of a setting in Go; the origin for a full address; empty for an address on the same server;
- `address`, the path with `{}` for each part that is only known at run time, without query and fragment; null when the source does not settle it;
- `conditional`, when the call can send different requests. Each one has its own entry.

Two rules hold for every language:

- A function that passes its own parameter on as the address or method is a wrapper. Record the request at the caller that supplies fixed text, not inside the wrapper. When callers add only run-time values, such as an ID, the request stays at the function that holds the address.
- Test files and code with a syntax error send no requests. The number of definitions and callers that the reader follows is limited, so a wide call tree cannot stop a scan. What is left open counts as unknown.

The TypeScript adapter reads `fetch` and `axios`:

- Follow constants, templates, joined text and functions that return an address, across files.
- Evaluate a condition once, so `id ? put(a) : post(b)` never becomes `put(b)`.
- When a value is one of a few fixed texts by its type, record one request for each.
- A name counts as `axios` only when it is imported from that package, and as `fetch` only when the project does not declare it.

The Go adapter reads the package `net/http`: `NewRequest`, `NewRequestWithContext`, and `Get`, `Head`, `Post` and `PostForm` of the package and of `Client`:

- Follow constants, joined text, `fmt.Sprintf`, trimmed slashes and functions with one result, across packages.
- Follow a variable or a struct field only when the approved code gives it a value in exactly one place and never takes its address. Adding a query to an address does not count as a second value.
- The base is the name of the setting when the code reads one with `GetString`, `Getenv` or `Env`, for example `ORDERS_URL`. Otherwise it is the full name of the field or variable, for example `orders.Client.BaseURL`, so two fields with the same short name stay apart.

### The connection file

The server address is a setting, so the source cannot say which repository answers. A maintainer says it once:

```json
{
  "repositories": {"web": "web.json", "orders": "orders.json"},
  "connections": [{"from": "web", "base": "window.backendUrl", "to": "orders", "prefix": "/v1"}]
}
```

`prefix` is the path that the setting already contains; leave it out when there is none. Paths to maps are relative to the file. For each base without a connection, the command prints the repository and prefix that would link the most requests, and counts only requests whose own fixed text meets fixed text of a route. It never uses a suggestion by itself.

### Matching

A route fits when the method is equal, or the route accepts any, and every part of the path fits:

- fixed text fits equal text or a route parameter; a run-time value fits a route parameter;
- when several routes fit, the one with fixed text at the first difference wins, as in the router of the supported framework;
- a slash at the end is ignored unless two routes differ only by it.

Every request gets one outcome:

| Outcome | Meaning |
| --- | --- |
| Linked | Exactly one route fits. |
| `uncertain_route` | A run-time value meets fixed text, the method is unknown, or several routes fit equally. The candidates are listed and no link is made. |
| `no_route` | The connected repository has no route that fits. |
| `not_connected` | The connection file does not mention the base. |
| `dynamic_address` | The source does not settle the address. |

`no_route` is a lead, not a verdict. The two maps can be from different versions, or the server can register the route in a way that its adapter reports as `dynamic_route`.

### The joined map

- Each node ID and path starts with the repository name, so equal paths stay apart. Each node also names its `repository`.
- Facts, reasons and diagnostics of each map stay as they are. The original provenance of each map is kept under its name, and the digest of each input map is recorded.
- The same inputs produce identical bytes. An existing file is never overwritten.

### Page for the joined map

`view` draws a joined map with the same three views. Name the folder of each repository whose code the page may show:

```text
view --graph joined.json --repo web=<folder> --repo orders=<folder> --output PAGE
```

- A repository without a folder is drawn without its code.
- Each repository has its own area and color. A request between two functions has its own kind of line, and the reader can show only the requests.
- Under a line that sends a request, the page names the route. Selecting it opens the server code. A request without a link says why, for example that no route receives it. These notes are not part of the source text.
- The page for a map of one repository stays as it is.

## Safety limits

- Read only the named maps. Never open a repository, a settings file or a network connection.
- Drop queries, fragments and credentials from addresses.
- The joined map is as private as its most private input. Keep it outside the repositories that not everybody may read.
- The page of a joined map holds source text of several repositories, so it is refused inside each of them, also as the shared `docs/kb/code-map.html`.
- Read a file only from the folder of its own repository, and show it only when its bytes match the digest in the map.

## Alternatives considered

| Option | Result |
| --- | --- |
| **Join finished maps by HTTP address** | Chosen. Each repository keeps its own scope, compiler and version, and the result can be rebuilt without reading code. |
| Scan the parent folder as one repository | One command, but one Git revision and one compiler setting cannot describe several projects, and the HTTP gap stays. |
| Use OpenAPI files | Names each route well, but covers only what somebody wrote down. It can supply routes for a server without an adapter later. |
| Read the address from environment files | Would avoid the connection file, but those files hold secrets and differ for each environment. |

## Graphify reference check

Reviewed at Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`: `global_graph.py`, `cross_repo_calls.py`, `cross_repo_types.py`, `tree_html.py`. This is a source review, not a runtime comparison.

| Topic | Graphify | This design |
| --- | --- | --- |
| Join finished graphs and put the repository name in each ID | Yes | Same |
| Keep nodes apart and add edges only | Yes | Same |
| Write down during the scan what only the join can settle | Yes, for member calls | Same, for HTTP requests |
| One clear match or no link | Yes | Same, and the reason and candidates are kept |
| Link by type and method name, or by shared type | Yes | Not included; separate services share an address, not a type |
| Link an HTTP request to a route | Not found in the reviewed files | Included |
| Which repository answers | Decided by name | Stated by the maintainer |
| Show several repositories | A tree with one root for each repository | One picture with one color for each, and the requests between them |

## Acceptance

1. Synthetic projects cover each request form, wrapper, matching rule and outcome above.
2. In two private user interfaces, 30 requests that were chosen at random and read by hand before the implementation have the expected outcome. In two private servers, all requests were read by hand before, and the map has exactly those.
3. No link in a random sample of the real result points to a wrong route.
4. Following a route upwards reaches the screen that uses it, and a request reaches the code behind the route, with `walk` and on the page.
5. Maps of adapters that do not read requests stay byte for byte the same, apart from the tool version.
6. The existing suite gives the same result as before.

## Later slices

- **Remaining addresses:** addresses that a component receives as a property, and routes that a server registers from a table.

## Not established by this work

- WebSocket, webhooks, queues, OpenAPI files and generated clients.
- `axios.create` instances, other request libraries in both languages, and a proxy that removes a part of the path.
- Go functions with several results, request addresses built with `net/url`, and calls through an interface. Such requests stay unknown or at the function that sends them.
- In TypeScript, two variables with the same text count as one base.
- Requests in Vue, Razor or plain JavaScript files that no TypeScript compiler reads.
- Rules of the KB that span repositories. The KB is still built for one repository.
- Use from the installed plugin.
