"""Host-neutral entry point for the assembled Windows x64 init preview."""

import argparse
import os
from pathlib import Path
import platform
import sys


OUTPUT = "kb-source-map.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--allow", required=True, action="append")
    parser.add_argument("--exclude", action="append", default=[])
    args = parser.parse_args()

    if not sys.flags.isolated or not sys.flags.no_site:
        parser.exit(1, "kb init: start the installed runner with Python -I -S\n")

    # Use the installed bundle, never a compiler path from the inspected project.
    plugin = Path(__file__).resolve().parents[2]
    payload = plugin / "preview"
    engine = payload / "engine"
    packages = payload / "python-packages"
    helper = payload / "roslyn" / "RoslynHelper.exe"
    references = payload / "roslyn" / "refs" / "net8.0"
    if not ((engine / "tools/source_map/__main__.py").is_file()
            and (packages / "tree_sitter").is_dir()
            and helper.is_file() and references.is_dir()):
        parser.exit(1, "kb init: preview payload is missing; use an assembled Windows x64 plugin\n")
    if (sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"}
            or sys.version_info[:2] != (3, 14) or sys.maxsize <= 2**32):
        parser.exit(1, "kb init: this preview requires Windows x64 and 64-bit Python 3.14\n")

    repo = args.repo.resolve()
    if plugin.is_relative_to(repo):
        parser.exit(1, "kb init: the installed plugin must be outside the inspected repository\n")
    output = repo / OUTPUT
    if os.path.lexists(output):
        parser.exit(1, f"kb init: {OUTPUT} already exists; keep or move it before creating a new map\n")

    # Do not resolve Python modules or child tools relative to the scanned checkout.
    os.chdir(plugin)
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(engine), str(packages)]
    from tools.source_map.__main__ import main as source_map

    command = [
        "build", "--repo", str(repo), "--output", str(output),
        "--adapter", "csharp-roslyn", "--adapter-option", f"helper={helper}",
        "--adapter-option", f"references={references}",
    ]
    for flag, paths in (("--allow", args.allow), ("--exclude", args.exclude)):
        command.extend(f"{flag}={path}" for path in paths)
    result = source_map(command)
    if result == 0:
        print(f"Created {OUTPUT}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
