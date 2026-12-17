# CSS stylesheet import verification

The CSS adapter is a static navigation slice, not a validator or cascade engine. It recognizes literal relative stylesheet imports in the leading prefix of approved UTF-8 stylesheets up to 256 KiB. Conditions are marked without raw values, and its location fields count original bytes including a BOM. It does not follow scripts, assets, custom loaders or preprocessors.

## Measured checks

- The eight-path graph fixture produced four exact positioned import edges, including one stylesheet-relative parent path and two conditional sites. Four focused tests check lexer boundaries and safe false negatives including comment decoys, unquoted URL comment text, BOM with Vietnamese text, malformed/late/nested statements, CSS-specific whitespace, reserved layer segments and the valid default layer.
- Graphify 0.9.130 in code-only mode on the same eight paths classified seven CSS code files and skipped the SCSS file but returned zero nodes and zero edges. The KB result has eight file nodes and four stylesheet edges. This measurement is only for the paired fixtures, not a claim about every Graphify CSS workflow.
- [postcss/postcss-import public input fixtures at 65c45d5](https://github.com/postcss/postcss-import/tree/65c45d58e9fd19728517c3bbe421badef2345631/test/fixtures): six exact links across eight approved CSS files. resolve-from.css lines 1/2 link to foo.css and foo-recursive.css; foo-recursive.css line 1 links to bar.css; media-query-screen.css line 1 links conditionally to foo.css; layer.css line 1 links to layer-level-2.css, and layer-level-2.css line 1 links to layer-level-3.css. Neither PostCSS nor the stylesheet was executed. Two graph builds matched byte for byte with no skips or diagnostics.
- The pinned eShop _Layout.cshtml line 9 byte 32 stylesheet edge still points to the same app.css ID. The previous mixed source graph is equal after accounting only for the app.css file becoming classified and no longer skipped (projection SHA-256 c33e35dd9bea1b26efc150d13452c5a70eb3e076e4c0035964c1c3fb38d4b8de).

- Independent final review passed five held-out synthetic links, five pinned PostCSS anchors plus the eShop stylesheet anchor, and 25 adversarial checks. No repository input or tool was executed as stylesheet code.

- Final full regression: 119/119 in 53.652 s, including four focused CSS tests.
