# TypeScript navigation graph v1

## Goal

Support navigation on approved TypeScript repository paths through the existing source-map CLI. A supported link must point to a concrete source declaration. Unknown targets remain visible as unresolved, never guessed.

## Design decision

Use the installed Tree-sitter TypeScript and TSX grammars. Reuse inventory, graph schema, query, and ID conventions. A language-specific extractor records syntax, source locations, lexical facts and module facts; a second pass resolves only supported, uniquely evidenced links after declarations have graph IDs. Do not run the scanned project's code, install dependencies, read outside the permitted inventory, or add a Node.js/TypeScript runtime dependency. C# behavior must remain unchanged.

Graphify's [extractor dispatch](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extract.py) and [resolution layer](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extractors/resolution.py) are comparison references, not dependencies or an oracle. Follow their broad split between extraction and resolution. Keep our bounded, Git-scoped policy rather than promise their wider workspace/package lookup. Consult the [TypeScript module reference](https://www.typescriptlang.org/docs/handbook/modules/reference.html) for relative imports and extension substitutions.

## Contract

- Accept `.ts`, `.tsx`, `.mts` and `.cts` with the appropriate grammar. Retain good facts on recoverable syntax errors and report diagnostics and skipped files.
- Cover common named declarations: functions and function-valued variables, classes and common members, interfaces, type aliases, enums and namespaces. Preserve nesting, exact source locations, and existing IDs for unchanged declarations where compatible.
- Model ordinary relative imports, side-effect imports and static re-exports within the scanned set. Test named/default/namespace aliases, explicit barrel exports and common path forms. Resolve direct lexical/imported/namespace calls, and only extend receiver resolution when static evidence and tests rule out ambiguous targets.
- Unsupported or ambiguous invocations, unresolved package/config-dependent lookups, type-only bindings, dynamic members, or shadowed names must not produce misleading call edges. `INFERRED` is static evidence, not proof of runtime dispatch. Compiler-complete dependency resolution, project execution, and plugin installation verification are not goals.

## Release gate

Use multiple independent synthetic TS/TSX modules and explicit ground truth by file, line, caller and target. Count expected declaration/import/call cases separately, including true negatives. Require zero wrong in-scope call targets and all mandatory fixture cases to pass, with an unresolved reason for negative call cases. Include malformed recovery, file-scope restrictions, repeated byte-identical CLI output, query, mixed-language and full regression. Compare Graphify code-only on the identical fixture and report checked cases, not general feature parity. Independent reviewer must review the final behavior and rerun regression; preserve output through any cleanup. A scanned public repository is optional only if already approved; report that as separate from fixture acceptance.
