# Runtime setup for the Knowledge Base plugin

[Tiếng Việt](2026-12-21-runtime-setup.vi.md)

## User flow
1. Install the slim preview and choose Git-tracked repository-relative scan paths.
2. Run `kb:setup`. It checks the host and approved scope, then reports tools already available and missing packages with their versions and download sizes. It does not send project contents to the package server.
3. If packages are missing, stop before any download, installation, or graph write. The skill asks the user to approve the exact plan and resumes only after approval. A changed plan needs fresh approval.
4. Verify and cache the needed packages atomically. Recheck availability, then call `kb:init` without overwriting an existing map. If all tools are initially available, no download approval is necessary.
5. Use the graph to resolve an exact cross-file call.

## Scope and decisions
- First end-to-end target: Windows x64, Python 3.14, Git, and a mixed C# + TSX project. Verify also that C# alone does not require JavaScript tools. Host requirements are checked, not silently installed. Existing explicit Vue preview is unchanged; no new Vue distribution is part of this slice.
- Adapter requirements use named capabilities and share the same preflight/selection pathway for setup and init. Prefer existing approved bundles or trusted compatible tools; otherwise retrieve only missing fixed-version packages. Finding the Node executable does not fulfill the TypeScript requirement. Do not execute an analyzer or configuration from the target repo.
- Separate package artifacts from the plugin. The maintainer's catalog pins approved artifact location, size, SHA-256 and file digests. Cache by package, version and digest. Downloads can come from the named release origin or an offline package set staged for the preview. No release is published by this work; absence of a published catalog must be clear.
- Support no-write planning, explicit approval bound to the plan, then revalidation, verified staging, and init. Do not fall back to weaker parsers when an explicitly required capability is missing. Keep the launcher readable and comment non-obvious constraints.
- Acceptance: decline/no approval leaves disk and network untouched, cached or trusted tools are reused, unexpected or changed assets fail before execution, approved mixed setup creates exact C# and TSX cross-file edges, and a second scope restriction does not request unrelated tools. Test from a newly assembled plugin and distinguish actual host invocation from runner tests.
