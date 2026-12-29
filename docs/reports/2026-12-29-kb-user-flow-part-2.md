# KB user flow, part 2: update

[Vietnamese companion](2026-12-29-kb-user-flow-part-2.vi.md). Tested on 2026-12-29 on Windows, for part 2 of the [spec](../specs/2026-12-29-kb-user-flow.md).

**Result:** a fresh agent ran `kb:update` on the KB from [part 1](2026-12-29-kb-user-flow-part-1.md). It found one changed code file and one new document without being told about them, corrected the rules concerned, and left the others as they were. Afterwards `kb:ask` answered with the new rules.

## Whole flow

The synthetic project got two changes: the first late day became free in the fee calculation, and a new document set the terms for deposits and the retention period.

| Acceptance | Observed |
| --- | --- |
| A changed file and a new document are found without being named | Met. The agent explained both changes in plain words, suggested both areas for the document, showed the cost and waited. |
| Only what is affected changes | Met. Of 106 rules, 6 were reworded, 11 were added and none was removed. All others kept their wording. Here both areas were affected; an engine test shows that an unaffected area keeps its page. |
| Readers keep the old page until the new one is checked | Met in engine tests |
| `kb:ask` gives the new rule | Met. A fresh agent was asked for the fee of a tool that is 3 days late: 1.00, because the first day is free. It said that the workshop lead intends this, and that the lending rules still lead to 1.50. It also answered a question that only the new document covers. |
| A decision by a person is recorded and ends when its rule changes | Met. The run recorded two decisions and carried an earlier one to the new page. The end is covered by engine tests. |
| Nothing changed: no agent starts | Met, in a task and in the last check of the run |

A reviewing agent rejected 2 of the new rules, because they left out the maximum fee. They passed after a correction. The changed and new rules were then compared by hand with the document and the code, and no error was found.

The update took 7 minutes for two areas at once. The host showed between 374,000 and 558,000 tokens for the four agents, depending on whether it counts a resumed agent's first round twice, and 130,000 for the coordinator. The estimate was 300,000; it is now 250,000 for each area.

## Skill tasks

Each task used a fresh agent and a simulated user.

| Task | Result |
| --- | --- |
| `update`: nothing changed, and the user settles a conflict | Passed. The decision was recorded in the user's words, and no agent started. |
| `update`: one changed file and one new document | Passed, see above |
| `update`: the user says that a rule is wrong | Passed. The sources contradicted the user in both cases. The agent showed the lines, changed nothing, asked whether the sources are outdated, and offered to record the answer with the role. |
| `ask`: a decision by a person | Passed. The answer names the intended value first, then what the program does. |
| `ask`: files have changed | It named the number of changed files, but not that the rule of this very answer was concerned. See below. |
| `update` after the review: a new document, a Word file, and two answers of the user | Passed up to the approval of the cost, where the task ended. The order of its questions was unclear in the skill and was corrected; the new text was not tried again. |
| README: a fresh reader | Found the installation, the first steps, the place for documents and the limits. Six unclear sentences were corrected. |

## Defects found by the runs

| Defect | Correction | Checked by |
| --- | --- | --- |
| The new skill could not check the computer or create a map | One launcher for `init` and `update` | Test with the assembled plugin |
| Any new C# file, and any new version of the map tool, made every rule that cites code count as affected. The update therefore checked 90 rules where 8 cited the changed file. | The recorded compiler identity no longer contains the list of files. A new map tool alone does not count as a change. | Unit and engine tests |
| A decision about one conflict also closed another one that shared a rule | A decision settles only the contradictions of its own rule | Engine test, and the KB of the run |
| `ask` could not tell which rules rest on a changed file | It now receives their names and marks them in the answer | Engine test |
| Authors did not see which citations of a changed code file to find again | They are listed for them | Engine test |

For the second row, the relevant part of Graphify was read (`graphify/cache.py`, commit `1ecd1cd3829bd02332ef0f11e3ea66ded9602560`). It also keeps the version of the extractor apart from the hash of each file. This was a source review, not a comparison at run time.

## Review of the whole change

Two fresh agents reviewed the branch: one the engine, one the skills and documents. Both asked for fixes before a merge. Each finding was checked against the code first. A third agent then reviewed the fixes and found eight more problems, three of them important. They are fixed as well, each with a test. The important findings:

