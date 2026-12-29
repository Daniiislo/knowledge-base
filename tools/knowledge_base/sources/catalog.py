"""Read only the sources named in an approved catalog."""

import hashlib
from pathlib import Path

from tools.knowledge_base.contracts import read_json, validate
from tools.knowledge_base.layout import KB_FOLDER, WORK, is_ignored_work
from tools.source_map.pipeline.inventory import list_source_paths


MAX_SOURCE_BYTES = 2 * 1024 * 1024
_TOOL_ROOT = Path(__file__).resolve().parents[3]
DOCUMENT_SUFFIXES = frozenset({".md", ".txt"})


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def approved_root(raw: str) -> Path:
    """Accept an existing local folder that is not reached through a link."""
    root = Path(raw)
    if not root.is_absolute() or raw.startswith(("\\\\", "//")) or ".." in root.parts:
        raise ValueError("Approved roots must be absolute local folders")
    if any(is_link(part) for part in (root, *root.parents)) or not root.is_dir():
        raise ValueError("Approved roots must be existing folders without links")
    return root.resolve(strict=True)


def contained_file(root: Path, relative: str) -> Path:
    """Check each component before opening, so a link cannot redirect the read."""
    path = root
    for part in relative.split("/"):
        path = path / part
        if is_link(path):
            raise ValueError("An approved source path contains a link")
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise ValueError("An approved source is missing or inaccessible") from error
    if resolved != path or not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError("An approved source is not a regular file inside its root")
    return resolved


def private_output(path: Path, catalog: dict) -> Path:
    """Keep catalogs and extracts, which hold paths and source text, out of the inputs and this tool."""
    folder = path.parent.resolve(strict=True)
    inputs = [approved_root(root) for root in catalog["roots"].values()]
    if folder.is_relative_to(_TOOL_ROOT) or (
            any(folder.is_relative_to(root) for root in inputs) and not is_ignored_work(folder)):
        raise ValueError(f"Write private records to {KB_FOLDER}/{WORK} of the repository after `prepare-folder`, "
                         "or to a folder outside the approved roots and this tool")
    return path


def _excluded(catalog: dict, roots: dict[str, Path], source: dict) -> bool:
    """A document root may overlap the code root, where the exclusion list still applies."""
    path, code = roots[source["root_id"]] / source["relative_path"], roots[catalog["code_root"]]
    if not path.is_relative_to(code):
        return False
    relative = path.relative_to(code).as_posix().casefold()
    return any(relative == scope or relative.startswith(scope + "/") for scope in map(str.casefold, catalog["exclude"]))


def check_scope(catalog: dict) -> dict:
    """Confirm that every registered path is inside the approved scope. No source bytes are read here."""
    roots = {name: approved_root(raw) for name, raw in catalog["roots"].items()}
    code = [source for source in catalog["sources"] if source["kind"] != "document"]
    for source in catalog["sources"]:
        if source["kind"] == "document" and Path(source["relative_path"]).suffix.lower() not in DOCUMENT_SUFFIXES:
            raise ValueError("Documents must be explicit .md or .txt files")
        if _excluded(catalog, roots, source):
            raise ValueError("A registered source is inside an excluded path")
    if code:
        # Reuse the source-map inventory so both tools agree on what Git scope means.
        tracked = set(list_source_paths(roots[catalog["code_root"]], allow=tuple(catalog["allow"]),
                                        exclude=tuple(catalog["exclude"])))
        if any(source["relative_path"] not in tracked for source in code):
            raise ValueError("Code sources must be Git-tracked files inside the approved scope")
    return catalog


def load_catalog(manifest_path: Path) -> dict:
    return check_scope(validate(read_json(manifest_path), "catalog"))


def source_entry(catalog: dict, source_id: str) -> dict:
    for source in catalog["sources"]:
        if source["id"] == source_id:
            return source
    raise ValueError("The source ID is not registered in the approved catalog")


def read_bounded(path: Path) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("An approved source exceeds the 2 MiB limit")
    return data


def decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("An approved source is not valid UTF-8") from error


def read_source(catalog: dict, source_id: str) -> dict:
    """Return private evidence whose bytes match the catalog before and after the read."""
    source = source_entry(catalog, source_id)
    path = contained_file(approved_root(catalog["roots"][source["root_id"]]), source["relative_path"])
    data = read_bounded(path)
    actual = hashlib.sha256(data).hexdigest()
    if actual != source["sha256"] or hashlib.sha256(read_bounded(path)).hexdigest() != actual:
        raise ValueError("An approved source changed since the catalog was recorded")
    return {"id": source["id"], "kind": source["kind"], "sha256": actual, "version": source["version"],
            "format": Path(source["relative_path"]).suffix.lower(), "text": decode_text(data)}
