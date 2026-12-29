# Plan: from install to a usable Knowledge Base

[Vietnamese companion](2026-12-29-kb-user-flow.vi.md) · [Spec](../specs/2026-12-29-kb-user-flow.md)

Status: **approved by the owner on 2026-12-29,** including the token budget and local commits for part 1.

## How the work is divided

Three parts. The owner accepted part 1 on 2026-12-29 and decided to put all code and documents into one branch and one pull request instead of three. The candidate, the test in both hosts and the publication (3.1 and 3.3 to 3.5) follow after that pull request, each release action with its own go-ahead. Nothing is published before, so users never see a half-renamed set of commands.

```text
Part 1: names, kb:init, kb:ask  ->  Part 2: kb:update  ->  Part 3: release and README
```

In each step, engine behavior gets a failing test first. The affected test files run while working. The full suite runs once at the end of a step, split over parallel processes.

## Part 1: `kb:init` and `kb:ask`

| Step | Work | Main files | Done when |
| --- | --- | --- | --- |
| **1.1 Names** | Rename the folders, script and roles listed in the spec. No change in behavior. Add the test that finds removed command names; it covers engine messages now, and the skills, README and guide as each is rewritten. | `tools/knowledge_base/`, `plugins/kb/runtime/`, `tools/stage_init_preview.py`, tests | The suite gives the same result as the baseline, and a KB built before the change is still read and updated. |
| **1.2 One runner** | Join the `setup` and `init` modes. Check system, Python, Git and engine in one call that reports everything that is missing. | `runtime/workflow.py`, `runtime/knowledge.py`, `skills/init/run.py` | One runner creates a map with and without downloads. An unsuitable computer gets one complete message and no other output. |
| **1.3 Scope and documents** | A document check: folders with documents, readable files, unread files with reasons, files that Git does not know. | `sources/plan.py`, `sources/pdf.py`, `__main__.py` | Markdown, text, tagged and untagged PDF, Word, too large and untracked files are each reported correctly, inside and outside the repository. |
| **1.4 Areas and cost** | Estimated tokens and time in `check-plan`. Build only selected areas; the others stay "Not covered yet" and can be built later. | `sources/plan.py`, `build/repository.py` | A run with two of three areas finishes. A second run builds the third and repeats nothing. |
| **1.5 Progress** | `build-status` adds counts, start time, remaining time and one state for each area, taken from the files on disk. | `build/repository.py` | Figures match the files in new, running, interrupted, failed and finished runs. Comparing areas counts as its own stage. |
| **1.6 Points for a person** | Each gap records who or what can settle it. A command lists conflicts, unanswered questions and disputed rules, and keeps code comments and other gaps apart. `review.html` opens with this list. | `contracts.py`, `build/`, `read/review_page.py` | A synthetic KB with one item of every kind shows exactly the right ones. Older records without the new field stay valid. |
| **1.7 Skills `init` and `ask`** | Rewrite by the method below. `ask` says when only an agent checked an answer, and points to `kb:init` when there is no KB. Remove `setup` and `build-knowledge`. | `skills/init/`, `skills/ask/`, `skills/about/` | The tasks below pass with fresh agents. |
| **1.8 Whole flow** | One run on the synthetic repository from an assembled plugin, interrupted once. | `docs/reports/` | The acceptance of part 1 in the spec is met and recorded. |

## Part 2: `kb:update`

| Step | Work | Main files | Done when |
| --- | --- | --- | --- |
| **2.1 Find changes** | Compare the approved scope with the published records of all areas: changed, removed and new files, and the affected rules. | `update/freshness.py`, `build/repository.py` | One changed file and one new document are found without being named. No change ends without starting an agent. |
| **2.2 Change only what is affected** | Use the existing correction path for changed rules. Add a new document to an existing area by reopening its page, as the comparison of areas already does, or build a new area. | `update/`, `build/settling.py` | Unaffected areas keep their snapshot. The old page stays until the new one is reviewed. |
| **2.3 Decisions by a person** | Record settled points in `confirmations.json`. Add an answer without a source to `project-decisions.md`, after the person agrees. | `contracts.py`, `update/`, `publish/` | A confirmation covers one rule and expires when that rule changes. An agent cannot create one without the person's statement. |
| **2.4 Freshness in `ask`** | Show how many project files changed since the KB was built. Without Git, or without the project, show only the date. | `publish/snapshots.py`, `skills/ask/` | Correct for no change, a changed file and a reader without the project. |
| **2.5 Skill `update`** | Write it from `curate` and the document part of `build-knowledge`. Remove `curate`. | `skills/update/`, `skills/about/` | The tasks below pass, and the acceptance of part 2 is met on the KB from step 1.8. |

## Part 3: release and README

