"""Host-neutral entry point for building a Knowledge Base."""

from pathlib import Path
import sys


if __name__ == "__main__":
    if not sys.flags.isolated or not sys.flags.no_site:
        raise SystemExit("kb init: start the installed runner with Python -I -S")
    plugin = Path(__file__).resolve().parents[2]
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(plugin))
    command, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    # The check comes first, and the other modules may not load on a computer that fails it.
    if command == "check-computer":
        from runtime.computer import main

        raise SystemExit(main(plugin, rest))
    if command == "map":
        from runtime.workflow import main

        raise SystemExit(main(plugin, rest))
    from runtime.knowledge import main

    raise SystemExit(main(plugin))
