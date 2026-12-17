# JavaScript navigation v1 verification

[Spec](../specs/2026-12-17-javascript-navigation-v1.md) · [Plan](../plans/2026-12-17-javascript-navigation-v1.md)

## Regression and review

The final full regression command (`python -B -m unittest discover -s tests`) passed 95/95 tests in 45.226 seconds. Independent review then passed seven additional failure-path probes, seven public-code positive checks and three negative checks. This is a go decision for the bounded CLI scope below.

## Synthetic CLI gate

The [acceptance fixture](../../tests/fixtures/javascript_navigation/src/) produced 25 scanned files, no skips, 62 nodes, 7 import edges and 28 call observations. All 15 expected call sites matched exact file, line, byte column and target; the other 13 stayed unresolved. Two builds were byte-identical. The 10 diagnostics across 8 files cover deliberately malformed, ambiguous, or unsupported JavaScript shapes. The gate exercises browser script and IIFE owners, ESM alias/default/namespace/re-export calls, local CommonJS calls, mixed JS/TS resolution, classes/constructors, optional calls, and embedded JSX expressions. Negative checks cover path scope, competing extensions, runtime asset suffixes, lexical shadowing, loader assumptions, and TSX grammar ambiguities.

## Paired Graphify comparison

The checked-in synthetic code was scanned by both tools. [Upstream dispatch](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extract.py) and [resolution](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extractors/resolution.py) were consulted; installed Graphify **0.9.130** ran locally with `extract --code-only --no-cluster`. Upstream uses a separate JavaScript grammar; this implementation uses the already-approved TSX grammar and withholds edges when the shape is ambiguous or unsupported.

Graphify produced 18 `calls` edges; 10/15 expected target tuples matched by source path, source line and target, with method labels normalized. On this fixture, the missing tuples were an alias call, re-export call, a constructor call, and two optional instance calls. Some matching call sites used a broader owner for an IIFE or JSX callback. Additional upstream edges included a shadowed imported name, one of two extension candidates, a JavaScript import resolved to a TypeScript file, and targets in direct `eval`/`with` scenarios. It also linked an actual call to an exported function in the comparison-expression file: we intentionally withhold that edge because the TSX grammar interprets the function body ambiguously. This is a fixture comparison, not a general ranking.

## Public-code spot checks

These were static CLI runs. No package scripts, JavaScript code, build tooling or customer source were executed or read.

| Corpus | Scanned JS | Out of scope | Import edges | Call edges | Diagnostics |
|---|---:|---|---:|---:|---:|
| [Axios](https://github.com/axios/axios/tree/b2cb45d5a533a5465c99559b16987e4d5fc08cbc/lib) `lib/` | 61 | 4 Markdown | 141 | 192 | 0 |
| [jQuery](https://github.com/jquery/jquery/tree/f79d5f1a337528940ab7029d4f8bbba72326f269/src) `src/` | 115 | 1 JSON | 0 (AMD deferred) | 176 | 0 |

Each produced byte-identical repeated builds. Eight site/target spot checks passed: four cross-file Axios calls (two from `buildFullPath`, one from `Axios`, and `createInstance → bind`) and four jQuery calls in `src/ajax.js` (two calls to `inspectPrefiltersOrTransports`, plus `ajaxHandleResponses` and `ajaxConvert`). Counts are not a correctness claim for uninspected edges.

## Boundaries

No CommonJS/AMD cross-file resolution, JSX tag mapping, package or browser global resolution, URL-to-backend linking, Vue ingestion, or full ECMAScript validation. Unsupported TSX shapes, import attributes, ESM forms in `.cjs`, and dynamic binding constructs (`eval`, `with`) are conservatively withheld. This validates the source-map CLI, not plugin-host integration.
