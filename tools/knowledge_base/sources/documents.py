"""Find the documents of a project and tell which files a build can read, before anyone approves a plan."""

from collections import Counter
import os
from pathlib import Path
import subprocess

from tools.knowledge_base.layout import KB_FOLDER
from tools.knowledge_base.sources.catalog import DOCUMENT_SUFFIXES, approved_root, is_link
from tools.knowledge_base.sources.ingest import hash_text
from tools.knowledge_base.sources.pdf import convert_pdf
from tools.source_map.pipeline.inventory import list_tracked_paths


# Formats that usually hold a document but that no reader understands. Any other file is only counted.
_UNREADABLE = frozenset({".adoc", ".csv", ".doc", ".docx", ".htm", ".html", ".odt", ".ppt", ".pptx", ".rst", ".rtf",
                         ".xls", ".xlsx"})
_LISTED = DOCUMENT_SUFFIXES | _UNREADABLE | {".pdf"}
_MOST_FOLDERS = 20


def _git_names(code_root: Path, *options: str) -> set[str]:
    listed = subprocess.check_output(["git", "-C", str(code_root), "ls-files", "-z", *options])
    return {name for name in listed.decode("utf-8", "surrogateescape").split("\0") if name}


def _is_document(path: str) -> bool:
    return Path(path).suffix.lower() in _LISTED and not path.startswith(f"{KB_FOLDER}/")


def find_folders(code_root: Path) -> list[dict]:
    """Count the documents below each folder of the project, two levels deep, so that a user can choose one."""
    root = approved_root(str(code_root))
    folders: dict[str, Counter] = {}
    for path in filter(_is_document, _git_names(root, "--cached", "--others", "--exclude-standard")):
        kind = "readable" if Path(path).suffix.lower() in DOCUMENT_SUFFIXES else "other_formats"
        parts = path.split("/")[:-1]
        for depth in range(min(len(parts), 2) + 1):
            folders.setdefault("/".join(parts[:depth]) or ".", Counter())[kind] += 1
    # A folder whose documents all sit in one folder below it is the same choice, so only the deeper one is offered.
    rows = [{"folder": name, "readable": count["readable"], "other_formats": count["other_formats"]}
            for name, count in folders.items() if not any(
                count == inner and other != name and (name == "." or other.startswith(f"{name}/"))
                for other, inner in folders.items())]
    return sorted(rows, key=lambda row: (-row["readable"] - row["other_formats"], row["folder"]))[:_MOST_FOLDERS]


def check_folder(code_root: Path, folder: Path, poppler: Path | None = None) -> dict:
    """Sort every file of the chosen folder into what a build reads and what it does not, with a reason.

    With a Poppler folder, each PDF without a Markdown version gets one beside it. No other file is written.
    """
    code, root = approved_root(str(code_root)), approved_root(str(folder))
    if root.is_relative_to(code / KB_FOLDER):
        raise ValueError(f"{KB_FOLDER} holds the finished knowledge base and cannot be its source")
    inside = root.is_relative_to(code)
    tracked = {code / path for path in list_tracked_paths(code)}
    files = []
    for parent, folders, names in os.walk(root):
        folders[:] = [name for name in folders if name != ".git" and not is_link(Path(parent, name))
                      and Path(parent, name) != code / KB_FOLDER]
        files += [Path(parent, name) for name in names if not is_link(Path(parent, name))]

    readable, converted, unread, not_in_git, seen, others = [], [], [], [], {}, 0

    def skip(path: Path, reason: str, action: str) -> None:
        unread.append({"path": path.relative_to(root).as_posix(), "reason": reason, "action": action})

    def read(path: Path) -> None:
        name = path.relative_to(root).as_posix()
        # The build applies the same rule: inside the project, Git decides which files belong to it.
        if path.is_relative_to(code) and path not in tracked:
            not_in_git.append(name)
            return
        try:
            digest = hash_text(path)
        except ValueError as error:
            skip(path, str(error), "Save it as UTF-8 text below 2 MiB, or split it.")
            return
        if digest in seen:
            skip(path, f"Same content as {seen[digest]}", "Nothing to do; the other file is read.")
            return
        seen[digest] = name
        readable.append(name)

    for path in sorted(files):
        suffix = path.suffix.lower()
        if suffix in DOCUMENT_SUFFIXES:
            read(path)
        elif suffix in _UNREADABLE:
            skip(path, f"{suffix[1:]} files are not supported", "Export it as Markdown, or as a PDF with structure tags.")
        elif suffix != ".pdf":
            others += 1
        elif not (target := path.with_suffix(".md")).exists():
            if poppler is None:
                skip(path, "A PDF must be converted first", "Name the folder of an installed Poppler, or add a Markdown version.")
                continue
            try:
                report = convert_pdf(path, poppler, target)
            except ValueError as error:
                skip(path, str(error), "Export it again from the original, or add a Markdown version.")
                continue
            converted.append({"path": target.relative_to(root).as_posix(), **{key: report[key] for key in (
                "figures", "filled_cells", "joined_rows", "empty_tables", "missing_word_count")}})
            read(target)
    return {"folder": str(root), "shared_with_project": inside, "readable": readable, "converted": converted,
            "unread": unread, "not_in_git": not_in_git, "other_files": others}
