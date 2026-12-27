"""Keep everything about one repository's knowledge base in one folder, `docs/kb`.

Shared files are meant for Git. The work folder holds absolute paths and copies of private documents, so Git ignores it.
"""

from pathlib import Path


KB_FOLDER = "docs/kb"
WORK = "work"
SOURCE_MAP = "source-map.json"
# Two pages for people: one shows whether the rules are right, the other how the code is connected.
REVIEW_PAGE = "review.html"
CODE_MAP = "code-map.html"
_IGNORE_RULE = f"/{WORK}/"
# Projects often ignore names such as coverage*.json. Without the first rule, colleagues would get damaged snapshots.
_IGNORE_FILE = f"""# Share the knowledge base, even when the project ignores such file names elsewhere.
!/**
# Drafts and reviews hold paths of this computer and copies of private documents.
{_IGNORE_RULE}
"""
# Pages are checked byte for byte. Git for Windows would otherwise change their line endings at checkout.
_BYTES_RULE = "* -text"
_ATTRIBUTES_FILE = f"""# Reviewed pages are checked byte for byte, so Git must not change their line endings.
{_BYTES_RULE}
# Generated files are too large to review as text.
{REVIEW_PAGE} -diff
{CODE_MAP} -diff
{SOURCE_MAP} -diff
"""


def prepare_folder(repo: Path) -> dict:
    """Create the folder and its ignore rule. Existing files are kept, so the command can run again."""
    root = repo.resolve(strict=True)
    if not (root / ".git").exists():
        raise ValueError("Name the root folder of a Git repository")
    folder = root
    for part in (*KB_FOLDER.split("/"), WORK):
        folder = folder / part
        folder.mkdir(exist_ok=True)
        # A link would place private files somewhere that nobody approved.
        if folder.resolve() != folder:
            raise ValueError("The knowledge base folder must not be a link")
    kb = folder.parent
    ignore = kb / ".gitignore"
    if not ignore.exists():
        ignore.write_text(_IGNORE_FILE, encoding="utf-8", newline="\n")
    elif not is_ignored_work(folder):
        raise ValueError(f"{KB_FOLDER}/.gitignore must end with the rule {_IGNORE_RULE}; add that line first")
    attributes = kb / ".gitattributes"
    if not attributes.exists():
        attributes.write_text(_ATTRIBUTES_FILE, encoding="utf-8", newline="\n")
    elif _BYTES_RULE not in attributes.read_text(encoding="utf-8").splitlines():
        raise ValueError(f"{KB_FOLDER}/.gitattributes needs the rule {_BYTES_RULE}; add that line first")
    return {"status": "ready", "kb_root": str(kb), "work": str(folder), "source_map": str(kb / SOURCE_MAP),
            "review_page": str(kb / REVIEW_PAGE)}


def is_ignored_work(folder: Path) -> bool:
    """Tell whether a resolved folder is inside the work folder of a knowledge base, and Git ignores it."""
    for work in (folder, *folder.parents):
        kb = work.parent
        if work.name != WORK or not kb.as_posix().endswith(f"/{KB_FOLDER}"):
            continue
        ignore = kb / ".gitignore"
        if not (kb.parent.parent / ".git").exists() or not ignore.is_file() or ignore.resolve() != ignore:
            return False
        rules = [line.strip() for line in ignore.read_text(encoding="utf-8").splitlines()]
        # The last matching rule decides, so nothing after this one can include the folder again.
        return next((rule for rule in reversed(rules) if rule and not rule.startswith("#")), None) == _IGNORE_RULE
    return False
