# One Knowledge Base for the whole repository

[Vietnamese companion](2026-12-27-whole-repository-kb.vi.md) · [Product architecture](../PRODUCT_DESIGN.md) · [Plan](../plans/2026-12-27-whole-repository-kb.md)

Status: **approved by the owner on 2026-12-27.** Step 1 is implemented first. Steps 2 to 4 follow in order.

## Outcome

A maintainer runs one workflow for a repository, approves one list of capabilities, and gets one KB that covers all of them. A reader asks questions in one place and does not need to know which part holds the answer.

The pilot allowed only one capability per KB root. That was a pilot limit, not the product design. From now on acceptance is measured by questions about the whole repository. Earlier results for single capabilities only show that the building method works.

## Why the KB still has parts

An agent cannot read a whole repository in one session, and a reader should not load the whole KB for one question. The unit of building, review and update stays one business capability, such as access or payment. It is never one file or class. These parts are internal: there is one index, one status file and one place to ask.

## Behavior

### 1. One KB holds many capabilities

- `index.md` links the active snapshot of every capability and shows its vocabulary, so a reader can choose a page without opening the others. Approved capabilities without a page are listed under "Not covered yet".
- Each snapshot also holds one short file per question, `questions/q01.md` and so on, with the complete statements, conflicts and gaps of that question. The index lists the questions of every capability by name, so a reader opens a few of them instead of whole pages. The page stays the place that answers cite. The owner approved this on 2026-12-27, because whole pages had used up most of the token reduction.
- `activate` and `apply-update` change only the entry of their own capability. Every other entry stays the same. A damaged snapshot of another capability stops the change instead of being carried along.
- `plan-capabilities` records the approved list in the index. It never removes a page. A capability leaves "Not covered yet" when its first snapshot is activated.
- `status.json` holds one freshness entry per capability. A check of one capability keeps the entries of the others. The earlier form with a single entry stays readable.
- `inspect` returns the best matching pages, three by default, and the state of every capability: `covered`, `needs_reverification` or `not_covered`.
- Existing snapshots stay valid. One without question files is read as a whole page. An index written by the pilot is upgraded by the next activation.

| Component | Input | Output |
| --- | --- | --- |
| `plan-capabilities` | Approved public list of capability IDs and summaries | Updated `index.md` |
| `activate`, `apply-update` | Reviewed snapshot of one capability | Updated entry in `index.md` |
| `check-changes` | Change record of one capability | Updated entry in `status.json` |
| `ask` | `index.md`, `status.json` and the chosen question files | Cited answer, including what is not covered |
| `inspect` | `index.md`, `status.json` and the matching pages | Cited answer, including what is not covered |

### 2. List the capabilities of a repository

- An agent uses the source map, file inventory and documents to propose business capabilities. The proposal is private and names the files of each one. A shared file may belong to several.
- Code computes the file accounting: every tracked file in the approved scope belongs to a capability or to an exclusion with a reason. Anything else is reported as unassigned.
- The owner approves the list once, and may exclude parts such as generated code. Only IDs and summaries reach the published index.

### 3. Build everything in one run

- One skill run works through the approved list: register, draft, find missing rules, review, export and activate. Host agents write the knowledge. Python never calls a model.
- Several capabilities may be built at the same time, but activations happen one after another.
- Progress is stored in the private work folder. An interrupted run continues with unfinished capabilities and does not repeat finished ones.
- A capability that fails stays under "Not covered yet" with its reason in the run report. It does not block the others.
- When two capabilities state conflicting rules, the run records the conflict for review instead of choosing one.

#### Look at the whole repository

The first acceptance run showed that authors who see only their own capability write gaps that another file answers, and rules that another file makes false. The owner approved these rules on 2026-12-27:

