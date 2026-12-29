# User guide

[Vietnamese](GUIDE.vi.md) · [README](../README.md) · [Measured quality and speed](reports/2026-12-28-source-map-measurement.md)

The plugin gives a coding agent two things: a **Knowledge Base** (KB), which holds the rules of a project with their sources, and a **source map**, which says where code is and how it connects.

## Commands

Type `/kb:<name>` in Claude Code. In Codex, type `$` and choose `kb:<name>`. Every command starts only when you ask for it.

| Command | Ask for it when you want to | It needs |
| --- | --- | --- |
| `kb:init` | create the KB of a project, continue after an interruption, add areas, or create only the source map | Windows x64, Git, 64-bit Python 3.14 |
| `kb:ask` | get an answer with sources | A KB |
| `kb:update` | take in changed code and documents, record a decision, or correct a rule | The same as `kb:init`, and the private folder of the build |
| `kb:trace` | find a function or route, see who calls it, follow what it reaches | A map, Python 3.11 or later |
| `kb:link` | join the maps of a user interface and its servers | Their maps, Python 3.11 or later |
| `kb:view` | see a map as one page | A map, Python 3.11 or later |
| `kb:about` | see this list in the agent | Nothing |

You can write what you want after the command, for example:

```text
/kb:init     Use src and tests, and the documents in docs/references.
/kb:ask      When is a refund refused?
/kb:update   1 follows the document, 2 is 90 days, skip 3.
/kb:trace    Who calls POST /v1/orders/{id}/pay?
/kb:link     Join the maps of web, orders and billing. Keep the result in D:\private\shop.
/kb:view     Draw the joined map with Vietnamese labels.
```

## What is available today

| Where | What works |
| --- | --- |
| Published version 0.2.0, Codex on Windows | Only source maps, for C#, JavaScript and TypeScript, with other command names |
| Version 0.3.0, not published yet | All commands above. This guide describes it. |
| A clone of this repository, on any system | The map commands from the command line, also for Go. See [Use a clone](#use-a-clone). |

A plugin that is installed straight from the source folder has no engine. Its commands then stop with "engine is missing". This is what Claude Code installs until version 0.3.0 is published.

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

### Create a Knowledge Base

Run `kb:init` in the project. It checks the computer first. You then make three main decisions:

1. **Scope:** which code folders and which document folder to use. Only files that Git tracks are read inside a project.
2. **Tools,** only if one is missing: you see its name, version, size and source. Nothing is downloaded before you agree.
3. **Areas:** the business areas of the project, what is left out and why, and the estimated tokens and time. Choose which areas to build now and how many at once. Areas for later are shown as "Not covered yet".

Then one agent writes each area and another one checks it. The session stays open and shows the progress, for example "8 of 15 steps". If it is interrupted, run `kb:init` again; finished steps are kept. An area can be asked as soon as it is checked.

The result is in `docs/kb`. The last message names the place of `review.html`, which shows every rule beside its source. It is in `docs/kb` when all sources are committed in the project, and otherwise in the private `docs/kb/work`, because the page quotes them. Commit the folder when you want to share it; Git ignores its private part, `docs/kb/work`.

### Add documents

Put them into the document folder that you chose in `kb:init`. For new shared documents, `kb:init` can create `docs/references/`. Private documents belong in a folder outside the project, but the rules taken from them appear in `docs/kb`. A KB has one document folder; a parent folder can cover several. Inside a project, Git must know a file before it is read; the agent points out the others and offers to add them.

| File | What happens |
| --- | --- |
| Markdown, text | Read directly |
| PDF with real text | Converted if Poppler is installed; losses are reported |
| Word, scanned PDF, very large file | Listed as not read, with what you can do |

If the KB exists already, run `kb:update` afterwards.

### Ask

Run `kb:ask` with a question in your own words. The answer links to the rule and its source. It also says what is not established, where sources contradict each other, and which rules rest on a file that has changed since.

A colleague needs only this plugin and the committed `docs/kb` folder, no Python. With Python 3.14 the answer can also tell how many project files have changed and which rules rest on them. Documents outside the project are not checked. To share the KB with people who may not see the code, give them only `index.md`, `snapshots`, `status.json` and `confirmations.json`.

### Keep it up to date

Run `kb:update`. It finds changed, removed and new files itself, shows which rules they concern and what the update costs, and starts after your approval. Only those rules are checked again. Readers keep the old page, with a warning on the rules concerned, until the new one is checked. If nothing changed, no agent starts.

An update needs the private folder `docs/kb/work` of the build, which Git does not share. Run it on the same computer and keep a backup. Without the folder, the KB can still be asked, but an update needs a new build.

### Settle open points

`kb:init` and `review.html` list what only people can settle: contradictions, questions that no source answers, and rules on which author and checker disagreed. Answer whenever you like and skip what you want:

```text
/kb:update 1 follows the document, 2 is 90 days, skip 3. I am the product owner.
```

- **You name the intended side of a contradiction:** both sides stay visible. `kb:ask` says which one is intended and what the program does today.
- **You give an answer that no source contains:** the agent shows you the sentence and adds it to `project-decisions.md` in your document folder, with your role and the date.
- **A rule is wrong:** say so. The agent looks at its sources and corrects the rule, or shows you what the sources say.

Decisions about existing rules are saved in `docs/kb/confirmations.json` with a role, not a name. One counts only for its own rule and ends when that rule changes. A contradiction that appears later is shown again. It is a note, not a proof of who said it.

### Map only the code

1. Run `kb:init` and say that you want only the source map.
2. The map is `docs/kb/source-map.json` in the project. After a code change, ask to replace it.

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
| `engine is missing` | The plugin was installed without its engine. Use a published release, or a clone for source maps. |
| `The source map requires Windows x64 and 64-bit Python 3.14` | `kb:init` and `kb:update` run only there. On other systems, use a clone for source maps. |
| `already exists` | A map or page is never replaced by accident. Ask to replace the map, or choose a new name. |
| `JSX/TSX files require the JS/TS compiler` | Select the `jsx-tsx-compiler` adapter, or run `kb:init`. |
| `Compiler runtime paths must be outside the inspected repository` | Use a Node, TypeScript or helper that does not belong to the project. |
| `input exceeds the batch size limit` | The folders hold more than 32 MB of source in one language. Scan fewer folders. |
| `TypeScript compiler helper could not complete` | Most often the computer has too little free memory. Scan fewer folders. |
| `Write the page outside the repository` | The page holds source text. Use a private folder. |
| `A joined graph needs --repo NAME=FOLDER` | Name each folder as in the connection file, for example `web=/work/web`. |
| `nodes are called` | Several functions have this name. Use more of the full name, for example `Client.Pay`, or one of the listed names in quotes. |
| `changed_files` is not 0 | These files changed after the scan and are drawn without code. Create the map again. |