| Step | Work | Done when |
| --- | --- | --- |
| **3.1 Runtime packages** | Build a new Roslyn package, because the helper has changed since v0.2.0, and add the reviewed list of compile references. Keep the Node and TypeScript packages if their hashes still match. | The packages match the catalog, and the tests that need them run instead of being skipped. |
| **3.2 README and guide** | Rewrite them as the spec describes. Update the product design, roadmap and builder decision with their Vietnamese companions. | Every command and claim is checked against the candidate. A fresh reader finds how to install, where documents go and what the limits are. |
| **3.3 Candidate** | Assemble version 0.3.0 on a release branch, with both marketplace entries pinned to the same commit. | A check of the package contents finds the engine, seven commands, equal versions and no private files. |
| **3.4 Both hosts** | Install from GitHub in a clean profile of Codex and of Claude Code. Run `init`, `ask` and one `update`. Record permission prompts during the run. | The acceptance of part 3 is met in both hosts. |
| **3.5 Publish** | Show the evidence to the owner. After the owner's go-ahead: publish the release and assets, merge, switch both marketplaces, install once more from the public entry. | A new user can follow the README from start to finish in both hosts. |

If a host fails in 3.4, neither marketplace is switched. If a problem appears after 3.5, both entries return to their previous commits.

## Method for the skills

1. **List the rules** of the current text and mark each: keep, merge, move to the engine, or drop with a reason. The list is part of the pull request.
2. **Baseline:** fresh agents do the tasks with the current text. Record what goes wrong. Where nothing goes wrong, no new guidance is written.
3. **Rewrite** by the five principles in the spec.
4. **Review** with `writing-skills` and `skill-creator`, and once by an agent that knows neither the spec nor the discussion.
5. **Repeat the tasks.** For each failure, name the general principle that should have covered it and correct that. If a skill fails the same task twice, stop and report instead of adding rules.

| Skill | Tasks |
| --- | --- |
| `init` | A first run with documents; without documents; private documents outside the repository; a user who answers everything in the first message; a computer without a requirement; "how far is it?" during a run; continuing after an interruption |
| `ask` | No KB; a covered question; a question over two areas; a conflict; a topic that is not covered; a repository that changed |
| `update` | Nothing changed; one changed file; a new document; an answer to a conflict; a user who says that an answer is wrong |

Most tasks simulate the user and use a prepared KB, so they need no build.

## Token budget

These are estimates from earlier trials: about 300,000 tokens for one small area.

| Use | Estimate |
| --- | --- |
| Skill tasks, before and after, all three skills | 0.8 million |
| Part 1: one build of two small areas, with questions | 0.7 million |
| Part 2: updates on the same KB | 0.4 million |
| Part 3: the whole flow in two hosts | 1.8 million |
| **Total** | **about 3.7 million** |

Approval of this plan covers these runs. One failed build may be repeated once; anything beyond that needs a new question to the owner. No large repository is built.

## Risks

| Risk | Response |
| --- | --- |
| The rename in 1.1 hides a change in behavior | It is a separate commit without other edits, compared with the baseline |
| New fields break existing KBs | They are optional; a KB from before the change is part of the tests |
| Permission prompts cannot be avoided in a host | Record them in 3.4, state them in the README, show `needs you` |
| Claude Code does not install the pinned folder as documented | Try the install with a small candidate at the start of part 3 |
| The skills miss the word targets | Correct behavior comes first; report the numbers |

## Needs the owner

- Approval of this plan, including the token budget.
- Each commit, push and pull request, unless the owner allows them for a whole part.
- The go-ahead in step 3.5.

## Checkpoint

- 2026-12-29: the owner approved the plan, its token budget and local commits for part 1. Steps 1.1 to 1.8 are done on the local branch `feat/kb-user-flow`; nothing is pushed. [The report](../reports/2026-12-29-kb-user-flow-part-1.md) holds the evidence, the token use and the limits.
- Baseline on Windows with Python 3.14, before any change: 871 tests ran, 176 were skipped because their compiler, Go, Poppler or staged plugin was not configured, and one failed in four of four runs. It passes since step 1.1.
- The whole-flow run used more than its 0.7 million tokens. A second whole build was not made.
- The owner accepted part 1, the extra tokens included, and approved one pull request for parts 1, 2 and step 3.2, with commits during the work and a code review before the pull request.
- Steps 2.1 to 2.5 and 3.2 are done. [The report](../reports/2026-12-29-kb-user-flow-part-2.md) holds the evidence. The manual commands of `curate` are gone, because `find-changes` and `start-update` replace them.
- The owner approved the merge and the publication. Version 0.3.0 is published and installs from GitHub in both hosts; [the report](../reports/2026-12-29-kb-user-flow-part-2.md#release-030) lists what was checked. Two parts of the plan were not done: the compile reference list of 3.1, and the full run of `init`, `ask` and `update` in both hosts of 3.4.
- Next: run the whole flow of the published version in Codex and in Claude Code.
