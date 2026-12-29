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

## Not established

- The whole update after the corrections in the table above. Their parts were tested.
- The installed plugin in Codex or Claude Code. This belongs to the release.
- Large projects, repeated runs, and an update after a new compiler version. The last one checks every rule that cites code in the areas that are updated.
- Updated areas are not compared with each other again. A contradiction between two updated areas can stay unnoticed.
- A moved file counts as removed and added. Its rules are checked again even when the text is the same.

## Tests

The full suite has 917 tests; 176 were skipped because their compiler, Go, Poppler or assembled plugin was not configured, and none failed. ASSEMBLED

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
