"""Host-neutral entry point for the Knowledge Base trace skill."""

from pathlib import Path
import sys


if __name__ == "__main__":
    if not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit("kb trace: start the installed runner with Python -I -S")
    plugin = Path(__file__).resolve().parents[2]
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(plugin))
    from runtime.maps import main

    raise SystemExit(main(plugin, ("find", "query", "walk"), sys.argv[1:]))
