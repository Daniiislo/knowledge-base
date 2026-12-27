# KB check page (first called dashboard)

Status: requested by the owner on 2026-12-27 after a mockup. [Vietnamese companion](2026-12-27-kb-dashboard.vi.md).

The [product architecture](../PRODUCT_DESIGN.md) does not require a web UI in the first release. This is an optional private view for maintainers and reviewers. It adds no server, no new record and no new source of truth.

The owner renamed it to **KB check** on 2026-12-27, because the source map also has a page. The command is `review-page` and the page of published rules is `review.html`. It shows whether the rules are right. The [code map](2026-12-27-whole-repository-kb.md#4-keep-everything-in-one-folder) shows how the code is connected.

## Problem and end-user capability

A draft is a JSON file. To judge one rule, a reviewer must open the draft, find each locator, and open the document and the code separately. With dozens of rules, few people do this for every rule.

**End-user capability:** a reviewer opens one page, sees each rule beside the document passage and the code that it cites, and sees which links are missing, broken or in conflict.

## Input and output

`review-page --rules <catalog> <draft> --language <en|vi> --output <page.html>`

- Repeat `--rules` to show several capabilities on one page.
- The output is one HTML file. It opens from disk, needs no server and loads nothing from a network.
- The page is a record of the moment when it was written. Run the command again after a change.

## Views

| View | What it answers |
| --- | --- |
| Overview | Do the automatic checks pass? How many rules rest on documents, on code, or on both? Where do sources disagree, and what is still unknown? |
| Rules | What does this rule say, and what exactly do its document and code citations say? |
| Links | Which document section and which code file support which rule? |
| Sources | Is each file still the one that was reviewed? Which paragraphs in a cited section does no rule use? |

## Rules for honest display

- A citation is shown as found only when the file still matches its recorded hash and the locator exists.
- When a file changed or cannot be read, its citations show no text. The current text may no longer be what the rule was written from.
- A broken draft still produces a page, because the page helps to find the fault.
- The page states that automatic checks do not judge meaning. It never calls a rule correct or approved.
- A rule without a code citation is described as "cites no code", not as "not implemented".

## Safety

- For drafts (`--rules`), the page contains private source text. The command refuses to write it inside an approved root or this tool, and refuses to replace an existing file. The page of published rules follows [one folder](2026-12-27-whole-repository-kb.md#4-keep-everything-in-one-folder).
- Source text is embedded as data and shown as text. It cannot add markup or scripts. A content policy in the page blocks all network requests.

## Not established

- Approving, editing or rejecting a rule from the page.
- The state of a published snapshot, or a comparison between two versions.
- Source map coverage of each repository.
- Any judgment about the meaning or completeness of the rules.

## Acceptance

1. Tests with synthetic data cover each display rule, hostile source text, two capabilities on one page and both languages.
2. On two private drafts, every citation on the page matches the text read independently from the files.
3. The four views work in a browser with a wide and a narrow window, in light and dark mode, without console errors.
