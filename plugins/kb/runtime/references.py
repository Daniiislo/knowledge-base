"""Download and stage approved compile-only NuGet references for C# project context.

Only the setup orchestrator authorizes install_reference. Nothing here restores a project, runs a
package script, or loads an assembly. The compiler adapter decides what is needed and verifies the cache.
"""
from __future__ import annotations

import base64
from hashlib import sha512
from http.client import HTTPException
import os
from pathlib import Path
from time import monotonic
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from zipfile import BadZipFile
from zlib import error as ZlibError

from .packages import (
    _DOWNLOAD_SECONDS, PackageError, _digest_stream, _directory_chain, _preflight_zip, _read_regular,
    _staging_directory,
)


CATALOG = "references.json"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PackageError("unexpected package redirect")


def _open_registry(url: str):
    # No ambient proxy, credentials, project feed, or redirect can change the approved origin.
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    response = opener.open(Request(url, method="GET"), timeout=10)
    if response.geturl() != url:
        response.close()
        raise PackageError("unexpected package response origin")
    return response


def bundled_archive(plugin: Path, pin) -> Path | None:
    """Find an archive that the plugin already ships, so that setup needs no network."""
    path = plugin / "runtime/assets" / pin.filename
    return path if path.is_file() and path.resolve() == path else None


def _fetch(plugin: Path, pin, archive: Path) -> None:
    bundled = bundled_archive(plugin, pin)
    with archive.open("xb") as output:
        if bundled is not None:
            with _read_regular(bundled) as (handle, _):
                amount, digest = _digest_stream(handle, pin.size, output=output, algorithm=sha512)
        else:
            try:
                with _open_registry(pin.url) as handle:
                    amount, digest = _digest_stream(handle, pin.size, output=output, algorithm=sha512,
                                                    deadline=monotonic() + _DOWNLOAD_SECONDS)
            except PackageError:
                raise
            except (OSError, URLError, HTTPException, ValueError):
                raise PackageError("cannot retrieve the approved package reference") from None
    if amount != pin.size or digest != base64.b64decode(pin.sha512).hex():
        raise PackageError("package reference does not match its approved size and hash")


def install_reference(cache, plugin: Path, pin) -> Path:
    """Install one approved archive and its listed compile files. The caller has confirmed the plan."""
    from tools.source_map.adapters.dotnet.csharp.package_references import ARCHIVE, archive_members

    final = cache.destination(pin)
    if cache.locate(pin.id, pin.version) is not None:
        return final
    if os.name != "nt":
        raise PackageError("package reference installation is supported on Windows only")
    try:
        _directory_chain(final.parent, create=True)
        if os.path.lexists(final):
            raise PackageError("invalid existing package reference; refusing to overwrite")
        # Stage on the same volume, then rename, so a partial package is never visible.
        with _staging_directory(final.parent) as stage:
            payload = stage / "package"
            payload.mkdir()
            archive = payload / ARCHIVE
            _fetch(plugin, pin, archive)
            _preflight_zip(archive)
            # Only the listed compile files leave the archive; scripts, targets and tools stay inside it.
            members, _, _ = archive_members(archive.read_bytes(), pin)
            for name, body in members.items():
                target = payload.joinpath(*name.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    output.write(body)
            os.rename(payload, final)
    except PackageError:
        raise
    except (OSError, BadZipFile, EOFError, RuntimeError, ValueError, ZlibError):
        raise PackageError("cannot verify or stage the package reference") from None
    return final
