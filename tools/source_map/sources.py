"""Find the repositories that a map describes, and read a file only when it is still the mapped one."""

import hashlib
from pathlib import Path


def open_repositories(graph: dict, repos: list[str]) -> tuple[list[str], dict[str, Path]]:
    """Return the names inside a joined map and the folder of each given repository. One repository has no name."""
    joined = list((graph.get("provenance") or {}).get("repositories", ()))
    roots = {}
    for entry in repos:
        name, separator, folder = entry.partition("=")
        if not joined:
            # One repository needs no name. A name before the folder is ignored, unless the folder itself has a "=".
            name, separator, folder = "", "=", folder if folder and not Path(entry).exists() else entry
        if not separator or joined and name not in joined:
            raise ValueError(f"A joined graph needs --repo NAME=FOLDER with one of these names: {', '.join(joined)}")
        if name in roots:
            raise ValueError(f"The repository {name} is named twice" if joined else "This graph describes one repository")
        roots[name] = Path(folder).resolve(strict=True)
    return joined, roots


def read_mapped(graph: dict, joined: list[str], roots: dict[str, Path], path: str) -> bytes | None:
    """Return the bytes of a mapped file. Positions belong to the mapped bytes, so a file that differs gives None."""
    # A joined map starts each path with the name of its repository.
    name, _, relative = path.partition("/") if joined else ("", "", path)
    root = roots.get(name)
    try:
        if root is None or not (root / relative).is_relative_to(root) \
                or (root / relative).resolve(strict=True) != root / relative or not (root / relative).is_file():
            return None
        data = (root / relative).read_bytes()
    except OSError:
        return None
    recorded = (graph.get("provenance") or {}).get("sources", {})
    return data if hashlib.sha256(data).hexdigest() == recorded.get(path) else None
