# Record what a person decided

Point numbers come from `kb list-points --work "<work>" --kb-root "<kb>"`. Look all of them up before you record the first, because the numbers move up afterwards. Repeat each point in your answer, so that a wrong number is noticed.

| The user | What to do |
| --- | --- |
| says which side of a conflict is intended | `kb confirm-rule` with `--decision intended` and every statement of that side. Both sides stay visible, because the other one still describes what happens. When the page also asks which side is right, offer to answer that question as described below. |
| says that a rule is right | `--decision confirmed`, only for the rules they named |
| wants a disputed rule left out | `--decision left_out` |
| answers a question that no source answers, or settles a disputed rule | Show the sentence that you would add to `project-decisions.md` in the document folder: the question, the answer, the role and the date. Ask for `git add` of this file in the same question if it lies in the project. After their yes, add it, and assign the file in the plan to each area that asks the question. It is a document like any other from then on. |
| names a document that has the answer, or adds one | Treat it as a new file |
| says that a rule is wrong or missing | Look at the sources of that rule. If they support the user, reopen it with `--recheck`, for a missing rule with the nearest existing one. If they do not, show what they say and ask whether the source is outdated. If it is, handle the correct rule like an answer that no source contains, and say that the program and the old document stay as they are. |

```text
kb confirm-rule --work "<work>" --kb-root "<kb>" --rule <area>/<statement name> --decision intended --role "<role>" --statement "<their words>"
```

Ask for the role when you do not know it. Record no names of people: these records are shared with everyone who can read the KB. Points that the user skips stay open.

If the KB has no document folder yet, offer `docs/references/` and set it as `document_root` in the plan.
