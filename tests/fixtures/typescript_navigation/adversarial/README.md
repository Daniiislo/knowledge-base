# Adversarial TypeScript navigation inputs

These files are synthetic. Some cases are intentionally invalid at the type-checking
stage (using a type-only import as a value, reading a block-scoped binding before its
declaration, and conflicting star exports). The source map should still extract useful
facts and must not infer a false target from nearby declarations.
