# package.json script navigation v1 verification

[Spec](../specs/2026-12-17-package-json-navigation-v1.md) · [Plan](../plans/2026-12-17-package-json-navigation-v1.md)

## Synthetic CLI gate

The [focused test module](../../tests/test_package_json_navigation.py) passed 2/2. Its CLI fixture yielded 23 script declarations and all six exact references: three between declared scripts and three to tracked Node entry files. The remaining 17 observations stayed unresolved. Repeated outputs were byte-identical. The test verifies original BOM/CRLF/Unicode byte positions, decoded duplicate keys and invalid JSON, nested package and scan fences, rejected shell syntax, an oversized read cap, and no content reads for unrelated JSON. No raw command, dependency value or sample configuration value appeared in the graph.

A mixed established-format fixture compared against `41ef2da` remained byte-identical: SHA-256 `2e32c45308aa253876582f77feb71b6c43415ad4fb30f95ebe60fc1ffd47952b`.

## Paired Graphify check

With the same synthetic files, Graphify **0.9.130** ran locally using `extract --code-only --no-cluster`. It produced package-key containment observations plus one dependency import and declaration, including lexical evidence from some malformed or duplicate manifests. It produced none of the six concrete script-command references measured here. Our intentionally narrower adapter rejects invalid manifests and does not model or expose dependency/version evidence. This compares specific local versions and fixtures, not overall manifest capabilities.

## Public-code check

The production CLI scoped to `package.json` and exactly three tracked target files in [Axios](https://github.com/axios/axios/tree/b2cb45d5a533a5465c99559b16987e4d5fc08cbc) confirmed **4/4** exact targets:

| Manifest key and line | Target |
| --- | --- |
| `test:build:version`, L45 | `bin/check-build-version.js` |
| `start`, L46 | `sandbox/server.js` |
| `prepublishOnly`, L49 | Manifest script `test:build:version` |
| `examples`, L52 | `examples/server.js` |

No scripts were executed. No skips or diagnostics and repeated graph bytes were identical. Linking a script named `prepublishOnly` records its explicit source reference; it does not infer when npm invokes that lifecycle hook.

## Independent review and regression

The final full regression passed **108/108** tests in 29.031 seconds. Independent review gave a go after seven exact held-out fixture links, four exact Axios links and 11 safety checks. Repeated graph bytes were identical. Generic JSON stayed unopened; commands were neither published nor executed.

## Boundaries

Only UI-independent CLI navigation was verified. Other JSON is unopened, unsupported shell/command shapes stay unresolved, and no runtime lifecycle, dependency configuration, command payload or plugin-host behavior is covered.
