"""Plan, verify, and run local compiler-backed Knowledge Base initialization."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

from .packages import install_package
from .requirements import cache_path, load_catalog, offerable, public_package, select_runtimes, system_program_files


OUTPUT = "kb-source-map.json"
APPROVAL_REQUIRED = 3


@dataclass(frozen=True)
class Inputs:
    plugin: Path
    repo: Path
    cache: Path
    allow: tuple[str, ...]
    exclude: tuple[str, ...]
    vue_major: str | None


def _args(mode, argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--allow", required=True, action="append")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--cache", type=Path, help="trusted absolute runtime cache outside the repository and plugin")
    parser.add_argument("--vue-major", choices=("2", "3"), help="select an already prebundled Vue preview")
    if mode == "setup":
        parser.add_argument("--approve", metavar="ID", help="resume exactly the requested download plan")
    return parser, parser.parse_args(argv)


def _preflight(args, plugin):
    # Validate the host and output before a package plan can be displayed.
    if not sys.flags.isolated or not sys.flags.no_site:
        raise ValueError("Start the installed runner with Python -I -S")
    if (sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"}
            or sys.version_info[:2] != (3, 14) or sys.maxsize <= 2**32):
        raise ValueError("This preview requires Windows x64 and 64-bit Python 3.14")
    repo = args.repo.resolve(strict=True)
    if not repo.is_dir() or plugin.is_relative_to(repo):
        raise ValueError("The installed plugin must be outside the inspected Git repository")
    engine, packages = plugin / "preview/engine", plugin / "preview/python-packages"
    if (any(path.resolve() != path for path in (engine, packages))
            or not (engine / "tools/source_map/__main__.py").is_file()
            or not (packages / "tree_sitter").is_dir()):
        raise ValueError("The preview engine is missing; use an assembled Windows x64 plugin")
    inputs = Inputs(plugin, repo, cache_path(args.cache, repo, plugin),
                    tuple(sorted(set(args.allow))), tuple(sorted(set(args.exclude))), args.vue_major)
    _check_output(inputs)
    return inputs, engine, packages


def _check_output(inputs):
    if os.path.lexists(inputs.repo / OUTPUT):
        raise ValueError(f"{OUTPUT} already exists; keep or move it before creating a new map")


@contextmanager
def _trusted_git(program, inputs):
    # Ignore checkout PATH entries and preexisting Git variables. Disable repo fsmonitor commands.
    options = (program / "Git/cmd/git.exe", program / "Git/bin/git.exe")
    git = next((item for item in options if item.resolve() == item and item.is_file()
                and not item.is_relative_to(inputs.repo)), None)
    if git is None:
        raise ValueError("Install trusted Git for Windows in Program Files before continuing")
    saved = {key: os.environ[key] for key in os.environ if key.upper().startswith("GIT_") or key.upper() == "PATH"}
    sandbox = {
        "PATH": str(git.parent), "GIT_OPTIONAL_LOCKS": "0", "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "false",
    }
    for key in saved:
        del os.environ[key]
    os.environ.update(sandbox)
    try:
        yield
    finally:
        for key in sandbox:
            os.environ.pop(key, None)
        os.environ.update(saved)


def _fingerprint(document):
    encoded = json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _scope(inputs, paths, catalog):
    # Bind the approval to this local scope and full catalog pins, including every file digest.
    return {
        "repo": str(inputs.repo), "cache": str(inputs.cache), "plugin": str(inputs.plugin),
        "allow": inputs.allow, "exclude": inputs.exclude, "vue_major": inputs.vue_major,
        "inventory": paths, "catalog": {key: asdict(package) for key, package in catalog.items()},
    }


def _describe(selection, packages, approval=None):
    response = {
        "status": "approval_required" if approval is not None else "ready",
        "required": list(selection.required),
        "available": {key: runtime.origin for key, runtime in selection.available.items()},
        "packages": [public_package(package) for package in packages],
    }
    if approval is not None:
        response["approval_id"] = approval
    print(json.dumps(response, sort_keys=True, ensure_ascii=True), flush=True)


def _source_map(inputs, selection, profiles):
    from tools.source_map.__main__ import main as source_map

    _check_output(inputs)
    adapters = tuple(profiles[name].explicit(options) for name, options in selection.profiles)
    command = ["build", "--repo", str(inputs.repo), "--output", str(inputs.repo / OUTPUT)]
    for flag, paths in (("--allow", inputs.allow), ("--exclude", inputs.exclude)):
        command.extend(f"{flag}={path}" for path in paths)
    result = source_map(command, bundled_adapters=adapters)
    if result == 0:
        print(f"Created {OUTPUT}")
    return result


def _execute(mode, args, inputs, program):
    from tools.source_map.adapters.catalog import PROFILES
    from tools.source_map.pipeline.inventory import list_source_paths

    def inventory():
        return list_source_paths(inputs.repo, allow=inputs.allow, exclude=inputs.exclude)

    def discover(paths, catalog):
        return select_runtimes(paths, inputs.plugin, inputs.repo, inputs.cache, catalog,
                               PROFILES, program, inputs.vue_major)

    # Step 1. Inspect approved Git paths only. No source bytes are read by the planner.
    paths, catalog = inventory(), load_catalog(inputs.plugin)
    if not paths:
        raise ValueError("No Git-tracked files match the approved scope")
    selection = discover(paths, catalog)
    if mode == "init":
        if selection.missing:
            raise ValueError(f"Missing runtime: {', '.join(selection.missing)}. Run kb:setup first")
        return _source_map(inputs, selection, PROFILES)

    # Step 2. Show exactly what is missing; a plan never downloads or creates cache files.
    unavailable = [name for name in selection.missing
                   if name not in catalog or not offerable(inputs.plugin, catalog[name])]
    if unavailable:
        raise ValueError(
            f"No approved runtime artifact is available for: {', '.join(unavailable)}. "
            "Use a maintained preview bundle or wait for a published runtime package"
        )
    requested = [catalog[name] for name in selection.missing]
    scope = _scope(inputs, paths, catalog)
    approval = _fingerprint({
        "scope": scope, "required": selection.required, "missing": selection.missing,
        "available": {key: asdict(item) for key, item in selection.available.items()},
    })
    if args.approve is not None and not hmac.compare_digest(args.approve.encode("utf-8"), approval.encode("ascii")):
        raise ValueError("The approved runtime plan changed; run kb:setup again for a new plan")
    if requested and args.approve is None:
        _describe(selection, requested, approval)
        return APPROVAL_REQUIRED

    # Step 3. Only an exact, explicit approval reaches the installer.
    for package in requested:
        install_package(inputs.cache, inputs.plugin / "runtime", package)

    # Step 4. Recheck the scope and verified runtimes, then use the same init path.
    new_paths, new_catalog = inventory(), load_catalog(inputs.plugin)
    if _scope(inputs, new_paths, new_catalog) != scope:
        raise ValueError("The approved runtime plan changed before initialization; run kb:setup again")
    selection = discover(new_paths, new_catalog)
    if selection.missing:
        raise ValueError(f"Required runtime verification failed: {', '.join(selection.missing)}")
    _describe(selection, [])
    return _source_map(inputs, selection, PROFILES)


def main(mode, plugin, argv=None):
    parser, args = _args(mode, argv)
    try:
        inputs, engine, packages = _preflight(args, plugin)
        program = system_program_files()
        if program.is_relative_to(inputs.repo):
            raise ValueError("The system runtime location cannot be inside the inspected repository")
        # Import the assembled compiler engine only from installed plugin paths.
        os.chdir(plugin)
        sys.dont_write_bytecode = True
        sys.path[:0] = [str(engine), str(packages)]
        with _trusted_git(program, inputs):
            return _execute(mode, args, inputs, program)
    except subprocess.CalledProcessError:
        parser.exit(1, f"kb {mode}: could not read the approved Git scope\n")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"kb {mode}: {exc}\n")
