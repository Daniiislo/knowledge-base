"""Identify tools and records by content. A reader without the parser packages can import this module."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path


def json_digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


@lru_cache
def package_digest(package: Path) -> str:
    """Identify a tool by its shipped code. Line endings must not change the identity."""
    files = sorted(path for path in package.rglob("*")
                   if path.suffix in {".py", ".cjs"} and "__pycache__" not in path.parts)
    return json_digest({path.relative_to(package).as_posix():
                        hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for path in files})
