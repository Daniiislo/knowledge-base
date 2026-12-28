# PR review fixes: HTTP links

[Vietnamese companion](2026-12-28-pr9-review-fixes.vi.md).

Scope authorized by the owner: review the existing findings, fix confirmed defects, and commit to the existing PR branch. This bounded correction follows the [product architecture](../PRODUCT_DESIGN.md), [layout decision](../decisions/2026-12-18-source-map-layout.md) and approved [HTTP link spec](../specs/2026-12-28-cross-repository-links.md). It does not replace the accepted design.

## Capability and contracts

Users follow HTTP requests to their actual handlers without false certainty. The JavaScript and Go readers consume approved synthetic source files and emit method/base/path facts; the linker consumes finished maps and emits either one supported edge or unresolved candidates. Preserve provenance and repository isolation. Knowledge synthesis, document evidence, private-project acceptance and installed-host commands are not established by these checks.

## Findings and implementation order

1. **P2, existing finding:** retain a static route that can outrank a parameter route for a dynamic request. Compare complete precedence ranks; exclude candidates already dominated by a certain route. Verify dynamic/static overlap, later segments and fixed requests.
2. **P2, existing finding:** preserve the Axios base/URL boundary through wrapper substitution. Join relative paths with one slash and ignore the base for absolute URLs by default. Verify both slash boundaries, a base path, absolute override and wrappers.
3. **P2, additional finding:** apply Go standard-library semantics to fixed text for `TrimSpace`, `TrimLeft`, `TrimRight` and `QueryEscape`. Keep prefix/suffix operations distinct and retain uncertainty for dynamic text. Verify exact emitted paths.
4. **Test portability:** write synthetic scan inputs with LF, matching checkout fixtures. Do not relax source-digest verification to accommodate newline differences.
5. Run focused compiler/link tests, independent tester verification and controller diff review; stage only this batch and commit/push to the existing branch. No merge or release.

## Reference check

Reviewed Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`, `graphify/cross_repo_calls.py`: parked unresolved evidence is joined only for an unambiguous target. This correction preserves that guard; HTTP routing and Axios/Go URL semantics deliberately remain adapter-specific. No upstream implementation was copied. No Graphify runtime comparison was performed. Axios `lib/core/buildFullPath.js` and `lib/helpers/combineURLs.js` were reviewed for absolute override and slash joining.

## Checkpoint

- Original route precedence tests reproduce both false-certain links; the new Axios regression fails against the original helper.
- Windows revealed two fixture failures caused by CRLF scan inputs versus LF checkout bytes. Explicit LF removes these failures without changing the reader's digest gate.
- Controller verification on Windows with Python 3.14.6, Node 24.18.1, TypeScript 6.0.3 and Go 1.26.12: cross-repository suite 41 passed; final expanded Axios and Go regressions also passed individually. Batch adapter 6 and source-map contract 2 passed; JavaScript syntax check and Go helper build passed. Both compiler regressions failed against the original implementations before the fixes.
- Independent tester: plugin 11, view 18, CLI 2 and navigation 20 passed; Go adapter 66 passed with 3 POSIX-only skips; JSX compiler 9 passed with 2 staged-bundle skips. Final diff review found no blocking issue.
- All planned fixes are complete. Not checked: full repository suite, private project scans, installed-host commands, staged plugin compiler bundles, browser rendering and Graphify runtime parity. No dependencies were added or upgraded; existing local tools were used. Next action: commit and push this batch to the existing PR branch.
