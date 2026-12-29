# Knowledge Base

**Ask your project why it behaves the way it does, and get an answer with sources.**

The rules of a project are spread over code, tests and documents. This plugin lets your coding agent collect them once, check each one against its source, and keep them in the project as a Knowledge Base (KB). From then on, everyone on the team can ask it, in any session.

It is for teams that use Codex or Claude Code, and also for people who only read, such as testers, analysts and support staff.

> **You:** `kb:ask` What does it cost to return a tool late?
>
> **Agent:** 0.50 per day and at most 30 per tool. The lending rules and the program agree on this. A code comment still says 20, but the program does not use that number. *(with a link to each source)*

[Install](#install) · [Your first Knowledge Base](#your-first-knowledge-base) · [User guide](docs/GUIDE.md) · [Tiếng Việt](docs/GUIDE.vi.md)

## Requirements

| To | You need |
| --- | --- |
| Build or update a KB | Windows x64, Git for Windows, 64-bit Python 3.14, and Codex or Claude Code |
| Ask a KB | Codex or Claude Code, with this plugin |

The project must be a Git repository. The source map covers C#, JavaScript and TypeScript. A KB of other code can be built without a map.

## Install

> The current version is [0.3.0](https://github.com/Daniiislo/knowledge-base/releases/tag/v0.3.0), a preview for Windows. If you have version 0.2.0 in Codex, remove the plugin and its marketplace as in [Remove](#remove), then install again.

Codex, in a terminal:

```powershell
codex plugin marketplace add Daniiislo/knowledge-base
codex plugin add kb@knowledge-base
```

Claude Code, inside a session:

```text
/plugin marketplace add Daniiislo/knowledge-base
/plugin install kb@knowledge-base
```

Then start a new session in your project. Every command runs only when you call it: type `$` and choose `kb:<name>` in Codex, or type `/kb:<name>` in Claude Code.

## Your first Knowledge Base

1. **Run `kb:init`.** It checks your computer and suggests which code and documents to use. If a tool is missing, it shows the name, version, size and source, and downloads nothing before you agree.
2. **Choose the areas.** The agent divides the project into business areas, such as "Order processing", and shows the estimated tokens and time. Start with one or two. The session stays open while agents write and check the rules, and you see the progress. After an interruption, `kb:init` continues where it stopped.
3. **Run `kb:ask`** with a question in your own words. Each area can be asked as soon as it is checked.

At the end you get a list of the points that only people can settle: contradictions, open questions and disputed rules. The KB works without your answers. Give them whenever you like, for example `kb:update 1 follows the document, 2 is 90 days`.

## Your documents

Code shows what the program does. Documents add what it should do, and why.

| Your documents | Where they go |
| --- | --- |
| Already in the project | They stay where they are. Choose their folder in `kb:init`. |
| New, and everyone with access to the project may read them | `docs/references/`, which `kb:init` offers to create |
| Private | A folder outside the project. The files stay there, but the rules taken from them appear in the KB, for everyone who can read the project. |

A KB has one document folder; a parent folder can cover several. Inside a project, Git must know a file before it is read. `kb:init` and `kb:update` point out the others and offer to add them.

Markdown and text files are read directly. A PDF with real text is converted if [Poppler](https://poppler.freedesktop.org/) is installed. Word files and scans are listed as not read; export them to Markdown or PDF first.

To add a document later, put it in the same folder and run `kb:update`.

## What is shared and what stays private

| Place | Contents | In Git |
| --- | --- | --- |
| `docs/kb/` | The checked rules and their index | You decide when to commit it |
| `docs/kb/work/` | Drafts, extracts and records of the build. `kb:update` needs them. | Ignored |
| `review.html` | Every rule beside its source | In `docs/kb/` when all sources are committed in the project, otherwise in `docs/kb/work/`, because the page quotes them |

- The names of private documents stay hidden, unless you allow them during `kb:init`. The rules taken from them do not, so look at them before you commit.
- The plugin sends nothing to a service of its own. Your coding agent reads the approved files with the model that you already use.
- Every rule is checked by a second agent, not by a person. An answer says so, and names what a person has confirmed.

## Commands

| Command | Use it to |
| --- | --- |
| `kb:init` | create the KB, continue it, or add areas |
| `kb:ask` | ask a question and get an answer with sources |
| `kb:update` | take in changed code and documents, record a decision, or correct a rule |
| `kb:trace` | find a function or route, see who calls it and what it reaches |
| `kb:view` | see the source map as a page |
| `kb:link` | join the maps of a user interface and its servers |
| `kb:about` | see this list |

The [user guide](docs/GUIDE.md) explains each one.

## Limits

- Building costs tokens: in our trial, one small area took roughly 300,000 to 450,000, with several agents. `kb:init` shows an estimate before it starts.
- The KB does not update itself. `kb:ask` tells you when project files behind it have changed, if Python 3.14 is installed. It cannot see changes in documents outside the project. `kb:update` finds both and checks only the areas concerned.
- `kb:update` works on the computer that has the `docs/kb/work` folder of the build. Git does not share this folder, so keep a backup. If it is lost, the KB can still be asked, but an update needs a new build.
- Creating and updating a KB needs Windows. Asking works everywhere. On macOS and Linux, source maps can be made [from a clone](docs/GUIDE.md#use-a-clone); the same holds for maps of Go code.
- The KB describes rules, not the current state of a customer or an order.

## Remove

```powershell
codex plugin remove kb@knowledge-base
codex plugin marketplace remove knowledge-base
```

In Claude Code, use `/plugin uninstall kb@knowledge-base`. Your `docs/kb` stays.

## More

- **Evidence:** [the KB flow](docs/reports/2026-12-29-kb-user-flow-part-1.md), [updates](docs/reports/2026-12-29-kb-user-flow-part-2.md), [answers with a whole repository](docs/reports/2026-12-27-whole-repository-kb.md), [quality and speed of the maps](docs/reports/2026-12-28-source-map-measurement.md)
- **Design:** [product design](docs/PRODUCT_DESIGN.md), [roadmap](docs/ROADMAP.md)
- **Contributing:** [contribution guide](CONTRIBUTING.md)
