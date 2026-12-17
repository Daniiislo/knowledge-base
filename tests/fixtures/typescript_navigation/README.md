# Synthetic TypeScript navigation corpus

Use only these small, invented files to compare static source-map implementations.

`call:` markers name independently expected links. `unresolved:` markers describe
calls where the adapter must preserve honest uncertainty or refrain from inventing a target.
`module:` marks safe local module references. No dependency installation or project execution
is needed to build a graph from this fixture.
