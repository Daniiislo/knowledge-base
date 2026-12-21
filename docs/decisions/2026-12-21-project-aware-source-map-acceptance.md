# Project-aware source map acceptance

Status: proposed release gate. The project-aware C# runner is experimental.

A successful scan proves that the tool ran, not that it found the correct internal call targets. Fixtures and graph size are not substitutes for evaluation on real projects.

1. Freeze the source revision, scope, tool version, and project settings before tuning. Use a manually verified answer set with production cross-file and cross-project calls, overloads, external calls, and ambiguous targets. Keep a holdout from another real repository. Keep private source and answers out of published reports.
2. Compare on the same inputs: report **correct, wrong, and unresolved** for verified internal targets, false links for external and ambiguous calls, and production and test results separately. Show missing-context failures. Treat total edge count as a diagnostic only, and account for deduplication when comparing tools.
3. Verify a cold install and the actual setup/init path. Require no unexplained loss of correct holdout links, no newly incorrect links on protected cases, and an explicit warning when context is partial. Record scan duration and setup prerequisites separately.

## Context contract by adapter

- **C#:** verify the target framework, reference assemblies, cached package metadata, global usings, defines, and project references. A prototype that merges dependency sources is not equivalent to real project boundaries or generated-code support.
- **JS/TS/JSX/TSX/Vue:** test project boundaries, tsconfig paths and references, package exports, declaration-only targets, and supported Vue versions, with and without dependencies and config.
- **Future Java and Python adapters:** document the equivalent module/classpath or import roots, stubs, and environment. Test missing dependencies and ambiguous same-name candidates.

Only use reviewed metadata and approved references. Do not automatically restore, build, run project code, enable analyzers or generators, or send source externally. Keep unresolved targets visible.
