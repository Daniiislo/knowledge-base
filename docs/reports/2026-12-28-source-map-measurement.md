# Source map measurement

[Vietnamese companion](2026-12-28-source-map-measurement.vi.md). Measured on 2026-12-28 with the working tree of `feat/go-routes`, which contains routes, links between repositories and the plugin commands.

This report measures map correctness, speed, whether an agent can use the map commands, and how many tokens it needs with and without a map. It does not measure answers from a knowledge base.

## What was measured

Four private repositories of one project: two user interfaces in TypeScript (603 and 180 files) and two Goravel servers (705 and 176 Go files). Names and source text stay private. Each result is compared with an answer that does not come from the map.

## Correctness

| Facts in the map | Independent answer | Expected | Found | Wrong |
| --- | --- | ---: | ---: | ---: |
| Go calls, server A | Full type check with all third-party packages | 12,190 | 12,186 (99.97%) | 0 |
| Go calls, server B | The same | 2,300 | 2,300 (100%) | 0 |
| Go types that implement an interface, A and B | The same | 147 | 147 (100%) | 0 |
| Routes, A and B | A separate text reader, and 40 routes read by hand | 428 | 428 (100%) | 0 |
| TypeScript calls, interface A | The project's own compiler settings and packages | 8,176 | 8,167 (99.9%) | 0 |
| TypeScript calls, interface B | The same | 1,670 | 1,662 (99.5%) | 1 |
| HTTP links between the four repositories | A second matcher that uses the routes of the text reader | 333 | 333 (100%) | 0 |

- The one wrong TypeScript call goes through a property that two functions in one list provide. The map names one of them and the compiler the other.
- The map has three more routes than the text reader. They are split over two lines and were confirmed in the source.
- 17 routes of server A are registered from a table. The map reports the four lines as `dynamic_route` and names none of them.
- 26 requests have no route in the map. The second matcher finds none either.
- The text of both interfaces has 333 places that send a request. All are recorded, directly or at the caller of a wrapper, except one that is a code sample inside a text.
- The team's own OpenAPI file lists 75 operations of server A. 60 are in the map. 13 belong to the table. Two have an address in the file that differs from the code.

### TypeScript calls that were missing at first

The first measurement found 7,765 calls (95.0%) of interface A and 1,461 (87.5%) of interface B. Two rules closed most of the gap, still without loading a package:

| Cause | Missing before, A | Missing before, B | Rule |
| --- | ---: | ---: | --- |
| A component with content between its tags. Without the types of React, the compiler reports a type error there. | 105 | 128 | Only a syntax error leaves a component open. |
| A function that `useCallback` of React keeps, also through the object that a hook returns. Its type is unknown without the packages. | 306 | 80 | The reader follows the name to that function through constant values, for at most 8 steps. |
| Still missing | 9 | 7 | |

