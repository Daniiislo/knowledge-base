# Build every capability of a repository

Use this guide after the user approved the [capability list](repository-plan.md). You coordinate; other agents write and check the knowledge. `kb` stands for `python -I -S "<installed skill directory>/run.py"`; paths must be absolute.

## Before the run

1. Tell the user the number of capabilities to build and the expected cost, and wait for approval. In tests, one capability of about 100 files took about 600,000 tokens and 20 agent minutes, most of it reading. A tiny one of five to seven files still took about 300,000, so fewer, larger capabilities are cheaper than many small ones. Say in the same question that finished pages become visible to readers as soon as their review is complete, so the approval covers that too.
   Let the user choose in the same question how many capabilities to build at the same time. Offer three choices with the expected duration of each: all at once (the fastest), three, or one. The total token use is about the same; more at once reaches a usage limit of the account sooner. One capability takes about 15 minutes, so the duration is that time multiplied by the number of rounds. Do not choose for the user. If the user approves the run without naming a number, say which one you use.
2. Ask once whether source labels may be shown to readers (`reader_approved`) or not (`private`).
3. Record the list for readers with `plan-capabilities`, if that is not done yet.
4. Prepare all work folders at once. Add `--context` or `--graph` when an approved build context or a current source map exists:

   ```text
   kb start-build --plan "<approved plan>" --work "<work folder>" --classification private
   ```

   Each capability gets `<work folder>/<id>/` with `catalog.json`, `packet.json`, and one extract per document in `extracts/`. `skipped.json` names files that could not be registered; tell the user when one of them matters. A capability without any usable file is `failed` at once, and the others start. This replaces `start-catalog`, `register-source`, `ingest-document`, and `prepare` for these capabilities.

## The run

Repeat until the status is `finished`:

1. Run `kb build-status --plan "<approved plan>" --work "<work folder>" --kb-root "<kb root>"`. It derives `next` for each capability from the files that are complete, so the same command starts, continues, and resumes a run. Never repeat a step that it does not ask for. While an agent works, its capability still shows the step in progress; do not start a second one.
2. For each capability, give the `next` step to a fresh agent, using the host's own subagent feature. Keep as many capabilities in progress as the user chose, never with two agents in one folder. As soon as one is done, start the next. If the host allows fewer agents or reports a usage limit, continue with fewer and tell the user. If the host has no subagents, do one step at a time and ask the user for a new session before `find_missing_rules` and before `review`.
3. When at least one capability says `publish`, run `kb publish-ready` with the same three options. It exports and activates them one after another, and writes the review page again. Add `--language vi` or `en` the first time. Do not run it twice at the same time.

| `next` | Give the agent | It writes |
| --- | --- | --- |
| `start` | Nothing; run `start-build` again. It keeps existing folders. | |
| `draft` | The section "Draft" of the skill, steps 2 to 5, and "Look outside the capability"; the packet of step 1 exists | `draft-1.json`, `investigation-1.json` |
| `find_missing_rules` | The section "Find missing rules", steps 1 to 3 | `missing-1.json` |
| `correct` | The newest draft, and `missing-1.json` or the reasons in `review-notes-<n>.json`; the section "Find missing rules", step 4 | `draft-<n>.json`, `investigation-<n>.json`, with `<n>` from `draft` in the status |
| `settle` | See "After the run", step 2 | `draft-2.json`, `investigation-2.json`, `settling-notes-2.json` in `settling/` |
| `review` | The section "Hand off for review", the review format, `missing-1.json`, and the rejected results | `review-<n>.json`; `review-notes-<n>.json` with one reason per rejected claim; `answered-gaps-<n>.json` when a file answers an open gap |
| `publish` | Nothing; run `publish-ready`. | |
| `restart` | Nothing. The sources or the plan changed. Rename the folder, run `start-build`, and give the old draft to the new author as a starting point. | |
| `failed` | Nothing; it stays "Not covered yet". | |

Tell every agent the paths of this skill and of the capability folder, its one step, and that it may read only that folder and the files of the approved plan. Give it the plan and the section "Look outside the capability". Ask for a reply of a few lines; the files hold the result. An agent must never see an evaluation answer key.

### Look outside the capability

`catalog.json` holds the files that this capability starts with, not the limit of what may be read. A rule often depends on a file of another capability: how long an object lives, who calls the code, what is registered at startup, which setting applies, or whether another action changes the same data. Authors who do not look there write gaps that the repository answers, or rules that are true for one line and wrong for the user.

- Before an author records a gap, or states a result that depends on something the registered files do not show, the author searches all files of the approved plan for it. Use the source map to find callers and registrations. Files that the plan excludes stay closed.
- To cite a file that is not registered yet, the author runs the command below and binds the next draft and its investigation to the new `source_manifest_digest`. Add only files that a claim or a gap needs, never whole folders. Only the author runs it, before writing the next draft; a reviewer who needs a file names it in the review notes.

  ```text
  kb add-sources --plan "<approved plan>" --work "<work folder>" --capability <id> --file "<path in the code root>" --graph "<docs/kb/source-map.json>"
  ```

  Use `--document` for a document. Leave out `--graph` when the catalog records no map.
- A gap that remains says what was searched, or names what the repository cannot answer, such as deployment, a library, or an owner's intention.
- The reviewer has the same view. For each decisive claim, the reviewer looks in the other files for a fact that makes the claim false or misleading, and searches them for an answer to each remaining gap. The review itself keeps every gap; the reviewer lists the IDs of answerable gaps in `answered-gaps-<n>.json`, a JSON list, and names the file for each in the notes. That sends the draft back once, like a rejected claim. A claim whose words are correct but that leads a reader to the wrong result is rejected too.

