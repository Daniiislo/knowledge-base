# package.json script navigation v1

Index only the exact filename `package.json` from approved tracked paths. Other JSON stays unopened. Require bounded strict UTF-8 JSON (optional BOM), reject malformed or duplicate decoded keys, and keep original one-based line and byte column for supported direct `scripts` keys. Do not index any other value or emit command strings.

- Expose safe, literal script names and unresolved reasons, without copying commands. Connect a whole `npm run <name>` literal to the exact declared script in the same manifest. Connect a whole `node ./relative-path.js` (also `.mjs`, `.cjs`) literal to an exact approved tracked file in the same package. A nested approved `package.json` separates scope. These are static references, not runtime verification.
- Accept only token delimiters consisting of ASCII space/tab, and narrow unquoted names and package-relative paths. Reject parents, drive/UNC/absolute paths, queries, escaped control characters, environment or shell syntax, flags, arguments and synthesized commands. Do not model npm hooks/lifecycle execution, dependencies, version resolution or scripts in other workspaces.
- Fail closed on unsafe syntax, missing targets, ambiguous/generic structure and invalid manifest data. Preserve graph output on previous inputs where there is no `package.json` present.

Verify exact source positions (BOM/CRLF/non-ASCII prefix), edges and reasons in fixture and independent tests, byte-identical reruns, earlier-format parity, paired Graphify code-only comparison, and pinned public source. Do not execute a manifest command or its target.
