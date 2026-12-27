# Intake guide

Use this guide to turn one approved Markdown or text file into located evidence, and then into a reviewed page. `kb` below stands for `python -I -S "<installed skill directory>/run.py"`. The host launcher accepts absolute paths only.

## Folder layout

```text
C:/work/project/                        approved code root (Git); sources are only read
  src/Policy.cs
  docs/kb/                              knowledge base root: reviewed content only
    index.md                            active snapshot of each capability, and what is not covered yet
                                        (activate, apply-update, plan-capabilities)
    status.json                         optional freshness entry per capability (check-changes)
    snapshots/<snapshot-id>/            one capability; immutable (snapshot, apply-update)
      index.md, manifest.json, coverage.json
      pages/archive-notebook.md
      questions/q01.md                  the statements of one question; `ask` reads these instead of the page
      evidence/e01.md
C:/work/approved-documents/             approved document root; originals stay here
  rules.md
C:/work/project/docs/kb/work/archive-notebook/    private work folder; `prepare-folder` makes Git ignore it
  catalog-0.json, catalog-1.json        one new file per accepted registration
  doc-rule-1.json                       extract with source text and locators
  context.json, map-1.json, catalog-3.json    approved build context, source map, catalog that names the map
  packet-1.json, draft-1.json, validation-1.json, review-1.json
  changes-2.json, proposal-2.json, applied-2.json
```

Intake never copies, moves, or changes an original. It refuses to write a catalog or extract inside an approved root, except in `docs/kb/work` while Git ignores that folder, and inside the tool's own folder. Do not commit the private work folder or send it to another service.

## What the commands accept

- **Files:** one named `.md` or `.txt` document at a time, UTF-8, at most 2 MiB, inside an approved root, and not reached through a link. There is no folder scan. Code, test, and configuration files must be tracked by Git inside `--allow`.
- **Exclusions:** `--exclude` applies to every file inside the code root, including documents.
- **Locators:** `#H2P1` is the first paragraph under the second heading. Only `#` headings count: a heading underlined with `===` or `---` is read as an ordinary paragraph. A fenced block stays in one paragraph. Plain text uses `#H0P1`, `#H0P2`, and so on. The same bytes always give the same locators.

| `register-source` status | Meaning | Files written |
| --- | --- | --- |
| `new` | The source ID did not exist. | New catalog |
| `changed` | The content, location, or description differs; see `changed_fields`. | New catalog |
| `unchanged` | Everything matches the catalog. | None |
| `error` | The file or a value was refused. The exit code is 1. | None |

`map_cleared: true` means that the code changed, so the recorded source map no longer applies. Record a new one.

Reuse the source ID when a file changes. New content needs a new `--version`. A different location needs `--moved`. To remove a source, delete its entry in a copy of the catalog; there is no command for this. Change an approved build context the same way.

## PDF files

`convert-pdf` turns one tagged PDF, such as an export from Word, into a new Markdown file. It needs `pdfinfo` and `pdftotext` from a Poppler installation that the maintainer already trusts. The PDF is only read.

```text
kb convert-pdf --input "C:/work/incoming/rules.pdf" --poppler "C:/tools/poppler/bin" \
  --output "C:/work/approved-documents/rules.md"
```

Each table row becomes one paragraph, such as `Code: NB-01 | Rule: Only the owner can archive.`, so a claim can cite one requirement. Read the report before registering the file:

| Field | What to do |
| --- | --- |
| `source_sha256` | Put its first 12 characters in `--version`, for example `0.1 pdf 4f2a9c1d7e30`, to link the Markdown to the PDF. |
| `figures` | The text inside these images is not in the file. Check them by eye, and record a gap when one matters. |
| `filled_cells` | A merged cell was repeated and marked `[row above]`. Check that the value applies to the row. |
| `joined_rows` | A row split by a page break was joined. Compare it with the PDF. |
| `empty_tables` | The original table has headers but no content. |
| `missing_words` | Up to 20 words that the PDF shows but the result lacks. Page headers and numbers are expected here. |

Colors and highlighting are lost and not reported. A scanned or untagged PDF is refused: ask for a new export with structure tags, or for a Markdown version. When the PDF changes, convert it to a new file, replace the registered Markdown with it, and register the source again under the same ID.

## Versions that a snapshot records

Every snapshot manifest names the code revision, changed working-tree files, source map, compiler context, approved build context, tool versions, and the version and hash of each cited source. Two commands supply what registration cannot know:

