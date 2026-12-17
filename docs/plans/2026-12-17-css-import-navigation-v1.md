# CSS import navigation implementation plan
1. Review design independently and add a failing fixture asserting literal includes, original source positions, root path safety and no false edges from comments, nested rules or late imports.
2. Implement the bounded prefix adapter and exact graph lookup, without adding dependencies or executing CSS tooling on project code.
3. Run focused and full tests, compare against Graphify 0.9.130 on identical synthetic files, check public postcss-import CSS input files and an existing Razor-to-CSS edge, then repeat and run independent review.
