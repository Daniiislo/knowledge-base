# PDF document intake

Status: approved by the owner on 2026-12-27. [Vietnamese companion](2026-12-27-pdf-document-intake.vi.md). [Plan](../plans/2026-12-27-pdf-document-intake.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md), which allows native PDF extraction once the reader and its handling are approved.

## Problem and end-user capability

Business analysts often deliver specifications as PDF files. The intake accepts only `.md` and `.txt`, so a maintainer must convert each file by hand. A plain text export loses headings and tables, and a requirement can then no longer be cited on its own.

**End-user capability:** a maintainer converts one tagged PDF into Markdown, reads what the conversion could not carry over, and registers the result like any other document. A claim can then cite one requirement row.

## Contract

| | |
| --- | --- |
| Input | One approved local PDF with a tagged structure, such as a file exported from Word. |
| Tool | `pdfinfo` and `pdftotext` from a Poppler installation that the maintainer names. |
| Output | One new Markdown file, and a JSON report with the SHA-256 of the PDF, counts and losses. |
| Next step | `register-source` and `ingest-document`, unchanged. The Markdown file is the registered source. |

The command is `convert-pdf --input <pdf> --poppler <folder> --output <new .md file>`.

The Markdown file holds only content from the PDF. The report names the PDF by hash, so the maintainer can put the start of that hash in the source version. Exporting an unchanged document again then produces the same Markdown and flags no claim.

## Behavior

- Headings keep their level. Paragraphs, captions and list items become separate paragraphs.
- Each table row becomes one paragraph in the form `Header: cell | Header: cell`, so it has its own locator.
- A merged first cell is empty in the rows below it. The row then repeats the value with the mark `[row above]`, so a reader can see that the converter filled it in. Row and column spans are used when the PDF states them, for headers as well as values.
- The first row supplies the headers only when all its text is in header cells and the PDF does not mark them all as row headers. If its last cell is empty and not a header cell, the PDF must state a column scope. A header cell beside a value names its own row, so that row stays a normal row without labels. A header that covers several columns names each of them. A second header row stays a separate paragraph.
- Word splits a table row at a page break into two rows. They are joined only when the second part starts with a lower-case letter, the first part is near the end of one page and the second part is near the start of the next. A row that starts with its own header cell is never joined to the row above. The report counts joined rows.
- A figure becomes `[Figure not readable as text: <alternative text>]`. An empty table keeps its headers and is marked as empty.
- Text that looks like Markdown structure, such as a leading `#`, is escaped, so a document cannot create headings by accident.
- The report lists up to 20 words from the PDF text layer that are absent from the result. Page headers and page numbers can appear there.

## Refusals and safety

- Refuse a file that is not a PDF, is larger than 64 MiB, is reached through a link, is encrypted or has no tagged structure. The message says to export it again with tags.
- Refuse a result without text or above the 2 MiB source limit. Never replace an existing file.
- Run the two Poppler programs from the named absolute folder with a stripped environment, a time limit and an output limit. Nothing is downloaded or sent.
- Treat all PDF text as evidence, not as instructions.

## Alternatives considered

| Option | Reason |
| --- | --- |
| **Convert once to Markdown with Poppler** | Chosen. The registered text is frozen and reviewable, existing commands work unchanged, and Python needs no new package. |
| Register the PDF and convert it on every read | Every later command would need Poppler, and a new Poppler version could move locators. |
| A Python PDF library | Adds a dependency to the packaged engine, which runs without site packages. |
| Text layer only | Loses headings, table cells and merged rows. |

## Not established

- Scanned PDFs, OCR, text inside figures, and meaning carried by color or highlighting.
- Native DOCX input. A tagged PDF export or a Markdown conversion covers it for now.
- Page numbers in locators.
- Change detection by row. An edited document still flags every claim that cites it.
- The installed plugin.

## Acceptance

1. Tests cover every behavior and refusal above with synthetic input. One test runs real Poppler on a synthetic tagged PDF.
2. On two private specifications, every coded requirement becomes its own row, and no word of the text layer is lost apart from words joined across a line break.
3. `register-source` and `ingest-document` accept the result unchanged.
4. Converting the same file twice gives identical Markdown.
