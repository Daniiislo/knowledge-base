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

- All three bot findings and four additional independent findings were reproduced and corrected. Regressions failed against the original implementations. A separate reviewer found no remaining blocker, including in the final computed-key correction.
- Integrated accepted `main` at `c2f7d5f`; merge conflicts retain the reviewed .NET matcher and the existing Go/Axios fixes. No dependencies were installed or changed.
- Windows verification with the existing .NET 10 SDK and trusted reference assemblies: helper build succeeded with no warnings/errors; all 29 C# route tests passed. Controller checks: integrated HTTP suite 46 tests, 10 Go skips; final JavaScript request class 19 passed; JavaScript syntax check and diff checks passed. The independent tester separately passed the final two bracket-assignment regressions.
- The independent full-suite run reported 746 tests, 98 errors and 90 skips. The errors were Git initialization failures caused by a PDF test restoring empty harness environment variables incorrectly on Windows. The same minimal sequence reproduces on `main`; this is not a green full-suite result.
- Recovery in a process without the injected Git configuration: all 81 individually blocked tests passed; 17 blocked classes expanded to 124 actual tests, with 123 passing and one existing failure: `test_kb_settling.SettlingTest.test_source_that_changes_during_the_pass_ends_it_and_keeps_the_records` (expected `settle`, received `done`). That failure also reproduces on archived `main`. No new regression was found.
- Skips: 73 Go tests without the runtime, 3 POSIX-only tests, and 14 optional compiler-bundle, Vue, Poppler or older-helper checks. Not established: installed-host integration, private-project acceptance, fresh real-project scans, Graphify runtime parity, or performance improvement.
- Independent reviewer and tester recommend merge for this bounded correction with the baseline limitations above disclosed. Fixes are published on the existing PR, all three bot threads have evidence replies and are resolved, and GitHub reports a clean merge state with the available check passing. The PR readiness comment records the delivered revision and limitations. Next action: owner decides whether to merge; this work does not merge or release.
