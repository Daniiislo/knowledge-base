# Source map view

Status: approved by the owner on 2026-12-27. [Vietnamese companion](2026-12-27-source-map-view.vi.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md) and the [layout decision](../decisions/2026-12-18-source-map-layout.md).

## Problem and end-user capability

A source map is one large JSON file. `query`, `find` and `walk` print parts of it for an agent. A person cannot see how the code connects or judge whether the map is right.

**End-user capability:** a maintainer opens one local page, sees every mapped function, follows calls through several levels and reads the line that makes each call. It works for each language that the source map resolves calls for, without code for that language in the page builder.

The page shows the map. It does not explain a rule and is not evidence of one.

## Component contracts

| | Contract |
| --- | --- |
| Input | A map from `build`, and the repository that it describes. |
| Output | One new HTML file that needs no network and no server. |
| Command | `view --graph MAP --repo ROOT --output PAGE [--exclude PATTERN]... [--language en\|vi]`. A joined map takes one `--repo NAME=ROOT` for each repository; see [links between repositories](2026-12-28-cross-repository-links.md#page-for-the-joined-map). |
| Unchanged | The map format, every adapter and the existing commands. |

## Behavior

### What the page draws

- Draw each named function, method and constructor, and any other declaration that starts or receives a call, such as a C# property or a callable variable. Name a member after its owner, for example `Order.Pay`.
- Draw a call that starts outside every function under its file.
- Draw `implements` between two methods when the map has it. Mark the methods of an interface.
- Count the calls that the map could not resolve, and show the count on the function or file that makes them. Do not draw a line for them.
- Show a function that calls itself as its own caller and callee.
- Leave out files that match `--exclude`, for example `*_test.go`.

A call inside an unnamed function, such as a click handler, belongs to the nearest named function around it. The map does not record that function, so the builder finds it by indentation. In a private TypeScript repository, 3,501 of 8,629 calls start in an unnamed function. The rule agreed with the syntax tree for 3,458 of them. The line of the call is always exact.

### Three ways to look

- **Whole map:** each dot is a function, grouped by file and folder. Colors show up to six folder groups, which the page derives from the paths.
- **Network:** one, two or three levels of calls from or to a function. Reaching the code behind an interface does not use up a level.
- **List:** direct callers and callees in source order.

An empty search suggests the functions that call the most others, because the most called ones are usually small helpers. Each view shares the search box and a code panel. The panel opens the file at the function, marks the lines that make the selected call and links each resolved call to its target.

### Source text

- Show the text of a file only when its bytes match the digest in the map. Otherwise show the function without code and report the number of changed files. Positions from an older version would mark the wrong line.
- Read only the paths that the map lists. Refuse links and paths that leave the repository.

## Safety limits

- The page contains private source text. Refuse an output inside the repository, and never overwrite a file. The one exception is `docs/kb/code-map.html`, approved with [one folder for the KB](2026-12-27-whole-repository-kb.md#4-keep-everything-in-one-folder): it is written only when Git already tracks every file on the page and its quoted content is committed in `HEAD` (allowing CRLF/LF checkout differences), a new page replaces the old one, and it links "KB check" beside it. The page is called "Code map".
- Treat source text and names as text only. The page blocks all network requests through its content security policy.
- The builder never runs the inspected code or its tools.
- The same map, sources and options produce identical bytes.

## Alternatives considered

| Option | Result |
| --- | --- |
| **One page from the shared map format** | Chosen. Every adapter already returns the same records. |
| Record the end of each function in every adapter | Exact function boundaries, but it changes four adapters and the map format. Showing the whole file at the right line needs neither. |
| A local web server | Can load large projects in parts. Adds a process and a port, which the current size does not need. |

## Graphify reference check

Reviewed at Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`: `graphify/exporters/html.py`. This is a source review, not a runtime comparison.

| Topic | Graphify | This design |
| --- | --- | --- |
| One HTML page with the graph data inside | Yes | Same |
| Search, and a panel for the selected node | Yes | Same |
| Drawing library | vis-network from a public CDN, with an integrity check | None; the page makes no request |
| Large graphs | A canvas view or groups above 5,000 nodes | The whole map is always a canvas |
| Grouping | Detected communities | File and folder, which a reader can find in the repository |
| Position | Physics simulation of nodes | Fixed circles by folder and file; the same map gives the same picture |
| Source text | File name only | The file at the called line |

## Acceptance

1. A map from the built-in TypeScript reader and a map with C# declaration kinds both produce a page with the right names, calls and positions.
2. Every marked call position in the page holds the called name in the source text, also after non-ASCII characters.
3. A changed file, a missing file, a link and a path outside the repository never reach the page.
4. Source text cannot add markup or start a request.
5. On one private Go repository and one private TypeScript repository, the page opens without errors in the three views, and the number of calls equals the map.
6. The existing suite gives the same result as before.

## Not established by this work

- C# with a real Roslyn scan. The C# case uses synthetic facts, because the Roslyn helper is packaged for Windows x64 only.
- `implements` for C# and TypeScript. Their adapters do not record it between methods.
- Languages without an adapter, such as Java, Python and PHP.
- Links between files only, such as CSS or Markdown imports.
- Use from the installed plugin. The command runs from this repository; the plugin runner does not offer it yet.
