# Block-level change plan

Status: approved by the owner on 2026-12-27. Implements the [spec](../specs/2026-12-27-block-level-changes.md). [Vietnamese companion](2026-12-27-block-level-changes.vi.md).

| File | Change |
| --- | --- |
| `tools/knowledge_base/intake/ingest.py` | Compute the identity of each document block. |
| `tools/knowledge_base/build/drafts.py` | Record block identities and claim locators in the dependency record. |
| `tools/knowledge_base/contracts.py` | Validate the new fields. Change records become version 3. |
| `tools/knowledge_base/maintain/freshness.py` | Compare blocks, map moved locators and recheck them before applying. |
| `tools/knowledge_base/__main__.py` | Add `--recheck`, the new counts and `carry-draft`. |
| `plugins/kb/skills/curate/SKILL.md` | Tell the curator to read added blocks and nearby claims. |
| `tests/test_kb_block_changes.py`, `tests/test_kb_freshness.py` | New cases, and the old whole-document expectations. |

1. Write failing tests for each row of the behavior table and for each refusal.
2. Implement until they pass, then update the old tests that asserted the whole-document rule.
3. Try a one-row edit and an inserted row on a private specification outside the repository.
4. Rerun the existing suite and compare it with the baseline.

## Risks

| Risk | Response |
| --- | --- |
| A real change is not flagged. | Include headings and the lead-in in the identity, treat unequal duplicates as changed, and list every added block. |
| A moved citation points to other text. | Accept only the exact mapped locators for unaffected claims. |
| An old record loses protection. | Keep the whole-document rule when identities are missing. |

## Checkpoint

- Tests: 16 new tests pass, and the 41 maintenance tests pass with the new expectations. The Windows-only intake, catalog and snapshot tests were run on macOS with a stand-in for one Windows module; the only failure also occurs without this change.
- One private 41-page specification with 35 claims: a one-row edit flagged 1 claim instead of 18. An inserted row flagged none and moved 13 citations. A new section flagged none and moved 21. After each of five edits, every citation of an unaffected claim still pointed to the same text.
- Not run: Windows, Python 3.14 and the installed plugin.
- Next action: owner reviews the diff.

## Working rules

- Keep single-use logic inline. Never extract a function only for a test.
- Keep private documents, names and excerpts out of the repository.
