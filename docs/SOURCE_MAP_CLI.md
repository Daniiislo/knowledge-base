# Source map CLI

Run these commands from the Knowledge Base checkout with its development
environment installed. The CLI reads approved Git-tracked source files. It does
not build or execute the scanned project.

```powershell
.\.venv\Scripts\python.exe -m tools.source_map build --repo F:/example --allow src --output graph.json
.\.venv\Scripts\python.exe -m tools.source_map query --graph graph.json --symbol Hint --direction in --relation calls
```

Repeat `--allow` to scan more paths and add `--exclude` to narrow the scope.
Paths given to either option are relative to the scanned repository. The output
path is relative to the current directory unless you supply an absolute path.
Use a new output path: the CLI refuses to overwrite an existing file.

The graph contains `nodes`, `edges`, observed `call_sites`, `skipped`
files, and `diagnostics` for partial extraction. Diagnostics include the
repository-relative path, one-based line and byte column, and reason.
A recoverable syntax error does not discard all usable facts in the file.
C# anonymous callables and executable property/accessor regions are reported
as unsupported, not assigned to the enclosing declaration as calls. Automatic
properties without code or an initializer are not flagged.

The scanner does not evaluate C# build defines. In a callable containing an
unresolved `#if`, call sites stay visible but unresolved: branch-dependent
local bindings can affect calls after `#endif`. For file- or type-level
directives, inferred bindings involving the affected file are conservative;
declarations inside a directive carry `configuration_dependent: true`.
Build-dependent syntax is not evidence that a specific branch ran.

C# type annotations can appear in `type_uses` even when no edge is
inferred. A call site without a matching `calls` edge records a call the
extractor saw but could not confidently link. An `INFERRED` edge is source
analysis, not proof of runtime dispatch.

Query matches names, qualified names, or IDs exactly. If several nodes share a
name, the result lists them separately with their source paths and adjacent
edges. Use the node ID to select one. Query also reports graph-wide
`coverage`: diagnostic availability, diagnostics, skipped files, and the
number of observed unresolved calls. No incoming edge in the graph is not
proof that a symbol has no callers. Older snapshots without diagnostics
report `diagnostics_available: false`.

## Supported resolution and extension boundary

C# call resolution covers lexical bare calls, ordinary positional arguments,
provably unique overloads, named local functions and direct conditional access.
Observed sites carry `resolution`; unresolved sites also include a `reason`.
Conditional sites and their edges include `conditional: true`, which describes
possible static execution rather than guaranteed execution or runtime dispatch.
Definition nodes include one-based `byte_column` evidence; overload parameter
metadata retains modifiers and generic arity for disambiguation on the same line.

| Surface | Current behavior |
| --- | --- |
| `Finish()` / `this.Finish()` | Lexical variable/delegate and local-function shadowing precedes own-type member lookup; own private and static bare members are supported. |
| `worker.Record(1)` | Matches ordinary positional signatures using known literal or declared variable types. |
| Overloads | Exact types and proven implicit numeric conversions select a unique better target; uncertain candidates remain unresolved. |
| Local functions | Separate declarations and call ownership, forward invocation, recursion, scoped visibility and visible binding captures. |
| `worker?.Hint()` | Records the conditional site and resolves the static target when the receiver/signature is known. |
| Plain calls on nullable value types | Keep the call as unresolved rather than bind it to an instance method on the underlying struct. Conditional access and nullable reference annotations keep their existing behavior. |
| `order.Team.Lead.Go()` | Follows public readable instance fields/properties from a typed parameter or local when each type is uniquely identified. |
| Complex receivers and unknown aliases/types | Observed when the callee syntax is readable; unresolved without name-only fallback. |
| Generic substitution, optional/named/ref/params arguments | Retain observed sites and explicit unresolved reasons where applicability is outside the supported policy. |
| Lambda bodies, inherited calls, indexers, factory-return chains and implicit constructors | Outside supported resolution; anonymous bodies have a diagnostic instead of an invented owner. |

Unknown foreach/pattern/deconstruction bindings still block unrelated fallback.
Explicit `global::` paths bypass relative namespace lookup; ordinary qualified
paths respect lexical namespace and nested-type scope. Invalid source is useful
for syntax tests but must be excluded from compiler-clean correctness claims.

`models.py` defines the shared `FileFacts` and `ResolvedFile` contract. Each adapter
returns declarations, graph metadata, structural relationships, namespaces and
observed call sites. `registry.py` selects the adapter by extension and runs its
optional language resolver after all declarations have graph IDs. C# binding,
using, await and partial-type state remains private to its extractor/resolver;
TypeScript keeps its own module and lexical facts private to its extractor and resolver.
Supported
file and declaration nodes include a `language` field. Existing IDs are preserved for unchanged declaration kinds and names.


## TypeScript and TSX

