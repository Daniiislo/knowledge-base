"""Compare working files with the checked-out Git revision. This module needs no parser package."""

import hashlib
import os
from pathlib import Path
import subprocess


def checked_out(root: Path) -> tuple[str | None, dict[str, str] | None]:
    """Return the checked-out revision and its file hashes, or None for what cannot be established."""
    # Read object names only. `git status` and `git diff` could run a repository-configured filter.
    git = ["git", "-C", str(root)]
    # Older Git versions ignore this variable, so the partial-clone branch below must not need any object.
    safe = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    # Looking up an object that a partial clone lacks starts a fetch, which can run a configured command.
    partial = subprocess.run([*git, "config", "--name-only", "--get-regexp",
                              r"^(extensions\.partialclone|remote\..*\.(promisor|partialclonefilter))$"],
                             capture_output=True, env=safe)
    # Resolving the reference itself reads no object. Peeling it to a commit could already fetch one.
    lazy = partial.returncode != 1
    head = subprocess.run([*git, "rev-parse", "--verify", "--quiet", "HEAD" if lazy else "HEAD^{commit}"],
                          capture_output=True, env=safe)
    if head.returncode:
        return None, None
    revision = head.stdout.decode("ascii").strip()
    if lazy:
        # Comparing files needs the tree, which this clone may lack, so the working-tree state stays unknown.
        return revision, None
    blobs = {}
    for entry in subprocess.check_output([*git, "ls-tree", "-r", "-z", revision], env=safe).split(b"\0"):
        if entry:
            metadata, raw = entry.split(b"\t", 1)
            blobs[raw.decode("utf-8", errors="surrogateescape")] = metadata.split()[2].decode("ascii")
    return revision, blobs


def matches_blob(data: bytes, blob: str) -> bool:
    # A checkout may differ from the stored blob only by its line endings.
    algorithm = "sha1" if len(blob) == 40 else "sha256"
    return any(hashlib.new(algorithm, b"blob %d\0" % len(body) + body).hexdigest() == blob
               for body in (data, data.replace(b"\r\n", b"\n")))
