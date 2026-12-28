# Map commands of the plugin

Status: requested by the owner on 2026-12-28; the owner has not reviewed this text yet. [Vietnamese companion](2026-12-28-plugin-map-commands.vi.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md) and the [runtime setup design](2026-12-21-runtime-setup.md). The commands use the [source map view](2026-12-27-source-map-view.md) and the [links between repositories](2026-12-28-cross-repository-links.md).

## Problem and end-user capability

The installed plugin can create a source map, but nothing in it helps a person or an agent to use one. The commands for that exist only in a clone of this repository.

**End-user capability:** after installing the plugin, a user asks the agent to follow a function or a route, to join the maps of several repositories, or to draw a map. The agent does it with a documented command and does not guess options.

These commands locate code. An answer about a business rule still comes from the reviewed knowledge base through `kb:ask`.

## Component contracts

| Command | Input | Output |
| --- | --- | --- |
| `kb:trace` | One source map or joined map | Matching functions and routes, their callers and what they reach |
| `kb:link` | The maps of several repositories and one connection file | A summary, and one joined map |
| `kb:view` | One map and the folder of each repository | One private page |

- `kb:setup` and `kb:init` create maps as before. This work does not change them.
- Each command starts the engine inside the installed plugin with isolated Python, like the other skills.

## Behavior

- **No compiler and no package.** The three commands only read finished maps, so they need no parser package. They run on Windows, macOS and Linux with Python 3.11 or later.
- **Short answers.** `find`, `query` and `walk` take `--brief`. It prints the name and place of each node and edge as compact JSON, and counts instead of the lists of skipped files, diagnostics and unresolved calls. `kb:trace` always uses it. Without the option the output stays as it is.
- **The source line of each step.** With `--brief`, `query` and `walk` take `--repo` for the folder of the repository, or `NAME=FOLDER` for each repository of a joined map. Each step then shows its source line. A file that differs from the mapped one gives no line and is counted in `changed_files`; a file of a repository without a folder is counted in `files_without_folder`. The rules are those of the page.
- **Names from the page work in a query.** `query` and `walk` accept a name, also the end of a full name, for example `Client.Pay` for `shop/billing.Client.Pay`. When several nodes have the name, `walk` lists a clear name for each and stops.
- **A printed name can start the next search.** A name gets folders in front of it only while it is not clear, for example `contracts/disk.File.Read`. If the full name is still shared, its place follows, for example `save web/a.ts:1`. Nodes that share both the name and the line show their ID.
- **One command for a whole chain.** `walk --behind-interfaces` continues from an interface method to the code that implements it, and back when it walks in. It does the same for an overridden method.
- **Hidden code has a reason.** `view` counts files that changed apart from files of a repository whose folder was not given, and the page says which of the two it is.
- **Look before writing.** `link` without `--output` prints the summary and the suggested connections, and writes nothing. The user confirms which server answers before the agent adds a connection.
- **Only the listed operations.** A skill refuses every other engine command, and every relative path.

## Safety limits

- Read only the maps and repository folders that the user names. Never change a repository. The one file that `kb:view` can write there is `docs/kb/code-map.html`, under the rules of the view.
- For that page the commands start only Git from Program Files on Windows, or `/usr/bin/git` elsewhere, with repository hooks and settings switched off as in `kb:setup`.
- A joined map and its page are as private as the most private repository in them.

## Acceptance

1. Each command works from an assembled plugin that contains no parser package, with isolated Python.
2. The short answer for one route in a joined map of four private repositories is at most a tenth of the previous size and names the same nodes.
3. The skill texts name only options that exist, and `kb:about` lists every skill of the plugin.
4. The existing suite gives the same result as before.
5. Another model answers questions with known answers about synthetic projects from the skill texts alone. The [measurement](../reports/2026-12-28-source-map-measurement.md#another-model-uses-the-commands) has the result.

## Not established by this work

- `kb:setup` for Go, and `kb:setup` or `kb:init` on macOS and Linux. A Go map is still built from a clone.
- An installed release with these commands. A maintainer must assemble and publish it on Windows.
- Invocation inside Codex or Claude Code.
