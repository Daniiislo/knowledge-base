# JavaScript navigation graph v1

Extend existing syntax-based navigation to tracked `.js`, `.jsx`, `.mjs`, and `.cjs` files. Default output stays the same schema, with `language: javascript` on these files and their symbols. Parse with the already-approved TSX grammar; this is a bounded extraction subset, not an ECMAScript validator or a new dependency.

- Extract lexical declarations, class members, ordinary calls, and calls inside JSX expressions. Resolve unambiguous same-file and relative ES module targets. Record unproven calls without edges.
- Use explicit runtime paths for JavaScript, plus bounded extensionless JavaScript paths when unique. Do not substitute a TypeScript file for a JavaScript import. Existing TypeScript runtime-extension substitution remains eligible; real JavaScript files can now resolve when unique. Never resolve two plausible candidates by traversal order.
- Do not interpret TypeScript-only type arguments or assertions as JavaScript calls. Detect unsupported TS-only syntax conservatively and withhold runtime links when the file cannot be trusted. Keep recoverable declaration evidence and diagnostics.
- Do not infer CommonJS exports, browser cross-script globals, JSX tag component edges, Vue templates, frontend-to-backend routes, package alias resolution, or dynamic imports. These need different evidence. Never run imported code, build scripts, or Node modules.

Acceptance: fixtures exercise all extensions, positive and negative targets, ambiguous JS/TS paths, malformed input, JavaScript/JSX grammar traps, and unchanged pure-TypeScript behavior. A pinned public JavaScript corpus must exercise the CLI offline after retrieval, verify at least one cross-file target against source and measure build diagnostics and determinism. Compare the same synthetic corpus with Graphify, then obtain independent review.
