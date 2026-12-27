# Source map view plan

Status: approved by the owner on 2026-12-27. Implements the [source map view spec](../specs/2026-12-27-source-map-view.md). [Vietnamese companion](2026-12-27-source-map-view.vi.md).

| File | Change |
| --- | --- |
| `tools/source_map/view.py` | Turn a map and its unchanged sources into page data, then write the page. |
| `tools/source_map/view.html` | The page: three views, search and the code panel. No library. |
| `tools/source_map/__main__.py` | The `view` command. |
| `tests/test_source_map_view.py` | Checks through the `build` and `view` commands. |

1. Write failing tests for names, owners, positions, unnamed functions, exclusions, changed files, unsafe paths, hostile text and both label languages. Use the built-in TypeScript reader and synthetic C# facts.
2. Implement the command until they pass.
3. Open the page for one Go and one TypeScript repository. Compare the number of calls with the map and use each view at a wide and a narrow size, in light and dark mode.
4. Run the existing suite and compare it with the recorded baseline.

Grouping, layout and text coloring stay in the page, because they only affect the display. Everything that can be wrong about the code stays in Python, where tests reach it.

## Risks

| Risk | Response |
| --- | --- |
| The indentation rule names a wrong outer function. | State the measured rate. Keep the exact line on every call. |
| A large repository makes a large page. | Each file is stored once. The existing scan limits also bound the page. |
| The page is shared by mistake and exposes source text. | Refuse an output inside the repository and describe the content in the command help. |

## Checkpoint

- Done. 12 new tests pass on macOS arm64 with Python 3.13. The existing suite gives the same result as the recorded baseline: 382 passed, 71 skipped, and the same 6 failures and 3 collection errors.
- Private Go repository, test files excluded: 4,185 functions and 8,681 calls, equal to the map. Every call position holds the called name.
- Private TypeScript and React repository, test files excluded: 6,035 functions and 7,600 calls, equal to the map. 17 calls have no marked name, because the map points to the object before the name. Their line is still shown.
- Browser check in the built-in Chromium browser: 240 networks with three levels had no overlapping boxes and no errors. The whole map had no overlapping folders. Each view was used at 1360 and 493 pixels, in light and dark mode.
- C#: synthetic facts and a synthetic project only.
- Review fixes: calls of a function to itself, the count of unresolved calls outside every function, and missing levels behind an interface. Checked with a synthetic map in headless Chromium on Windows. The full suite on Windows with Python 3.14: 631 tests run, 559 passed, 72 skipped. Files that have only unresolved calls are now drawn, so the function counts above are from before this change. The private repositories were not measured again.
- Not run: other browsers, a real C# map and any installed-plugin check.
- Next action: owner reviews the diff.
