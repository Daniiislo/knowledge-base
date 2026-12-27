# Evidence-based KB pilot: status report

[Vietnamese companion](2026-12-22-evidence-based-kb-pilot.vi.md) · [Spec and gates](../specs/2026-12-22-source-map-agent-utility.md) · [Later whole-repository report](2026-12-27-whole-repository-kb.md)

Updated 2026-12-23. **Verdict: not accepted.** The workflow runs end to end and gives correct answers on the primary capability. On unseen capabilities the first draft still misses decisive rules, and the source map has not shown a reliable benefit.

This report keeps the results that decide the next step. Target names, answer keys, transcripts and the full measurement history stay in the restricted work record. No failed result was removed or regraded.

## What works

- An installed agent can register approved code and Markdown or text documents, draft claims, export a reviewed snapshot, answer from it without a checkout, and find claims whose evidence changed.
- A reviewed primary snapshot with 38 claims is active locally. Six of six new KB-only answers passed independent grading, with no source access. This snapshot has no paired raw-source run, and its source working-tree state is unknown. Review had to correct one claim that omitted a bypass condition.
- Setup resolves supported C# references from one approved plan. Nobody has to find a DLL.

This was verified on Windows x64 with Codex and a local marketplace. Claude Code, remote reading, PDF/DOCX input and a published release were not verified.

## Gates

| Gate | Result | Evidence |
| --- | --- | --- |
| G1 Map | Samples pass | Primary: 27/30 calls and 10/10 method relations. Second holdout: 30/30 and 5/5. No forbidden links. The first holdout failed with 22/30. |
| G2 Builder | **Fail** | Primary: 18/18 mandatory facts. Second holdout: 17/22, three decisive facts missing. Third holdout: 18/20, one decisive fact missing. |
| G3 Map usefulness | **Fail** | See the table below. |
| G4 Reader | Primary only | Raw input 6/6 and KB 6/6. Holdout readers were not run because the knowledge was known to be incomplete. |
| G5 Truth and access | Primary only | No material false claim and no access outside the active snapshot. |
| G6 Answer cost | Primary only | Median paired token reduction of 28.66%, measured on an earlier reviewed snapshot. Two of six questions cost more through the KB. |
| G7 Maintenance | Partial | The original stale-document answer failed. A separate four-question check of the corrected reader passed. |
| G8 Host | Partial | A signed-in host ran all four skills with an earlier engine. The final version-bound audit is missing. |

## Builder comparison

A has no map, B uses the previous map, and C uses the candidate map. These are the valid final-configuration runs.

| Scope | Arm | Mandatory facts | Tokens |
| --- | --- | ---: | ---: |
| Primary | A | 18/18 | 341,555 |
| Primary | B | 18/18 | 500,212 |
| Primary | C | 18/18 | 419,134 |
| Second holdout | A | 16/22 | 288,728 |
| Second holdout | B | 19/22 | 425,846 |
| Second holdout | C | 17/22 | 422,148 |

A later overview-based run failed the structural handoff in all six sessions, so it has no gate credit. Its content is still informative: every arm found 18/18 facts on the primary scope and 18/20 on the third holdout. C used 535,400 tokens against B's 439,798 on the primary scope, and 382,929 against 548,886 on the third holdout, where it lost a mandatory fact. An earlier single run with the investigation ledger used 886,176 tokens and also failed the handoff.

B had two provenance errors in the final primary run and one material overstatement in an earlier one.

An earlier primary run showed a 30.92% token reduction for C against B. Final measurements replaced it, and B's record in that run had an identity error. Do not quote it as a current benefit.

## What the results say

1. **Recall is the main quality gap.** Arm C made no material false claim in the graded runs above, but it missed rules on both later holdouts. The arm without a map missed them too, so map changes alone will not close the gap.
2. **Review does not look for missing rules.** The reviewer checks claims and gaps that already exist. No step asks a second reader to look for conditions the draft never mentions.
3. **Map savings are not stable.** C used fewer tokens than B in some runs and more in others.
4. **The structural failures came partly from the harness.** It left out the validation loop that the installed skill provides. A later session with that loop submitted a valid draft, but a provider error stopped it before its final answer, so its total cost is unknown.

