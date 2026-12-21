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
    parser.add_argument("--vue-major", choices=("2", "3"), help="select the approved Vue compiler for this scope")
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
            and ((payload / "roslyn").is_dir() or (payload / "jsx-compiler").is_dir())):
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
    from tools.source_map.adapters.catalog import PROFILES
    from tools.source_map.pipeline.inventory import list_source_paths

    # Select from installed language bundles only; never read personal compiler configuration.
    try:
        inventory = list_source_paths(repo, allow=tuple(args.allow), exclude=tuple(args.exclude))
        suffixes = {Path(name).suffix.lower() for name in inventory}
        adapters = []
        csharp = PROFILES["csharp-roslyn"]
        jsx = PROFILES["jsx-tsx-compiler"]
        if suffixes.intersection(csharp.suffixes):
            if not helper.is_file() or not references.is_dir():
                raise ValueError("Install the Knowledge Base C# runtime bundle for this scope")
            adapters.append(csharp.explicit({"helper": str(helper), "references": str(references)}))
        home = payload / "jsx-compiler"
        node = home / "node.exe"
        compiler = home / "typescript/lib/typescript.js"
        if suffixes.intersection(jsx.suffixes):
            if not node.is_file() or not compiler.is_file():
                raise ValueError("Install the Knowledge Base JS/TS runtime bundle for this scope")
            adapters.append(jsx.explicit({"node": str(node), "compiler": str(compiler)}))
        if ".vue" in suffixes:
            vue_entries = {
                "2": payload / "vue-2/node_modules/vue-template-compiler/index.js",
                "3": payload / "vue-3/node_modules/@vue/compiler-sfc/dist/compiler-sfc.cjs.js",
            }
            if args.vue_major is None and any(entry.is_file() for entry in vue_entries.values()):
                raise ValueError("Select the project's Vue major explicitly with --vue-major 2 or 3")
            if args.vue_major is not None:
                entry = vue_entries[args.vue_major]
                if not all(item.is_file() for item in (node, compiler, entry)):
                    raise ValueError(f"Install the Knowledge Base Vue {args.vue_major} compiler bundle for this scope")
                vue = PROFILES["vue-compiler"]
                adapters.append(vue.explicit({"node": str(node), "vue": str(entry),
                                              "typescript": str(compiler), "version": args.vue_major}))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"kb init: {exc}\n")

    command = ["build", "--repo", str(repo), "--output", str(output)]
    for flag, paths in (("--allow", args.allow), ("--exclude", args.exclude)):
        command.extend(f"{flag}={path}" for path in paths)
    result = source_map(command, bundled_adapters=tuple(adapters))
    if result == 0:
        print(f"Created {OUTPUT}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
