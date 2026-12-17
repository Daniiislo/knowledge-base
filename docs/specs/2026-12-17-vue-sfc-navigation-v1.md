# Vue single-file component navigation v1

Read approved UTF-8 `.vue` sources through the source-map CLI, recording original one-based byte coordinates for top-level SFC blocks, literal script imports, and static component-style template tags.

- Extract literal relative ES imports from one inline ordinary JS/TS script with the existing Tree-sitter grammars. Resolve only unique permitted paths. Keep file imports distinct from template component references. Do not infer package aliases, remote sources, query-suffixed assets or dynamic imports.
- A template component edge requires a literal direct entry in Vue 2 `export default { components: { … } }` tied to a default import of a unique approved `.vue` file. Recognize normal local Pascal/camel/kebab spellings; conflicting registrations, spread/computed keys and dynamic factories are not guessed. Native HTML/SVG names and framework built-ins are not resolved as local components.
- Inspect normal nested template markup even inside literal Vue `v-if`/`v-for` markup: an edge is a static source reference, not proof of runtime rendering. Opaque comments, raw-text tags, Vue interpolation, `v-pre`, `v-html`/`v-text`, explicit slot subtrees, and dynamic component selectors cannot produce misleading links. Do not evaluate directive values.
- Do not link through `script setup`, macros, duplicate/unsupported blocks, external compiler sources, global registrations or build configuration. Preserve all previous format outputs. Publish locations and evidence, not raw template values/script bodies.

The gate requires exact synthetic and held-out tests, byte-stable CLI replay and previous-language output, Graphify 0.9.130 code-only on identical fixtures, and exact links on versioned public Vue 2 sources. No script execution, bundler integration or installed-plugin claim.
