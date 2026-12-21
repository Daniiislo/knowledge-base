from pathlib import Path
import subprocess


def _relative_path(path: str) -> bool:
    """Accept explicit Git-style paths relative to the repository root."""
    return not any(c in path for c in ("\\", ":", "\0")) and all(
        part not in ("", ".", "..") for part in path.split("/")
    )


def _matches(path: str, scopes: tuple[str, ...]) -> bool:
    return any(path == scope or path.startswith(scope + "/") for scope in scopes)


def list_source_paths(
    repo_root: Path, *, allow: tuple[str, ...], exclude: tuple[str, ...] = ()
) -> list[str]:
    """List approved regular-file paths from the Git index without reading source."""
    # Require an explicit scan scope before asking Git for files.
    if not allow or not all(_relative_path(item) for item in (*allow, *exclude)):
        raise ValueError("Use explicit, repository-relative paths for the scan scope")

    # Use the Git root as the base for every scope and output path.
    git = ["git", "-C", str(repo_root)]
    top_level = subprocess.check_output([*git, "rev-parse", "--show-toplevel"])
    if Path(top_level.rstrip(b"\r\n").decode("utf-8")).resolve() != repo_root.resolve():
        raise ValueError("Scan must start at the repository root")

    return sorted(path for path in _tracked(git) if _matches(path, allow) and not _matches(path, exclude))


def list_project_metadata(repo_root: Path) -> list[str]:
    """Read tracked metadata names only; consumers select files relevant to the approved scope."""
    return sorted(path for path in _tracked(["git", "-C", str(repo_root)])
                  if path.lower().endswith((".csproj", ".props", ".targets")))


def _tracked(git: list[str]):
    # NUL separators preserve spaces. Never return symlinks or unmerged entries.
    entries = subprocess.check_output([*git, "ls-files", "--cached", "--stage", "-z"])
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, _, stage = metadata.split()
        # Ignore symlinks, submodules, and unresolved merge entries.
        if mode not in (b"100644", b"100755") or stage != b"0":
            continue

        path = raw_path.decode("utf-8", errors="surrogateescape")
        if _relative_path(path):
            yield path
