# Compiler-backed source map adapters

Status: accepted for C#. [Vietnamese](2026-12-18-source-map-compiler.vi.md)

## Decision

The Git inventory selects approved tracked paths; the scanner reads their
current working-tree bytes. An adapter returns language-neutral facts. The
graph builder validates endpoints, assigns stable IDs, and assembles nodes
and edges. Tool-specific resolution must not leak into the shared graph
schema. Different languages and formats can keep their existing readers until
a compiler-backed adapter is selected and verified.

For standalone C# files, Roslyn is the only analyzer. It processes the scoped
compilation together using trusted metadata references and explicit context.
It does not restore, build or execute the inspected repository, and does not
run analyzers or source generators. Missing configuration fails the C# scan;
ambiguous, external, or otherwise unproved targets remain unresolved. Use the
correct reference assemblies, global usings, and defines for the compilation.
Do not treat a source graph as proof of runtime dispatch.

Razor and Web Forms can use compiler facts to connect markup to C#.
The Blazor reader still uses a C# grammar to fence embedded text in
`.razor` files; this is not a fallback for standalone `.cs` analysis.

## Distribution boundary

Codex and Claude Code share one `init` skill and runner. The Windows x64
local preview pairs Python 3.14 and Git with an approved self-contained
Roslyn helper and .NET 8 references. It does not require a system .NET SDK
or fetch assets at scan time. Broader targets and first-run host acceptance
are separate work; this decision does not announce a public release.

## Comparison boundary

Graphify v0.9.130 (commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`) uses
Tree-sitter extraction and separate binding logic; see its
`graphify/extract.py` and `graphify/extractors/{engine,csharp}.py`. KB keeps
the separation between extraction and graph assembly, but uses compiler
binding for C# rather than duplicating heuristic resolution. This is an
architecture comparison, not a claim of feature or benchmark parity.

[Project-aware source map acceptance](2026-12-21-project-aware-source-map-acceptance.md).
