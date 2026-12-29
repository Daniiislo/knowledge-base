# Divide the scope into business areas

The result is one plan that assigns every approved file to an area or leaves it out with a reason.

## What an area is

An area is something the business does or decides, such as signing in, order processing or refunds. It groups related functions: "Order processing" includes cancelling an order. It is not a layer, a folder, a class or a single function. A reader would recognize it in a question.

- Start from documents, entry points (controllers, commands, jobs, pages) and the map. File names are usually enough; open a file when its name does not show what it is for.
- Keep the entry point, rules, data, settings and tests of one decision together, wherever they are stored. A file may belong to several areas; assign shared rules to each area whose answers depend on them, and a general document to each area that it describes.
- One agent must be able to read an area in full. `check-plan` marks an area as `large`; split it by business decision, or keep it and say why. Few larger areas cost less than many small ones, and a small project may need only one.
- Rules that no business area owns, such as retries or scheduled work, go into one to three technical areas. Do not create an area for leftovers.
- Leave out only files without project rules, such as generated code, images, vendored libraries and build scripts. Whatever you leave out stays closed to every later step, so look inside when you are unsure: base classes, filters, settings, database scripts and message texts often decide something.
- Do not open files that exist to hold keys or passwords; leave them out. When a file holds rules as well as such values, name the file to the user and never repeat the values.

## Write and check the plan

Keep each version in `docs/kb/work`, as `plan-1.json`, `plan-2.json` and so on:

```json
{"schema": 1, "code_root": "C:/work/project", "allow": ["src", "tests"], "exclude": ["docs/kb"],
 "document_root": "C:/work/project/docs/references",
 "capabilities": [
   {"id": "refunds", "summary": "When a customer gets money back, how much, and who approves it.",
    "vocabulary": ["refund", "cancellation", "credit note"],
    "files": ["src/Billing/Refunds", "tests/**/Refund*.cs"], "documents": ["refunds.md"]}],
 "excluded": [{"files": ["src/**/Generated"], "documents": [], "reason": "Generated API client."}]}
```

- `allow`, `exclude` and `files` are relative to the project, `documents` to `document_root`, which is `null` without documents. `exclude` takes paths out of the scope; keep `docs/kb` there.
- A path names a file or a whole folder. `*` matches inside one name and `**/` any number of folders. Prefer folders, so that a file added later is assigned already. An exclusion wins over an assignment.
- Readers see `id`, `summary` and `vocabulary`. Put the words there that users of the project would use, and no paths or private names.

```text
kb check-plan --plan "<plan-n.json>" --output "<new file in docs/kb/work>"
```

Correct the plan until `status` is `ready`. The result file lists what is missing: `unassigned` files, `unmatched` paths, `unreadable` files. Also look at:

- `excluded_code_in_use`: files you left out although other files use them. Open each one, and assign it when it decides whether, when or how something happens. Tell the user about those that you keep out.
- `sources` of each area, for files that a wide path caught by mistake. `ready` means that every file was considered, not that the areas make sense.

The printed `estimate` covers all areas; repeat `--capability <id>` to estimate only some. Give the user `tokens`, which is what hosts usually show for agents; add `tokens_with_cached_reads` for someone who pays for each token, because it also counts text that is read again from the cache. `time` gives the duration for each useful number of areas at once.

When the user has approved, save the approved version as `docs/kb/work/plan.json`. It replaces an earlier one only after a new approval.
