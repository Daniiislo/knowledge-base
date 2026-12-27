# Whole-repository KB plan

[Vietnamese companion](2026-12-27-whole-repository-kb.vi.md) · [Spec](../specs/2026-12-27-whole-repository-kb.md)

Status: approved by the owner on 2026-12-27. It succeeds the open steps of the pilot, whose results stay in the [pilot report](../reports/2026-12-22-evidence-based-kb-pilot.md).

| Step | Surfaces | Done when |
| --- | --- | --- |
| 1. One KB, many capabilities | `publish/snapshots.py`, `maintain/freshness.py`, `read/retrieval.py`, `contracts.py`, `__main__.py`; the `ask`, `build-knowledge` and `curate` skills | Two synthetic capabilities are activated, updated and marked stale separately, and an index and status from the pilot still work. |
| 2. Capability list | File accounting command, `build-knowledge` skill | Every file in a synthetic repository is assigned, excluded or reported, and the approved list appears in the index. |
| 3. One run | Run state in the work folder, skill orchestration | An interrupted run on a small repository finishes without repeating completed capabilities. |
| 4. Acceptance | One new public repository | Gates W1 to W5 have a reported result. |

- Step 1 also adds three questions to the existing search for missing rules: is a defect or example in a document still true in the code, does a comment state an intention, and is a refusal or failure logged or reported. The last blind test failed on such details.
- Work test first. Run the related test files in parallel while working, and the full suite once per step.
- Ask the owner before step 4 about the repository and the expected token use. Commits, pushes and package installation need their usual approval.
- If a step fails its check twice, stop and report instead of adding process.

## Checkpoint

- Decided: one KB per repository; acceptance on whole-repository questions.
- Step 1 is done. Sixteen new tests cover two capabilities that are activated, updated and marked stale separately, and an index and status in the pilot form. The full suite ran 592 tests with no failure; 83 were skipped because Go, Poppler, a compiler runtime or a staged plugin was not configured.
- The staged plugin combined two earlier reviewed pages from different repositories into one KB. One agent then answered three questions: one page, two pages, and a topic listed as not covered. It opened only the index and the two pages it needed, and did not invent an answer for the missing topic. The answers were not graded against a key, so this is a check of the route, not acceptance.
- Step 2 is done. `check-plan` accounts for every tracked file and document of the approved scope; twelve new tests cover it, and the full suite ran 604 tests with no failure and 83 skipped. An agent used the installed guide on a public repository with 1,218 code files and 32 documents in scope. Its first proposal assigned or excluded every file: 18 capabilities, of which 6 were technical. No owner judged that list, so its quality is not established. The guide now also covers files with secrets, general documents and repeated technical code, and asks for fewer technical capabilities.
- Two open branches, block-level changes and the dashboard, touch the same command table. Merging block-level changes needs one small manual resolution in `runtime/knowledge.py`.
- Step 3 is done. `start-build` registers every assigned file at once, `build-status` derives the next action from the finished files, and `publish-ready` exports and activates complete reviews one after another. Fifteen new tests cover it, one of them on the staged plugin; the full suite ran 619 tests with no failure and 83 skipped.
- The staged plugin then built a synthetic repository of nine files with three capabilities, with separate agents as authors and reviewers. One agent was stopped in the middle of its step; the run continued with that step and repeated nothing else. Each first review rejected claims (one, two and six), each second review approved all. Every step took 60,000 to 100,000 tokens, about 300,000 per capability.
- A comparison agent found both contradictions that were planted across capabilities. One reader answered four questions correctly against the source, including two contradictions, one question over two pages, and one topic that is not covered. The repository is tiny and was written by the implementer, so this is not acceptance.
- Step 4 was run on a new public repository; see the [report](../reports/2026-12-27-whole-repository-kb.md). W1, W4 and W5 pass. **W2 and W3 do not**, because an author sees only the files of one capability and leaves gaps that another page or file settles.
- The owner then approved [one folder](../specs/2026-12-27-whole-repository-kb.md#4-keep-everything-in-one-folder) for the pages, map, dashboard and private records, and a dashboard that is written at every publication. Both are done. The full suite ran 671 tests with no failure; three were skipped because their stand-in helper is a POSIX script.
- The source map view on another open branch merges without a conflict. It still refuses to write inside the repository, so placing its page in `docs/kb` is a follow-up after both are merged.
- The owner approved a pass over the whole repository and clearer names for the two pages: "KB check" (`review.html`) and "Code map" (`code-map.html`). Both are done on this side. After the last change, 703 tests ran with no failure and three skipped; the Go tests first needed a helper rebuilt from the merged source.
- Repeated with 14 new questions: no false statement, but the KB answered 12 or 13 of 14 and the sources 14. The token reduction fell to 4.3%. **W3 and W4 are not met**; see the [second pass](../reports/2026-12-27-whole-repository-kb.md#second-pass-over-the-whole-repository).
- The owner then approved two of three follow-ups and asked not to build the test repository again, because of its cost. Both are done: `check-plan` lists excluded program files that a capability uses, and `start-settling` opens only pages that a listed conflict or an answerable gap concerns. On the saved plan of the test repository, the new list names 20 files, and the one that made an answer wrong is second. That check used no model. **The effect on answers and the cost of the narrower pass were not measured.**
- The source map view is merged. Its page is now called "Code map", may be written to `docs/kb/code-map.html`, and links "KB check"; both pages were made for the test repository. The full suite ran 721 tests with no failure and three skipped.
- The owner then approved reading single questions and a small repeat on the test repository without a new build. Each snapshot now holds one file per question, and the index lists the questions. With 14 new questions the KB and the source both answered 14 correctly: **W2 and W3 pass, W4 does not** (5.9%). The narrower pass cost 8.45 USD for four pages. See the [third run](../reports/2026-12-27-whole-repository-kb.md#third-run-single-questions-and-a-narrower-pass).
- Open: W4. After the run the reader guide was changed to avoid repeated reads; its effect needs new questions and owner approval.
