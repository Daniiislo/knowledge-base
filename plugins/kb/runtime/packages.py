"""Stage manifest-pinned runtime files without executing package contents.

Only the setup orchestrator authorizes install_package. This module is not an
approval API, and it never consults a project's configuration or credentials.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPException
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
from tempfile import TemporaryDirectory
from time import monotonic
from typing import BinaryIO
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo
from zlib import error as ZlibError

_MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
_MAX_EXPANDED_BYTES = 256 * 1024 * 1024
_MAX_ENTRIES = 4096
_MAX_CENTRAL_BYTES = 8 * 1024 * 1024
_EOCD = struct.Struct("<4s4H2IH")
_BLOCK_BYTES = 64 * 1024
_DOWNLOAD_SECONDS = 120
_RELEASE_PREFIX = "/Daniiislo/knowledge-base/releases/download/"
_ASSET_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
_HASH = re.compile(r"[0-9a-f]{64}")
_DEVICES = re.compile(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", re.I)
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class PackageError(ValueError):
    """An absent, invalid or unverifiable runtime package; never includes URLs."""


@dataclass(frozen=True)
class Package:
    id: str
    version: str
    source: str
    sha256: str
    size: int
    files: dict[str, str]
    # What the packager verified about this artifact, for example "csharp_projects".
    capabilities: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Layout:
    files: dict[str, str]
    dirs: frozenset[str]


def _segment(value: str) -> bool:
    return (isinstance(value, str) and _SEGMENT.fullmatch(value) is not None
            and not value.endswith(".") and _DEVICES.fullmatch(value.partition(".")[0]) is None)


def _parts(path: str) -> tuple[str, ...]:
    if not isinstance(path, str) or len(path) > 220:
        raise PackageError("invalid package path")
    parts = tuple(path.split("/"))
    if not 1 <= len(parts) <= 16 or not all(_segment(part) for part in parts):
        raise PackageError("invalid package path")
    return parts


def _release_url(url: str, *, redirect: bool) -> bool:
    # Require exact authorities, never userinfo, custom ports, or ambient proxies.
    if not isinstance(url, str) or len(url) > 8192 or not url.isascii():
        return False
    if any(ord(ch) <= 32 or ord(ch) >= 127 for ch in url) or "\\" in url or "#" in url:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not url.startswith("https://") or not parsed.path.startswith("/"):
        return False
    if redirect and parsed.netloc in _ASSET_HOSTS:
        # Official assets use short-lived query signatures; keep them only in memory.
        return not parsed.path.startswith("//")
    if parsed.netloc != "github.com" or "?" in url or not parsed.path.startswith(_RELEASE_PREFIX):
        return False
    pieces = parsed.path[len(_RELEASE_PREFIX):].split("/")
    return len(pieces) == 2 and all(_segment(piece) for piece in pieces) and pieces[-1].endswith(".zip")


def _local_asset(source: str) -> str | None:
    if not isinstance(source, str):
        return None
    pieces = source.split("/")
    if len(pieces) == 2 and pieces[0] == "assets" and _segment(pieces[1]) and pieces[1].endswith(".zip"):
        return pieces[1]
    return None


def _layout(package: Package) -> _Layout:
    if not _segment(package.id) or not _segment(package.version):
        raise PackageError("invalid package identity")
    if not isinstance(package.sha256, str) or _HASH.fullmatch(package.sha256) is None:
        raise PackageError("invalid package digest")
    if type(package.size) is not int or not 0 < package.size <= _MAX_ARCHIVE_BYTES:
        raise PackageError("invalid package archive size")
    if _local_asset(package.source) is None and not _release_url(package.source, redirect=False):
        raise PackageError("unapproved package source")
    if not isinstance(package.files, dict) or not 0 < len(package.files) <= _MAX_ENTRIES:
        raise PackageError("invalid package file manifest")

    # Prefix claims reject case-folded aliases and file/directory conflicts.
    files = dict(package.files)
    dirs: set[str] = set()
    spellings: dict[str, str] = {}
    for name, digest in files.items():
        if not isinstance(digest, str) or _HASH.fullmatch(digest) is None:
            raise PackageError("invalid package file digest")
        pieces = _parts(name)
        prefix = []
        for idx, part in enumerate(pieces):
            prefix.append(part)
            path = "/".join(prefix)
            if spellings.setdefault(path.casefold(), path) != path:
                raise PackageError("ambiguous package paths")
            if idx < len(pieces) - 1:
                if path in files:
                    raise PackageError("package file and directory conflict")
                dirs.add(path)
    if len(files) + len(dirs) > _MAX_ENTRIES:
        raise PackageError("package tree has too many entries")
    return _Layout(files, frozenset(dirs))


def _reparse(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & _REPARSE)


def _is_directory(info: os.stat_result) -> bool:
    return stat.S_ISDIR(info.st_mode) and not _reparse(info)


def _is_file(info: os.stat_result) -> bool:
    # Hardlinks could allow mutation through a path outside the verified tree.
    return stat.S_ISREG(info.st_mode) and not _reparse(info) and info.st_nlink == 1


def _directory_chain(path: Path, *, create: bool) -> None:
    # Check each path component without following a link or Windows junction.
    path = Path(os.path.abspath(path))
    chain = (*reversed(path.parents), path)
    for directory in chain:
        try:
            info = directory.lstat()
        except FileNotFoundError:
            if not create:
                raise
            # Windows mode 0700 removes inherited restricted-token sandbox access.
            directory.mkdir(mode=0o777 if os.name == "nt" else 0o700, exist_ok=True)
            info = directory.lstat()
        if not _is_directory(info):
            raise PackageError("package path traverses an unsafe directory")


@contextmanager
def _staging_directory(parent: Path):
    """Keep atomic staging inside the approved cache and retain Windows host ACLs."""
    if os.name != "nt":
        with TemporaryDirectory(prefix=".stage-", dir=parent) as temporary:
            yield Path(temporary)
        return
    for _ in range(100):
        stage = parent / f".stage-{secrets.token_hex(12)}"
        try:
            # Exclusive creation: never adopt or remove a pre-existing directory.
            stage.mkdir()
        except FileExistsError:
            continue
        try:
            yield stage
        finally:
            shutil.rmtree(stage)
        return
    raise PackageError("cannot create package staging directory")


@contextmanager
def _read_regular(path: Path):
    before = path.lstat()
    if not _is_file(before):
        raise PackageError("package input is not an ordinary file")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as handle:
        after = os.fstat(handle.fileno())
        if not _is_file(after) or not os.path.samestat(before, after):
            raise PackageError("package input changed while opening")
        yield handle, after.st_size


def _digest_stream(handle: BinaryIO, limit: int, *, output: BinaryIO | None = None,
                   deadline: float | None = None, algorithm=sha256) -> tuple[int, str]:
    count = 0
    digest = algorithm()
    read = getattr(handle, "read1", handle.read) if deadline is not None else handle.read
    while True:
        if deadline is not None and monotonic() > deadline:
            raise PackageError("package download timed out")
        data = read(min(_BLOCK_BYTES, limit - count + 1))
        if not data:
            return count, digest.hexdigest()
        count += len(data)
        if count > limit:
            raise PackageError("package data exceeds its limit")
        digest.update(data)
        if output is not None:
            output.write(data)


def _verify_tree(path: Path, layout: _Layout) -> bool:
    _directory_chain(path, create=False)
    pending = [(path, "")]
    seen_files: set[str] = set()
    seen_dirs: set[str] = set()
    count = 0
    expanded = 0
    while pending:
        folder, prefix = pending.pop()
        _directory_chain(folder, create=False)
        with os.scandir(folder) as entries:
            for entry in entries:
                count += 1
                relative = prefix + entry.name
                if count > _MAX_ENTRIES:
                    return False
                # DirEntry's Windows fast path does not report hardlink counts.
                info = Path(entry.path).lstat()
                if relative in layout.dirs and _is_directory(info):
                    seen_dirs.add(relative)
                    pending.append((Path(entry.path), relative + "/"))
                    continue
                digest = layout.files.get(relative)
                if digest is None or not _is_file(info) or info.st_size > _MAX_EXPANDED_BYTES - expanded:
                    return False
                with _read_regular(Path(entry.path)) as (handle, size):
                    amount, actual = _digest_stream(handle, min(size, _MAX_EXPANDED_BYTES - expanded))
                if amount != size or actual != digest:
                    return False
                expanded += amount
                seen_files.add(relative)
    return seen_files == layout.files.keys() and seen_dirs == layout.dirs


def _version_path(cache: Path, package: Package) -> Path:
    return Path(os.path.abspath(cache)) / package.id / f"{package.version}-{package.sha256}"


def installed_package(cache: Path, package: Package) -> Path | None:
    """Return a fully verified cache hit without creating files or going online."""
    try:
        layout = _layout(package)
        path = _version_path(cache, package)
        return path if _verify_tree(path, layout) else None
    except (OSError, PackageError):
        return None


class _RestrictedRedirect(HTTPRedirectHandler):
    max_redirections = 5
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _release_url(newurl, redirect=True):
            raise PackageError("unexpected package redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_release(url: str):
    opener = build_opener(ProxyHandler({}), _RestrictedRedirect())
    response = opener.open(Request(url, method="GET"), timeout=10)
    if not _release_url(response.geturl(), redirect=True):
        response.close()
        raise PackageError("unexpected package response origin")
    return response


def _stage_archive(catalog_root: Path, package: Package, archive: Path) -> None:
    # The same bytes must satisfy both the pinned size and digest before unzip.
    bundled = _local_asset(package.source)
    with archive.open("xb") as output:
        if bundled is not None:
            assets = Path(os.path.abspath(catalog_root)) / "assets"
            _directory_chain(assets, create=False)
            with _read_regular(assets / bundled) as (handle, size):
                if size != package.size:
                    raise PackageError("bundled package size differs from catalog")
                amount, digest = _digest_stream(handle, package.size, output=output)
        else:
            deadline = monotonic() + _DOWNLOAD_SECONDS
            try:
                with _open_release(package.source) as handle:
                    amount, digest = _digest_stream(handle, package.size, output=output, deadline=deadline)
            except PackageError as exc:
                raise PackageError(str(exc)) from None
            except (OSError, URLError, HTTPException, ValueError):
                raise PackageError("cannot retrieve approved package") from None
    if amount != package.size or digest != package.sha256:
        raise PackageError("package archive does not match catalog")


def _ordinary_zip_entry(entry: ZipInfo, directory: bool) -> bool:
    kind = stat.S_IFMT(entry.external_attr >> 16)
    required = stat.S_IFDIR if directory else stat.S_IFREG
    return (
        entry.orig_filename == entry.filename
        and kind in (0, required)
        and not entry.external_attr & _REPARSE
        and not entry.flag_bits & 1
        and (directory or not entry.external_attr & 0x10)
        and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED)
    )


def _preflight_zip(path: Path) -> None:
    """Bound the member list before ZipFile allocates metadata objects."""
    with path.open("rb") as stream:
        if stream.read(4) != b"PK\x03\x04":
            raise PackageError("package must be a plain ZIP archive")
        end = stream.seek(-_EOCD.size, os.SEEK_END)
        record = stream.read(_EOCD.size)
        if len(record) != _EOCD.size:
            raise PackageError("incomplete package ZIP directory")
        signature, disk, central_disk, on_disk, count, size, offset, comment = _EOCD.unpack(record)
        if (signature != b"PK\x05\x06" or disk or central_disk or comment or on_disk != count
                or not 0 < count <= _MAX_ENTRIES or size > _MAX_CENTRAL_BYTES or offset + size != end):
            raise PackageError("unsupported package ZIP directory")
        # ZipFile can otherwise reinterpret a ZIP32 end record using a ZIP64
        # locator. The preview's size and member limits never require ZIP64.
        if end >= 20:
            stream.seek(end - 20)
            if stream.read(4) == b"PK\x06\x07":
                raise PackageError("unsupported ZIP64 package")
        stream.seek(offset)
        for _ in range(count):
            header = stream.read(46)
            if len(header) != 46 or header[:4] != b"PK\x01\x02":
                raise PackageError("invalid package ZIP member header")
            name, extra, note, member_disk = struct.unpack_from("<4H", header, 28)
            if not 0 < name <= 221 or member_disk or stream.tell() + name + extra + note > end:
                raise PackageError("invalid package ZIP member bounds")
            stream.seek(name + extra + note, os.SEEK_CUR)
        if stream.tell() != end:
            raise PackageError("package ZIP member count does not match directory")


def _extract_archive(archive_path: Path, output: Path, layout: _Layout) -> None:
    _preflight_zip(archive_path)
    with ZipFile(archive_path) as archive:
        entries = archive.infolist()
        if not 0 < len(entries) <= _MAX_ENTRIES:
            raise PackageError("package has too many archive entries")
        seen: set[str] = set()
        files: dict[str, ZipInfo] = {}
        expanded = 0
        # Validate all archive member names and metadata before creating files.
        for entry in entries:
            directory = entry.is_dir()
            name = entry.filename[:-1] if directory else entry.filename
            _parts(name)
            if name.casefold() in seen or not _ordinary_zip_entry(entry, directory):
                raise PackageError("unsafe or duplicate package archive member")
            seen.add(name.casefold())
            if directory:
                if name not in layout.dirs or entry.file_size != 0:
                    raise PackageError("unlisted package archive directory")
            else:
                if name not in layout.files or entry.file_size > _MAX_EXPANDED_BYTES - expanded:
                    raise PackageError("unlisted or oversized package archive member")
                expanded += entry.file_size
                files[name] = entry
        if files.keys() != layout.files.keys():
            raise PackageError("package archive does not contain the exact catalog files")

        for name, entry in files.items():
            target = output.joinpath(*name.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as content, target.open("xb") as handle:
                amount, digest = _digest_stream(content, entry.file_size, output=handle)
            if amount != entry.file_size or digest != layout.files[name]:
                raise PackageError("package member does not match catalog")


def install_package(cache: Path, catalog_root: Path, package: Package) -> Path:
    """Install after the caller has confirmed the exact package plan."""
    layout = _layout(package)
    final = _version_path(cache, package)
    existing = installed_package(cache, package)
    if existing is not None:
        return existing
    if os.name != "nt":
        raise PackageError("runtime package installation is supported on Windows only")

    try:
        _directory_chain(final.parent, create=True)
        try:
            final.lstat()
        except FileNotFoundError:
            pass
        else:
            raise PackageError("invalid existing package cache; refusing to overwrite")

        # The private stage and final directory are on one volume. Windows
        # rename publishes atomically and fails even for an empty existing dst.
        with _staging_directory(final.parent) as stage:
            archive = stage / "artifact.zip"
            payload = stage / "package"
            payload.mkdir()
            _stage_archive(catalog_root, package, archive)
            _extract_archive(archive, payload, layout)
            if not _verify_tree(payload, layout):
                raise PackageError("staged package verification failed")
            try:
                os.rename(payload, final)
            except FileExistsError:
                # A concurrent approved installer may have published the exact package.
                existing = installed_package(cache, package)
                if existing is None:
                    raise PackageError("invalid existing package cache; refusing to overwrite") from None
                return existing
        return final
    except PackageError:
        raise
    except (OSError, BadZipFile, EOFError, RuntimeError, ValueError, ZlibError):
        raise PackageError("cannot verify or stage runtime package") from None
