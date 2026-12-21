# Source map module boundaries

Status: accepted. [Vietnamese](2026-12-18-source-map-layout.vi.md)

Keep host commands and JSON stable. From `tools/source_map/__main__.py`,
follow `pipeline/build.py`: Git inventory selects paths, the adapter catalog
routes supported files, adapters produce facts, the assembler assigns node IDs
and edges, and any deferred resolvers run against the assembled evidence.
Standalone C# still uses Roslyn in a batch and does not fall back to a parser.

## End-to-end build flow

Except for the skill runner, the paths here are relative to `tools/source_map/`.

```text
kb:init preview → plugins/kb/skills/init/run.py → __main__.py (build)
                                                       |
                                              pipeline/build.py
                                                       |
                                             pipeline/inventory.py
                                           Git selects approved paths
                                                       |
                    +----------------------------------+----------------------------------+
                    |                                                                     |
                 C# (.cs)                                                       Other supported formats
             pipeline/batch.py                                           pipeline/read.py → adapters/catalog.py
    adapters/dotnet/csharp/roslyn.py                                      → reader in adapters/<format>/extract.py
    → compiler/Program.cs (Roslyn)                                         → Tree-sitter only for readers that use it
    returns declarations and call targets                                returns format-specific facts
                    |                                                                     |
                    +----------------------------------+----------------------------------+
                                                       |
                                             pipeline/assemble.py
                                        assigns IDs and builds nodes/edges
                                                       |
                                              pipeline/resolve.py
                                        runs deferred resolvers when needed
                                                       |
                                            __main__.py writes graph JSON
```

Inventory uses the Git index to select paths; readers inspect current
working-tree contents. Roslyn analyzes C# as a batch. The deferred resolver
stage does not re-resolve C# calls. A direct CLI build starts at
`__main__.py`; the preview skill supplies `kb-source-map.json` as its output.

## Adapter registration

Place an adapter's reader and resolver together under `adapters/`. Group
cross-language families when they share implementation, such as JS/TS and
the .NET markup family. The explicit catalog is the only registration point
for extensions, exact file paths, and compiler profiles. Add a new adapter
and its catalog entry and tests; do not modify inventory or assembly. Never
load adapters from the repository being analyzed.

Implementation order: capture graph and query output, move the modules,
separate orchestration and assembly without changing output order, then
rerun the comparison and regression suite. No new file formats, dependencies,
CLI syntax, host behavior, or schema changes in this refactor. The
[compiler adapter decision](2026-12-18-source-map-compiler.md) records the
Graphify comparison: keep the extraction/assembly separation, but organize
KB adapters by the format they own rather than copying upstream layout.
