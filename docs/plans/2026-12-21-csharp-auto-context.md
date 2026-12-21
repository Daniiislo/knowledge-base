# Automatic C# context: implementation and rollout

[Specification](../specs/2026-12-21-csharp-auto-context.md).

1. Test literal metadata inheritance and imports, shared source ownership, missing frameworks, approved NuGet metadata, and out-of-scope inputs.
2. Route discovered context into the installed setup runner and bind approval to the analyzed metadata and selected scope. Test that assumptions pause setup and that later edits invalidate approval.
3. Compare output from a clean installed candidate with the versioned baseline and reviewed manifests on one application and two public libraries. Require no regression in the checked exact call targets. Rehearse a cold offline package install separately.
4. Keep the current stable release and existing maps unchanged until publishing is authorized. To roll back the local candidate, remove the isolated install or stop selecting it; no tracked downstream file or original map is replaced.
