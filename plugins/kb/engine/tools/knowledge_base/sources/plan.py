"""Account for every file of an approved repository scope before any capability is built."""

from collections import defaultdict
import os
from pathlib import Path
import re

from tools.knowledge_base.contracts import SCHEMA, canonical_digest, validate
from tools.knowledge_base.sources.catalog import DOCUMENT_SUFFIXES, MAX_SOURCE_BYTES, approved_root, is_link
from tools.knowledge_base.layout import KB_FOLDER
from tools.source_map.pipeline.inventory import list_source_paths, list_tracked_paths


# Tested capabilities had up to 105 code files and about 1 MB of sources. Larger ones are better split.
_LARGE_FILES, _LARGE_BYTES = 100, 1_000_000
_CONFIGURATION = frozenset({".json", ".yml", ".yaml", ".xml", ".config", ".ini", ".toml", ".env", ".props", ".targets",
                            ".csproj", ".properties", ".resx"})
# The word must stand apart, by a separator or a capital letter. GetLatest, Contest and Inspect are ordinary names.
_TEST = re.compile(r"(?:^|[._-])(?:(?:[Uu]nit)?[Tt]ests?|[Ss]pecs?)$|[A-Za-z0-9](?:Tests?|Specs?)$"
                   r"|^(?:[Tt]ests?|[Ss]pecs?)[._-]")
# Files that can hold behavior. Styles, images, and markup without code are not worth a question to the owner.
_PROGRAM = frozenset({".c", ".cc", ".cpp", ".cs", ".cshtml", ".dart", ".fs", ".go", ".h", ".java", ".js", ".jsx", ".kt",
                      ".mjs", ".php", ".ps1", ".py", ".razor", ".rb", ".rs", ".scala", ".sh", ".sql", ".svelte", ".swift",
                      ".ts", ".tsx", ".vb", ".vue"})
# Shorter names, such as `app`, appear everywhere and would report almost every file.
_SHORTEST_NAME = 4


def source_kind(path: str) -> str:
    parts = path.split("/")
    if any(map(_TEST.search, (*parts[:-1], Path(parts[-1]).stem))):
        return "test"
    return "configuration" if Path(path).suffix.lower() in _CONFIGURATION else "code"


def _excluded_code_in_use(root: Path, excluded: set[str], kept: set[str]) -> list[dict]:
    """List excluded program files whose name appears in files that a capability uses.

    A rule may then depend on code that no later step may open. The name of a file is only a hint, so the owner decides.
    """
    names = defaultdict(list)
    for path in sorted(excluded):
        name = path.rpartition("/")[2].split(".")[0]
        if Path(path).suffix.lower() in _PROGRAM and source_kind(path) == "code" and len(name) >= _SHORTEST_NAME:
            names[name].append(path)
    users = defaultdict(set)
    for path in sorted(kept):
        location = root / path
        # Excluded files stay closed: only files that the plan keeps are read here.
        if is_link(location) or not location.is_file() or location.stat().st_size > MAX_SOURCE_BYTES:
            continue
        words = set(re.findall(r"\w+", location.read_text(encoding="utf-8", errors="ignore")))
        for name in words & names.keys():
            users[name].add(path)
    rows = [{"path": path, "used_by": len(users[name]), "examples": sorted(users[name])[:3]}
            for name, paths in names.items() if users[name] for path in paths]
    return sorted(rows, key=lambda row: (-row["used_by"], row["path"]))


def _matcher(patterns: list[str]):
    """Match a file, everything below a folder, `*` inside one folder name, and `**/` for any folder depth."""
    parts = []
    for pattern in patterns:
        body = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*", "[^/]*")
        parts.append(f"{body}(?:/.*)?")
    expression = re.compile("|".join(parts) or r"(?!)", re.DOTALL)
    return lambda path: expression.fullmatch(path) is not None


def _documents(root: Path, code_root: Path, exclude: list[str]) -> set[str]:
    """List approved documents. Inside the repository, only tracked files outside the exclusions count."""
    paths = set()
    if root.is_relative_to(code_root) or code_root.is_relative_to(root):
        tracked = (code_root / path for path in list_tracked_paths(code_root, exclude=tuple(exclude)))
        paths = {path.relative_to(root).as_posix() for path in tracked if path.is_relative_to(root)}
    if not root.is_relative_to(code_root):
        for folder, folders, names in os.walk(root):
            # The document folder can lie around the repository, whose files were just listed by their own rules.
            folders[:] = [name for name in folders if Path(folder, name) != code_root]
            paths |= {Path(folder, name).relative_to(root).as_posix() for name in names if not is_link(Path(folder, name))}
    return {path for path in paths if Path(path).suffix.lower() in DOCUMENT_SUFFIXES}


def _by_folder(paths: set[str]) -> dict[str, list[str]]:
    """Name each folder once, because the list of a whole repository is long."""
    folders = defaultdict(list)
    for path in sorted(paths):
        folder, _, name = path.rpartition("/")
        folders[folder or "."].append(name)
    return dict(folders)


