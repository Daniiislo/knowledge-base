# Building business-rule knowledge from source code

> Architecture checkpoint, 2026-12-17. Design direction for future work, not a shipped feature or a change to milestone order.

> Update, 2026-12-29: the [user flow specification](../specs/2026-12-29-kb-user-flow.md) decides the open interface. `kb:init` builds the KB, `kb:update` maintains it, and there is no separate command for the builder. A second agent reviews the rules; people settle only what the sources cannot.

## Decision

A source map locates relevant code; it does not explain the product's behavior. The Knowledge Factory needs a reusable **Knowledge Builder** that turns approved code, tests, configuration, and documents into reviewable, behavior-centered rule pages. `init` can lay the groundwork, but building or updating reviewed business knowledge is a distinct workflow. `build-knowledge` is a working name, not a committed CLI or skill interface. The `ask` skill reads the resulting knowledge; it does not need the original repository.

## Work by capability, not by file count

Each project supplies the same kinds of inputs: a capability or action to investigate, representative questions, permitted sources, and review ownership. Entry-point hints and local vocabulary are project configuration, not custom extraction logic for each project. Inventory the authorized code broadly, then read deeply by capability. Use the source map to find relevant entry points such as handlers, jobs, or policies. Follow the actual control flow through permissions, configuration, dependencies, and tests, including denied paths and exceptions. A missing graph edge is not evidence that no condition exists.

For each action, draft a rule page with its scope, prerequisites, blockers, exceptions, observable outcomes, and dependencies on runtime state. Attach evidence to each substantive claim: source ID, location and revision, and validation or review status. Distinguish observed implementation, intended policy, and confirmed rationale. Keep conflicting evidence visible; never present an inference as policy or treat a single happy-path test as complete coverage. Publish only reviewed material and evidence references the intended audience may see; do not publish raw private source or inputs by default.

## Coverage, freshness, and gaps

Maintain a coverage record by capability and supported question, with states such as **verified**, **partial**, **not covered**, and **needs re-verification**. Verification applies only to the stated scope and source revision, not all code paths or all future questions. Track dependencies on code, tests, configuration, and documents. Changes to that evidence flag only the affected pages for review. Measure usefulness with representative questions and checked answers, not the number of files scanned or pages generated.

A reader without a checkout answers only from authorized published knowledge. If evidence is missing, inaccessible, or stale, identify what is not established. An authorized maintainer or curator can investigate the resulting gap and publish a reviewed update; reporting a gap does not grant code access or auto-publish anything. Separate general eligibility rules from whether a specific entity qualifies now, which requires current data from an approved source.

## First acceptance check

Use a synthetic fixture whose eligibility rule exists only in code. After publishing the reviewed rule page, verify that a reader with **no checkout or code connector** answers “What conditions must a provider of type A meet to perform action B?” with the correct requirements, blocker or exception, and an authorized citation. Then remove or stale decisive evidence and verify the reader does not guess. Separately verify that changing the backing rule flags the affected page for re-review.

Keep the external-document-only rule test as a separate acceptance case. Neither scenario requires a new MCP service. See [build, storage, and access](2026-12-16-kb-build-storage-and-access.md) and [LangChain's Knowledge Factory](https://www.langchain.com/blog/knowledge-factory#context-vs-knowledge).
