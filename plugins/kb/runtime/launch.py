"""Send a command of the build and update skills to the module that runs it."""

import sys


def main(plugin):
    command, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    # The check comes first, and the other modules may not load on a computer that fails it.
    if command == "check-computer":
        from runtime.computer import main as run
    elif command == "map":
        from runtime.workflow import main as run
    else:
        from runtime.knowledge import main as run

        return run(plugin)
    return run(plugin, rest)
