# User guide

[Vietnamese](GUIDE.vi.md) · [README](../README.md) · [Measured quality and speed](reports/2026-12-28-source-map-measurement.md)

The plugin gives a coding agent two things: a **source map**, which says where code is and how it connects, and a **knowledge base**, which explains reviewed rules with their sources.

## Commands

Type `/kb:<name>` in Claude Code. In Codex, type `$` and choose `kb:<name>`. Every command starts only when you ask for it.

| Command | Ask for it when you want to | It needs |
| --- | --- | --- |
| `kb:setup` | prepare the tools and create the source map of a project | Windows x64, Git, Python 3.14 |
| `kb:init` | create or replace the map when the tools are there | The same |
| `kb:trace` | find a function or route, see who calls it, follow what it reaches | A map, Python 3.11 or later |
| `kb:link` | join the maps of a user interface and its servers | Their maps, Python 3.11 or later |
| `kb:view` | see a map as one page | A map, Python 3.11 or later |
| `kb:build-knowledge` | build reviewed pages from approved code and documents | Windows, Python 3.14 |
| `kb:ask` | get an answer from the reviewed knowledge, with sources | A knowledge base |
| `kb:curate` | find knowledge whose evidence changed | Windows, Python 3.14 |
| `kb:about` | see this list in the agent | Nothing |

You can write what you want after the command, for example:

```text
/kb:setup    Map src and tests of this project.
/kb:trace    Who calls POST /v1/orders/{id}/pay?
/kb:link     Join the maps of web, orders and billing. Keep the result in D:\private\shop.
/kb:view     Draw the joined map with Vietnamese labels.
```

## What is available today

