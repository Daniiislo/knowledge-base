# Milestone 2: Multilingual source map implementation plan

> Use Superpowers executing-plans and test-driven development after approval. Work together on one slice at a time. Stop after showing the code and actual output; wait before starting the next slice.

**Spec:** [Multilingual source map](../specs/2026-12-16-m2-source-map-design.md)
**Tooling:** Python, Tree-sitter bindings, language grammars, and Python's standard-library test runner. Review and pin the small dependency set before installing it in an isolated project environment. No installation, staging, commit, or push without the applicable approval.

| Step | Build | Checkpoint before continuing |
| --- | --- | --- |
| 1 | Parse a single C# fixture and extract class and method declarations; no graph or project recursion. | Exactly `class Session:1` and `method Hint:3`; ignore the fake method in a comment on line 4. Explain grammar, parser, tree, and named node fields. |
| 2 | Parse one TypeScript fixture. Select grammar by extension and standardize the record shape. | Both adapters emit the same fields; unsupported extension is explicit. Explain how grammar-specific node kinds differ. |
| 3 | Enumerate only approved tracked paths and assemble file-to-declaration relationships with stable IDs. | Exclude non-approved and generated paths; two same-name declarations in different files do not merge. |
| 4 | Add imports and call sites, then resolve supported targets in a separate pass. | Known calls point to the right target with evidence; ambiguous, same-name, or missing targets are not guessed. |
| 5 | Write deterministic graph JSON and a local navigation index. Rebuild rather than incrementally patch at first. | Identical input yields equivalent output; change, rename and delete tests remove stale facts while reviewed pages are untouched. |
| 6 | Add lookup by symbol, callers, callees, and directed path. | Compare against a pinned Graphify revision on the same neutral fixtures and record expected behavior from source, not merely tool agreement. |
| 7 | Connect the built tool to `init` and the local reader to `ask`; verify the authorized pilot and host installation path. | A fresh session answers a real navigation question with file/line evidence; rerun after one approved change. Do not send pilot source to unapproved hosts. |
| 8 | After retrieval works, add a concise report and lightweight local graph view as a parity follow-up. | Both read from the same graph; neither is required to generate or query it. |

## Step 1: working agreement

- [ ] Verify a real Python interpreter by explicit path/version, then verify official binding and C# grammar package compatibility. Do not use a broken PATH alias or install into the global environment.
- [ ] Use a tiny source fixture under `tests/fixtures/source-map/`, a single unit test under `tests/`, and one implementation module for the C# extractor. Defer abstractions shared by multiple adapters until step 2.
- [ ] Write and run the failing assertion for the exact declaration list. The comment contains a fake method, and line numbers refer to the names, starting from 1.
- [ ] Add only the minimal grammar setup, parse call and node reading required to pass. Explain each library call, rerun the test, and show actual output.
- [ ] Stop for review. No pilot repository scan, `init`, `ask`, CLI packaging, or second grammar in this slice.

## Release test for step 7

- [ ] Build and include a self-contained source mapper per supported platform, including the Python runtime, Tree-sitter, and grammars. Review the packaging tool when this step begins; do not add it to the first parsing exercise.
- [ ] Make `init` invoke the bundled program using a path within the installed plugin. Fail clearly on unsupported platforms; do not download dependencies at runtime.
- [ ] On a clean supported machine without Python or Tree-sitter, install the plugin from its release source, then run the bundled mapper offline. Test `init` separately through the actual host under its normal session requirements. Verify that a reader who only invokes `ask` does not need the bundle.
