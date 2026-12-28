"""Start the map commands of the installed engine. They only read finished maps, so they need no parser package."""

from contextlib import nullcontext
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from .requirements import system_program_files
from .workflow import _trusted_git


def main(plugin: Path, commands: tuple[str, ...], argv: list[str]) -> int:
    """Run one of the commands that the calling skill offers."""
    try:
        if not sys.flags.isolated or not sys.flags.no_site:
            raise ValueError("Start the installed runner with Python -I -S")
        if sys.version_info < (3, 11):
            raise ValueError("The map commands need Python 3.11 or later")
        engine = plugin / "preview/engine"
        if engine.resolve() != engine or not (engine / "tools/source_map/__main__.py").is_file():
            raise ValueError("The source map engine is missing; use an assembled plugin")
        if not argv or argv[0] not in commands:
            raise ValueError(f"This skill runs only: {', '.join(commands)}. Run one of them with --help to see its options")
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(engine))
        from tools.source_map.__main__ import build_parser, main as source_map

        args = build_parser().parse_args(argv)
        # A joined map names each folder, as in web=/work/web.
        folders = [Path(entry.partition("=")[2] or entry) if not Path(entry).is_absolute() else Path(entry)
                   for entry in getattr(args, "repo", ())]
        paths = [value for value in vars(args).values() if isinstance(value, Path)]
        if any(not path.is_absolute() for path in (*paths, *folders)):
            raise ValueError("Use absolute paths for every file and folder option")
        if args.command in ("find", "query", "walk"):
            argv = [*argv, "--brief"]
        # The current folder could be an inspected checkout. Only the page that Git shares needs Git at all.
        os.chdir(plugin)
        shared = args.command == "view" and args.output.parts[-3:] == ("docs", "kb", "code-map.html")
        program = system_program_files() if shared and sys.platform == "win32" else None
        with _trusted_git(program, SimpleNamespace(repo=plugin)) if shared else nullcontext():
            return source_map(argv)
    except (OSError, ValueError) as error:
        print(f"kb {commands[0] if len(commands) == 1 else 'trace'}: {error}", file=sys.stderr)
        return 1
