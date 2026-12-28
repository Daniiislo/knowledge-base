# Go source map plan

Status: approved by the owner on 2026-12-27. Slices 1 to 3 are done; slice 4 is not started. Implements the [Go source map spec](../specs/2026-12-27-go-source-map.md). [Vietnamese companion](2026-12-27-go-source-map.vi.md).

Each slice can be verified alone and ends with a reviewable diff. Stop after a slice if its checks fail.

## Before slice 1

- Obtain approval for the spec and its two owner decisions.
- Obtain approval to install the three packages already pinned in `tools/source_map/requirements.txt` into a virtual environment outside the repository. The adapter catalog imports `tree_sitter`, so no build command starts without them.
- Record the current test result as the baseline, including existing failures caused by the platform or Python version.

## Slice 1: declarations, calls and modules

| File | Change |
| --- | --- |
| `tools/source_map/adapters/golang/compiler/main.go`, `go.mod` | Helper that reads JSON from standard input, checks types and writes JSON facts. Standard library only. |
| `tools/source_map/adapters/golang/adapter.py` | Trusted paths, stripped environment, limits, output validation and compiler identity. |
| `tools/source_map/adapters/catalog.py` | Register the explicit `go-types` profile for `.go` and `.mod`. No default adapter. |
| `tests/test_go_adapter.py`, `tests/fixtures/go/` | Synthetic modules and expected facts. |

1. Write failing tests through the `build` and `query` commands for one two-package module.
2. Implement the helper and the adapter until they pass.
3. Add negative cases for names, shadowing, embedding, generics, test files, build constraints, two modules with one path, a missing `go.mod` and a syntax error.
4. Add safety cases: a helper or Go installation inside the repository, invalid helper output, a timeout and a size limit.
5. Compare other languages' output before and after the change.

The profile takes `helper` and `goroot`, with optional `goos`, `goarch` and `tags`. A maintainer builds the helper once with a documented `go build` command. The scan itself never compiles anything. The `.mod` suffix applies only to files named `go.mod`; another `.mod` file keeps its file node and gets a diagnostic.

**Done when:** all synthetic cases pass, and acceptance items 3, 5 and 6 of the spec hold for calls.

## Slice 2: interface implementations

| File | Change |
| --- | --- |
| `tools/source_map/models.py`, `pipeline/batch.py`, `pipeline/assemble.py` | One optional record for a relation between declarations in two files, validated like a call target. |
| Helper, adapter and tests | `implements` facts with their negative cases. |

1. Test a pointer receiver, a value receiver, an embedded type, a same-named method with another signature, an empty interface and a type constraint.
2. Confirm that `walk` reaches an implementation from an interface method with `--direction in`.
3. Confirm that output for other languages stays byte-identical.

**Done when:** every synthetic case passes, and 10 interfaces chosen in advance on a private server match the source.

## Slice 3: Goravel routes

1. Test literal and constant paths, nested prefixes, middleware chains, `Group` closures, a router passed to a function, a function used with two prefixes, a dynamic route and an unrelated type with a `Get` method.
2. Add route extraction to the helper as a separate pass over checked files.
3. Check the 20 routes per private server that were chosen before the run.

**Done when:** acceptance item 4 holds and no synthetic route has a wrong path or handler.

## Slice 4: comparison and documentation

1. Run the same synthetic fixture through Graphify in a separate environment. Record matches, deliberate differences and unverified items. This needs approval for its Go grammar package.
2. Document how to build the helper and scan a Go module in `README.md`.
3. Record the accepted compiler choice in `docs/decisions/`, with a Vietnamese companion.
4. Check the final diff against the spec, and report what ran and what did not.

## Risks

| Risk | Response |
| --- | --- |
| A missing third-party type hides an in-repository call. | Keep the 99% check and the reason `missing_type_information`. Loading third-party packages is a later option that needs approval. |
| Results differ between Go versions. | Record the Go version in the map identity. Test one stated version. |
| Loading the standard library takes several seconds. | Accept it in this version. The measured scans took about 10 seconds. |
| Route rules do not cover another project's style. | Report `dynamic_route` instead of guessing. |

