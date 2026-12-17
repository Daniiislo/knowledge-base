# Static shell navigation implementation plan
1. Review independently and add a failing contract fixture for function names, initial exact source edges and opaque lexer boundaries.
2. Implement a bounded shell reader, narrow declaration evidence, and exact approved file resolution. Do not add dependencies or execute shell input.
3. Run focused/full tests, compare the same fixtures in Graphify 0.9.130, verify pinned public Git source and unchanged CI edges, repeat and obtain independent review.
