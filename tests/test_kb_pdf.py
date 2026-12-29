"""Convert a tagged PDF into a document that existing source commands can register and cite."""

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tools.knowledge_base.__main__ import main
from tools.knowledge_base.sources.readers import markdown


FIXTURE = Path(__file__).parent / "fixtures/kb_pdf/rules.pdf"
POPPLER = os.environ.get("KB_TEST_POPPLER", "")
INFO = "Tagged:          yes\nPages:           2\nEncrypted:       no\n"


def element(tag, *children, notes=""):
    """Write one structure element the way `pdfinfo -struct-text` prints it."""
    lines = [tag + (":" if notes else "")]
    lines += ["   " + note for note in notes.splitlines()]
    for child in children:
        lines += ["  " + line for line in (child if isinstance(child, list) else [f'"{child}"'])]
    return lines


def table(*rows, head="TH"):
    """Build a table whose first row holds the headers."""
    return element("Table", *(element("TR", *(element(head if index == 0 else "TD", element("P (block)", cell))
                                              for cell in row)) for index, row in enumerate(rows)))


def run(*arguments):
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        code = main([str(argument) for argument in arguments])
    return code, json.loads(printed.getvalue())


class PdfWorkspace(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.docs, self.poppler = self.root / "docs", self.root / "poppler"
        self.docs.mkdir()
        self.poppler.mkdir()
        self.pdf = self.root / "source.pdf"
        self.pdf.write_bytes(b"%PDF-1.7 synthetic")
        self.output = self.docs / "source.md"


class PdfStructureTest(PdfWorkspace):
    def setUp(self):
        super().setUp()
        if sys.platform == "win32":
            # Windows cannot start a script by its first line, so name the interpreter for the stand-ins.
            start = subprocess.run
            patch = mock.patch("tools.knowledge_base.sources.pdf.subprocess.run",
                               lambda command, **options: start([sys.executable, *command], **options))
            patch.start()
            self.addCleanup(patch.stop)

    def programs(self, structure=(), *, pages=(), info=INFO, extra=""):
        """Install stand-in Poppler programs that print a synthetic structure and text layer."""
        lines = ["Document", *("  " + line for block in structure for line in block)]
        text = "\f".join(pages) if pages else "\n".join(line.strip().strip('"') for line in lines if '"' in line)
        body = {"pdfinfo": f"print({chr(10).join(lines)!r} if '-struct-text' in sys.argv else {info!r})",
                "pdftotext": f"print({text!r})"}
        for name, code in body.items():
            program = self.poppler / name
            program.write_text(f"#!{sys.executable}\nimport os, sys, time\n{extra}\n"
                               "if '-v' in sys.argv:\n    print('pdfinfo version 99.1.0', file=sys.stderr)\n    sys.exit()\n"
                               f"{code}\n", encoding="utf-8")
            program.chmod(0o700)

    def convert(self, structure=(), **options):
        self.programs(structure, **options)
        code, report = run("convert-pdf", "--input", self.pdf, "--poppler", self.poppler, "--output", self.output)
        self.assertEqual(code, 0, report)
        return self.output.read_text(encoding="utf-8").strip().split("\n\n"), report

    def test_headings_paragraphs_and_list_items_stay_separate(self):
        blocks, report = self.convert([
            element("H1 (block)", "Rules "), element("P (block)", "First ", element("Span (inline)", "bold"), " text."),
            element("H3", "Details"),
            element("L (block)", element("LI", element("Lbl", "1."), element("LBody", " One", element(
                "L", element("LI", element("LBody", "Nested")))))),
        ])
        self.assertEqual(blocks, ["# Rules", "First bold text.", "### Details", "1. One", "• Nested"])
        self.assertEqual((report["headings"], report["pages"], report["poppler"]), (2, 2, "99.1.0"))

    def test_each_table_row_can_be_cited_alone(self):
        blocks, report = self.convert([table(("Code", "Rule"), ("NB-01", "Only the owner."), ("NB-02", "No open comments."))])
        self.assertEqual(blocks, ["Code: NB-01 | Rule: Only the owner.", "Code: NB-02 | Rule: No open comments."])
        self.assertEqual((report["tables"], report["rows"]), (1, 2))

    def test_table_without_headers_keeps_every_row(self):
        blocks, _ = self.convert([table(("a", "b"), ("c", "d"), head="TD")])
        self.assertEqual(blocks, ["a | b", "c | d"])

    def test_filled_cell_is_marked(self):
        blocks, report = self.convert([table(("Group", "Column"), ("Cost", "Unit"), ("", "Total"))])
        self.assertEqual(blocks[1], "Group: Cost [row above] | Column: Total")
        self.assertEqual(report["filled_cells"], 1)

    def test_stated_spans_place_cells_under_their_headers(self):
        cell = lambda text, notes="": element("TD", text, notes=notes)
        blocks, report = self.convert([element(
            "Table", element("TR", element("TH", "A"), element("TH", "B"), element("TH", "C")),
            element("TR", cell("one"), cell("tall", "/RowSpan 2"), cell("x")), element("TR", cell("two"), cell("y")),
            element("TR", cell("wide", "/ColSpan 2"), cell("z")))])
        self.assertEqual(blocks, ["A: one | B: tall | C: x", "A: two | B: tall [row above] | C: y", "A: wide | B: | C: z"])
        self.assertEqual(report["filled_cells"], 1)

    def test_header_cell_beside_a_value_names_its_row(self):
        for notes in ("", "/Scope /Row"):
            with self.subTest(notes=notes):
                rows = [element("TR", element("TH", code, notes=notes), element("TD", rule))
                        for code, rule in (("NB-01", "Only the owner."), ("NB-02", ""), ("NB-03", "No open comments."))]
                blocks, report = self.convert([element("Table", *rows)])
                self.assertEqual(blocks, ["NB-01 | Only the owner.", "NB-02 |", "NB-03 | No open comments."])
                self.assertEqual(report["rows"], 3)
                self.output.unlink()

    def test_first_row_with_an_empty_value_is_not_a_header(self):
        blocks, _ = self.convert([element("Table", element("TR", element("TH", "NB-01"), element("TD", "")),
                                          element("TR", element("TH", "NB-02"), element("TD", "Rule")))])
        self.assertEqual(blocks, ["NB-01 |", "NB-02 | Rule"])

    def test_stated_scope_decides_what_a_header_cell_names(self):
        def first(scope, *last):
            return element("Table", element("TR", *(element("TH", name, notes=scope) for name in ("Code", "Rule")), *last),
                           element("TR", *(element("TD", value) for value in ("NB-01", "Own", "x")[:2 + len(last)])))
        for structure, expected in (
                (first("/Scope /Row"), ["Code | Rule", "NB-01 | Own"]),
                (first("/Scope /Column", element("TD", "")), ["Code: NB-01 | Rule: Own | x"])):
            with self.subTest(expected=expected):
                self.assertEqual(self.convert([structure])[0], expected)
                self.output.unlink()

    def test_rows_with_their_own_header_are_not_joined_at_a_page_break(self):
        rows = [element("TR", element("TH", name), element("TD", kind)) for name, kind in (
            ("amount", "number"), ("comment", "text"))]
        blocks, report = self.convert([element("Table", *rows)], pages=("amount number", "comment text"))
        self.assertEqual((blocks, report["joined_rows"]), (["amount | number", "comment | text"], 0))

    def test_column_headers_beside_an_empty_corner_still_apply(self):
        blocks, _ = self.convert([element(
            "Table", element("TR", element("TD", ""), element("TH", "Read"), element("TH", "Write")),
            element("TR", element("TH", "Owner"), element("TD", "Yes"), element("TD", "No")))])
        self.assertEqual(blocks, ["Owner | Read: Yes | Write: No"])

    def test_wide_header_names_every_column_below_it(self):
        blocks, report = self.convert([element(
            "Table", element("TR", element("TH", "Identity", notes="/ColSpan 2"), element("TH", "Permission")),
            element("TR", element("TD", "NB-01"), element("TD", "Notebook"), element("TD", "Owner only")),
            element("TR", element("TH", "Identity", notes="/ColSpan 2"), element("TH", "Permission")))])
        self.assertEqual(blocks, ["Identity: NB-01 | Identity: Notebook | Permission: Owner only"])
        self.assertEqual(report["rows"], 1)

    def test_header_that_spans_rows_does_not_shift_the_second_header_row(self):
        blocks, _ = self.convert([element(
            "Table", element("TR", element("TH", "ID", notes="/RowSpan 2"), element("TH", "Rights", notes="/ColSpan 2")),
            element("TR", element("TH", "Read"), element("TH", "Write")),
            element("TR", element("TD", "NB-01"), element("TD", "Yes"), element("TD", "No")))])
        self.assertEqual(blocks, ["ID: ID [row above] | Rights: Read | Rights: Write",
                                  "ID: NB-01 | Rights: Yes | Rights: No"])

    def test_cell_that_spans_rows_and_columns_keeps_its_width(self):
        head = element("TR", *(element("TH", name) for name in "ABC"))
        blocks, report = self.convert([element(
            "Table", head, element("TR", element("TD", "Group", notes="/RowSpan 3\n/ColSpan 2"), element("TD", "Rule 1")),
            element("TR", element("TD", "Rule 2")), element("TR", element("TD", "Rule 3")),
            element("TR", *(element("TD", value) for value in "xyz")))])
        self.assertEqual(blocks, ["A: Group | B: | C: Rule 1", "A: Group [row above] | B: | C: Rule 2",
                                  "A: Group [row above] | B: | C: Rule 3", "A: x | B: y | C: z"])
        self.assertEqual(report["filled_cells"], 2)

    def test_row_split_by_a_page_break_is_joined(self):
        rows = [table(("Item", "Text"), ("Label", "shown after"), ("on save", "the first review"))]
        blocks, report = self.convert(rows, pages=("Item Text Label shown after", "Item Text on save the first review"))
        self.assertEqual(blocks, ["Item: Label on save | Text: shown after the first review"])
        self.assertEqual((report["rows"], report["joined_rows"]), (1, 1))

    def test_lower_case_row_inside_a_page_is_not_joined(self):
        rows = [table(("Field", "Type"), ("amount", "number"), ("comment", "text"))]
        blocks, report = self.convert(rows, pages=("Field Type amount number comment text", "Next page"))
        self.assertEqual(blocks, ["Field: amount | Type: number", "Field: comment | Type: text"])
        self.assertEqual(report["joined_rows"], 0)

    def test_figures_and_empty_tables_are_visible_gaps(self):
        blocks, report = self.convert([
            element('Figure ["Save dialog"]'), element("P", element("Figure"), "Figure 1"),
            table(("Field", "Type"), ("", "")),
        ])
        self.assertEqual(blocks, ["[Figure not readable as text: Save dialog]", "[Figure not readable as text]", "Figure 1",
                                  "[Table is empty in the original: Field | Type]"])
        self.assertEqual((report["figures"], report["empty_tables"]), (2, 1))

    def test_figure_in_a_cell_and_table_caption_are_kept(self):
        blocks, report = self.convert([element(
            "Table", element("Caption", element("P", "Table 1")), element("TR", element("TH", "Icon"), element("TH", "Use")),
            element("TR", element("TD", element("P", element('Figure ["Flag"]'))), element("TD", "Review")))])
        self.assertEqual(blocks, ["Table 1", "Icon: [Figure not readable as text: Flag] | Use: Review"])
        self.assertEqual(report["figures"], 1)

    def test_document_text_cannot_create_markdown_structure(self):
        self.convert([element("H1", "Real"), element("P", "# Not a heading"), element("P", "```"),
                      table(("#", "Name"), ("1", "x"))])
        found = markdown.blocks(self.output.read_text(encoding="utf-8"))
        self.assertEqual([entry["heading"] for entry in found if entry["paragraph"] == 0], [1])
        self.assertEqual(len(found), 4)

    def test_words_missing_from_the_structure_are_reported(self):
        _, report = self.convert([element("P", "Kept words")], pages=("Kept words", "footer 7"))
        self.assertEqual((report["missing_word_count"], report["missing_words"]), (2, ["footer", "7"]))

    def test_same_file_gives_the_same_markdown_and_never_overwrites(self):
        structure = [element("P", "Text")]
        self.convert(structure)
        first = self.output.read_bytes()
        arguments = ("convert-pdf", "--input", self.pdf, "--poppler", self.poppler, "--output")
        self.assertEqual(run(*arguments, self.output)[0], 1)
        self.assertEqual(run(*arguments, self.docs / "again.md")[0], 0)
        self.assertEqual((self.output.read_bytes(), (self.docs / "again.md").read_bytes()), (first, first))

    def refuse(self, pattern, **changes):
        options = {"input": self.pdf, "poppler": self.poppler, "output": self.output, **changes}
        code, report = run("convert-pdf", *(part for key, value in options.items() for part in (f"--{key}", value)))
        self.assertEqual((code, report["status"]), (1, "error"))
        self.assertRegex(report["detail"], pattern)
        self.assertFalse(self.output.exists())

    def test_unsuitable_files_are_refused(self):
        plain = self.root / "plain.pdf"
        plain.write_bytes(b"not a pdf")
        self.programs([element("P", "Text")])
        self.refuse("not a PDF", input=plain)
        linked = self.root / "linked.pdf"
        # A Windows account may lack the privilege to create a link; the other refusals still apply.
        with contextlib.suppress(OSError):
            linked.symlink_to(self.pdf)
        if linked.is_symlink():
            self.refuse("without links", input=linked)
        self.refuse("absolute", input="source.pdf")
        self.refuse("absolute", poppler="poppler")
        self.refuse("Poppler", poppler=self.docs)
        self.refuse("\\.md", output=self.docs / "source.txt")
        self.programs([element("P", "Text")], info=INFO.replace("yes", "no"))
        self.refuse("no tagged structure")
        self.programs([element("P", "Text")], info=INFO.replace("Encrypted:       no", "Encrypted:       yes (print:no)"))
        self.refuse("encrypted")
        self.programs([element("P", " ")])
        self.refuse("no text")
        self.programs([element("P", "Text")], extra="if '-struct-text' in sys.argv: sys.exit(3)")
        self.refuse("Poppler could not read")

    def test_slow_program_is_stopped(self):
        self.programs([element("P", "Text")], extra="time.sleep(30)")
        with mock.patch("tools.knowledge_base.sources.pdf._TIMEOUT_SECONDS", 0.5):
            self.refuse("Poppler could not read")

    def test_programs_get_a_closed_environment(self):
        allowed = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LC_CTYPE", "__CF_USER_TEXT_ENCODING")
        with mock.patch.dict(os.environ, {"KB_PRIVATE": "value"}):
            blocks, _ = self.convert([element("P", "Text")], extra=f"assert set(os.environ) <= set({allowed!r})")
        self.assertEqual(blocks, ["Text"])


@unittest.skipUnless(POPPLER, "Provide KB_TEST_POPPLER")
class RealPopplerTest(PdfWorkspace):
    def test_converted_file_is_registered_and_cited_like_any_document(self):
        code, report = run("convert-pdf", "--input", FIXTURE, "--poppler", POPPLER, "--output", self.output)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["source_sha256"], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual((report["headings"], report["tables"], report["rows"], report["missing_words"]), (3, 2, 4, []))
        catalogs = [self.root / f"catalog-{index}.json" for index in (0, 1)]
        self.assertEqual(run("start-catalog", "--capability", "archive", "--vocabulary", "archive",
                             "--document-root", self.docs, "--output", catalogs[0])[0], 0)
        self.assertEqual(run("register-source", "--catalog", catalogs[0], "--file", self.output, "--source-id", "rules",
                             "--version", "1", "--classification", "private", "--reader-label", "Rules",
                             "--output", catalogs[1])[0], 0)
        extract = self.root / "extract.json"
        self.assertEqual(run("ingest-document", "--catalog", catalogs[1], "--source-id", "rules", "--output", extract)[0], 0)
        found = {block["locator"]: block["text"] for block in json.loads(extract.read_text(encoding="utf-8"))["blocks"]}
        self.assertEqual(found["rules#H2P1"], "Mã: NB-01 | Yêu cầu: Chỉ chủ sổ được lưu trữ sổ tay.")
        self.assertEqual(found["rules#H3P2"], "Nhóm: Chung [row above] | Cột: Ngày")
        self.assertIn("Mục thứ hai", found["rules#H3P4"])


if __name__ == "__main__":
    unittest.main()
