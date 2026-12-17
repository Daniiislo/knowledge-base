# Implement XML project and configuration navigation v1

[Spec](../specs/2026-12-17-xml-navigation-v1.md).

1. Verify the bounded read/output contract independently and add failing CLI fixtures for MSBuild namespaces, conditions, literal paths, configuration structure/privacy and XML parser failure cases.
2. Route only supported project/config filenames. Add a bounded namespace-aware Expat stream with original byte positions and safe declaration rejection. Separate project-reference observations from fixed configuration section structure.
3. Resolve reference declarations against exact authorized graph inventory only, without reading imported documents or evaluating MSBuild. Preserve existing Blazor namespace behavior and previously supported-format graph data.
4. Run focused/full regression, paired Graphify 0.9.130 code-only, byte comparison and versioned public examples for both file profiles where available.
5. Obtain independent final review, address defects and write bilingual evidence before local commit. No push, runtime execution or new dependencies.

References: [MSBuild ProjectReference](https://learn.microsoft.com/en-us/visualstudio/msbuild/common-msbuild-project-items#projectreference) and [ASP.NET configuration structure](https://learn.microsoft.com/en-us/previous-versions/aspnet/w7w4sb0w%28v%3Dvs.100%29).
