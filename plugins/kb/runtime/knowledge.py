"""Start the installed knowledge engine without trusting the current folder."""

from contextlib import nullcontext
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from .requirements import system_program_files
from .workflow import _trusted_git


# These commands never inspect a repository, so a reader does not need Git.
_WITHOUT_GIT = frozenset({"activate", "carry-draft", "convert-pdf", "inspect", "plan-capabilities",
                          "prepare-folder", "propose-update", "start-catalog", "unpack-builder"})


def _engine(plugin: Path) -> Path:
    engine = plugin / "engine"
    if engine.resolve() != engine or not (engine / "tools/knowledge_base/__main__.py").is_file():
        raise ValueError("The knowledge engine is missing; use an assembled Windows x64 plugin")
    return engine


def main(plugin: Path, argv: list[str] | None = None) -> int:
    try:
        if not sys.flags.isolated or not sys.flags.no_site:
            raise ValueError("Start the installed runner with Python -I -S")
        if sys.version_info[:2] != (3, 14):
            raise ValueError("The knowledge commands require Python 3.14")
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(_engine(plugin)))
        from tools.knowledge_base.__main__ import build_parser, main as knowledge

        args = build_parser().parse_args(argv)
        # An option that can be repeated holds a list of paths.
        values = [item for value in vars(args).values() for item in (value if isinstance(value, list) else [value])]
        if any(isinstance(value, Path) and not value.is_absolute() for value in values):
            raise ValueError("Use absolute paths for every file and folder option")
        # Windows may look for programs in the current folder, which could be the inspected checkout.
        os.chdir(plugin)
        git = (nullcontext() if args.command in _WITHOUT_GIT
               else _trusted_git(system_program_files(), SimpleNamespace(repo=plugin)))
        with git:
            return knowledge(argv)
    except (OSError, ValueError) as error:
        detail = str(error) if type(error) is ValueError else type(error).__name__
        print(f"kb knowledge: {detail}", file=sys.stderr)
        return 1
