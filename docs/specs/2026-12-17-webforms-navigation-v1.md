# Web Forms navigation graph v1

Build static source-map links from approved UTF-8 `.aspx`, `.ascx`, and `.master` markup. Preserve original one-based line and byte column, including CRLF and a leading UTF-8 BOM.

- Link explicit `CodeBehind` or `CodeFile` and exact case-sensitive `Inherits` to the declared C# class in that file. Only link supported declarative server-event attributes to a uniquely named method declared on that exact class. Do not infer inherited methods, partial parts outside the explicit file, overloads, generated designer code, or automatic event wiring.
- Link literal `MasterPageFile`, unambiguous `Register Src/TagPrefix/TagName` and corresponding `runat="server"` control use. Link literal local stylesheet and script references only. Ignore comments, script/style/raw-text bodies, client handlers, and embedded ASP expressions; unsupported attribute values are not published.
- Look up only graph inventory files. Use exact-case paths first, otherwise a unique case-folded match within this legacy .NET adapter. Resolve a server-side `~/` from the nearest folder containing exactly one approved tracked `.csproj` marker, not from the repository root by default. Read only the marker filename, not its contents. Reject arbitrary URLs, malformed paths, and missing, ambiguous, unapproved or redirected targets.
- Record only supported link kind, position, target or unresolved reason. Do not output raw attributes, inline source or secrets. Existing language output stays unchanged when markup is absent.

Validate exact target tuples across all three file kinds and ambiguous/malformed/fence inputs with repeatable CLI output. Run paired Graphify 0.9.130 code-only on synthetic input, a versioned real public scan of exact approved paths, the full regression suite and independent review before marking this CLI gate complete. No ASP.NET runtime or plugin integration is implied.