- Of the 16 that remain, 6 are components that the program picks from data, 6 use a function kept by `useMemo` or in a value that can change, and 4 have a type error at the call. They stay open as `unresolved`.
- No link of the earlier maps was lost, and the one wrong call is the same as before.
- Interface A then received 68 more commits. The rules were not written with that version. The map has 8,421 of its 8,430 calls (99.9%) and none is wrong. Its 19 new HTTP requests all reach a route, and the second matcher confirms every link.
- Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`, was reviewed for these two rules in `graphify/extractors/engine.py`, `graphify/extractors/resolution.py` and `graphify/extract.py`. It also links a component from its opening tag and leaves out tags that start with a lowercase letter. It links by name, and it skips a tag with a dot such as `<icons.Close>`. This reader links only what the compiler resolves, which includes such a tag when `icons` is a module. A search for `useCallback` in the three files has no match. This is a source review. Graphify was not run on the same fixture.

### Checks of the corrections

- New tests cover the TypeScript rules and the short answers. Breaking any of 20 rules makes at least one test fail.
- The complete suite has the same 9 failures as `main`, and the 69 Go tests and the 25 request tests pass. The plugin tests also pass on Python 3.11.
- Two scans of both interfaces gave identical bytes. 1,224 randomly damaged files in 24 scans did not stop the reader.

## Speed and memory

Apple M1 with 16 GB, macOS, Python 3.13, Node 22, Go 1.26. Median of three runs, one command at a time. Interface A is the later version with 614 files.

| Step | Time | On `main` | Python process | Result |
| --- | ---: | ---: | ---: | ---: |
| Scan interface A, 614 files | 5.0 s | 5.0 s | 0.5 GB | 39 MB |
| Scan interface B, 180 files | 2.0 s | | 0.3 GB | 6 MB |
| Scan server A, 705 files | 10.3 s | 10.1 s | 0.3 GB | 37 MB |
| Scan server B, 176 files | 5.5 s | | 0.1 GB | 8 MB |
| Join the four maps | 1.7 s | | 0.5 GB | 98 MB |
| Create the page of the four repositories | 1.6 s | | 0.6 GB | 14 MB |
| `find`, `query` or `walk` in the joined map | 0.5 to 0.9 s | | 0.4 GB | |

The page with 12,893 functions loads in 0.6 s in the browser of the desktop app. The slowest of 78 networks took 0.14 s.

### Larger projects

Copies of the same code in one repository show how a scan grows:

| Size | Interface A, files | Time | Compiler memory | Server A, files | Time |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 time | 614 | 5 s | not measured | 705 | 10 s |
| 2 times | 1,228 | 9 s | 0.8 GB | 1,412 | 15 s |
| 3 times | 1,842 | 14 s | 1.0 GB | not measured | |
| 4 times | 2,456 | 18 s | 1.3 GB | not measured | |
| 5 times | 3,070 | 21 s | 1.5 GB | not measured | |

On `main` the TypeScript compiler may use 768 MB, and a scan with about 1,800 files fails there. The limit is now 3 GB. The largest case holds 29.7 MB of source, close to the 32 MB that one scan accepts for each language, and uses half of the new limit. The limit for Vue files stays at 512 MB and was not measured.

### What an agent has to read

| Question in the joined map | Before | With `--brief` | With source lines |
| --- | ---: | ---: | ---: |
| Callers and callees of one route | 47.1 kB | 0.6 kB | 0.7 kB |
| Search with 5 results | 43.4 kB | 0.8 kB | |
| Follow a function for three levels | 68.4 kB | 5.0 kB | 6.2 kB |

All answers name the same nodes. The rest was a list of every skipped file and every diagnostic of the map, and long IDs.

## Another model uses the commands

DeepSeek V4.1 Flash ran in opencode with three small synthetic repositories, their maps and the skill texts. It saw no private code and could start only the plugin commands and file reads. The expected answers were known before.

| Task | Result | Tool calls, first run | After the corrections |
| --- | --- | ---: | ---: |
| Which screens reach a function two servers away | Correct | 30 | 15 |
| What runs behind a route, through an interface | Correct | 20 | 13 |
| Can an unused route be removed | Correct, with the warning that the map is no proof | 21 | 19 |
| Join three maps and list requests without a route | Correct | 15 | 11 |
| Draw the page without one repository | Correct file, wrong explanation of three hidden files; right after the correction | 9 | 22 |
| Which routes and screens reach an implementation | Correct | not run | 10 |
| Find code from a description | Correct | 10 | 16 |

Each task ran once for each version, so the number of tool calls is only an indication. The runs led to these corrections:

- `walk` accepts a name and not only an ID, so one command replaces a chain of queries.
- `walk --behind-interfaces` continues through an interface. Before, the model asked in the wrong direction and believed that no implementation exists.
- The page and its summary tell files that changed from files of a repository that was left out.

## Tokens with and without a map

The same model answered the same questions about a public Go framework (goravel/framework v1.18.0, 498 files without tests). One agent had the plugin and a map, the other had only file reads and text search. Both could read all the code. The expected answers were written down before the runs and checked in the source. Each number is the median of the runs. Creating the map took 18 seconds and no tokens.

| Question | Runs | Tokens, code only | Tokens, with map | Change | Tool calls | Complete answers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| What a change to a storage method affects | 3 | 917,000 | 348,000 | -62% | 39 → 20 | 3 of 3 → 3 of 3 |
| Which session, login and middleware code reaches a helper | 3 | 432,000 | 225,000 | -48% | 22 → 12 | 3 of 3 → 3 of 3 |
| What depends on a helper, up to the service providers | 3 | 355,000 | 341,000 | -4% | 20 → 16 | 3 of 3 → 3 of 3 |
| How the start of an application reaches a function | 3 | 526,000 | 1,095,000 | +108% | 30 → 30 | 3 of 3 → 3 of 3 |
| Which login methods reach a private method | 6 | 532,000 | 339,000 | -36% | 28 → 17 | 6 of 6 → 6 of 6 |
| What a change to a file helper affects | 6 | 571,000 | 545,000 | -5% | 28 → 25 | 4 of 6 → 6 of 6 |
| What runs behind a logout | 6 | 467,000 | 341,000 | -27% | 27 → 15 | 6 of 6 → 6 of 6 |
| What starts a clean-up timer when an application runs | 6 | 579,000 | 855,000 | +48% | 30 → 28 | 4 of 6 → 6 of 6 |
| **All eight** | 36 | 4,379,000 | 4,090,000 | -7% | 222 → 162 | 32 of 36 → 36 of 36 |

- **Overall the map does not clearly save tokens.** The sum of the medians is 7% lower and the sum of the means 3% lower. Runs of one question differ by a factor of two or more, so this is no real difference.
- **It depends on the question.** For the six questions about who uses something, what a change affects or what a function reaches, the sum is 35% lower. For the two questions about how an application starts, it is 76% higher: the map gives the chain of calls in one answer, and the agent then still reads how the parts are registered. This grouping was made after the runs.
- **The answers with a map were complete more often.** Without it, two answers missed that the start of a session is affected, and two missed that a request can start the timer. Complete means that every expected function or file is named. In both groups at least 98% of the cited lines exist and hold code.
- About 90% of all tokens are earlier text that the model reads again from its cache at each step. New input is 17% lower with a map and output is 15% higher. What that costs depends on the prices of the model.
- With a map, a run took longer: 75 seconds instead of 58 for the median of a question, on average.
- The last four questions were also used to improve the commands, the first four were not. With the first version of the commands, the medians of the last four add up to 2,815,000 tokens (three runs each); now they add up to 2,080,000. Three changes came from those runs: each step shows its source line, every printed name can start the next search, and a name before the folder of a single repository is accepted.

Limits: one model, one public Go project of medium size, eight questions. A larger project, several repositories or another model can give another result.

## Not measured

- C#, Vue, Razor and scripts. Earlier reports cover C# on a public repository.
- Windows, Python 3.14, and an installed release in Codex or Claude Code.
- Tokens for a TypeScript project, for joined maps, and with another model.