def _refuse_private_paths(plan: dict, paths: set[str]) -> None:
    """Readers see summaries and vocabulary, so these must not name a location in the repository."""
    published = "\n".join(value for entry in plan["capabilities"] for value in (entry["summary"], *entry["vocabulary"]))
    roots = [root for root in (plan["code_root"], plan["document_root"]) if root]
    private = {*roots, *(root.replace("\\", "/") for root in roots), *(path for path in paths if "/" in path)}
    if any(path.casefold() in published.casefold() for path in private):
        raise ValueError("A published summary or vocabulary entry contains a private path")


def check_plan(plan: dict) -> dict:
    """Report which files each capability owns and which files nobody has considered yet."""
    validate(plan, "repository_plan")
    code_root = approved_root(plan["code_root"])
    roots = {"files": code_root}
    scope = {"files": set(list_source_paths(code_root, allow=tuple(plan["allow"]), exclude=tuple(plan["exclude"]))),
             "documents": set()}
    if plan["document_root"] is not None:
        roots["documents"] = approved_root(plan["document_root"])
        scope["documents"] = _documents(roots["documents"], code_root, plan["exclude"])
        # A document in the repository is evidence once, as a document.
        scope["files"] -= {location.relative_to(code_root).as_posix() for path in scope["documents"]
                           if (location := roots["documents"] / path).is_relative_to(code_root)}
        # The knowledge base must not become evidence for itself.
        scope["documents"] = {path for path in scope["documents"]
                              if not (roots["documents"] / path).is_relative_to(code_root / KB_FOLDER)}
    # Git still names a file that was deleted but not committed. For the knowledge base it is gone.
    scope = {kind: {path for path in paths if os.path.lexists(roots[kind] / path)} for kind, paths in scope.items()}
    scope["files"] = {path for path in scope["files"] if not path.startswith(f"{KB_FOLDER}/")}
    _refuse_private_paths(plan, scope["files"] | scope["documents"])

    unmatched, unreadable = [], set()

    def matched(owner: str, entry: dict, kind: str) -> set[str]:
        for pattern in entry[kind]:
            if not any(map(_matcher([pattern]), scope[kind])):
                unmatched.append({"owner": owner, "path": pattern})
        return set(filter(_matcher(entry[kind]), scope[kind]))

    assigned = [{kind: matched(entry["id"], entry, kind) for kind in scope} for entry in plan["capabilities"]]
    dropped = [{kind: matched("excluded", entry, kind) for kind in scope} for entry in plan["excluded"]]
    # An exclusion always wins, so generated code inside an assigned folder needs no exception list.
    excluded = {kind: set().union(*(row[kind] for row in dropped)) for kind in scope}
    wanted = {kind: set().union(*(row[kind] for row in assigned)) for kind in scope}

    capabilities, owners = [], defaultdict(int)
    for entry, row in zip(plan["capabilities"], assigned, strict=True):
        size = 0
        for kind in scope:
            for path in row[kind] - excluded[kind]:
                owners[kind, path] += 1
                location = roots[kind] / path
                bytes_on_disk = location.stat().st_size if location.is_file() else None
                if bytes_on_disk is None or bytes_on_disk > MAX_SOURCE_BYTES:
                    unreadable.add(path)
                size += bytes_on_disk or 0
        owned = {kind: row[kind] - excluded[kind] for kind in scope}
        files, documents = len(owned["files"]), len(owned["documents"])
        notes = (["no_sources"] if not files + documents else
                 ["large"] if files > _LARGE_FILES or size > _LARGE_BYTES else [])
        capabilities.append({"id": entry["id"], "files": files, "documents": documents, "bytes": size, "notes": notes,
                             # The build registers exactly these sources, and a reviewer can see a too wide pattern.
                             "sources": {kind: _by_folder(paths) for kind, paths in owned.items()}})

    unassigned = {kind: scope[kind] - wanted[kind] - excluded[kind] for kind in scope}
    ready = (bool(capabilities) and not any(unassigned.values()) and not unmatched and not unreadable
             and all("no_sources" not in entry["notes"] for entry in capabilities))
    return {
        "schema": SCHEMA, "status": "ready" if ready else "incomplete", "plan_digest": canonical_digest(plan),
        "scope_digest": canonical_digest({kind: sorted(paths) for kind, paths in scope.items()}),
        "totals": {"files": len(scope["files"]), "documents": len(scope["documents"]),
                   "excluded": sum(map(len, excluded.values())), "shared": sum(n > 1 for n in owners.values()),
                   "unassigned": sum(map(len, unassigned.values()))},
        "capabilities": capabilities,
        "excluded": [{"reason": entry["reason"], "files": len(row["files"]), "documents": len(row["documents"]),
                      "also_assigned": {kind: _by_folder(row[kind] & wanted[kind]) for kind in scope}}
                     for entry, row in zip(plan["excluded"], dropped, strict=True)],
        "excluded_code_in_use": _excluded_code_in_use(
            code_root, excluded["files"], (wanted["files"] - excluded["files"])),
        "unassigned": {kind: _by_folder(paths) for kind, paths in unassigned.items()},
        "unmatched": unmatched, "unreadable": sorted(unreadable)}


def public_plan(plan: dict) -> dict:
    """Keep only what readers may see."""
    return validate({"schema": SCHEMA, "capabilities": [{"id": entry["id"], "summary": entry["summary"]}
                                                        for entry in plan["capabilities"]]}, "capability_plan")
