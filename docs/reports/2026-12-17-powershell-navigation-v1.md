# Static PowerShell navigation verification

Scope: approved .ps1 UTF-8 input up to 256 KiB. The adapter maps complete top-level ordinary functions and exact standalone script-root-relative dot-source references. It never runs source code, invokes the PowerShell runtime, loads modules, or retains string/command values. Only visibly ordinary direct/variable-list script-root writes are modeled; static source links do not imply runtime variable values.

## Evidence

- The six-path synthetic graph fixture produces four exact positioned function declarations and two dot-source edges. Focused checks include opaque comments, escaped/expandable text, here-strings, script blocks, stop-parsing, leading and trailing pipeline continuation, malformed blocks, script-root writes, disallowed paths, original byte positions and opaque .psd1 input.
- Graphify 0.9.130, code-only on the identical six paths, returned 14 nodes and 10 edges (five contains and five imports_from). The KB graph had 10 nodes/six edges (four contains and two exact dot-source refs). Both find the direct literal Core.ps1 link at entry line 4. KB additionally finds the braced PSScriptRoot form at line 5, and intentionally withholds cwd-dependent line 6, nonexpanding single-quoted line 7, above-repository line 10, and untracked line 11; Graphify emits imports for those four lines in this fixture.
- [Official PowerShell v7.4.7, pinned source](https://github.com/PowerShell/PowerShell/tree/3027638cc49c7ba2990588c70d3a123d02216294): four approved scripts, two exact dot-source edges and six function facts. tools/findMissingNotices.ps1 at 15:18 links tools/buildCommon/startNativeExecution.ps1 with script-scoped Start-NativeExecution at 6:17. test/tools/NamedPipeConnection/build.ps1 at 50:17 links doBuild.ps1, with DoBuild at 8:10. No input code was executed.
- The earlier pinned Git CI/Bash graph remains byte-identical to d8201c1 (whole-file SHA-256 23b5627a2a7e01e4b1a82629bef37e7324fe2fcb2a0b181f7d808d99b5d4b58a).

- Final full regression: 128/128 in 59.115 s, including four focused PowerShell tests. Independent review passed 16/16 direct probes and verified both exact pinned source and declaration locations. Repeating the pinned four-path build produced byte-identical output with six function facts, no skips and no diagnostics.
