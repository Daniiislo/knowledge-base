"""Tell whether this computer can build a Knowledge Base, before the user answers any question.

This file must also load on an old Python, so it uses plain syntax and imports nothing from the plugin at the top.
"""

import json
import os
import platform
import struct
import sys


PYTHON = (3, 14)


def _git_is_installed():
    """Look only where the later steps look. A Git on PATH may belong to an inspected project."""
    if sys.version_info[:2] == PYTHON and sys.platform == "win32":
        from .requirements import system_program_files
        root = str(system_program_files())
    else:
        root = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or ""
    return any(os.path.isfile(os.path.join(root, "Git", folder, "git.exe")) for folder in ("cmd", "bin"))


def missing(plugin, repo=None):
    """Return everything that is missing at once, so the user fixes the computer only one time."""
    found = []

    def need(what, state, action):
        found.append({"need": what, "found": state, "action": action})

    windows = sys.platform == "win32"
    if not windows or platform.machine().lower() not in ("amd64", "x86_64"):
        need("Windows x64", "%s %s" % (platform.system(), platform.machine()),
             "Build the Knowledge Base on a Windows x64 computer. Reading one works on any system.")
    if sys.version_info[:2] != PYTHON or struct.calcsize("P") != 8:
        need("64-bit Python %d.%d" % PYTHON, "%s, %d-bit" % (platform.python_version(), struct.calcsize("P") * 8),
             "Install 64-bit Python %d.%d from python.org and start this command with it." % PYTHON)
    if windows and not _git_is_installed():
        need("Git for Windows in Program Files", "not found", "Install Git for Windows for all users.")
    if not all(os.path.isfile(os.path.join(plugin, "engine", "tools", part, "__main__.py"))
               for part in ("source_map", "knowledge_base")):
        need("The engine of this plugin", "not in the installed plugin",
             "Install the released plugin. The source folder of the project has no engine.")
    if repo is not None and not os.path.exists(os.path.join(repo, ".git")):
        need("A Git project", "no Git root at the given folder", "Name the root folder of the project.")
    return found


def main(plugin, argv):
    if len(argv) not in (0, 2) or (argv and argv[0] != "--repo"):
        sys.stderr.write("kb check-computer: the only option is --repo <Git root>\n")
        return 2
    rows = missing(str(plugin), argv[1] if argv else None)
    print(json.dumps({"status": "not_ready" if rows else "ready", "missing": rows}))
    return 1 if rows else 0