## Follow-up: missing-rule check and new blind capability

The read logs explain the seven facts missing from the candidate-map drafts of the last two holdouts. The builder had read the main source of five and did not record them fully. It never opened the file for the other two. None was caused by a missing map edge. `validate-draft` now lists every paragraph and file that no claim cites, and a fresh agent checks that list before review.

The complete workflow then ran once on a new public repository, with 105 code files and two documents. An independent agent froze 30 facts and six questions first. **Strict verdict: P1 fails.**

| Check | Result |
| --- | --- |
| Mandatory facts, first draft and final KB | 29/30 in both; decisive 25/26 in both. The order in which rules are checked is incomplete. |
| Material false claims in the final KB | 1 of 118. It inferred a result that depends on persistence code outside the approved sources. The reviewer had approved it. |
| Answers from the KB only | 5/6. The failure comes from that false claim and was graded as borderline. |
| Answers from raw sources | 4/6. One failure was graded as borderline. |
| Tokens reported by the host for the six answers | KB 142,351; raw sources 96,078. The KB cost 48% more. |

What this does and does not show:

- The missing-rule check added 12 claims and corrected others, but it did not change the score. Its benefit is shown only on the two old drafts, where it recovered five of seven facts in full.
- Review rejected two claims that hid an exception. It still let one unsupported inference through.
- The builder, checker, reviewer, readers and grader were Claude subagents, because the Codex quota was exhausted. The results cannot be compared directly with the earlier Codex runs, and access limits relied on instructions, not enforcement.
- No source map was used. One reader answered all six questions in one session per arm, and the planned repeats were not run. G4 and G6 therefore remain open.

## Second follow-up: cheaper reading and claims inside approved sources

Two problems from the previous run were corrected first: the reader opened several files that repeat the page, and one claim went beyond the approved sources. See [section 6 of the builder spec](../specs/2026-12-23-builder-completeness-audit.md#6-compact-pages-and-claims-inside-approved-sources-owner-approved-2026-12-23). The workflow then ran once on another public repository from a different domain, with 68 code and test files and four documents. An independent agent froze 30 facts and six questions first. **Strict verdict: P1 fails by one partial fact.**

| Check | Result |
| --- | --- |
| Mandatory facts | First draft 27/30, final KB 29/30 |
| Decisive facts | First draft 22/25, final KB 24/25. The KB does not say that a leak described in the policy document has since been fixed. |
| Material false claims in the final KB | 0 of 128 |
| Answers from the KB only | 4/6. Both failures were graded as borderline. |
| Answers from raw sources | 5/6. The failure was graded as borderline. |
| Tokens reported by the host for the six answers | KB 364,485; raw sources 852,778. Every question cost less through the KB, by 32% to 77%. The median paired reduction is 50.7%. |

What this does and does not show:

- Reading from the KB is now much cheaper than reading the code. The cost part of G6 is met here, but the KB answers were not better than the raw ones, so G4 is not met.
- One KB failure comes from the missing fact. In the other, the KB did not record that a response is documented in the code and that a refusal is not logged, so the answer called both unknown.
- The missing-rule check returned 26 missing rules, 6 broad claims and 3 unknowns. The reviewer then rejected 18 of 128 claims, including two that depended on unapproved code. After one narrowing round, all 128 were approved.
- The cost figures cannot be compared directly with the previous run. This time each question had its own session, and the approved sources were much larger, about 1.06 million characters.
- The agents were again Claude subagents, without a source map. Access limits relied on instructions. The builder reported that a wildcard printed 10 unapproved files; the reviewer found no claim that uses them. The repeats were not run. The reader sessions ran in parallel with the P1 grading, although the plan makes them depend on it, because their cost was the question being tested.
- Answers were graded without naming their origin, but the citation style can reveal it.

## Known limits

- All three holdouts and both follow-up capabilities are now regression data and cannot support a new blind claim.
- One KB root serves one capability. A snapshot does not describe the whole project or its live state.
- In the active snapshot, 62 registered sources are unresolved and all eight investigation dimensions have open gaps.
- Review cost was not metered, so total break-even is unknown.