| Finding | Now | Checked by |
| --- | --- | --- |
| A private document's name without its suffix reached the published pages | Private files get a neutral label. The choice holds for the whole KB, also for areas added later. | Engine test |
| The warning on a rule stayed when the rule was found right, or when the change was undone | Both cases remove it and close the pass | Engine tests |
| A rule called wrong during an open update was not looked at again | A new pass covers both rules | Engine test |
| A deleted file that was not committed blocked the update with a wrong message | It counts as removed. Files that are too large are named. | Engine tests |
| New Word and PDF files were reported as "nothing changed" | They are listed with the reason. A replaced PDF is noticed by its date. | Engine test |
| A decision about a contradiction also hid contradictions that appeared later | It covers only the statements that the person saw, and ends when they are reworded | Engine test |
| The words of a person could carry a private path into the shared folder | They pass the same check as a page | Engine test |
| After the private work folder was lost, a new build ended at once without doing anything | The area is built again, and readers keep the old page until then | Engine test |

The automated review of the pull request, and a second look at its fixes, found five more problems. All were reproduced and fixed, each with an engine test:

- A page that was updated was not compared with the other areas again. Now only the changed pages are compared, once for each update.
- `kb:ask` did not notice an edited file when an unchanged copy of it existed in the project. A page now records the place of each file as a hash, unless the names of files are hidden.
- An update that interrupted an open comparison and was then undone lost what the comparison had found. The page is now compared again.
- An update could not finish when only a file was removed that no rule cites.
- Changed project or compiler settings were not noticed when the code stayed the same. With a new map, the rules about code are now checked again.

## Not established

- The whole update after the corrections in the table above. Their parts were tested.
- `init` and `update` with agents from the published package, and any command inside a Codex session. The release section below says what was tried.
- Large projects, repeated runs, and an update after a new compiler version. The last one checks every rule that cites code in the areas that are updated.
- The comparison after an update with real agents. It is covered by an engine test, and the estimate of an update does not include it.
- When the names of files are hidden, `kb:ask` can miss a changed file if an unchanged copy of it exists. `kb:update` still finds it.
- Pages of an area that was taken out of the plan stay visible. `kb:update` names them, but no command removes them.
- After a change of line endings only, a page is left alone. When another file of the same area changes too, its rules are checked again.
- A moved file counts as removed and added. Its rules are checked again even when the text is the same.

## Tests

The full suite has 951 tests; 176 were skipped because their compiler, Go, Poppler or assembled plugin was not configured, and none failed. The five test files that need an assembled plugin and the C# or TypeScript compiler ran separately against plugins assembled from the final code: 33 tests, 2 skipped, none failed.

## What happened to each old rule of `curate`

| Rule in the old text | Decision |
| --- | --- |
| Ask the user which files changed; register each one | Drop: the engine compares all files of the plan |
| Do not register files that nobody named | Changed: files inside the approved folders are found, and the user approves where they belong |
| `register-source`, `ingest-document`, `record-map`, `check-changes`, `carry-draft`, `propose-update`, `apply-update` and digests by hand | Engine: `find-changes`, `start-update` and `publish-ready` |
| Record the map again after a code change | Engine refuses to go on without it; the skill says how |
| Read added paragraphs even when no claim is affected; begin with the nearby claims | Keep in the author guide |
| `--recheck` for a rule that no longer holds | Keep: `recheck.json` for authors, `--recheck` for a rule that a person calls wrong |
| Change only affected claims, coverage and gaps | Engine |
| Keep both claims and the conflict | Keep, in the author guide |
| Leave a question unresolved without evidence | Keep: an update that fails keeps the old page with its warning |
| Do not approve your own correction | Keep |
| A gap report does not change shared knowledge | Keep, in `ask` and `update` |
| Do not edit snapshots or bypass a digest | Merge into "when a command refuses something" |

## Release 0.3.0

The package is commit `c9c88e5` of the branch `release/v0.3.0`, assembled from the merge of the pull request. Both marketplaces name this commit.

| Check | Result |
| --- | --- |
| C# compiler package | Built again from the current source with .NET SDK 10.0.402. All 154 tests that need a compiler passed; 17 of them used a build of the same source that is not self-contained. |
| Node and TypeScript packages | Same hashes as in version 0.2.0 |
| Package contents | Engine, seven commands, equal versions; no private files or machine paths found |
| Installation from GitHub in a clean profile | Worked in Codex 0.179.0 and Claude Code 2.1.358 |
| `check-computer`, then `map` with the real download, from both installations | Worked on a synthetic C# project; both maps are the same |
| `kb:about` and `kb:ask` in Claude Code | Answered from the KB of the trial, with links to its rules, and said that the KB does not cover what the question named |

The list of compile references is not part of this release, because it was made for trial projects and not reviewed for others. Without it, the map of a C# project stays partial where a NuGet package is missing on the computer.
