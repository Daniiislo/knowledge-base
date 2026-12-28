# Links between repositories plan

Status: approved by the owner on 2026-12-28. Slices A to C are done; slice D is not started. Implements the [spec](../specs/2026-12-28-cross-repository-links.md). [Vietnamese companion](2026-12-28-cross-repository-links.vi.md).

Each slice can be verified alone and ends with a reviewable diff.

| Slice | Surfaces | Done when |
| --- | --- | --- |
| A1. Requests in the map | `adapters/javascript/compiler/helper.cjs`, `adapter.py`, `models.py`, `pipeline/batch.py`, `pipeline/assemble.py` | Each request form and wrapper case passes. |
| A2. Join | `tools/source_map/link.py`, `__main__.py` | Matching, outcomes, suggestions and invalid files pass, and acceptance items 2 to 6 have a result. |
| B. Page | `view.py`, `view.html` | One page draws the joined map and follows a request into the other repository. |
| C. Server to server | `adapters/golang/compiler/requests.go`, `main.go`, `adapters/golang/adapter.py`, `pipeline/batch.py` | Requests between the two private servers are linked. |
| D. Remaining addresses | Both compiler helpers | Addresses passed as a component property and routes from a table are linked or reported. |

- Write failing tests first. Test through `build`, `link` and `query`.
- Keep single-use logic inline.
- Slice A needs the routes of the [Go source map](2026-12-27-go-source-map.md), so it lands together with or after its slice 3.

| Risk | Response |
| --- | --- |
| A request is linked to a wrong route. | Link only one clear match. List candidates otherwise. Check a random sample by hand. |
| An address in the source looks fixed but changes at run time. | Follow constants only. A variable that can be assigned again counts as unknown. |
| Different maps are from different versions. | Keep each provenance and describe `no_route` as a lead. |
| Maintainers write a wrong connection. | Print how many requests each connection links and suggest a better one for a base without a connection. |

## Checkpoint

- Measured before the design with a throwaway script: 211 of 257 requests of one private user interface fit exactly one route of its server, and 52 of 74 in a second pair. 16 of 18 requests between two servers fit after adding the prefix that the setting contains.
- Slice A tests: 25 new tests pass on macOS arm64 with Python 3.13, Node 22 and TypeScript 5.7. Breaking any of 29 rules makes at least one test fail. The existing suite, now with the TypeScript tests switched on, has the same failures as `main`, and the 69 Go tests pass.
- Slice A on the private projects: all 30 requests that were read by hand before the implementation have the expected outcome, and 30 more random links are right.

| Requests | First user interface | Second user interface |
| --- | ---: | ---: |
| Found | 288 | 85 |
| Linked to one route | 247 | 64 |
| `dynamic_address` | 16 | 12 |
| `no_route` | 20 | 6 |
| `uncertain_route` | 1 | 3 |
| `not_connected` | 4 | 0 |

- 18 of the 20 requests without a route use the routes that the server registers from a table. The other two and the 6 of the second interface have no route in the checked version of the server.
- Nodes, edges and call sites of both user interface maps equal those of `main`. Two scans and two joins gave identical bytes. Without a connection file entry, the suggestion named the right server for each user interface.
- Found while testing: a wide call tree stopped the scan, and an invisible character in a base made it fail. Both have a test. 1,440 randomly damaged source files did not stop the reader.
- Not run: Windows, Python 3.14, other Node or TypeScript versions, a runtime comparison with Graphify, and the installed plugin.
- Slice B tests: 4 new tests pass, and the existing suite has the same failures as `main`.
- Slice B on the four private repositories: one page with 12,893 functions, 20,186 calls and 311 requests opened without errors on a wide and a narrow screen, in light and dark. In 78 networks no boxes overlap, and the slowest took 140 ms. All 273 requests in the checked files are named under the right line. Selecting a request opens its route, and Back returns.
- The picture of a single repository keeps every position, color and label.
- Found while looking at the page: line numbers left their column when a long line was scrolled sideways. All lines now have one width.
- Not run for slice B: other browsers, and a keyboard or screen reader check of the new parts.
- Slice C tests: 9 new Go tests pass with Go 1.26.0. Breaking any of 20 rules makes a test fail or run out of time. The 69 earlier Go tests pass, and the suite has the same failures as `main`.
- Slice C on the two private servers: the map has all 45 requests that were listed by hand before the implementation, with the same method, base and address. It has one more, which was read before but left out of the list by mistake. All 18 requests from the first server to the second are linked, and all 4 in the other direction. The command suggested both connections, including the prefix, by itself.
- 14 and 5 requests of the servers have an address that comes from a database, a signed storage link or a function that the reader does not follow. 5 go to services outside the four repositories.
- Nodes, edges and call sites of both server maps did not change. Two scans gave identical bytes. 1,080 randomly damaged files did not stop the helper.
- Found while testing slice C: the +N button of the network had disappeared with slice B. It is back, and 114 networks of a single repository equal those from before slice B, buttons included.
- Not run for slice C: Windows, Python 3.14 and Go versions other than 1.26.
- Next action: owner reviews the diff of slices A to C, then slice D.
