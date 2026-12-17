# Vue single-file component navigation v1 verification

[Spec](../specs/2026-12-17-vue-sfc-navigation-v1.md) · [Plan](../plans/2026-12-17-vue-sfc-navigation-v1.md)

## Synthetic CLI and compatibility

The focused tests passed 2/2. On the [seven-file synthetic Vue fixture](../../tests/test_vue_navigation.py), all six explicit script-import targets and five template-component target locations were exact, with no extra edge. Three imports and ten tag observations remained unresolved. Repeat builds were byte-identical. Separately verified: opt-out/raw/dynamic and slot fences, typed and duplicate script rules, native names, directional name casing, escaped/prototype option keys, literal paths, and bound-symbol reassignment/duplicate detection. Markup in an opaque Pug block does not affect independently verified script imports.

Prior C#/TS/JS/Web Forms/Razor/Blazor graph output remained byte-identical to `18bdd2e` over a mixed fixture (SHA-256 `db525dd52fe20df595d0d755584b2bc72ed0b6c6886ca9b641fca6c68fd69182`). The exact paired Vue CLI graph hash after hardening was unchanged (`cf75a4e2e7a7a6599c0cc57050cdb0498b23e50cdebb147bb4f5c042fe50577a`).

## Paired Graphify check

The [Vue 2 registration guide](https://v2.vuejs.org/v2/guide/components-registration.html) and its pinned [`resolveAsset` implementation](https://github.com/vuejs/vue/blob/v2.7.16/src/core/util/options.ts#L442-L465) guided name resolution. We independently implement only local exact/camelized/PascalCase candidates, and withhold when multiple registration keys give conflicting possibilities.

Graphify **0.9.130** ran locally on the same synthetic files with `extract --code-only --no-cluster`. It produced nine `imports_from`, one `imports` edge to an imported JavaScript symbol, one `dynamic_import`, and no template-component edges in this fixture. It also retained import observations from setup/duplicate script blocks and symbolic references for some unresolvable aliases or queries. This gate instead distinguishes validated ordinary-script import sites from explicit Vue 2 local template bindings. The difference is a fixture result, not a general ranking.

## Public-code verification

On eight approved Vue files from [Vue HackerNews 2.0](https://github.com/vuejs/vue-hackernews-2.0/tree/98399b55c6f1da4197840ba76189795b3e95be0f/src), all **6/6** exact import and template positions matched source:

| SFC | Template tag | Import | Target |
| --- | --- | --- | --- |
| `views/ItemView.vue` | L20 | L31 | `components/Spinner.vue` |
| `views/ItemView.vue` | L23 | L32 | `components/Comment.vue` |
| `views/ItemList.vue` | L13 | L23 | `components/Item.vue` |

No skips or diagnostics. Repeated builds were byte-identical. This was a static CLI scan; site scripts, webpack, dependencies and framework runtime were not executed.

## Independent review and regression

The final full regression passed **106/106** tests in 27.866 seconds. Independent review gave a go: five exact held-out edges across 15 tracked files with 14 approved, plus 14 adversarial probes. Independent public verification also passed 6/6 exact targets, no diagnostics, and identical repeated output.

## Limits

No Vue 3 setup/macro binding, alias or extensionless resolution, global or dynamic registration, slot or raw interpolation interpretation, runtime condition evaluation, bundler integration, or plugin-host claim.
