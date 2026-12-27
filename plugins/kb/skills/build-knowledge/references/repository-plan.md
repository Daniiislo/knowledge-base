# List the capabilities of a repository

Use this guide once per repository, before building any page, and again when files were added. The result is one private plan that assigns every approved file to a business capability or excludes it with a reason. `kb` stands for `python -I -S "<installed skill directory>/run.py"`; paths must be absolute.

## 1. Agree on the scope

Ask the user for the code folders to include, and the document folder if there is one. Do not widen this scope. Then run `kb prepare-folder --repo "<Git root>"` once. It creates one folder, `docs/kb`, for everything: the pages, `source-map.json`, and `review.html`, which the team shares through Git, and `work`, which Git ignores because it holds paths of this computer and copies of documents. Use `docs/kb/work` as the private work folder. Names of tracked files are enough for this step; open a file only when its name and folder do not show what it is for.

Write `plan-0.json` in the work folder with no capabilities yet:

```json
{"schema": 1, "code_root": "C:/work/project", "allow": ["src", "tests"], "exclude": ["docs/kb"],
 "document_root": "C:/work/project", "capabilities": [], "excluded": []}
```

- `allow` and `exclude` are paths inside the repository. Paths in `exclude` are outside the scope and are not counted, so tell the user which ones you put there. Always exclude the published knowledge base itself.
- `document_root` may be the repository, another folder, or `null`. Only `.md` and `.txt` files count as documents. Inside the repository, only tracked ones do, and they are counted as documents and not as code. A PDF counts after its conversion; see [the intake guide](intake.md#pdf-files).

Run `kb check-plan --plan "<plan-0.json>" --output "<new result>"`. The result lists all files by folder under `unassigned`.

## 2. Propose capabilities

A capability is something the business does or decides, such as signing in, sharing, or refunds. A reader would name it in a question. It is not a layer, a folder, a class, or a technology. Start from documents, entry points such as controllers, commands, jobs, and pages, and the source map if there is one.

- Put the entry point, the rules, the data it uses, its settings, and its tests in the same capability, even when they live in different folders.
- A file may belong to several capabilities. Assign shared rules, such as a permission check, to each capability whose answers depend on them.
- Aim for a size that one agent can read in full. `check-plan` marks a capability `large` above 100 files or 1 MB. Split it by business decision, or keep it whole and say why.
- Assign a general document, such as a README, to every capability whose rules it describes. It counts toward the size of each one; ignore that when you decide whether to split.
- Exclude only files that hold no project rule, such as generated code, images, vendored libraries, build scripts, test helpers, and sample data. When you are not sure, look inside. A file that is closed here stays closed for every later step, so a rule that depends on it can only be reported as not settled. A base class of screens, a request filter, or a shared helper often decides when a rule runs. Settings, database scripts, and translations of messages can hold rules.
- Do not open files that exist to hold keys or passwords; exclude them. When a file with rules also contains such values, such as a settings file or a script with demo accounts, list it for the user in step 4 and never repeat the values.
- Rules that no business capability owns, such as retries, scheduled work, or error responses, go into as few technical capabilities as possible, usually one to three. When several modules repeat the same technical code, keep the copies together in one of them. Do not create a capability named "other" to make the check pass.

Each entry has these fields. Readers see `id`, `summary`, and `vocabulary`, so they must not contain paths or private names:

```json
{"id": "refunds", "summary": "When a customer gets money back, how much, and who approves it.",
 "vocabulary": ["refund", "cancellation", "credit note"],
 "files": ["src/Billing/Refunds", "src/Billing/RefundPolicy.cs", "tests/**/Refund*.cs"], "documents": ["docs/refunds.md"]}
```

An exclusion is `{"files": ["src/**/Generated"], "documents": [], "reason": "Generated API client."}`. A path names a file or a whole folder. `*` matches inside one name, and `**/` matches any number of folders, so `src/*/Tests` covers everything below each `Tests` folder, and `src/*.cs` covers only files directly in `src`. An exclusion wins over an assignment; `also_assigned` in the result lists such files, so check them. Prefer folders over long file lists: a file added there later is then assigned without a new plan.

## 3. Check until nothing is left

Write each change to a new plan file and run `check-plan` again. Its `status` is `ready` only when:

- `unassigned` is empty. Assign each file, or exclude it with a true reason.
- `unmatched` is empty. A path there matches no approved file; it is misspelled, or the file is gone.
- `unreadable` is empty. Files above 2 MiB cannot be registered; exclude them and say what is lost.
- No capability is marked `no_sources`.

`excluded_code_in_use` lists excluded program files whose name appears in files that a capability uses, most used first. It does not block `ready`, because a name is only a hint. Look inside each one. Assign it when it decides whether, when, or how often something happens; keep it excluded when it is generated or only changes how something looks.

`ready` means that every file was considered. It does not mean that the list is sensible: look through `sources` of each capability for files that a wide path caught by mistake.

## 4. Ask for one approval

Show the user a short table: each capability with its summary, number of files and documents, and `notes`; then every exclusion with its reason and count, including the paths in `exclude`. List separately the entries of `excluded_code_in_use` that you keep excluded, each with its reason, and say that the knowledge base cannot answer questions that depend on them. Name the decisions you were unsure about, and the files that contain passwords or keys beside rules. Ask whether a business area is missing, and which capabilities should not be built. Do not build before the user approves.

After approval, run `check-plan` once more with `--public-plan "<new file>"`. It writes the list for readers only when the plan is `ready`. Then record it:

```text
kb plan-capabilities --kb-root "<kb root>" --plan "<public list>" --expected-index-digest "<sha256, or absent>"
```

Keep the approved plan and its result. When `scope_digest` in a later check differs, files were added, removed, or renamed since the approval; resolve only the difference and ask about it.
