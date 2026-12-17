# C# callable and invocation coverage

Status: Approved for local implementation by the owner on 2026-12-17.
Extends the [M2 design](2026-12-16-m2-source-map-design.md) and follows the completed [resolution repairs](../plans/2026-12-16-csharp-resolution-repair.md).

## Behavior

Support four previously missing surfaces together: lexical bare calls; argument-bearing calls and provably unique overload selection; named local-function declarations and their own call bodies; conditional invocation (`receiver?.Method(...)`). Preserve directed source evidence and callable ownership. A conditional edge records a possible static call, not guaranteed execution or runtime dispatch.

Bare names first honor visible variable/delegate bindings and local functions, including forward local-function references and recursion. Resolve enclosing type members only when not shadowed. Local functions receive separate declaration IDs, parent ownership and lexical visibility; sibling blocks must not leak declarations. Local bodies can capture visible outer bindings, but their parameters and locals shadow captures. Do not attribute a local function or lambda body's calls to an outer method. Anonymous lambda bodies remain an explicitly reported unsupported callable surface.

Select overloads from the receiver's unique static type, or a proven lexical callable scope. Keep all candidates until applicability is considered: unsupported/generic signatures cannot silently disappear and make another overload look unique. Support ordinary positional parameters with known literal or declared variable types, exact built-in/project types and safe implicit numeric conversion comparisons. Zero-argument overloads are selected by signature rather than name uniqueness. Keep unknown, ambiguous, dynamic, generic substitution, optional/named/ref/params cases unresolved unless the supported policy proves a target. Preserve their observed sites and report a reason. Unknown source types never trigger name-only fallback.

Direct calls on `this` and bare members may reference private members of their own declaring type; external instance calls require proven accessibility. Static bare calls within their own type are supported. Static/instance mismatches, inherited/member-chain dispatch and unsupported base lookup must not produce guessed targets. Existing safe name/alias/type-parameter and foreach-shadowing gates remain.

## Acceptance

- Compiler-clean synthetic fixtures exercise each positive surface and negative ambiguity/shadowing boundaries. Tests assert exact source caller, target and site, not only aggregate edge counts.
- Local functions appear in declarations and own their calls; captures, forward calls, recursion, nested local functions and sibling blocks are tested.
- Conditional access preserves a conditional marker on observed and resolved calls, including unsupported receivers which stay observed and unresolved.
- Unresolved sites have inspectable reasons. A source-coverage matrix distinguishes resolved, observed unresolved and unsupported/unobserved syntax.
- Run the full suite, one independent tester/reviewer, and paired Graphify plus Roslyn checks. Reference agreement is not an oracle: compiler-verified wrong upstream targets must not be copied. Record versions, exact input hashes, raw outputs and comparison limits separately from repository documentation.

## Boundaries

No new dependency, project execution, customer data, host/release integration, performance claim, staging, commit or publishing. Keep common graph assembly language-neutral; signature and binding policies belong to C# extractors/resolvers. Preserve unrelated working-tree changes and existing declaration identities where names/order have not changed.
