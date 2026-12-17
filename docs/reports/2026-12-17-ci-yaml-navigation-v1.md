# CI YAML navigation verification

## Scope and limits

The bounded standard-library reader indexes only direct root GitHub Actions workflows and the root GitLab manifest. It records positioned job IDs, local needs and single-path GitHub shell script references. It never executes CI or interprets expressions, shell instructions, include targets, secrets or environment values. Opaque YAML shapes are diagnosed or withheld rather than guessed. Both profiles were checked on generated fixtures and the pinned public Git repository.

## Reproducible evidence

- The 10-path acceptance fixture has four job declarations, two local-needs links and one script link (all positions verified), three intentionally unsupported YAML structures, and five skips for deliberately unsupported profiles or script source types. Expanded fixtures check multiline quote/flow boundaries, block-scalar opacity, BOM/CRLF, escaped/duplicate keys, same-workflow case sensitivity, shell/checkout/working directory and GitLab remote or matrix references.
- Identical 10-path synthetic corpus in Graphify 0.9.130 code-only mode: 33 nodes and 27 generic contains edges, with no CI needs or script relationships. Graphify marked the intentionally unresolved alias source incomplete. This adapter adds narrowly scoped relationships rather than generic YAML field traversal.
- [git/git public workflow at v2.49.0](https://github.com/git/git/blob/683c54c999c301c2cd6f715c411407c413b1d84e/.github/workflows/main.yml): exact local needs at 108:12 and 133:13/24, exact script paths at 335:12, 336:12 and 442:12. The same pinned [GitLab manifest](https://github.com/git/git/blob/683c54c999c301c2cd6f715c411407c413b1d84e/.gitlab-ci.yml) correctly links test:mingw64 to build:mingw64 at 135:13 and test:msvc-meson to build:msvc-meson at 179:13. No workflow was run.
- Selected earlier eShop C#, Razor, Blazor and project navigation output was byte-identical to c355bfe (SHA-256: 2727669eab1114b06abb5a9211f474956864d6e00dbe40b7ff9a4f5118b20a83).

- Final full regression: 115/115 in 52.989 s (five focused YAML tests). Independent review passed 11 edges across 13 held-out tracked inputs and 17/17 adversarial probes. Repeated public builds were byte-identical with no diagnostics: GitHub 13 jobs/23 CI edges and six exact source anchors, GitLab 11 jobs/two dependency edges and two exact anchors.
