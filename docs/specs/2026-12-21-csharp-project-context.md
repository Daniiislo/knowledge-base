# C# project context

An explicitly reviewed local context manifest maps approved source paths to C# projects. Analyze one Roslyn compilation per project and link only declared project dependencies. Support trusted local metadata references, global usings and compiler defines without restore, build, analyzers or generators. Reject incomplete ownership, cycles and unsafe paths. No flag keeps the existing loose-file mode. The local comparison must report known correct, wrong and missing links and not replace an existing map.

A project may list linked_paths that repeat approved files owned by another project. The graph indexes each physical source once. Review the manifest against actual project metadata; this runner does not evaluate MSBuild or discover all SDK defaults. A candidate helper must acknowledge project mode, otherwise setup fails instead of silently flattening the project.

## Missing frameworks and other SDKs (2026-12-27)

Setup used to stop for the whole repository when one project targeted a .NET version without local references, used another SDK such as `MSTest.Sdk`, or had only mobile targets. It now continues and shows each case in the plan that the user approves:

- **No local references for the version:** setup proposes the closest installed version, a newer one first. Conditions and compiler defines still follow the version that the project states. APIs that differ stay unresolved.
- **Another SDK:** the project is read as a plain .NET project. The packages and usings that its SDK adds are not known.
- **Only platform targets, such as Android:** the project is read without the platform references.
- `IsOSPlatform` conditions are evaluated for Windows, the only system that setup supports.

Setup still refuses a project without an SDK, one without a modern .NET target, and a machine without any usable references.

**Graphify comparison:** the comparison in the [compilation support spec](2026-12-23-csharp-compilation-support.md#upstream-graphify-reference-check) (v0.9.130) still applies. Graphify reads C# with Tree-sitter and needs no framework, so a missing one cannot stop it. The knowledge base keeps compiler binding and reports what is missing. No runtime comparison was made for this change.
