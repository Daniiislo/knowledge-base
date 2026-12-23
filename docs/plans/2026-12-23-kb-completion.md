# Knowledge Base completion plan

[Vietnamese companion](2026-12-23-kb-completion.vi.md) · [Product architecture](../PRODUCT_DESIGN.md) · [Gates](../specs/2026-12-22-source-map-agent-utility.md#approved-acceptance-gates) · [Status report](../reports/2026-12-22-evidence-based-kb-pilot.md)

Status: **approved by the owner on 2026-12-23; two blind capabilities have failed P1.** It replaces the open steps of the [pilot plan](2026-12-22-evidence-based-kb-pilot.md) and the [builder audit plan](2026-12-23-builder-completeness-audit.md). Their completed work and failed results stay as recorded.

## Goal

A maintainer builds a reviewed KB for one capability with the installed plugin. A fresh agent then answers questions about that capability correctly, without a checkout, and says what it does not know.

| Component | Input | Output |
| --- | --- | --- |
| Builder | Approved code, tests, configuration, documents and an optional source map | Private draft, investigation ledger and gaps |
| Omission check (new) | The same approved sources and the locked draft | Private list of missing or too broad rules, each with a source locator |
| Review | Corrected draft, omission list and evidence | Decision for every claim, then a snapshot |
| Reader | Active snapshot only | Cited answer with gaps and freshness |

This plan does not establish whole-project coverage, other hosts, remote reading, PDF/DOCX input or lifetime savings.

## Why this approach

The [report](../reports/2026-12-22-evidence-based-kb-pilot.md#what-the-results-say) shows that drafts are mostly accurate but incomplete, with or without a map. Review checks only what the draft already says. The smallest useful change is a second reader whose only job is to find what is missing. More map tuning or a stricter ledger does not address that cause.

## Decisions needed from the owner

Decisions 1 and 2 change approved gates; the spec currently requires all of them. If approved, record a bilingual spec amendment before slice 2. The pilot verdict stays failed.

1. **Measure completeness at publication.** Add gate P1: the *reviewed snapshot* contains 100% of decisive facts and at least 95% of mandatory facts, with no material false claim. These are the G2 thresholds. G2 on the first draft is still measured and reported, but only P1 decides whether the KB can be used.
   Recommended, because readers see the snapshot and never see the first draft.
2. **Separate the map claim from the KB claim.** G3 stays failed and is reported as "no demonstrated map saving". It no longer blocks KB acceptance, and map tuning stops. The spec already requires the two to be reported separately.
3. **Approve one new blind capability.** It needs public or otherwise approved sources and at least two documents. All earlier holdouts have been used.

If any decision is declined, stop after slice 2. Its exit then uses the same measurements without calling them P1, and the KB is offered only as an assisted draft.

## Slices

### 1. Add the omission check

- Files: the `build-knowledge` skill, its `references/records.md`, the builder audit spec pair, and `tests/test_kb_builder.py`.
- After the first valid draft is locked, a fresh agent reads the approved sources and lists missing conditions, blockers, exceptions, outcomes and document rules. It also lists claims that are too broad. Every item needs a locator.
- The author checks each item against the source, then saves a corrected draft and a matching investigation ledger as new files and validates them together. The first draft never changes. One round only.
- Reuse the current contracts and validator. Add no schema, command or dependency.
- Verify: a synthetic capability whose draft lacks one code exception and one document-only rule. A fresh agent must find both and must not invent others. Run the focused builder and packaging tests.

**Exit:** both planted omissions are found and every reported item is supported by the source. If not, make one wording correction and repeat once.

### 2. Run the complete primary journey

- Commit slice 1 locally once the owner approves it. Stage the plugin from that commit, run setup and install it in the approved host. Use the installed skills, not a separate benchmark harness.
- Run build, omission check, review, snapshot and activation. Then ask three of the six existing questions, including the two that cost more through the KB. The reader already passed all six on an earlier snapshot. Record tokens for every session, including review.
- Finish the paused maintenance test on its isolated copy: apply the reviewed document change, then ask one question about it. The active primary KB is not touched.

**Exit:** P1 holds, all three answers are correct, the update answer is current, and no session is missing its token count. This covers G8 on the primary scope. G7 stays partial because only one of its four probes is repeated.

### 3. One blind acceptance

- An independent person or agent freezes the answer key and six questions before the build. The builder, the omission checker and the reviewer never see the key.
- Run the slice 2 workflow once, then six KB answers, two repeats and six raw-source answers. Do not run separate map arms.

**Exit:** P1, G4, G5 and G6 pass on this capability.

### 4. Hand off

- Run the full suite with the C# runtime and the staged plugin. List every remaining skip.
- Update the report, README and roadmap with the observed result. Prepare release notes.
- Report G1–G8 and P1 one by one. Gates that were not repeated keep their earlier status.
- A push, pull request or release needs separate owner approval.

**Exit:** the owner has a verdict for each gate and an installable local plugin.

## Limits that keep this short

- **32 model sessions** as the base count, below. One correction in slice 2 may add up to four. Slice 3 has no correction. One grader session per slice checks the snapshot first, then the answers. The builder and reader share is 20; the previous design allocated 36 for that share alone.

  | Slice | Sessions | Total |
  | --- | --- | ---: |
  | 1 | Omission check, one possible repeat, independent review | 3 |
  | 2 | Build, omission check, correction, review, 3 answers, 1 update answer, grading | 9 |
  | 3 | Key, build, omission check, correction, review, 6 answers, 2 repeats, 6 raw-source answers, grading | 20 |

- One correction batch in slices 1 and 2, followed by one targeted recheck. No second blind capability without a new owner decision.
- One independent review of the slice 1 change and one independent grading of slice 3. No reviewer per file or per fix.
- Retry a session only for a provider or infrastructure failure, once, and report it separately. Never retry a poor answer.
- Run focused tests while working and the full suite once, in slice 4.

## When to stop

| Observation | Action |
| --- | --- |
| The omission check misses planted rules twice | Stop. The approach does not work as designed; report before trying another. |
| The primary journey fails P1 after one correction | Stop before spending the blind capability. |
| The blind capability fails P1 | Skip its reader sessions, keep the failure, and offer the KB only as an assisted draft that needs expert review. |
| P1 passes but answers fail | Correct the reader guidance only. The capability becomes regression data. |

## Checkpoint

- Done: the implementation is committed locally in dependency order; the report was condensed and earlier records were archived outside the repository.
- Owner decisions 1–3 were approved. The owner then approved finding the cause first, so the synthetic check in slice 1 was replaced by a regression run on the two old drafts. The separate primary journey in slice 2 was skipped.
- Changed from slice 1: `validate-draft` gained one output field, because a computed list exposed all seven missing facts.
- Slice 3 ran once without a map and failed P1 under strict grading. See the [follow-up results](../reports/2026-12-22-evidence-based-kb-pilot.md#follow-up-missing-rule-check-and-new-blind-capability).
- The owner then approved correcting the reading cost and the unsupported inferences, and approved a second blind capability. It ran once: no material false claim and a 50.7% median token reduction, but P1 failed by one partial decisive fact and the KB answered 4/6 against 5/6 from raw sources. See the [second follow-up](../reports/2026-12-22-evidence-based-kb-pilot.md#second-follow-up-cheaper-reading-and-claims-inside-approved-sources).
- Next: the owner decides whether P1 keeps requiring 100% of decisive facts, or accepts a small number of omissions when there is no material false claim. Until then the KB stays an assisted draft that needs expert review.
