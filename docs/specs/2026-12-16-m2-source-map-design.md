# Milestone 2: Multilingual source map

**Status:** Draft for review. No implementation or dependency installation is authorized by this document.

## Goal

Build an independent, local source mapper inspired by Graphify. Approach parity in code navigation for the languages and cases in a declared comparison set, rather than copying its code, data, format, or complete feature list.

## Design

Use Python and Tree-sitter. Choose a grammar by file type. Each language owns its declaration and relationship extraction rules; the scanner, schema, persistence, and query logic are shared. Begin with C# and TypeScript as two test languages, not permanent limits. Additional languages must pass the same output contract. A parser sees syntax; resolving names across files is a separate task.

One record identifies a declaration by language, kind, name, repo-relative file, and a one-based line. The graph adds stable identifiers, typed directed edges, source revision and evidence locations. Distinguish a visible syntax fact, a resolved target, and an unresolved reference. Do not turn uncertainty into an edge to the wrong symbol, or claim runtime dispatch from static evidence. Unsupported files are reported rather than guessed.

Scan only approved Git-tracked paths. Do not execute target-project code, read secrets, upload project data, or install dependencies without approval. Output generated graph JSON and a navigation index separately from reviewed pages. Rebuild the small corpus from scratch before considering incremental optimization; renames and deletions must remove stale facts.

## Acceptance and scope

- The first local exercise recognizes a class and method in one synthetic file, ignores a fake method in a comment, and uses human-readable line numbers. It emits declaration records only.
- C# and TypeScript declare the same record shape. Test same-named symbols and unresolved calls. Compare definition, incoming/outgoing calls, and paths against a pinned Graphify reference on the same harmless fixtures, then verify each answer against source. Record unsupported cases and report correctness before any speed claim.
- An approved real pilot confirms that installed `init` produces a useful map and that local `ask` cites the relevant source. A rerun after an approved change removes stale facts and preserves reviewed pages.
- Report generation and a local graph viewer are parity follow-ups once retrieval is correct. Remote `ask`, external document ingestion, MCP, a graph database, and automatic updates are outside this milestone. Existing host verification gates remain in place.

## Release packaging

Ship the source mapper with the plugin as a self-contained runtime bundle for each supported OS and architecture. The bundle includes the program, Python runtime, Tree-sitter binding, and supported grammars. The `init` skill selects the local bundle and runs it; it must not install Python, fetch packages, or download grammars at runtime. Report unsupported platforms explicitly. Reading a published KB with `ask` does not require the mapper runtime.

Release acceptance: install the plugin on a clean supported machine without Python or Tree-sitter. After installation, verify the bundled mapper generates a map with networking disabled. Then verify explicit `init` invocation in the actual host with its normal session requirements. The Python environment used during development is separate from the release bundle.
