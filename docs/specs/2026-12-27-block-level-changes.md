# Document changes by block

Status: approved by the owner on 2026-12-27. [Vietnamese companion](2026-12-27-block-level-changes.vi.md). [Plan](../plans/2026-12-27-block-level-changes.md).

This spec refines the maintenance step of the [product architecture](../PRODUCT_DESIGN.md), which asks that changed evidence flags only the affected pages.

## Problem and end-user capability

Change detection compares whole files. Editing one row of a long specification flags every claim that cites the document. In one trial, a one-row edit in a 41-page document flagged 18 of 35 claims, while one claim cited that row. Reviewers who must reconfirm many unchanged claims stop reading them carefully.

**End-user capability:** after a document changes, a maintainer sees which claims cite changed text, which claims stand next to a change, and which new text no claim covers yet.

## Behavior

A block is a heading, a paragraph or a converted table row. Its identity is its text together with the headings above it and the lead-in before it. A lead-in is the last paragraph of the section that ends with a colon, such as "The following cases are not paid:". A changed heading or lead-in therefore changes every block that depends on it.

| Change in the document | Result |
| --- | --- |
| A cited block was edited or deleted | The claim is affected and becomes stale for readers. |
| A cited block only moved | The claim stays valid. The record maps its old locator to the new one. |
| A block was added or edited | It is listed under `added`, so a curator reads it. |
| Another block in the same section changed | The claim is listed as nearby. It is not stale. |
| The same text now appears more or fewer times | Every claim that cites it is affected, because the match is ambiguous. |

- A curator can add claims with `--recheck <claim ID>`. The option can only widen the result.
- Code, tests, configuration, removed documents and documents with a new classification keep the whole-file rule.
- A dependency record written before this change has no block identities. It keeps the whole-document rule.
- `check-changes` reports the number of changed blocks, moved locators and nearby claims.
- `carry-draft` copies the previous draft to the new source version, moves the locators that the record maps, and lists the citations that still need work. It never changes a claim's text.

## Safety

- `propose-update` accepts an unaffected claim only when it is identical except for exactly the mapped locators.
- The change record carries the block identities that it compared. Every later step repeats the comparison, and `apply-update` also recomputes the identities from the current files. An edited record cannot hide an affected claim.
- Block identities are hashes in private records. A snapshot still stores only the digest of the dependency record.
- The rules prefer a false alarm to a missed change. A renumbered heading flags the blocks below it.

## Known trade-off

A new row does not make an existing claim stale, even when the row is an exception to it. A program cannot tell. The curator must read every block under `added` and use `--recheck`, or draft a new claim. Until then, readers see the old claim as current, as they already do when a new source is added.

## Not established

- Changes by line or symbol in code.
- Detection of a meaning change without a text change, such as an edited image or highlight.
- Automatic checks. A maintainer still starts the comparison.

## Acceptance

1. Tests cover every row of the table, both widening options, old dependency records and every refusal, with synthetic documents.
2. On a private specification, a one-row edit flags exactly the claims that cite the row, and a row inserted above others flags none and maps every moved citation.
3. A corrected draft passes from `check-changes` to `apply-update` with moved locators.
4. Existing tests change only where they asserted the whole-document rule.
