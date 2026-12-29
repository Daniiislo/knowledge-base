"""Convert one tagged PDF into Markdown whose paragraphs can be cited one by one."""

from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import subprocess
import unicodedata

from tools.knowledge_base.sources.catalog import MAX_SOURCE_BYTES, is_link


_TIMEOUT_SECONDS = 120
_MAX_PDF_BYTES = 64 * 1024 * 1024
_MAX_TEXT_BYTES = 32 * 1024 * 1024
# Characters, without spaces, near a page edge that may hold a repeated table header.
_PAGE_EDGE = 600
_ELEMENT = re.compile(r"([A-Z][A-Za-z0-9]*)(?= |:|$)")
_ALTERNATIVE = re.compile(r'\["(.*)"\]')
_SPAN = re.compile(r"/(RowSpan|ColSpan) (\d{1,4})")
# Elements that end the paragraph around them. Every other element is text inside a paragraph.
_BLOCKS = frozenset({"Document", "Part", "Art", "Sect", "Div", "BlockQuote", "Caption", "TOC", "TOCI", "Index", "Note",
                     "Title", "P", "H", "H1", "H2", "H3", "H4", "H5", "H6", "L", "LI", "LBody", "Table", "Figure"})
_MARKDOWN_STRUCTURE = re.compile(r"#{1,6}(?:\s|$)|`{3}|~{3}")