The same CLI handles `.ts`, `.tsx`, `.mts`, and `.cts`; TSX selects the JSX-aware
grammar. The TypeScript extractor records declarations, scopes, imports, exports,
calls, and locations. The resolver runs after declarations have graph IDs.
Standalone calls can belong to their source file; malformed files retain
available structure and diagnostics without asserting uncertain targets.

For module navigation, local links are limited to permitted, tracked files in
the same graph. File nodes retain static module observations in
`module_references`, including unresolved specifiers. Relative imports,
re-exports, and supported runtime-extension substitutions can be linked when
unambiguous. A type-only binding is not an executable target. A concrete
TypeScript `calls` edge is labeled `INFERRED`; ambiguous, dynamic, or unsupported
sites retain a reason rather than matching by name alone. Toolchain-specific
`tsconfig` paths, external package exports, and runtime dispatch are not modeled.

See the [v1 spec](specs/2026-12-17-typescript-navigation-v1.md) for scope and
acceptance. The [synthetic scale measurement](../tests/measure_typescript_source_map.py)
reports exact, wrong, missing and duplicate links, skipped files, diagnostics,
repeatability, and informational CLI timings. See the [verification report](reports/2026-12-17-typescript-navigation-v1.md) for the measured results and remaining boundaries.

For C#, the implementation follows Graphify's language configuration and resolver-pass separation,
reviewed at commit `27692ddcecec0e183315329e8f418a7c1ff62244`: `extractors/models.py`,
`resolver_registry.py`, `extractors/csharp.py`, and
`tests/test_csharp_foreach_loop_variable.py`. The local Git allowlist, JSON format
and common traversal location deliberately follow this repository's requirements.
Paired AST extraction and directed graph assembly against installed Graphify
0.9.130 has been exercised on the same synthetic fixtures, with separate Roslyn
checks of source targets. Graphify output is a comparison reference, not a
correctness oracle. Host `init`/`ask` acceptance has not been performed.

C# syntax/signature extraction remains in `extractors/csharp.py`; C# name,
callable and overload resolution remains in `resolvers/csharp.py`. No additional
per-feature C# files or common-language special cases are required.

## JavaScript and JSX

The CLI also reads `.js`, `.jsx`, `.mjs`, and `.cjs` using the existing
JSX-aware grammar. It records JavaScript declarations and supported local calls,
including browser scripts, IIFE bodies, classes, and JSX expressions. Relative
ES module links are limited to unambiguous scanned files. JavaScript imports
do not substitute TypeScript source for an explicit runtime path.

`.cjs` supports local lexical navigation only. CommonJS and AMD module bridges,
browser globals spanning multiple scripts, JSX tags, and frontend routes are
not linked. When TS-only shapes, direct `eval`/`with`, or unsupported module
syntax make the file uncertain, the extractor does not assert runtime links.
See the [JavaScript verification report](reports/2026-12-17-javascript-navigation-v1.md).

## ASP.NET Web Forms

The CLI maps literal directives in `.aspx`, `.ascx`, and `.master`. A
`code_behind` edge identifies the explicit file path; `code_behind_type`
requires exact C# type evidence in that file. `handles_event` links only a
uniquely declared, supported server handler on that type. Other supported links
cover master pages, local user-control registration and use, and eligible local
script and stylesheet references.

File nodes record `markup_references` with original line and byte column and
either a target or an unresolved reason. For server-side `~/`, the tool
requires the nearest permitted, unique `.csproj` marker; it does not open
the marker or read application configuration. Client-relative assets inside
controls or master pages are withheld when their rendering page is unknown.
No generated designer code, runtime event execution, template rendering, or
plugin installation is implied.

See the [Web Forms verification report](reports/2026-12-17-webforms-navigation-v1.md).

## Razor views

The CLI maps bounded `.cshtml` references. A `view_model` edge points to an
exact C# declaration supported by a qualified name, local namespace directives,
or a Razor Page's direct `.cshtml.cs` sibling. It connects literal partial
references and standalone explicit layout assignments when unambiguous. Static
`~/` assets require an exact target under the approved app's `wwwroot`.

The adapter does not render views, interpret embedded code or apply custom
view discovery. Conditional markup, ambiguous matches and runtime paths are
not guessed. Blazor components (`.razor`) are separate.
See the [Razor verification report](reports/2026-12-17-cshtml-navigation-v1.md).

## Blazor components

The CLI recognizes literal component tags in `.razor` markup and emits
`uses_component` edges only for an exact, unique source in the same approved
project. Component file nodes expose positioned `component_directives` and
`component_references`, plus the evidence for a qualified component identity.
Namespace evidence can come from the file, an ancestor `_Imports.razor`, or a
bounded SDK project convention; unsatisfied or ambiguous observations stay unresolved.

This adapter does not evaluate MSBuild or Blazor. It does not bind routes,
events, child-content parameters, dynamic tags, or tags in conditional Razor
code. Project metadata is read only for active Blazor analysis, and only from
an exact approved project marker. See the
[Blazor verification report](reports/2026-12-17-blazor-navigation-v1.md).

