# Markdown navigation implementation plan
1. Review scope independently and add a failing fixture for exact file/section links and opaque decoys.
2. Implement the bounded reader and resolve only against approved file and heading graph facts.
3. Compare the same synthetic input against Graphify 0.9.130 code-only, verify real project docs, repeat, run full regression and independent review before the atomic commit.