## Working rules

- Keep single-use logic inline. Extract a function only for real reuse or when the runtime requires one. Never extract one for a test.
- Keep private project names, paths and code out of the repository and test fixtures.
- Commit, push, open a pull request or install a package only after explicit owner approval.

## Checkpoint

- Accepted decisions: the spec, both owner decisions and the installation of the three pinned packages outside the repository.
- Slice 1 tests: 34 Go tests pass on macOS arm64 with Go 1.26.0 and Python 3.13. The existing suite gives the same result as before the change: 382 passed, 6 failed, 3 collection errors, 71 skipped. The existing failures come from the platform, the Python version or a missing Roslyn configuration.
- Private servers, test files included: 12,185 of 12,190 and 2,300 of 2,300 in-repository calls match the baseline with third-party packages, with no different target. Four of the five missing calls go through an unnamed interface, which has no declaration to point to. The fifth depends on a third-party type.
- Slice 2 tests: 51 Go tests and 6 shared adapter tests pass on the same machine, 19 of them new. Breaking any of eight interface rules makes at least one test fail. The existing suite gives the same failures as before; its two extra passes are the new shared tests.
- Slice 2 on the private servers, test files excluded: 117 of 117 and 30 of 30 type and interface pairs match the baseline with third-party packages, with no wrong pair. Ten interfaces chosen before the implementation were also compared with a text search of the source. Every edge was correct. The types that matched by name only had another signature or were text inside a string, except one test type that cannot import the package of the interface.
- Slice 2 kept slice 1 results: 12,186 of 12,190 and 2,300 of 2,300 calls match, one more than before, because the type of the fifth call now keeps its name. Conversions to a missing type that a declaration names are no longer listed as unresolved calls. Every method now has an owner, also across files.
- Repeated scans were identical. Output for Markdown, JavaScript and TypeScript fixtures stayed the same apart from the tool digest.
- Known limits: the servers report 66 and 12 types that embed a missing type, mostly database models. `query` prints every diagnostic of the map, so its output grows by that number of entries.
- Review fixes after the slice 1 merge: an unfinished file, a `//line` comment before a syntax error, or an unusable module or import path no longer stops the scan. Without slice 2, 38 Go tests run on Windows x64 with Go 1.26.12 and Python 3.14; three of them use a POSIX stand-in and are skipped there.
- Slice 2 after that merge: a damaged interface or method signature could match on its valid part, for example when Git conflict markers cut an interface short. Such declarations are now reported instead of compared. All 56 Go tests pass on macOS arm64, and the maps of both private servers did not change.
- Slice 3 tests: 69 Go tests pass on macOS arm64 with Go 1.26.0 and Python 3.13, 13 of them for routes. Breaking any of ten route rules makes at least one test fail. The existing suite gives the same failures as before. 4,000 randomly damaged route files did not stop the helper.
- Slice 3 on the private servers: the 20 routes per server that were chosen and read by hand before the implementation all match by method, full path and handler. A separate text-based reader found 336 and 92 routes. The map has all of them, and three more that are split over two lines and were confirmed in the source. Two of the 431 routes have an inline handler.
- One server registers 17 routes from a table in a loop. The map reports the four registration lines as `dynamic_route` and names none of the 17.
- Controller methods without a known caller fell from 290 to 22 on the larger server: the 17 table handlers, four methods of error types and one handler without a route. Results of slices 1 and 2 did not change, and the scan time stayed the same.
- Slice 3 on top of the [source map resolution](2026-12-28-source-map-resolution.md) change: all 69 Go tests pass, and the suite has the same failures as `main`. In the maps of both private servers only one thing changed: library calls now use the reason `standard_library_target`.
- Not run: slices 2 and 3 on Windows or Python 3.14, Go versions other than 1.26, the Graphify comparison, C# output with Roslyn and any installed-plugin check.
- Part of slice 4 is done: the [user guide](../GUIDE.md#go) explains how to build the helper and scan a Go project, and the [measurement](../reports/2026-12-28-source-map-measurement.md) repeats the checks of all three slices on the final code.
- Next action: owner reviews the slice 3 diff, then slice 4.
