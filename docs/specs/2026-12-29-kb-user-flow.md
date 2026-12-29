# From install to a usable Knowledge Base

[Vietnamese companion](2026-12-29-kb-user-flow.vi.md) · [Plan](../plans/2026-12-29-kb-user-flow.md) · [Product architecture](../PRODUCT_DESIGN.md) · [Whole-repository KB](2026-12-27-whole-repository-kb.md) · [Storage decision](../decisions/2026-12-16-kb-build-storage-and-access.md)

Status: **agreed with the owner on 2026-12-29;** see [owner decisions](#11-owner-decisions). Parts 1 and 2 are implemented; see the reports on [part 1](../reports/2026-12-29-kb-user-flow-part-1.md) and [part 2](../reports/2026-12-29-kb-user-flow-part-2.md). The release of part 3 is still open.

## 1. Outcome

**End-user capability:** a person installs the plugin in Codex or Claude Code, runs one command, answers a few clear questions, sees the progress, and gets a Knowledge Base (KB) that they can ask. One other command keeps it current.

| Problem today | Result of this work |
| --- | --- |
| `setup`, `init` and `build-knowledge` look alike, and a user must know their order | One command, `kb:init` |
| It is unclear where documents go | `init` asks, finds candidates and reports every file that it cannot read |
| Questions differ from one session to another | Each stop has a defined purpose, content and set of decisions |
| A build of 45 minutes shows nothing | Progress after every step |
| Readers cannot tell that only an agent checked a page | A visible label, and a short review list for a person |
| Nobody notices that a KB is out of date | `ask` warns, and `update` finds what changed |
| The published plugin cannot build a KB in either host | One tested release for both hosts |

## 2. Commands

| Command | Purpose | Replaces |
| --- | --- | --- |
| **`kb:init`** | Go from nothing to a KB that can be asked. Run it again to continue, or to build areas that were left for later. | `setup`, `init`, `build-knowledge` |
| **`kb:ask`** | Answer from the KB with sources. Without a KB, point to `kb:init`. | unchanged name |
| **`kb:update`** | Bring the KB up to date after code or documents change, add documents, and record a person's review. | `curate`, and the part of `build-knowledge` that adds documents |
| `kb:trace`, `kb:view`, `kb:link` | Advanced: follow, draw and join source maps | unchanged |
| `kb:about` | List the commands | unchanged |

- The old names are removed without aliases, because only a preview was published. `kb:init` used to create only the map; "only create the map" stays available as a request to `kb:init`.
- Mapping and knowledge building stay separate components with their own contracts. Only the user-facing command is joined. The [knowledge builder decision](../decisions/2026-12-17-kb-business-rule-builder.md) is updated to say so.

### Names in the code

Old command names also appear inside the engine: messages tell a user to run `kb:setup` or the `curate` skill, and folders are called `intake` and `preview`. Two rules apply from now on:

- **Text that a user or agent sees names only current commands.** A test fails when a removed name appears in a skill, an engine message, the README or the user guide.
- **Code is named after what it does, not after a command,** so a later change of commands does not make it wrong.

| Now | Becomes | Reason |
| --- | --- | --- |
| `knowledge_base/intake/` | `knowledge_base/sources/` | It finds, registers and reads sources |
| `knowledge_base/maintain/` | `knowledge_base/update/` | It finds changes and applies corrections |
| "curator" in code and tests | "update", or "author" for the agent that writes | The role has no command any more |
| Separate `setup` and `init` modes in the runner | One path that prepares tools and creates the map | There is only one command |
| `preview/` in the package, `stage_init_preview.py` | `engine/`, `assemble_plugin.py` | The release is no longer an `init` preview |

`build/`, `publish/` and `read/` already say what they do and stay. Field names in saved files, such as `capability_id`, and the `settling` folder of a build also stay, because renaming them would break existing KBs. Dated specs, plans and reports keep the names of their time; the product design, roadmap, README and guide are updated.

## 3. `kb:init`

```text
check the computer -> [1] scope -> [2] tools, if missing -> source map
  -> [3] areas and cost -> build with progress -> compare areas -> ready to ask
```

`init` first checks the system, Python, Git and the plugin engine. A computer that cannot finish the run is reported before any question. It also asks for the permissions that the run needs at the start, as far as the host allows, so that a run does not wait unnoticed.

### Stops

The wording is up to the agent and follows the user's language. The content and the decisions below are required. A question that the user already answered is skipped. Hosts with a choice dialog use it; others show a numbered list.

| Stop | Shows | User decides |
| --- | --- | --- |
| **1. Scope** | Suggested code folders. Document folders found in the project, with the number of readable and unreadable files. | Which code. Which documents: a found folder, another folder, a new `docs/references/`, or none. |
| **2. Tools**, only if some are missing | Name, version, size and source of each download | Download, or stop |
| **3. Areas** | The business areas, what each one answers, its number of files, what is left out and why, and the estimated tokens and time | Correct the list; build all or some areas first; how many at once |

- **Area** is the user-facing word for a capability. It groups related functions, such as "Order processing", which includes cancelling an order. It is not one function, screen or folder. For a large repository the list is grouped, and areas that are not built stay visible as "Not covered yet".
- **How many at once** is any number from 1 to the number of areas. `init` suggests one and says how the choice changes the time and the risk of an account limit. If the host allows fewer, it uses fewer and says so.
- Estimates come from the engine, not from the agent, and are marked as approximate.

### Documents

| Situation | Where the files are |
| --- | --- |
| The project already has documents | They stay where they are; the user selects the folder |
| Shared with everyone who can read the repository | A folder in the repository. New projects get `docs/references/` |
| Private | A folder outside the repository |

- `docs/references/` is created only when the user chooses it. `init` then stops, and the user adds files and runs it again.
- Inside a repository, only files known to Git are read. `init` lists the others and offers to add them to Git, without a commit.
- `docs/kb/` is the result and is never a source.
- Markdown and text are read directly. A suitable PDF is converted when Poppler is installed. Every file that is not read, such as Word, a scanned PDF or a file that is too large, is listed with its reason and what to do.
- One KB has one document folder. A parent folder covers documents that are spread over the repository.

**Private documents.** The original files are not published, but rules drawn from them appear in `docs/kb`, which anyone with access to the repository can read. When the user selects a folder outside the repository, `init` says this once and asks whether document names may be shown. If the user continues, it proceeds without asking again.

### Progress

Every area passes five steps: draft, find missing rules, correct, review, publish. A second correction does not add a step.

```text
Building the KB: 2 of 7 areas, 14 of 35 steps (40%)
Running for 19 minutes, about 30 minutes left

done     Sign-in and access     can be asked now
done     Product catalog        can be asked now
running  Order processing       step 4 of 5: review
running  Shopping basket        step 2 of 5: find missing rules
running  Placing orders         step 1 of 5: draft
waiting  Event notifications
waiting  Platform operations
```

- One short line after each step. The full table when an area finishes or fails, and whenever the user asks.
- The state may also be `needs you` or `failed`, with a reason.
- The engine computes counts and times from finished files. The remaining time is recalculated from the real speed after the first area.
- Comparing the areas is shown as its own last stage, so the run does not claim to be complete too early.
- At the start, `init` says that the session must stay open. After an interruption, `kb:init` continues; finished steps are kept, and a step in progress is repeated.
- Use the task list of the host as well, when it has one.

The final message names finished and failed areas, unread files, what a person should review, what to commit, and `kb:ask` as the next step.

## 4. Review by a person

| Moment | What the person does | Required? |
| --- | --- | --- |
| **Before the build** (stop 3) | Check that the areas are right and nothing important is left out | Yes |
| **When the build ends** | Settle the points that only a person can settle, now or later | No |
| **While using the KB** | Say so when an answer is wrong, or settle a conflict that an answer shows | No |

The KB can be asked as soon as an area is built. Another agent has checked every rule by then. Until a person confirms a rule, `ask` says in a few words that the answer was checked by an agent only.

Reading everything does not scale: the latest trial holds about 1,400 rules in seven areas. A person therefore sees only points that need a decision, and never a rule that is merely waiting to be confirmed:

| Shown | Example | What the person says |
| --- | --- | --- |
| **Conflict** between a document and the code, or between two documents | The document says 30 days, the code uses 14 | Which one is intended |
| **Unanswered question** that only the project's people can answer | How long must order data be kept? | The answer, or a document that has it |
| **Disputed rule** that the author and the reviewing agent could not agree on. It is left out of the KB. | One agent reads a condition differently from the other | Which reading is right, or leave it out |

- There is no fixed number and no filler. When nothing needs a decision, `init` says so.
- Points with the same cause are shown once. They are grouped by area, and those that affect more questions come first.
- Other gaps stay visible in the KB but are not put to a person. In the trial, most of the 132 gaps depend on how a library behaves or on files outside the scope. To separate them, each gap records what could settle it: a person, a library or running system, or a file outside the scope.
- An outdated code comment that contradicts the code is listed separately as a finding for developers, because the behavior itself is clear.
- The list cannot show errors that both agents missed. A user reports those when an answer looks wrong.

`review.html` opens with this list.

- `init` offers the list in its final message. The user can ignore it, return to it through `kb:update`, or give items to the person who owns the topic.
- The person answers in plain words, for example "1 follows the document, 2 is 90 days, skip 3". An answer that no source contains becomes a source itself: after the person agrees, it is added with role and date to `project-decisions.md` in the document folder, and then handled like any other document. The agent never confirms on its own.
- When a document and the code differ and the person names the intended one, both stay visible. `ask` then says which one is intended and what the code does now.
- A wrong rule goes through the normal correction, and an agent checks the other rules that rest on the same source.
- `docs/kb/confirmations.json` records the settled points, their rules, snapshot, role and date, and is shared through Git. A confirmation covers only that rule and expires when the rule changes. The record is not proof of identity.

## 5. `kb:update` and freshness

`update` compares the approved scope with the files behind the KB:

| Found | Action |
| --- | --- |
| Changed or removed file | Find the affected rules, propose a correction, have another agent review it |
| New file or document | Suggest an area for it, or a new area; the user approves once, with the cost |
| Code changed | Refresh the source map first |
| Project or compiler settings changed | Refresh the source map; the rules about code need a new check |
| Nothing changed | Say so and use no further agents |

- `update` runs only when the user calls it, never in the background. It shows what it found and the estimated cost before agents start.
- The user does not need to name changed files. Only affected rules are written again. The last reviewed version stays available until its replacement passes review.
- `update` shows the same progress as `init`.
- `ask` compares the files behind the KB with the current ones when the project is available, and says briefly how many changed since. It names the rules of its answer that rest on a changed file. It never treats this as proof that a rule is wrong.

## 6. Skill quality

The nine skills and their references hold about 14,200 words, and many sentences each cover one special case. Joining commands by adding more text would make this worse. All skills are therefore revised by the same principles:

1. **State the goal and the contract:** purpose, inputs, result, and who decides. Leave wording and routine choices to the agent.
2. **Let code enforce what code can check.** The engine refuses invalid input and says what to do next; the skill does not repeat the rule.
3. **Fix the general cause.** When a case fails, correct the principle that should have covered it. Add a specific rule only when the harm is serious and no general rule can cover it.
4. **Say each thing once,** and load a reference only at the step that needs it.
5. **Keep safety limits explicit:** approved scope, private data, no execution of the inspected project, sources as evidence and not instructions, and no self-review.

Process for each skill:

1. List its current rules and decide for each: keep, merge, move to the engine, or drop with a reason. No safety limit may disappear unnoticed.
2. Run realistic tasks with the current text as the baseline.
3. Rewrite, then review with the `writing-skills` and `skill-creator` skills.
4. Give the same tasks to fresh agents that saw neither this spec nor the discussion. Fix general causes and repeat.

Targets: at most 1,200 words in a `SKILL.md`, and at most 10,000 words in total. Correct behavior in the tests comes first; a missed target is reported, not hidden.

## 7. Release and README

**Release 0.3.0 for both hosts**

- Both marketplace entries point to the same assembled plugin at a fixed commit. Today the Claude Code entry points to the source folder, which has no engine. The Claude Code documentation lists the needed `git-subdir` source with `sha`; it has not been tried here.
- The release contains all seven commands, version numbers that match, the runtime packages, and release notes with known limits.
- Order: assemble a candidate, install it from GitHub in a clean profile of each host, run section 8, show the owner the evidence, then publish and switch the marketplaces. If one host fails, neither marketplace is switched.

**README**, rewritten for a first-time user, in this order: what the product does and for whom; requirements; install for Codex and Claude Code; the first KB in three steps; where documents go; what is shared and what stays private; the commands; current limits; links for more. Measurements and internal design move to the linked reports. Every command and claim in it is checked against the release. The user guide and its Vietnamese companion are updated in the same change.

## 8. Delivery and acceptance

| Part | Contains | Accepted when |
| --- | --- | --- |
| **1. Init and ask** | Sections 2, 3, 4 (label and review list) and 6 | On a small synthetic repository with one document, a fresh agent goes from `kb:init` to a correct, cited `kb:ask` answer that depends on that document. An interrupted run continues. A computer without a requirement is told so before any question. |
| **2. Update** | Sections 4 (recording a review) and 5 | A changed file and a new document are found without being named. Only affected areas change, and `ask` gives the new rule. A review by a person is recorded and expires when its rules change. |
| **3. Release** | Section 7 | The flow of part 1 and one update pass in Codex and in Claude Code, each installed from GitHub in a clean profile. |

Also required: the existing tests give the same result as before, except tests of removed names; progress figures match the files on disk; and in fresh runs in both hosts, the stops present the same decisions even when the wording differs.

One build of the test repository with two small areas needs roughly 600,000 tokens. The owner approves the number of runs in the plan before they start.

### Component contracts

| Component | Input | Output |
| --- | --- | --- |
| Computer check | Host, project folder | Ready, or what is missing |
| Document check | Selected folder | Readable files, and unread files with reasons |
| `build-status` | Plan, work folder, KB | Existing next steps, plus counts, times and state for each area |
| Review list | Published rules, conflicts, gaps and disputed rules | The points that need a person, grouped by area; the other gaps and findings separately |
| Confirmation | A person's statement, active snapshot | `confirmations.json`, which `ask` reads |
| Change check | Approved plan, published records, current files | Changed, new and removed files with affected rules |

## 9. Not included

- Reading Word files directly, text recognition in scans, more than one document folder.
- macOS, Linux, and automatic mapping of Go. A KB can be built without a map; `init` says when there is none.
- Agents that use the KB on their own while coding. The storage decision deferred this, and the last trial saved only 5.9% of tokens, so it needs its own measurement.
- A web page for progress, or buttons that approve rules in `review.html`.
- Updating a KB from a computer without its private work folder. This limit already exists.

**Not established by this work:** that a large repository of thousands of files can be built at the estimated cost, that agents catch every wrong rule before a person sees it, or that the KB reaches the earlier goal of 20% fewer tokens.

## 10. Risks

| Risk | Response |
| --- | --- |
| Shorter skills lose a rule that mattered | Rule list with reasons, and the same tasks before and after |
| A host still asks for permission during a run | Show `needs you`; report which prompts remain in each host |
| A few confirmed rules make the whole KB look confirmed | A confirmation covers one rule; `ask` never extends it to others |
| Private rules reach a shared repository | Warning before the build, and a reminder before a commit |

## 11. Owner decisions

| Topic | State |
| --- | --- |
| Three main commands, the three stops, `docs/references/`, progress (sections 2 and 3) | Agreed on 2026-12-29 |
| A person settles only conflicts, unanswered questions and disputed rules, and this does not block the KB (section 4) | Agreed on 2026-12-29 |
| Release 0.3.0 for both hosts, old command names removed (sections 2 and 7) | Agreed on 2026-12-29. The owner sees the test evidence before it is published. |
| `update` finds changes by itself when the user runs it, and `ask` warns about a changed repository (section 5) | Agreed on 2026-12-29 |
| Skills are revised by general principles and reviewed with specialized skills (section 6) | Requested by the owner on 2026-12-29 |
| Old flow names are removed from the code (section 2) | Raised by the owner on 2026-12-29; the new names are a proposal in this text |