A `detail` in the status says why the newest file does not count yet, such as a missing investigation or a changed line. Send it to the next agent. If the same step fails twice for a capability, write `failed.json` with `{"reason": "<one public sentence without paths>"}` in its folder and continue with the others. Delete that file to try again.

One correction follows a review that rejects claims. To save reading, the agents that wrote and reviewed the previous draft may continue: the author changes only the rejected claims, and the reviewer checks only what differs from the draft it reviewed, then writes a complete new review. The author never reviews. If the second review rejects claims again, they are left out of the page.

There is no third round. Author and reviewer may still disagree about a claim, and more rounds rarely settle that. The page is published without the claim, and you list it for the user in the report with both reasons. Only a page that the engine refuses, for example because it quotes a private source, gets one more draft; then the status is `failed` and the run continues with the others.

## After the run

1. Run `build-status` once more with `--output "<new file>"`. In that file, `shared_claims` holds statements of different capabilities about the same lines, each once under `<capability>/<claim>`, and `groups` names those to compare with each other; `open_gaps` lists what each page leaves open. Give the file and the published pages to one fresh agent. It searches the pages for the terms of a gap instead of reading every page in full, and writes two lists to the work folder; an empty list is `[]`.
   - `conflicts.json`: statements that contradict each other and that some page does not show, as `[{"id": "<short name>", "reason": "<one sentence>", "statements": [{"capability_id": "<id>", "claim_id": "<id>"}, ...]}]`. The next command adds their text and locations. A document that requires one thing while the code does another counts, even when both statements report their source correctly. Look first at a group where one claim has `conflicts_with` and a claim of another capability has none: a reader of the second page does not see the contradiction.
   - `gaps.json`: only gaps that another page answers, or for which it names the file that does: `[{"capability_id": "<id>", "gap_id": "<id>", "look_at": "<page and claim, or file>"}]`. Leave out a gap about deployment, a library, or an owner's intention, and a gap whose author already searched the plan without a result.
2. Settle these entries, once. Run `kb start-settling --plan "<approved plan>" --work "<work folder>" --kb-root "<kb root>" --conflicts "<work folder>/conflicts.json" --gaps "<work folder>/gaps.json"`. It opens `<work folder>/<id>/settling/` only for pages that an entry concerns. The others say `nothing_to_settle` and cost nothing more. A `refused` page says why; correct the list and run it again.

   Then tell the user how many pages were opened and with how many entries, unless the approval of the run covered this step. The earlier form of this step opened every page, checked all of its claims again, and cost as much as the whole build. In one trial, this shorter form cost about 2 USD for each opened page. When it is approved, repeat the run above. `build-status` says `settle`, `review`, `correct`, and `publish` for these folders; readers keep the old page until the new one is reviewed. There is one pass and one correction. A page that fails, or whose sources change during the pass, keeps its last reviewed version, and `settling_failed` says why. Never rename or delete a capability folder that holds `published/`.

   Give the step `settle` to a fresh agent with `open.json`. It holds the listed gaps and conflicts of this page, the questions they belong to, and the claims they are about. These tasks are the whole step:
   - For each gap, open the place in `look_at`, then only the files that are needed to confirm the answer. Replace the gap with a claim that cites a file. Another page only shows where to look; it is not evidence.
   - For each conflict, open the lines behind every statement. Correct a claim of this capability that misreads its source. When the sources themselves disagree, such as a document and the code, do not choose a side: keep both claims and connect them with `conflicts_with`. The agent of the other capability has the same entry, so do not edit that page.
   - Use the section "Look outside the capability" for these entries only. Do not read all sources again, and leave every other claim unchanged. When a source shows by chance that another claim is wrong, correct that claim too.
   - Write only the changes, with a small script that starts from `draft-1.json` and `investigation-1.json`, when present, and writes the complete `draft-2.json` and `investigation-2.json`. `settling-notes-2.json` has one sentence for each changed claim or gap.

   The reviewer of this pass checks each claim, gap, and question that differs from `draft-1.json`, and each entry of `open.json`, against the cited lines. An unchanged claim keeps its approval, because its text and its sources are the same as in the last review. The review itself is complete and names every claim. Show the user the conflicts in which the sources themselves disagree.
3. Report the capabilities that are done, the failed ones with their reasons, the skipped files, the open conflicts, and the entries in `unknown_provenance` that apply to all pages. Name what readers still find under "Not covered yet".
4. Give the user the path under `review_page` in the last `publish-ready` result. This page is called "KB check" and shows every published rule beside its source, so a person can check whether the rules are right. It does not draw the code; that is the code map. It is written to `docs/kb/review.html` only when every source is tracked and its catalog-matched content is committed in `HEAD` (allowing CRLF/LF checkout differences). Otherwise it goes to the ignored work folder, including when source text is local-only or the committed revision cannot be verified; tell the user which one and why.
5. Name what to commit: `docs/kb` without `work`. Do not commit it yourself unless the user asks. Warn the user that whoever receives a copy of the whole folder, instead of a Git checkout, also receives `work` and the source text in the review page. Readers without access to the code get only `index.md`, `status.json`, and `snapshots/`.
6. Keep the work folder. The `curate` skill needs the records in `<capability>/published/<snapshot ID>/` for later updates.
