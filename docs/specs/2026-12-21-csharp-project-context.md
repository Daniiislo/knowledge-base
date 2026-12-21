# C# project context

An explicitly reviewed local context manifest maps approved source paths to C# projects. Analyze one Roslyn compilation per project and link only declared project dependencies. Support trusted local metadata references, global usings and compiler defines without restore, build, analyzers or generators. Reject incomplete ownership, cycles and unsafe paths. No flag keeps the existing loose-file mode. The local comparison must report known correct, wrong and missing links and not replace an existing map.

A project may list linked_paths that repeat approved files owned by another project. The graph indexes each physical source once. Review the manifest against actual project metadata; this runner does not evaluate MSBuild or discover all SDK defaults. A candidate helper must acknowledge project mode, otherwise setup fails instead of silently flattening the project.