def convert_pdf(source: Path, poppler: Path, target: Path) -> dict:
    """Write one new Markdown file and report what the structure could not carry over."""
    if any(not path.is_absolute() for path in (source, poppler, target)):
        raise ValueError("Use absolute paths for the PDF, the Poppler folder, and the output")
    if any(is_link(path) for path in (source, *source.parents)) or not source.is_file():
        raise ValueError("The PDF must be a regular file reached without links")
    if target.suffix.lower() != ".md":
        raise ValueError("The output must be a new .md file")
    with source.open("rb") as handle:
        data = handle.read(_MAX_PDF_BYTES + 1)
    if len(data) > _MAX_PDF_BYTES:
        raise ValueError("The PDF exceeds the 64 MiB limit")
    if b"%PDF-" not in data[:1024]:
        raise ValueError("The file is not a PDF")

    def program(name: str, *options: str) -> subprocess.CompletedProcess:
        # The maintainer names the folder, so neither PATH nor the current folder can supply another program.
        path = next((item for item in (poppler / name, poppler / f"{name}.exe") if item.is_file()), None)
        if path is None:
            raise ValueError("The Poppler folder must contain pdfinfo and pdftotext")
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
        try:
            done = subprocess.run([str(path.resolve(strict=True)), *options], stdin=subprocess.DEVNULL,
                                  capture_output=True, env=env, cwd=poppler, timeout=_TIMEOUT_SECONDS, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError("Poppler could not read the PDF") from error
        if done.returncode or len(done.stdout) > _MAX_TEXT_BYTES:
            raise ValueError("Poppler could not read the PDF")
        return done

    def clean(value: str) -> str:
        return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip()

    information = program("pdfinfo", str(source)).stdout.decode("utf-8", errors="replace")
    facts = {key.strip(): value.strip() for key, _, value in (line.partition(":") for line in information.splitlines())}
    if not facts.get("Encrypted", "no").startswith("no"):
        raise ValueError("The PDF is encrypted; export an unprotected copy")
    if facts.get("Tagged") != "yes":
        raise ValueError("The PDF has no tagged structure; export it again from the original document with "
                         "structure tags, or register a Markdown version")
    version = re.search(r"version (\S+)", program("pdfinfo", "-v").stderr.decode("utf-8", errors="replace"))
    pages = program("pdftotext", "-enc", "UTF-8", str(source), "-").stdout.decode("utf-8", errors="replace").split("\f")
    edges = [re.sub(r"\s+", "", unicodedata.normalize("NFC", page)) for page in pages]

    report = Counter({key: 0 for key in ("headings", "tables", "rows", "joined_rows", "filled_cells", "figures",
                                         "empty_tables")})
    # Rebuild the tree from the indented listing. A node is [element name, attribute line, children].
    root = ["Document", "", []]
    stack = [(-1, root)]
    for line in program("pdfinfo", "-struct-text", "-enc", "UTF-8", str(source)).stdout.decode(
            "utf-8", errors="replace").splitlines():
        depth, body = len(line) - len(line.lstrip()), line.strip()
        if not body:
            continue
        if body.startswith("/"):
            # Attributes describe the element above them, not a child.
            stack[-1][1][1] += " " + body
            continue
        while stack[-1][0] >= depth:
            stack.pop()
        if body.startswith('"'):
            stack[-1][1][2].append(body[1:-1] if len(body) > 1 and body.endswith('"') else body[1:])
        elif (found := _ELEMENT.match(body)) and found[1] != "Object":
            node = [found[1], body[found.end():], []]
            if found[1] == "Figure":
                alternative = _ALTERNATIVE.search(node[1])
                node[2].append("[Figure not readable as text" + (f": {clean(alternative[1])}]" if alternative else "]"))
                report["figures"] += 1
            stack[-1][1][2].append(node)
            stack.append((depth, node))

    result: list[str] = []

    def add(value: str, prefix: str = "") -> None:
        value = clean(value)
        if value:
            # The document's own text must not become Markdown structure.
            result.append(prefix + ("\\" if not prefix and _MARKDOWN_STRUCTURE.match(value) else "") + value)

    def text(node: list) -> str:
        # Blocks inside a cell or an item are separate words, not one run of characters.
        return "".join(child if isinstance(child, str) else
                       f" {text(child)} " if child[0] in _BLOCKS else text(child) for child in node[2])

    def rows(node: list):
        for child in node[2]:
            if isinstance(child, list):
                if child[0] == "TR":
                    yield [cell for cell in child[2] if isinstance(cell, list) and cell[0] in ("TD", "TH")]
                else:
                    yield from rows(child)

    def emit(node: list) -> None:
        run: list[str] = []
        for child in node[2]:
            if isinstance(child, str) or child[0] not in _BLOCKS and not any(
                    isinstance(part, list) and part[0] in _BLOCKS for part in child[2]):
                run.append(child if isinstance(child, str) else text(child))
                continue
            add("".join(run))
            run.clear()
            name = child[0]
            if name in ("Title", "H") or re.fullmatch(r"H[1-6]", name):
                before = len(result)
                add(text(child), "#" * (int(name[1]) if name[1:].isdigit() else 1) + " ")
                report["headings"] += len(result) - before
            elif name == "LI":
                label = clean("".join(text(part) for part in child[2] if isinstance(part, list) and part[0] == "Lbl"))
                own, nested = [], []
                for part in child[2]:
                    for item in (part[2] if isinstance(part, list) and part[0] == "LBody" else [part]):
                        if isinstance(item, list) and item[0] == "L":
                            nested.append(item)
                        elif not isinstance(item, list) or item[0] != "Lbl":
                            own.append(item if isinstance(item, str) else f" {text(item)} ")
                add("".join(own), (label or "•") + " ")
                emit(["LI", "", nested])
            elif name == "Table":
                report["tables"] += 1
                for part in child[2]:
                    if isinstance(part, list) and part[0] == "Caption":
                        add(text(part))
                body = list(rows(child))
                # Column headers fill the first row. A header cell beside a value names its own row instead.
                # An empty last cell may be a missing value, so such a row is a header only when the PDF says so.
                headed = bool(body and body[0]) and all(
                    cell[0] == "TH" or not clean(text(cell)) for cell in body[0]) and any(
                    cell[0] == "TH" and "/Scope /Row" not in cell[1] for cell in body[0]) and (
                    body[0][-1][0] == "TH" or any("/Scope /Column" in cell[1] for cell in body[0]))
                header, labels = None, []
                written, previous, spans = 0, None, {}
                for row in body:
                    values, wide, filled, queue = [], [], set(), list(row)
                    while queue or len(values) in spans:
                        column = len(values)
                        if column in spans:
                            # A cell that spans rows also applies here, as the PDF states.
                            value, left = spans.pop(column)
                            if left > 1:
                                spans[column] = (value, left - 1)
                            values.append(value)
                            wide.append(value)
                            if value:
                                filled.add(column)
                            continue
                        cell = queue.pop(0)
                        value, stated = clean(text(cell)), {key: int(count) for key, count in _SPAN.findall(cell[1])}
                        covered = [value, *[""] * (min(stated.get("ColSpan", 1), 256) - 1)]
                        if stated.get("RowSpan", 1) > 1:
                            # Hold every covered column, so the next rows keep their cells under the right header.
                            spans.update({column + index: (part, stated["RowSpan"] - 1)
                                          for index, part in enumerate(covered)})
                        values += covered
                        wide += [value] * len(covered)
                    if headed and header is None:
                        # A wide header names each column below it.
                        header, labels = values, wide
                        continue
                    if not any(values) or values == header:
                        continue
                    first = re.sub(r"\s+", "", next(value for value in values if value))[:20]
                    # A row that starts with its own header cell is a new row, even after a page break.
                    keyed = bool(row) and row[0][0] == "TH" and bool(clean(text(row[0])))
                    # Word splits a row at a page break. Join only text that ends one page and starts the next.
                    if previous is not None and not keyed and first[0].islower() and len(values) == len(previous[0]) and any(
                            first in after[:_PAGE_EDGE] and any(
                                re.sub(r"\s+", "", value)[-20:] in before[-_PAGE_EDGE:] for value in previous[0] if value)
                            for before, after in zip(edges, edges[1:])):
                        values, filled = [clean(f"{old} {new}") for old, new in zip(previous[0], values)], previous[1]
                        report["joined_rows"] += 1
                        result.pop()
                    else:
                        if previous is not None and not values[0] and previous[0][0]:
                            # Without stated spans, a merged first cell is empty in the rows below it.
                            values[0] = previous[0][0]
                            filled.add(0)
                        written += 1
                        report["filled_cells"] += len(filled)
                    previous = values, filled
                    named = [*labels, *[""] * (len(values) - len(labels))]
                    add(" | ".join(f"{label}: {value}".strip() if label else value for label, value in zip(
                        named, (f"{value} [row above]" if index in filled else value for index, value in enumerate(values)))))
                report["rows"] += written
                if not written:
                    report["empty_tables"] += 1
                    result.append(f"[Table is empty in the original: {' | '.join(filter(None, header or []))}]")
            else:
                emit(child)
        add("".join(run))

    emit(root)
    body = "\n\n".join(result) + "\n"
    if not any(clean(block) for block in result):
        raise ValueError("The PDF structure contains no text")
    encoded = body.encode("utf-8")
    if len(encoded) > MAX_SOURCE_BYTES:
        raise ValueError("The converted document exceeds the 2 MiB source limit")
    # Page headers and numbers are not part of the structure, so they can appear in this list.
    known = set(re.findall(r"\w+", body.lower()))
    missing = [word for word in dict.fromkeys(
        re.findall(r"\w+", unicodedata.normalize("NFC", " ".join(pages)).lower())) if word not in known]
    with target.open("xb") as output:
        output.write(encoded)
    return {"source_sha256": hashlib.sha256(data).hexdigest(), "poppler": version[1] if version else "unknown",
            "pages": int(facts["Pages"]) if facts.get("Pages", "").isdigit() else None, **report,
            "missing_word_count": len(missing), "missing_words": missing[:20]}
