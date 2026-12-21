# Compiler-backed JSX and TSX

Status: the legacy JSX/TSX route is retired; Windows preview verified locally.
[Vietnamese](2026-12-18-jsx-tsx-compiler.vi.md)

## Analysis boundary

Standalone JSX and TSX require the TypeScript Compiler API. The preview
`init` uses the bundled JS/TS runtime. The development CLI uses the explicit
`jsx-tsx-compiler` adapter and fails clearly without it. The compiler can also
read approved JS/TS companion files in the same batch. The existing JS/TS
reader is retained for scopes not using that batch, as is the grammar used by
Vue and JavaScript with embedded JSX.

The compiler receives only approved tracked source buffers and standard
library files from the trusted compiler package. It does not discover target
packages, load target project configuration, execute code, restore packages
or emit JavaScript. Declarations in `.d.ts` retain `target_evidence:
"declaration_only"`; the graph must not infer the runtime implementation by
matching filenames.

## Coverage and regression criteria

Do not use raw node counts as the gate. Compare source path, position,
declaration category and target identity. Classify different names or owners
before calling a node missing. Use multiple projects and synthetic checks:

| Surface | Requirement |
| --- | --- |
| Declarations and ownership | Preserve functions, components, types, fields and variables; default exports and callback bodies retain their owners. |
| Imports and calls | Resolve exact compiler-proved in-scope targets, including JSX tags, re-exports and companion JS/TS files. |
| Missing context | Missing imports, package aliases, ambiguous diagnostics and declaration-only targets must not invent implementation edges. |
| Packaging | Approved scopes scan with the installed runtime only. Missing bundles fail before writing a graph. |

Compared with the frozen legacy adapter and Graphify v0.9.130, code only, on
2,478 public JS/TS files (621 TSX, 57 JSX) across four scopes. The repositories
are MUI v6.4.0 (`f9949a8889c7e69cac145ce56411298a234d2e49`), Next.js v15.3.0
(`b2ff04995be722a5c93225e16e1c7fcc8bb53f91`), and Excalidraw v0.18.1
(`a2ec2889babf7d2295469c6d90ebe77fae57df84`).

| Scope | Anchors | Legacy | Compiler | Graphify |
| --- | ---: | ---: | ---: | ---: |
| MUI material and utilities | 9 | 7 | 9 | 6 |
| Next client, shared, example | 12 | 7 | 12 | 12 |
| Next PPR application fixtures (JSX) | 11 | 0 | 9 | 4 |
| Excalidraw app and library | 12 | 7 | 12 | 6 |

These are source anchors checked by exact target file and declaration line,
not overall accuracy. The shared callback/default-export gap was addressed
with AST-based rules. A remaining set of legacy anonymous function records
in MUI, Next TSX and Excalidraw all have a compiler function on the same line;
that is evidence to inspect naming differences, not proof of one-to-one
equivalence. The compiler still leaves two Next PPR JSX tags unresolved
because of compiler diagnostics. Project aliases and multiple compilation
contexts remain separate work.

## Packaging

The Windows x64 preview can stage C# and JS/TS separately, or both. The
JS/TS flavor requires Node and the TypeScript compiler in its isolated
bundle, not on PATH. A smaller future setup may reuse an approved local
runtime; the scan itself never downloads. A local marketplace install and
launcher test do not establish a public release or signed-in invocation.