| Where | What works |
| --- | --- |
| Published v0.2.0, Codex on Windows | `kb:setup`, `kb:init`, `kb:about`, for C#, JavaScript and TypeScript |
| The next release | All commands above. A maintainer has to assemble and publish it. |
| A clone of this repository, on any system | The map commands from the command line, also for Go. See [Use a clone](#use-a-clone). |

A plugin that is installed straight from the source folder has no engine. Its commands then stop with "engine is missing". Host invocation in Claude Code has not been verified.

## Install

Codex, from the project that you want to map:

```text
codex plugin marketplace add Daniiislo/knowledge-base
codex plugin add kb@knowledge-base
```

Claude Code, inside a session:

```text
/plugin marketplace add Daniiislo/knowledge-base
/plugin install kb@knowledge-base
```

Start a new session afterwards. To remove it, use `codex plugin remove kb@knowledge-base` or `/plugin uninstall kb@knowledge-base`.

## Typical work

### Map one project

1. Run `kb:setup` and name the folders to scan. Only files that Git tracks are read.
2. If a tool is missing, you see its name, version, size and source. Nothing is downloaded before you agree.
3. The map is `docs/kb/source-map.json` in the project. After a code change, ask to replace it.

### Follow a function or a route

Run `kb:trace` with a name or a few words. The agent answers with the path and line of each step and opens the source before it explains the code.

### Join a user interface with its servers

1. Create one map for each repository.
2. Run `kb:link` and name the maps and a private folder.
3. The agent shows each server address that the code uses, with the repository that fits best. You confirm which server answers at each address, because the address itself is a setting that the code does not show.
4. The agent writes the joined map and lists requests for which no route exists. Such a request is a lead: the two maps can be from different versions.

### See the map

Run `kb:view`. Open the page in a browser:

- **Whole map** shows every function. In a joined map each repository has its own area, and the legend can show only the requests between them.
- **Network** follows calls from or to one function through up to three levels. **+N** opens more.
- **List** shows direct callers and callees.
- The code panel marks each call. Under a line that sends a request, it names the route that receives it.

### Build and use knowledge

`kb:build-knowledge` lists the capabilities of a project and drafts pages. A person approves the list and reviews the pages. Then `kb:ask` answers from them, and `kb:curate` finds what a code change made uncertain. These three are candidates and not accepted yet; see the [report](reports/2026-12-27-whole-repository-kb.md).

## Use a clone

Use this for Go, for macOS and Linux, or to try the commands before the next release. The examples use a Unix shell.

```bash
KB=/path/to/knowledge-base       # your clone of this repository
WORK=/path/to/private/folder     # outside every project; maps and pages are private
cd "$KB"
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install -r tools/source_map/requirements.txt
```

### Go

You need Go 1.26 or later. Build the helper once. It reads the project and never runs or builds it:

```bash
(cd tools/source_map/adapters/golang/compiler && go build -trimpath -o "$WORK/kb-go-helper" .)
"$WORK/venv/bin/python" -m tools.source_map build --repo "$ORDERS" \
  --allow go.mod --allow app --allow routes \
  --adapter go-types --adapter-option helper="$WORK/kb-go-helper" --adapter-option goroot="$(go env GOROOT)" \
  --output "$WORK/orders.json"
```

Approve `go.mod` together with the code folders. Goravel routes become part of the map.

### JavaScript and TypeScript

You need Node 20 or later and the TypeScript compiler, version 5. Both must lie outside the project that you scan:

```bash
"$WORK/venv/bin/python" -m tools.source_map build --repo "$WEB" \
  --allow src \
  --adapter jsx-tsx-compiler --adapter-option node="$(readlink -f "$(command -v node)")" \
  --adapter-option compiler="$TYPESCRIPT/lib/typescript.js" \
  --output "$WORK/web.json"
```

### Read, join and draw

```bash
"$WORK/venv/bin/python" -m tools.source_map find --brief --graph "$WORK/orders.json" --text "pay order"
"$WORK/venv/bin/python" -m tools.source_map walk --brief --graph "$WORK/orders.json" --seed "POST /v1/orders/{id}/pay" \
  --repo "$ORDERS" --direction out --relation calls --relation requests --behind-interfaces --depth 8
"$WORK/venv/bin/python" -m tools.source_map link --config "$WORK/links.json"
"$WORK/venv/bin/python" -m tools.source_map link --config "$WORK/links.json" --output "$WORK/joined.json"
"$WORK/venv/bin/python" -m tools.source_map view --graph "$WORK/joined.json" \
  --repo web="$WEB" --repo orders="$ORDERS" --output "$WORK/map.html"
```

`--brief` prints names, places and counts instead of whole records. With `--repo`, each step also shows its source line, as long as the file is still the mapped one. For a joined map, name each folder as in `view`.

The file `links.json` looks like this. Leave `connections` out for the first run; the command then suggests them:

```json
{
  "repositories": {"web": "web.json", "orders": "orders.json"},
  "connections": [{"from": "web", "base": "window.backendUrl", "to": "orders"}]
}
```

One repository can hold the user interface and its servers, as many .NET solutions do. Name its map once under `repositories`, and use that name for both `from` and `to`.

### Which addresses a map knows

| Code | Routes that it receives | Requests that it sends |
| --- | --- | --- |
| Go | Goravel | `net/http` |
| TypeScript | | `fetch`, `axios` |
| C# | Minimal API and controllers of ASP.NET Core, Web API 2, MVC 5, gRPC | `HttpClient`, Refit, gRPC |
| Razor and Blazor | `@page` | |

What each reader leaves out is listed in the specs of the [links](specs/2026-12-28-cross-repository-links.md#not-established-by-this-work) and of [.NET](specs/2026-12-28-dotnet-routes-and-requests.md#not-included).

## What to expect

- A link in the map is almost always right: in the measured projects, 1 of 24,000 calls was wrong. A missing link proves nothing: the code can be called by a framework, through a value that is known only at run time, or in a way that the reader does not follow. The [measurements](reports/2026-12-28-source-map-measurement.md) have the numbers for each language.
- A scan takes seconds: about 5 seconds for 600 TypeScript files and 10 seconds for 700 Go files.
- One scan takes at most 32 MB of source for each language. That is about 3,000 TypeScript files of the measured size, which need 1.5 GB of memory. Scan a part of a larger project.
- An agent with a map gives complete answers more often. It needs fewer tokens to find who uses something or what a change affects, and more for how an application starts. Overall the [measured difference](reports/2026-12-28-source-map-measurement.md#tokens-with-and-without-a-map) is small.
- Maps and pages contain names or source text of the project. Keep them as private as the project. No command sends them anywhere.

## When something stops

| Message | Meaning and next step |
| --- | --- |
| `engine is missing` | The plugin was installed without its engine. Use a published release, or a clone. |
| `This preview requires Windows x64 and 64-bit Python 3.14` | `kb:setup` and `kb:init` run only there. Use a clone on other systems. |
| `already exists` | A map or page is never replaced by accident. Ask to replace the map, or choose a new name. |
| `JSX/TSX files require the JS/TS compiler` | Select the `jsx-tsx-compiler` adapter, or run `kb:setup`. |
| `Compiler runtime paths must be outside the inspected repository` | Use a Node, TypeScript or helper that does not belong to the project. |
| `input exceeds the batch size limit` | The folders hold more than 32 MB of source in one language. Scan fewer folders. |
| `TypeScript compiler helper could not complete` | Most often the computer has too little free memory. Scan fewer folders. |
| `Write the page outside the repository` | The page holds source text. Use a private folder. |
| `A joined graph needs --repo NAME=FOLDER` | Name each folder as in the connection file, for example `web=/work/web`. |
| `nodes are called` | Several functions have this name. Use more of the full name, for example `Client.Pay`, or one of the listed names in quotes. |
| `changed_files` is not 0 | These files changed after the scan and are drawn without code. Create the map again. |
