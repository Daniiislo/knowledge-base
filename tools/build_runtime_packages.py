"""Build unpublished Windows x64 runtime packages from locally approved files."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", re.ASCII)
GITHUB = "https://github.com/Daniiislo/knowledge-base/releases/download"
CHUNK = 1024 * 1024


def real_path(path: Path, *, directory: bool) -> Path:
    """Reject redirected paths, including any ancestor and Windows junction."""
    path = path.absolute()
    if path.anchor.startswith(("\\\\", "//")) or ".." in path.parts:
        raise ValueError("Use a local path without traversal")
    for part in (*reversed(path.parents), path):
        entry = part.lstat()
        if stat.S_ISLNK(entry.st_mode) or getattr(entry, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Redirected runtime input: {part}")
    entry = path.lstat()
    if not (stat.S_ISDIR if directory else stat.S_ISREG)(entry.st_mode):
        raise ValueError(f"Unexpected runtime input type: {path}")
    return path


def _files(root: Path) -> dict[str, Path]:
    entries = {}
    def walk(folder):
        for path in sorted(folder.iterdir()):
            if path.is_dir():
                walk(real_path(path, directory=True))
            else:
                entries[path.relative_to(root).as_posix()] = real_path(path, directory=False)
    walk(root)
    return entries


def _selected(root: Path, names: list[str]) -> dict[str, Path]:
    return {name: real_path(root / name, directory=False) for name in names}


def _digest(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def _capabilities(name: str, root: Path) -> dict[str, list[str]]:
    """Declare C# helper capabilities only when this exact helper acknowledges each protocol probe."""
    if name != "roslyn":
        return {}
    # Also support running this file by path, where the `tools` package is not importable yet.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools.source_map.adapters.dotnet.csharp.roslyn import (
        accepts_compilation_support, accepts_private_dependencies, accepts_project_context,
    )

    options = {"helper": str(root / "RoslynHelper.exe"), "references": str(root / "refs/net8.0")}
    caps = []
    if accepts_project_context(options):
        caps.append("csharp_projects")
    if accepts_compilation_support(options):
        caps.append("csharp_compilation_support")
    if accepts_private_dependencies(options):
        caps.append("csharp_private_dependencies")
    return {"capabilities": caps} if caps else {}


def _zip_package(destination, name, version, entries, tag):
    if not VERSION.fullmatch(version):
        raise ValueError(f"Invalid {name} version")
    filename = f"{name}-{version}-win-x64.zip"
    archive = destination / "assets" / filename
    manifest = {}
    folded = set()
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=6) as writer:
        for relative, path in sorted(entries.items()):
            if (relative.casefold() in folded or any(
                    not re.fullmatch(r"[A-Za-z0-9_.+-]+", part) or part in {".", ".."}
                    or part.endswith(".") or os.path.isreserved(part)
                    for part in relative.split("/"))):
                raise ValueError(f"Invalid or duplicate archive path: {relative}")
            folded.add(relative.casefold())
            info = ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            digest = hashlib.sha256()
            with real_path(path, directory=False).open("rb") as source, writer.open(info, "w") as target:
                while block := source.read(CHUNK):
                    digest.update(block)
                    target.write(block)
            manifest[relative] = digest.hexdigest()
    return {"id": name, "version": version,
            "source": f"{GITHUB}/{tag}/{filename}" if tag else f"assets/{filename}",
            "sha256": _digest(archive), "size": archive.stat().st_size, "files": manifest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--roslyn-bundle", type=Path)
    parser.add_argument("--roslyn-version")
    parser.add_argument("--node-bundle", type=Path)
    parser.add_argument("--node-version")
    parser.add_argument("--typescript-package", type=Path)
    parser.add_argument("--release-tag", help="write planned release URLs without uploading anything")
    args = parser.parse_args()
    try:
        if (bool(args.roslyn_bundle) != bool(args.roslyn_version)
                or bool(args.node_bundle) != bool(args.node_version)
                or bool(args.node_bundle) != bool(args.typescript_package)
                or not (args.roslyn_bundle or args.node_bundle)):
            raise ValueError("Select versioned Roslyn, a versioned Node + TypeScript pair, or both")
        if args.release_tag and not VERSION.fullmatch(args.release_tag):
            raise ValueError("Invalid planned release tag")
        destination = args.destination.absolute()
        real_path(destination.parent, directory=True)
        if (".." in destination.parts or destination.is_relative_to(ROOT)
                or destination.exists() or destination.is_symlink()
                or any(destination.is_relative_to(folder.absolute()) for folder in
                       (args.roslyn_bundle, args.node_bundle, args.typescript_package) if folder)):
            raise ValueError("Use a new destination outside the checkout and input trees")
        bundles = []
        # Preserve the reviewed self-contained Roslyn runtime and reference pack as one unit.
        if args.roslyn_bundle:
            root = real_path(args.roslyn_bundle, directory=True)
            files = _files(root)
            if not {"RoslynHelper.exe", "coreclr.dll", "refs/net8.0/System.Runtime.dll"} <= files.keys() \
                    or not any(name.startswith("licenses/") for name in files):
                raise ValueError("Use the approved Roslyn runtime, reference pack and licenses")
            bundles.append(("roslyn", args.roslyn_version, files))
        # Node and TypeScript are independently cacheable, paired only at adapter resolution.
        if args.node_bundle:
            node = real_path(args.node_bundle, directory=True)
            ts = real_path(args.typescript_package, directory=True)
            bundles.append(("node", args.node_version, _selected(node, ["node.exe", "LICENSE"])))
            lib = real_path(ts / "lib", directory=True)
            names = ["package.json", "LICENSE.txt", "ThirdPartyNoticeText.txt",
                     "lib/typescript.js", "lib/lib.es2022.full.d.ts"]
            names.extend(f"lib/{path.name}" for path in sorted(lib.glob("lib*.d.ts")))
            files = _selected(ts, sorted(set(names)))
            package = json.loads(files["package.json"].read_text(encoding="utf-8"))
            if (package.get("name"), package.get("version")) != ("typescript", "5.9.3"):
                raise ValueError("Use the approved TypeScript 5.9.3 package")
            bundles.append(("typescript", package["version"], files))
        # Catalog is written only after all archives are complete; this script never publishes.
        destination.mkdir()
        (destination / "assets").mkdir()
        packages = [{**_zip_package(destination, *bundle, args.release_tag),
                     **_capabilities(bundle[0], root if args.roslyn_bundle else destination)} for bundle in bundles]
        (destination / "catalog.json").write_text(
            json.dumps({"schema": 1, "packages": packages}, indent=2) + "\n",
            encoding="utf-8", newline="\n",
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(destination)


if __name__ == "__main__":
    main()
