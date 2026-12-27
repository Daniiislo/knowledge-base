# Whole-repository KB acceptance report

[Vietnamese companion](2026-12-27-whole-repository-kb.vi.md) · [Spec and gates](../specs/2026-12-27-whole-repository-kb.md) · [Plan](../plans/2026-12-27-whole-repository-kb.md)

Date: 2026-12-27. Result: **not accepted, because of W4 only**. In the [latest run](#third-run-single-questions-and-a-narrower-pass) the KB answered 14 of 14 new questions correctly, as many as the source (W3), and no false statement was found (W2). The token reduction is 5.9% instead of the required 20% (W4). The two earlier runs below stay as they were recorded.

## What was tested

A public .NET repository that the project had not used before, at one pinned commit: 1,051 mapped files. The packaged plugin was installed in Claude Code from a local marketplace and used through its skills only: setup, build, ask, curate. Installation in Codex was checked, but the build ran in Claude Code. Installation from GitHub was not tested.

The source map resolved 1,069 of 7,963 calls (13%), and 66 packages were unavailable, so it helped navigation but could not prove most relationships.

## Results

| Gate | Result | Evidence |
| --- | --- | --- |
| W1 coverage | Pass | Every file in scope was assigned or excluded. Seven capabilities were published in one run of 47 minutes, three at a time: 1,117 claims, 191 open gaps. First reviews rejected 51 claims, second reviews none. |
| W2 truth | Not met | A comparison of the published pages found six contradictions. At least three need a correction of a page. |
| W3 answers | Not met | 14 new questions, graded blind against a key written from the source: 12 of 14 with the KB, 14 of 14 without it. |
| W4 cost | Pass | Median reduction of 24.8% in tokens per question; median time 14 instead of 29 seconds. Money was not saved: 7.18 instead of 6.73 USD for all questions. |
| W5 update | Pass | One changed setting marked exactly 3 of 1,117 claims. Two were corrected and reviewed by a separate agent; the other six snapshots stayed byte-identical. |

The build cost about 46 USD: 57.7 million processed tokens, mostly cached.

## Why two answers were wrong

Each author may read only the files of its own capability. When a rule depends on a file elsewhere, the page records a gap, although another page may settle it. Of the 191 gaps, 112 mention files outside the capability, and at least 25 are settled by another page. Both wrong answers were of this kind. The contradictions have the same cause.

## Second pass over the whole repository

Authors and reviewers could now read every file of the approved plan. Each published page was opened once more, corrected, and reviewed by a separate agent. The other gates were not measured again.

| | First run | After the pass |
| --- | --- | --- |
| Claims, open gaps | 1,117 and 191 | 1,388 and 133; 85 earlier claims were corrected |
| Contradictions between pages | 6 | 3 were wrong claims and are corrected; in 3 the sources themselves disagree, and both sides are shown |
| Correct answers (W3) | KB 12, sources 14 of 14 | KB 13 or 12, depending on the grader; sources 14 of 14 |
| False statements in KB answers | 1 | 0 |
| Median token reduction (W4) | 24.8% | 4.3%; -3% for questions over several areas |
| Median time per question | 14 s, sources 29 s | 16 s, sources 29 s |
| Cost of all answers | 7.18 USD, sources 6.73 | 8.53 USD, sources 6.10 |

The 14 questions were new, and seven instead of five needed several areas, so the two runs are not a direct comparison. An agent wrote them from the source without seeing the KB. Two agents graded independently, without being told which answer used the KB; its citation style can still reveal it.

- One answer was wrong for both graders. It says that something is not established, because the approved plan had excluded the file that settles it. The exclusion was made when the capabilities were listed, so no later step could correct it.
- One answer was borderline. It says that no alert is recorded instead of saying that there is none.
- The pages grew by about a quarter. A reader opens whole pages, so questions over several areas now read as much as the sources need.
- The pass took 20 minutes and about 49 USD, as much as the first build.
- In a few searches, agents also touched excluded files. They reported that no claim rests on them.
- A reviewer could not send back an answerable gap. This was added after the pass and is covered by synthetic tests only.

## Third run: single questions and a narrower pass

Three things changed after the second run. The plan no longer excludes the file behind the wrong answer. The second pass opens only pages with a listed conflict or an answerable gap. Readers open one short file per question instead of whole pages. The KB was not built again: its pages were published in the new form without a model, then one agent compared them and four of the seven were settled and reviewed.

| Gate | Result | Evidence |
| --- | --- | --- |
| W1 coverage | Pass | Every file of the corrected plan is assigned or excluded. |
| W2 truth | Pass | The comparison found one wrong claim, which was corrected before the questions, and one contradiction in the sources, which the pages now show. Two graders found no false statement in the KB answers. |
| W3 answers | Pass | 14 of 14 with the KB and 14 of 14 from the source, for both graders. |
| W4 cost | **Not met** | Median reduction of 5.9% in tokens per question, from -21% to 55%. |
| W5 update | Not measured again | It passed in the first run. |

| | KB | Source |
| --- | --- | --- |
| Tokens for all questions | 1.86 million | 2.21 million (KB 16% lower) |
| Median time per question | 18 s | 30 s |
| Cost of all answers | 4.37 USD | 5.42 USD |

- The questions were new: five for one area, seven for several areas, and two that the sources do not settle. The method was the same as in the second run.
- **The narrower pass cost 8.45 USD for four pages**, including one correction, instead of about 49 USD for seven. The comparison before it is not included, because its cost was not kept.
- Every request carries about 30,000 tokens of host instructions, and the shortest KB answer needs three requests. That is a floor of about 107,000 tokens. Some questions cost little more than that, or less, when answered from the source.
- Five answers needed extra requests. In some, several files were printed with one command, the host cut the output, and they were read again. The guide now asks for separate reads. Repeating those five answers lowered the tokens in four and raised them in one. These questions were known by then, so the results above do not include them.
- In one review an agent opened an excluded settings file. It reported this and did not use the file.

## Limits

- One repository and one build. The third run corrected that build; it does not show what a new build with the current guides would give. The first run had one grader. The citation style can reveal which answer used the KB, so the grading was only weakly blind.
- All three sets of questions are now known. A repeated test needs new ones.
- Only the computer that holds the private work folder can update the KB, because its records contain absolute paths.

## Fixed during the test

- Setup stopped on frameworks and project SDKs that the computer does not have. It now uses the closest installed reference and says so.
- A page that the engine refuses gets one more draft and then fails, so authors and reviewers cannot repeat forever.
- An update left the old warning in the status file. It now replaces it.
- The map, the pages and the page that shows rules beside their sources were in three places. They are now in `docs/kb`, and publishing writes the page "KB check" again.
- Git for Windows changed line endings, so a fresh clone refused its pages as damaged. The folder now carries a rule that prevents it; a commit and clone of the trial KB passed.
