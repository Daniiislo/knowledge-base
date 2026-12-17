# XML project references and Web.config structure v1

Read only tracked approved `.csproj` files and exact basenames `Web.config` or `web.config`. Apply a 256 KiB read limit and strict UTF-8 XML parsing (optional BOM). Other XML/config content remains unopened. Do not evaluate Microsoft Build (MSBuild) or configuration, open external sources, process DTD/entities, or retain raw values.

- Read literal, unqualified `ProjectReference Include` directly inside a project-level `ItemGroup` in the unqualified SDK/modern XML shape or the legacy MSBuild XML namespace. Resolve normalized slash/backslash paths to exact approved tracked `.csproj` nodes within the repository. Reject absolute/drive/UNC paths, wildcard/list/property forms, invalid/excluded targets and nonliteral operations.
- Record reference sites by original opening-tag byte position. Preserve the existence of a `Condition` at project/group/reference scope, without evaluating or emitting it. The edge means an explicit declaration; it is not a final or unconditional build/assembly dependency. Do not link `Update`, `Remove`, `Exclude`, target-generated or `Choose` items.
- On Web.config, record only fixed allowlisted direct element names under an unqualified `configuration` root, with source positions. No nested settings, custom section names, attributes, text, connection strings, app setting values, paths such as `configSource`, or inherited configuration.
- Finalize facts only after a complete successful parse. Malformed, unsupported-encoding/namespace and unsafe documents fail closed. No dependencies beyond the standard library.

Validate exact synthetic paths/positions and forbidden outputs, independent held-out cases, paired Graphify code-only, and pinned public examples. Check byte-stable output for previously supported formats; approved project files now gain their intentional new XML structure. No runtime integration claim.
