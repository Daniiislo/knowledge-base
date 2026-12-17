# Implement Web Forms navigation v1

[Spec](../specs/2026-12-17-webforms-navigation-v1.md).

1. Establish the pre-change C#/JS/TS output and add CLI fixtures for exact Web Forms targets and withheld links, including mixed line endings/encoding and path fences.
2. Register a byte-oriented reader separate from Tree-sitter. Parse only supported tags/directives, preserve positions, skip comments/raw bodies, and never render/evaluate attributes. Hand structured observations to a separate resolver.
3. Resolve dependencies from the approved graph inventory and C# ownership edges. Never open project manifests, assembly references or other implicit source. Preserve C#/JS/TS behavior.
4. Run exact fixture oracle, original output comparison, and full regression. Re-run identical synthetic inputs using Graphify 0.9.130 and validate a pinned public Web Forms source through the production CLI.
5. Request independent review. Resolve findings and record bilingual benchmarks and boundaries for the authorized local commit. No push.

References: [Graphify supported formats](https://docs.graphify.com/open-source/features/languages), [ASP.NET code-behind semantics](https://learn.microsoft.com/en-us/troubleshoot/developer/webapps/aspnet/development/code-behind-model), and [user control registration](https://learn.microsoft.com/en-us/previous-versions/aspnet/sbz9etab%28v%3Dvs.100%29).
