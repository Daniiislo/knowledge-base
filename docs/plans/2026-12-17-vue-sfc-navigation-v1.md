# Implement Vue SFC navigation v1

[Spec](../specs/2026-12-17-vue-sfc-navigation-v1.md).

1. Independently review the evidence contract. Add a failing CLI fixture with imported component tags, duplicate/unknown candidates and ignored syntax traps.
2. Add a byte-oriented SFC reader using exact outer blocks and nested template fences. Use the approved script parser to record imports, declarations of local registration, and their source coordinates without evaluating script or preserving unrelated values.
3. Resolve only authorized files from the existing inventory. Keep independent evidence for script imports and Vue template edges. Verify the declared static registration grammar and deliberately unresolved paths.
4. Run CLI repeats, focused and full regression, previous format byte comparison, and Graphify 0.9.130 code-only on identical synthetic inputs. Spot-check pinned public Vue 2 template tag and script import links.
5. Obtain independent review, address findings, and record measured results in bilingual verification notes before local commit. No push.

Reference: [Vue 2 component registration and name casing](https://v2.vuejs.org/v2/guide/components-registration.html).
