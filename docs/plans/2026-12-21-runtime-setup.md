# Runtime setup implementation

[Specification](../specs/2026-12-21-runtime-setup.md) · [Tiếng Việt](2026-12-21-runtime-setup.vi.md)

1. Produce a slim preview and a lockable catalog for separately assembled Roslyn, Node and TypeScript packages. Keep existing staged preview compatibility.
2. Implement bounded artifact verification and cache staging independently of the project. Exercise invalid content and approval before any write.
3. Wire shared requirements, host/scope checks and approval plans. After explicit approval (or no missing runtime), use the same probe for init and build the graph.
4. Test approve/decline, changed plans, retry and cache reuse, exact cross-file targets from a mixed fixture, and C#-only selection. Run regression and independent review before reporting; no commit or publish by default.