## Vue single-file components

The CLI recognizes `.vue` top-level blocks and separates `vue_import` edges
from `uses_vue_component` edges. A template link requires an exact relative
default import and an explicit Vue 2 local registration in the ordinary script.
Static declarations inside `v-if` or `v-for` markup retain conditional evidence;
they do not imply that rendering occurs. Original positions and unresolved
reasons stay available without retaining template values or script bodies.

Dynamic/bound selectors, opaque blocks, setup and computed/spread registration
are not expanded. See the
[Vue verification report](reports/2026-12-17-vue-sfc-navigation-v1.md).

## npm script manifests

Only the exact filename `package.json` is read for this adapter, up to
256 KiB. It exposes safe direct script names and original key positions. A
complete literal `npm run name` can link to a script in the same manifest, and
`node ./tools/run.js` can link to an exact approved file in the same package.
Other commands remain unresolved without retaining their values.

No other JSON is opened by this adapter. It does not evaluate npm lifecycle
hooks, dependency versions, shell syntax, arguments, or runtime environment.
See the [package.json verification report](reports/2026-12-17-package-json-navigation-v1.md).

## XML project references and Web.config

`.csproj` files can produce a positioned `project_reference` edge for an
explicit literal `ProjectReference Include` under a project-level
`ItemGroup`. Only exact approved tracked project files qualify. Conditional
sites record which structural levels declare a condition, without retaining
or evaluating expressions. This is not the evaluated MSBuild dependency graph.

`Web.config` and `web.config` produce only fixed direct section names and their
positions. Values, custom sections, attributes, external configuration paths,
and other XML/config files are not indexed. DTDs and external entities are
refused; no MSBuild, IIS or configuration code runs. See the
[XML verification report](reports/2026-12-17-xml-navigation-v1.md).

## GitHub Actions and GitLab CI workflows

Only direct YAML files under the root .github/workflows directory and the root
.gitlab-ci.yml are opened by this adapter. It records direct
job declarations and literal local needs, linked by exact job name in the same
file. GitHub steps may link a single literal shell script path to an approved
tracked file when a preceding ordinary repository checkout and compatible
runtime settings are visible. The relation is a source reference, not proof of
execution; default runner and CI expressions are not evaluated.

General YAML, unsupported multiline shapes, aliases and unsafe dependency forms
are not expanded. GitLab includes, external needs, workflow commands, environment
values and CI expressions are never exported. See the
[CI YAML verification report](reports/2026-12-17-ci-yaml-navigation-v1.md).

## CSS stylesheet imports

The CSS adapter reads only approved UTF-8 stylesheets (up to 256 KiB).
A literal leading @import can link to the exact tracked CSS file relative
to the importing stylesheet. Complete string and url() forms are supported;
simple layer, supports and media suffixes are recognized without evaluating
or recording expressions. Conditional sites are marked, not executed.

Ordinary rules end the import prefix. Nested, late, escaping, external,
query/fragment and dynamic targets are not followed. Assets and CSS
preprocessors are not indexed by this adapter. See the
[CSS verification report](reports/2026-12-17-css-import-navigation-v1.md).

## Bash and shell scripts

The CLI reads approved .sh and .bash files (UTF-8, up to 256 KiB). It records
positioned complete simple function declarations and links initial literal
dot/source commands using an exact script-path anchor. An entry-script anchor
assumes invocation through a path containing a slash, not sourcing or a PATH
lookup. A Bash active-source anchor is also supported.

The graph does not run shell code or resolve dynamic commands. Non-top-level
function declarations are marked conservatively. Unsupported shell compounds
may produce diagnostics and limit coverage. See the
[shell verification report](reports/2026-12-17-shell-navigation-v1.md).

## PowerShell scripts

The CLI reads approved .ps1 files (UTF-8, up to 256 KiB). It records complete
ordinary top-level function declarations with original byte positions and a
supported explicit scope, and links an exact standalone dot-source written
relative to the current script's PSScriptRoot. Visible direct/variable-list
writes to that root can withhold later references. The link is a static source
fact, not execution or proof of the runtime variable value.

No CWD fallback, call-operator interception, module import, arbitrary command
parsing or execution is performed. Comments, strings, nested blocks and
unresolved paths do not create speculative links. See the
[PowerShell verification report](reports/2026-12-17-powershell-navigation-v1.md).

## Markdown documents

Approved UTF-8 .md files (up to 256 KiB) supply plain top-level ATX heading
positions (including plain Unicode names) and exact local inline links. A simple ASCII GitHub-style
fragment is linked only when the entire target heading set is unambiguous.
Ordinary links can point at any exact approved tracked file.

The reader excludes code, images, reference definitions, unsupported Markdown
or HTML contexts, and dynamic, external, query or unsafe relative destinations.
It does not fetch URLs, render Markdown, or ingest semantic knowledge. See the
[Markdown verification report](reports/2026-12-17-markdown-navigation-v1.md).
