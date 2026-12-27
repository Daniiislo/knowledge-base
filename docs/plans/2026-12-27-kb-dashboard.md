# Knowledge dashboard plan

Status: implemented, waiting for the owner to review the diff. Implements the [spec](../specs/2026-12-27-kb-dashboard.md). [Vietnamese companion](2026-12-27-kb-dashboard.vi.md).

| File | Change |
| --- | --- |
| `tools/knowledge_base/read/dashboard.py` | Collect rules, citations and source states, then write the page. |
| `tools/knowledge_base/read/dashboard.html` | Page layout, style and behavior. |
| `tools/knowledge_base/__main__.py` | Add the `dashboard` command. |
| `plugins/kb/runtime/knowledge.py` | Require absolute paths inside list options too. |
| `plugins/kb/skills/build-knowledge/SKILL.md` | Offer the page to the reviewer. |
| `tests/test_kb_dashboard.py` | Synthetic cases for each display rule. |

1. Write failing tests through the command line entry point.
2. Implement the command and the page.
3. Open the page with two private drafts outside the repository, and compare every citation with the files.
4. Rerun the existing suite and compare it with the baseline.

## Risks

| Risk | Response |
| --- | --- |
| Green checks are read as "the rules are correct". | State the limit next to the checks. Never use the words correct or approved for a rule. |
| Source text injects a script. | Embed it as escaped data, show it as text and block the network in the page. |
| A private page lands in a repository. | Reuse the check that keeps private records outside approved roots and this tool. |

## Checkpoint

- Tests: 12 new tests pass on macOS.
- Two private drafts on one page: 74 rules and 206 citations. A separate script read every cited passage from the files, and all 206 matched the page data. A check in the browser confirmed that the page shows the same text and marks the same lines.
- One edited row in a private document: the page marked 1 of 19 files as changed, withheld the text of its 22 citations and kept the other 84.
- Browser: the four views were opened in one Chromium-based browser at 1440 and 390 pixels wide. Rules and sources were also viewed in dark mode. No console messages appeared.
- Not run: Windows, Python 3.14, the installed plugin and other browsers.
- Next action: owner tries the page and reviews the diff.

## Working rules

- Keep single-use logic inline. Never extract a function only for a test.
- Keep private documents, names and excerpts out of the repository.
