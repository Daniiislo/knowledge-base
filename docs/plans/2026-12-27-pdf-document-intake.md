# PDF document intake plan

Status: approved by the owner on 2026-12-27. Implements the [PDF intake spec](../specs/2026-12-27-pdf-document-intake.md). [Vietnamese companion](2026-12-27-pdf-document-intake.vi.md).

| File | Change |
| --- | --- |
| `tools/knowledge_base/intake/pdf.py` | Convert one tagged PDF and report losses. |
| `tools/knowledge_base/__main__.py` | Add the `convert-pdf` command. |
| `plugins/kb/runtime/knowledge.py` | Allow the command without Git, because it reads no repository. |
| `plugins/kb/skills/build-knowledge/` | Describe when to convert a PDF and how to read the report. |
| `tests/test_kb_pdf.py`, `tests/fixtures/kb_pdf/` | Synthetic structure text and one synthetic tagged PDF. |

1. Write failing tests through the `convert-pdf` command. Stand-in Poppler programs print a synthetic structure, so most tests need no installation.
2. Implement the converter until they pass, then run the real-Poppler test.
3. Convert two private specifications outside the repository. Compare requirement codes and words with the PDF text layer.
4. Register and ingest the result with the existing commands.
5. Rerun the existing suite and compare it with the baseline.

## Risks

| Risk | Response |
| --- | --- |
| Poppler changes its structure output. | Report the Poppler version. Fail when the output has no known structure. |
| A joined or filled cell changes meaning. | Join only at a page break, mark filled cells and count both in the report. |
| Content is missing from the structure. | Compare with the text layer and report absent words. |

## Checkpoint

- Tests: 16 pass on macOS with Python 3.13 and Poppler 26.08.0, including one with real Poppler.
- Two private specifications of 41 and 32 pages: 95 of 95 and 74 of 74 coded requirements became their own rows. Seven rows split by page breaks were joined. The only absent word was a code joined across a line break. Two runs gave identical files.
- Review fixes after the merge: row headers, wide headers and cells that span both rows and columns keep each value under its own header. 24 tests pass on Windows x64 with Python 3.14 and Poppler 26.09.0. The private specifications were not converted again.
- Not run: the installed plugin, Poppler versions other than these two and PDFs exported by tools other than Word and Chrome.
- Next action: detect document changes by block, so that an edited row does not flag every claim that cites the document. This needs separate approval.

## Working rules

- Keep single-use logic inline. Never extract a function only for a test.
- Keep private documents, names and excerpts out of the repository.
