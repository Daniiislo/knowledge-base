"""Host-neutral entry point for local Knowledge Base init."""

from pathlib import Path
import sys


if __name__ == "__main__":
    if not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit("kb init: start the installed runner with Python -I -S")
    plugin = Path(__file__).resolve().parents[2]
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(plugin))
    from runtime.workflow import main

    raise SystemExit(main("init", plugin))
