# C# call coverage implementation plan

Status: Local implementation and verification complete. [Spec](../specs/2026-12-17-csharp-call-coverage.md).

1. Add compiler-clean fixtures and failing tests for all four surfaces and their shadow/overload/ownership boundaries. Save baseline source snapshots outside the checkout for untracked-diff review.
2. Extend C# extraction: named local declarations/lexical scopes; per-callable signatures, arguments and binding captures; conditional receiver syntax. Keep common `CallSite` additions additive and graph assembly neutral.
3. Replace the zero-argument/name-only gate with a dedicated C# overload policy. Apply lexical local-function and binding precedence, own-type bare/this lookup and receiver typing; retain unresolved reasons. Preserve the existing awaited-result path and conservative unsupported semantics.
4. Update earlier tests where their old expected exclusions are intentionally superseded. Assert new caller ownership/site records and previously safe negative cases; do not weaken ambiguity checks.
5. Run full tests and an independent adversarial tester/reviewer for the coherent batch. Reproduce/fix material findings with tests. Re-run paired installed Graphify 0.9.130 and Roslyn on identical old/new inputs, reporting source coverage and exact-site correctness independently from logical-pair counts.

Reference reviewed: Graphify commit `27692ddcecec0e183315329e8f418a7c1ff62244`, installed release 0.9.130. Check `extractors/engine.py` conditional-call parsing and lexical binding boundaries, `extract.py` C# member-call signature resolution, and `resolver_registry.py`. Implement independently; retain common traversal outside extractors per local conventions. Record matched/deliberate/unverified behavior in final checkpoint.

## Checkpoint

- Authorization: all four surfaces plus independent testing and runtime comparison. No new dependency or publication authority.
- Ruling: work in the current checkout; most reviewed files are untracked, and owner changes must be preserved. Do not create another worktree or commit.
- Interface: the extractor owns signatures/scope/argument evidence; the C# resolver maps declaration indexes to graph IDs; generic assembly serializes neutral site markers and language resolver results.
- Baseline: 49 tests passed in prior repair; comparison found conservative coverage gaps and three wrong upstream logical targets. This batch must increase verified coverage without reintroducing those targets.
- Ruling after owner feedback: keep one C# extractor file and the existing C# resolver file. Consolidate provisional per-feature helper modules; preserve shared parsing/schema/dispatch outside language adapters.
- Implemented: lexical bare/this/static calls, ordinary positional overload selection with scoped type evidence, named local functions and captures, conditional sites/edges, and explicit unresolved reasons. Definition columns and signature metadata distinguish same-line overloads.
- TDD evidence: feature tests first failed, then passed. Independent testing caught a large unsigned-literal type error; regression and Roslyn checks verified the repair. Controller regressions additionally cover pattern/for/deconstruction/out-var shadowing, foreach scope leakage, relative CLR-looking type shadowing and unsupported-lambda capture boundaries. A proposed capture-readiness relaxation was withdrawn after Roslyn proved the fixture invalid (CS0841).
- Final suite: 62 tests passed, including 13 new test methods and subcases. No additional production changes followed this run.
- Independent result: 27 exact-site checks pass on consolidated source. Three final compiler-clean probes verify relative `System.Int32` shadowing, identity-vs-generic overload safety and unsupported-lambda ownership. No blocker remains in the reviewed batch.
- Paired runtime result: 44 identical synthetic cases ran through installed Graphify 0.9.130 and the mapper; 39 are compiler-clean. All 76 emitted mapper call-site edges in the clean subset match Roslyn by source position, signature and target declaration column. `SourceMapTour` has 7/7 named logical relationships and the new callable fixture 14/14. Invalid cases are excluded; duplicate fixture controls are counted separately.
- Matched Graphify approach: language configuration, AST facts, separate scoped resolution pass. Deliberate differences: physical declaration IDs, exact overload evidence instead of declaration-order fallback, unresolved reasons, neutral shared assembly and local Git/data boundaries. Advanced signatures, anonymous lambda owners, general inherited/chained dispatch and host/release acceptance remain outside the verified surface. No broad C# completeness or performance claim.
- Working-tree whitespace check passes. The owner-staged snapshot retains an EOF blank-line warning; its working file was corrected without changing the index. Existing staged changes were preserved; this batch did not stage, commit or publish.
- Next action: owner review of the completed local change and coverage matrix before extending the next supported surface.

## Navigation follow-up

Expose partial extraction in graph snapshots and queries. Resolve public instance
field/property chains rooted in explicitly typed local variables or parameters,
when each hop has a uniquely identified type. Inherited lookup, indexers, and
factory-return chains remain outside the supported surface. See the
[CLI contract](../SOURCE_MAP_CLI.md).

Compared with Graphify commit `27692ddcecec0e183315329e8f418a7c1ff62244`
(`tests/test_csharp_member_chain_calls.py`, `tests/test_partial_extraction_warning.py`)
and installed Graphify 0.9.130 in code-only mode. On one compiler-clean cross-file
fixture, both tools linked the direct call and one-hop receiver to the declared
target; the KB also linked its two-hop chain. This is a fixture result, not
general parity. A malformed C# fixture had no file-specific warning in that
Graphify CLI run. The KB exposes structured diagnostics with source positions
and does not assign anonymous calls to the surrounding method.

## C# navigation quality gate

Preserve observed call sites without choosing a build configuration. When
a callable contains conditional compilation, leave its calls unresolved,
including calls whose local bindings may be affected after the directive.
Conservatively withhold source/target inference for declaration-level
conditional compilation in the affected file. Report executable
property/accessor regions that have no modeled caller.

The same 18 compiler-clean invocation probes were checked with Roslyn and
Graphify 0.9.130 (code only). Roslyn with and without the synthetic define
confirmed different active #if sites. Graphify emits both edges; the KB
preserves both sites as unresolved and emits no edge from either branch.
Graphify extracts the tested getter and expression-bodied property calls;
the KB emits coverage diagnostics rather than inventing ownership. Seven
of seven emitted KB invocation edges matched Roslyn on this deliberately
adversarial set (7 of 18 supported; not a production coverage estimate).
The two reviewed blockers are closed for navigation v1. Compiler-equivalent
resolution remains out of scope.

## Independent review and behavior-preserving cleanup

Keep the C# extractor (syntax and file facts) separate from the resolver
(cross-file binding), with shared parsing, registration and graph assembly
outside both. Clearer internal helper and index names replace ambiguous ones.
Simple and chained receivers now share the same instance-method candidate
filter. No public CLI command, graph field, resolution rule, test expectation,
or staged change was modified in this cleanup.

All 68 tests passed before and after. Canonical JSON matched byte-for-byte
for the checked-in mixed-language fixture graph, 62 regression graph
snapshots and 30 query variants. Graphify 0.9.130 code-only and Roslyn
were comparison references, not correctness oracles for all C# syntax.

Separate correctness follow-up from the independent review: a plain call
`w.Go()` on `W?`, with `W` a struct and an applicable extension method
for `W?`, can bind incorrectly to the instance method on `W`. The current
resolver strips `?` before instance lookup. Preserve existing output in
this refactor. In the subsequent isolated bug fix, added regression cases for
parameters, locals, fields, properties and record structs. Plain nullable-value
receiver calls now remain unresolved with `nullable_value_receiver`.
Conditional access can still bind the underlying instance method; ordinary
struct and nullable-reference calls retain their behavior. Full extension-method
resolution is not part of this fix.
