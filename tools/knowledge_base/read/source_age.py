"""Tell how many project files behind the published pages changed since they were read."""

import hashlib
from pathlib import Path
import re

from tools.knowledge_base.contracts import SCHEMA
from tools.knowledge_base.publish.snapshots import linked_snapshots, load_snapshot, location_digest, unlinked
from tools.knowledge_base.sources.catalog import MAX_SOURCE_BYTES, is_link
from tools.source_map.pipeline.inventory import list_tracked_paths


# The build labels a file of the project with a Git revision, and a document kept elsewhere with its content.
_IN_PROJECT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{12} with local content [0-9a-f]{12}")


def _hashes(path: Path) -> set[str]:
    data = path.read_bytes()
    lines = data.replace(b"\r\n", b"\n")
    # Git may give a colleague the same file with other line endings.
    return {hashlib.sha256(body).hexdigest() for body in (data, lines, lines.replace(b"\n", b"\r\n"))}


def changed_sources(kb_root: Path, repo: Path | None) -> dict:
    """Compare content hashes only. The pages do not name private paths, so neither does the result."""
    root = unlinked(kb_root)
    snapshots = [load_snapshot(root, name) for name in linked_snapshots(root / "index.md")]
    result = {"schema": SCHEMA, "reviewed_at": max((row["manifest"]["reviewed_at"] for row in snapshots), default=None)}
    if repo is None or not (repo / ".git").exists():
        return {**result, "status": "project_not_available"}
    places: dict[str, set[str]] = {}
    for name in list_tracked_paths(repo):
        path = repo / name
        usable = not is_link(path) and path.is_file() and path.stat().st_size <= MAX_SOURCE_BYTES
        if usable or path.exists():
            places[location_digest(name)] = _hashes(path) if usable else set()
    everywhere = set().union(*places.values())
    files, changed, elsewhere, areas = set(), set(), set(), {}
    for snapshot in snapshots:
        manifest, outdated = snapshot["manifest"], set()
        for name, source in manifest["provenance"]["sources"].items():
            digest, place = source["sha256"], source.get("location")
            # A copy elsewhere does not make an edited file current. Without its place, for example after a move or in
            # a page that keeps the names of its files hidden, any file with the same content counts.
            present = places.get(place, everywhere)
            if (place is None and digest not in present and source["kind"] == "document"
                    and not _IN_PROJECT.fullmatch(source["version"])):
                elsewhere.add(digest)
                continue
            files.add(place or digest)
            if digest not in present:
                changed.add(place or digest)
                outdated.add(name)
        if outdated:
            # An area can list a changed file that none of its rules cites.
            areas[manifest["capability_id"]] = [claim["id"] for claim in snapshot["content"]["claims"]
                                                if outdated & set(claim["evidence"])]
    return {**result, "status": "changed" if changed else "unchanged", "files": len(files), "changed_files": len(changed),
            "areas": areas, "not_checked": len(elsewhere)}