- `start-catalog --context "<file>"` stores a JSON object with the build context that the maintainer approved, such as the language and defines. Use only values that they gave you.
- `record-map --catalog "<latest catalog>" --graph "<map>" --output "<new catalog>"` stores the identity of the source map. Run it after the last code registration.

Anything that was not recorded is published as `unknown`, and `snapshot` lists it under `unknown_provenance`. Never fill in a guess. A map from a partial clone names its revision, but the state of its working tree stays unknown. A catalog without code reports these values as `not_applicable`.

## Worked example

The names and rules are synthetic. Register the document and the code that implements it:

```text
kb start-catalog --capability archive-notebook --vocabulary archive --vocabulary notebook \
  --code-root "C:/work/project" --allow src --document-root "C:/work/approved-documents" \
  --context "C:/work/kb-private/archive-notebook/context.json" \
  --output "C:/work/kb-private/archive-notebook/catalog-0.json"
kb register-source --catalog "C:/work/kb-private/archive-notebook/catalog-0.json" \
  --file "C:/work/approved-documents/rules.md" --source-id doc-rule --version 2026-12-01 \
  --classification reader_approved --reader-label "Archive rules" \
  --output "C:/work/kb-private/archive-notebook/catalog-1.json"
kb register-source --catalog "C:/work/kb-private/archive-notebook/catalog-1.json" \
  --file "C:/work/project/src/Policy.cs" --source-id code-policy --kind code --version 4f2a9c1 \
  --classification private --reader-label "Archive policy implementation" \
  --output "C:/work/kb-private/archive-notebook/catalog-2.json"
kb ingest-document --catalog "C:/work/kb-private/archive-notebook/catalog-2.json" --source-id doc-rule \
  --output "C:/work/kb-private/archive-notebook/doc-rule-1.json"
```

One block of the extract looks like this:

```text
{"locator": "doc-rule#H2P1", "type": "paragraph", "lines": [7, 7],
 "text": "An archived notebook is kept for 30 days before deletion."}
```

Record the current source map, collect evidence, write `draft-1.json`, and check it. A claim that uses the block above cites `doc-rule#H2P1`:

```text
kb record-map --catalog "C:/work/kb-private/archive-notebook/catalog-2.json" \
  --graph "C:/work/kb-private/archive-notebook/map-1.json" \
  --output "C:/work/kb-private/archive-notebook/catalog-3.json"
kb prepare --catalog "C:/work/kb-private/archive-notebook/catalog-3.json" \
  --graph "C:/work/kb-private/archive-notebook/map-1.json" \
  --output "C:/work/kb-private/archive-notebook/packet-1.json"
kb validate-draft --catalog "C:/work/kb-private/archive-notebook/catalog-3.json" \
  --draft "C:/work/kb-private/archive-notebook/draft-1.json" \
  --output "C:/work/kb-private/archive-notebook/validation-1.json"
```

After a person has reviewed the draft and written `review-1.json`, export and activate it:

```text
kb snapshot --catalog "C:/work/kb-private/archive-notebook/catalog-3.json" \
  --draft "C:/work/kb-private/archive-notebook/draft-1.json" \
  --review "C:/work/kb-private/archive-notebook/review-1.json" \
  --destination "C:/work/project/docs/kb/snapshots"
kb activate --kb-root "C:/work/project/docs/kb" --snapshot-id 0123456789abcdef0123456789abcdef \
  --expected-index-digest absent
kb inspect --index "C:/work/project/docs/kb/index.md" --query "how long is an archived notebook kept" \
  --output "C:/work/kb-private/archive-notebook/answer-1.json"
```

When the document changes, register it again under the same ID and find the claims that need another review:

```text
kb register-source --catalog "C:/work/kb-private/archive-notebook/catalog-3.json" \
  --file "C:/work/approved-documents/rules.md" --source-id doc-rule --version 2026-12-20 \
  --output "C:/work/kb-private/archive-notebook/catalog-4.json"
kb check-changes --previous-catalog "C:/work/kb-private/archive-notebook/catalog-3.json" \
  --current-catalog "C:/work/kb-private/archive-notebook/catalog-4.json" \
  --dependencies "C:/work/kb-private/archive-notebook/validation-1.json" \
  --snapshot "C:/work/project/docs/kb/snapshots/0123456789abcdef0123456789abcdef" \
  --output "C:/work/kb-private/archive-notebook/changes-2.json"
```

The published page does not change until a reviewer approves a replacement draft and `apply-update` succeeds. The `curate` skill covers those steps.