- Authors and reviewers may read every file of the approved plan. `add-sources` registers a file that settles a rule. Files that the plan excludes or does not name stay closed.
- After all pages are published, one agent compares them. `start-settling` then opens once more only the pages with a listed contradiction or with a gap that another page or file answers. The author gets these entries and the claims they are about, not the whole page to check again. The author corrects claims that misread a source and answers gaps from the source. When sources disagree, both statements stay visible.
- A separate reviewer checks the result before readers see it. There is one pass and one correction; a page that fails keeps its last reviewed version.
- An excluded file stays closed for every later step. `check-plan` therefore lists excluded program files whose name appears in files that a capability uses, and the owner sees the ones that stay excluded before approving the list. The name is only a hint, so this never blocks a plan.

The owner approved the last rule and the narrower pass on 2026-12-27, after a pass over every page had cost as much as the build. The narrower pass no longer checks every decisive claim again, because authors and reviewers now look at the whole repository during the build. Its cost and its effect on answers were not measured.

### 4. Keep everything in one folder

The owner approved this on 2026-12-27, after a trial left the map, the pages and the rule page in three places. It replaces the default locations in the [storage decision](../decisions/2026-12-16-kb-build-storage-and-access.md) for a team whose KB readers may read the code.

| In `docs/kb` | Git | Why |
| --- | --- | --- |
| `index.md`, `status.json`, `snapshots/` | Shared | The reviewed knowledge. Answers use only these files, so everyone on one commit gets the same knowledge. |
| `source-map.json` | Shared | One map for everyone who updates the KB. A map built on another computer can differ, because installed frameworks and packages differ. |
| `review.html`, shown as "KB check" | Shared, if every source it quotes is tracked and its catalog-matched content is committed in `HEAD` (allowing CRLF/LF checkout differences) | People check whether the rules are right, beside their sources. Otherwise it is written to `work`. |
| `code-map.html`, shown as "Code map" | Shared under the same condition | People see how the code is connected. The [source map view](2026-12-27-source-map-view.md) draws it; the two pages link each other when both are there. |
| `work/` | Ignored | It holds absolute paths and copies of private documents. |

- `prepare-folder` creates the folder, its ignore rule, and a rule that keeps line endings, because pages are checked byte for byte and Git for Windows would change them. The engine writes private records inside a repository only to this `work` folder, and only while the rule exists.
- `publish-ready` and `apply-update` write "KB check" again, so it never lags behind the pages.
- `setup --replace-map` swaps the map only after a new one was built completely.
- Not solved: only the computer that holds `work` can update the KB, because its catalogs contain absolute paths.

### 4. Accept the KB on the whole repository

- Use one public repository that no earlier test used. An independent agent freezes the facts and questions before the build.
- Ask at least 12 questions without naming a capability. At least four need two or more capabilities, and at least two concern something that the approved sources do not establish.

| Gate | Requirement |
| --- | --- |
| W1 Coverage | Every file in the approved scope is assigned or excluded with a reason, and every approved capability has a reviewed page. |
| W2 Truth | No material false claim in the published pages that the questions depend on. |
| W3 Answers | The KB answers at least as many questions correctly as the raw sources, and at least 10 of 12. |
| W4 Cost | Median paired token reduction of at least 20% against raw sources. |
| W5 Update | One changed source marks only the capabilities that depend on it, and a reviewed correction leaves the others unchanged. |

The report also gives the build cost, the recall of decisive facts, and every failed gate. The earlier failed results are not changed.

## Out of scope

Vector search, a shared service, remote hosting, automatic scheduling, combining several repositories, and publishing a release.

## Risks

| Risk | Response |
| --- | --- |
| The list misses a business area | File accounting shows unassigned files; the owner reviews the list. |
| A question spans several pages | The index shows the vocabulary of all pages, and the reader may open several. Step 4 tests this. |
| The first build is expensive | Estimate the cost from the list and get approval before the run. |
| Two sessions activate at the same time | Every index and status write names the version it expects. The later write is refused and repeated. |

## What step 1 does not establish

Step 1 is verified with synthetic capabilities. It does not show that an agent proposes a good list, that a whole repository can be built, or that answers across capabilities are correct.
