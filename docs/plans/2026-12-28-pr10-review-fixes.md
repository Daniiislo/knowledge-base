# PR review fixes: .NET HTTP routes

[Vietnamese companion](2026-12-28-pr10-review-fixes.vi.md).

Status: review and corrections authorized by the owner, including commits, push, review-thread replies and resolution, and a readiness comment when verified. No merge or release is authorized.

This bounded correction follows the [product architecture](../PRODUCT_DESIGN.md), [layout decision](../decisions/2026-12-18-source-map-layout.md), [.NET spec](../specs/2026-12-28-dotnet-routes-and-requests.md) and [HTTP linking spec](../specs/2026-12-28-cross-repository-links.md). It preserves accepted scope and does not introduce a framework or dependency.

## Capability and contracts

Users follow requests to the correct .NET handler without false certainty. Readers consume approved synthetic sources and compiler context, emit validated routes and HTTP calls, and the linker consumes finished maps to emit supported edges or unresolved candidates. Knowledge synthesis, document-derived knowledge, private-project acceptance and installed-host commands remain separate product checks.

## Order and acceptance

1. Verify each of the three existing bot findings against the PR head. Reuse the reviewed base-branch Axios boundary fix where applicable; adapt route precedence to the .NET matcher. Preserve uncertain candidates that can outrank a certain candidate. Track bracket property assignments conservatively rather than trusting stale initializers.
2. Obtain one independent review of the .NET additions. Reproduce additional actionable findings with synthetic fixtures before implementing bounded corrections; preserve accepted behavior and document any material conflict.
   Confirmed corrections: do not settle mutated prepared messages; inherit `NonAction` and routing metadata independently; retain conventional controller group prefixes; rank original optional templates and constrained parameters. A dynamic value whose constraint cannot be checked stays `uncertain_route`.
3. Build the existing C# helper with the installed .NET 10 SDK outside the repository. Run the real compiler regressions, linker and adjacent adapter checks. An independent tester checks the final batch; distinguish baseline failures and skips from regressions.
4. Review the final diff, commit and push to the existing PR branch. Reply with evidence in each fixed thread before resolving it. Check the current remote head, reviews and checks before posting a readiness verdict; leave a blocker report if readiness is not established.

## Reference check

Review the cached Graphify v0.9.130 source identified by commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`, `extract.py`, before changing extraction behavior. Its generic extraction boundary informs the adapter separation; .NET HTTP route matching deliberately remains framework-specific. No upstream code is copied and no runtime parity is claimed.

## Checkpoint

- PR head inspected: `27f72c0`. The clean checkout was switched from the base feature branch to the existing PR branch.
- The base branch already contains related reviewed route and Axios fixes; the .NET matcher needs its own adaptation.
- Independent review and compiler environment preparation are in progress. Next: regressions, confirmed fixes, independent verification, then PR updates.
- All three bot findings and four additional independent findings were reproduced. Regression tests fail against the original implementations. The five focused JavaScript/linker regressions pass after correction; the C# batch is awaiting rebuilt-helper verification.
- The prerequisite PR has now merged into `main`. Integrate that accepted baseline before the final full-suite run and readiness decision.
