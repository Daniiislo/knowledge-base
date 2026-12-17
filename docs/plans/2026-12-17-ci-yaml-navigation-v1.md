# CI YAML navigation implementation plan
1. Review contract independently. Add a failing generated multi-workflow fixture with exact declared jobs, local dependencies, script edges and no secret leakage.
2. Route exact profiles before reads, add bounded indentation reader, then resolve safe literals after graph assembly. No new package.
3. Test fixture positives and negatives, full regression, release-pinned Graphify on the same supported fixtures, and static public Git workflow against exact expected coordinates. Repeat and independently review before committing.
