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
import re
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
    csharp_context: Path | None = None
    output_name: str = OUTPUT


def _args(mode, argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--allow", required=True, action="append")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--cache", type=Path, help="trusted absolute runtime cache outside the repository and plugin")
    parser.add_argument("--vue-major", choices=("2", "3"), help="select an already prebundled Vue preview")
    parser.add_argument("--csharp-loose", action="store_true",
                        help="explicitly scan C# without project context")
    parser.add_argument("--output-name", default=OUTPUT, help="new JSON basename in the project root")
    parser.add_argument("--csharp-context", type=Path,
                        help="reviewed absolute local C# project-context manifest")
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
    if args.csharp_context is not None and args.csharp_loose:
        raise ValueError("Choose either reviewed C# project context or explicit loose mode")
    repo = args.repo.resolve(strict=True)
    if not repo.is_dir() or plugin.is_relative_to(repo):
        raise ValueError("The installed plugin must be outside the inspected Git repository")
    engine, packages = plugin / "preview/engine", plugin / "preview/python-packages"
    if (any(path.resolve() != path for path in (engine, packages))
            or not (engine / "tools/source_map/__main__.py").is_file()
            or not (packages / "tree_sitter").is_dir()):
        raise ValueError("The preview engine is missing; use an assembled Windows x64 plugin")
    if not re.fullmatch(r"kb-[a-z0-9][a-z0-9-]{0,79}\.json", args.output_name, re.ASCII):
        raise ValueError("Output must be a new kb-*.json basename")
    inputs = Inputs(plugin, repo, cache_path(args.cache, repo, plugin),
                    tuple(sorted(set(args.allow))), tuple(sorted(set(args.exclude))), args.vue_major,
                    args.csharp_context, args.output_name)
    _check_output(inputs)
    return inputs, engine, packages


def _check_output(inputs):
    if os.path.lexists(inputs.repo / inputs.output_name):
        raise ValueError(f"{inputs.output_name} already exists; keep or move it before creating a new map")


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


def _scope(inputs, paths, catalog, context=None):
    # Bind the approval to this local scope and full catalog pins, including every file digest.
    return {
        "repo": str(inputs.repo), "cache": str(inputs.cache), "plugin": str(inputs.plugin),
        "allow": inputs.allow, "exclude": inputs.exclude, "vue_major": inputs.vue_major,
        "csharp_context": (str(context.path), context.digest) if context else None,
        "output_name": inputs.output_name,
        "inventory": paths, "catalog": {key: asdict(package) for key, package in catalog.items()},
    }


def _describe(selection, packages, approval=None, draft=None):
    response = {
        "status": "approval_required" if approval is not None else "ready",
        "required": list(selection.required),
        "available": {key: runtime.origin for key, runtime in selection.available.items()},
        "packages": [public_package(package) for package in packages],
    }
    if draft is not None:
        response["csharp_context"] = {
            "mode": "partial" if draft.warnings else "project",
            "targets": [{"project": project, "framework": framework} for project, framework in draft.targets],
            "warnings": list(draft.warnings),
        }
    if approval is not None:
        response["approval_id"] = approval
    print(json.dumps(response, sort_keys=True, ensure_ascii=True), flush=True)


def _source_map(inputs, selection, profiles, context=None):
    from tools.source_map.__main__ import main as source_map

    _check_output(inputs)
    adapters = []
    for name, options in selection.profiles:
        if name == "csharp-roslyn" and context is not None:
            from tools.source_map.adapters.dotnet.csharp.profile import explicit_adapter
            adapters.append(explicit_adapter(options, projects=context.projects))
        else:
            adapters.append(profiles[name].explicit(options))
    command = ["build", "--repo", str(inputs.repo), "--output", str(inputs.repo / inputs.output_name)]
    for flag, paths in (("--allow", inputs.allow), ("--exclude", inputs.exclude)):
        command.extend(f"{flag}={path}" for path in paths)
    result = source_map(command, bundled_adapters=tuple(adapters))
    if result == 0:
        print(f"Created {inputs.output_name}")
    return result


def _execute(mode, args, inputs, program):
    from tools.source_map.adapters.catalog import PROFILES
    from tools.source_map.pipeline.inventory import list_project_metadata, list_source_paths

    def inventory():
        return list_source_paths(inputs.repo, allow=inputs.allow, exclude=inputs.exclude)

    def discover(paths, catalog):
        return select_runtimes(paths, inputs.plugin, inputs.repo, inputs.cache, catalog,
                               PROFILES, program, inputs.vue_major)

    # Step 1. Inspect approved Git paths only. No source bytes are read by the planner.
    paths, catalog = inventory(), load_catalog(inputs.plugin)
    if not paths:
        raise ValueError("No Git-tracked files match the approved scope")
    context = None
    if inputs.csharp_context is not None:
        from tools.source_map.adapters.dotnet.csharp.project_context import load_project_context
        context = load_project_context(inputs.csharp_context, inputs.repo)
        owned = {source for project in context.projects for source in project["paths"]}
        if owned != {path for path in paths if Path(path).suffix.lower() == ".cs"} or not owned:
            raise ValueError("C# context ownership does not match the approved C# source scope")
    selection = discover(paths, catalog)

    def infer_context(source_paths, runtimes):
        ready = runtimes.available.get("roslyn")
        cs_paths = tuple(path for path in source_paths if Path(path).suffix.lower() == ".cs")
        if not cs_paths or inputs.csharp_context is not None or args.csharp_loose or ready is None:
            return None
        metadata = list_project_metadata(inputs.repo)
        if not any(path.lower().endswith(".csproj") for path in metadata):
            return None
        from tools.source_map.adapters.dotnet.csharp.context_discovery import discover_project_context
        reference_folder = Path(ready.options["references"])
        from tools.source_map.adapters.dotnet.csharp.roslyn import _approved_references
        bundled = _approved_references(reference_folder) if reference_folder.name == "net8.0" else ()
        return discover_project_context(inputs.repo, cs_paths, metadata,
                                        program / "dotnet/packs", Path.home() / ".nuget/packages", bundled)

    draft = infer_context(paths, selection)
    if draft is not None:
        context = draft.context()
    if mode == "init":
        if selection.missing:
            raise ValueError(f"Missing runtime: {', '.join(selection.missing)}. Run kb:setup first")
        if draft is not None:
            raise ValueError("Use kb:setup to review automatic C# project context before initializing")
        return _source_map(inputs, selection, PROFILES, context)

    # Step 2. Show exactly what is missing; a plan never downloads or creates cache files.
    unavailable = [name for name in selection.missing
                   if name not in catalog or not offerable(inputs.plugin, catalog[name])]
    if unavailable:
        raise ValueError(
            f"No approved runtime artifact is available for: {', '.join(unavailable)}. "
            "Use a maintained preview bundle or wait for a published runtime package"
        )
    requested = [catalog[name] for name in selection.missing]
    scope = _scope(inputs, paths, catalog, context)
    approval = _fingerprint({
        "scope": scope, "required": selection.required, "missing": selection.missing,
        "csharp_loose": args.csharp_loose,
        "available": {key: asdict(item) for key, item in selection.available.items()},
    })
    if args.approve is not None and not hmac.compare_digest(args.approve.encode("utf-8"), approval.encode("ascii")):
        raise ValueError("The approved runtime plan changed; run kb:setup again for a new plan")
    if (requested or (draft is not None and draft.warnings)) and args.approve is None:
        _describe(selection, requested, approval, draft)
        return APPROVAL_REQUIRED

    # Step 3. Only an exact, explicit approval reaches the installer.
    for package in requested:
        install_package(inputs.cache, inputs.plugin / "runtime", package)

    # Step 4. Recheck the scope and verified runtimes, then use the same init path.
    new_paths, new_catalog = inventory(), load_catalog(inputs.plugin)
    if context is not None:
        if inputs.csharp_context is not None:
            context = load_project_context(context.path, inputs.repo)
        else:
            draft = infer_context(new_paths, selection)
            context = draft.context() if draft else None
    if _scope(inputs, new_paths, new_catalog, context) != scope:
        raise ValueError("The approved runtime plan changed before initialization; run kb:setup again")
    selection = discover(new_paths, new_catalog)
    if selection.missing:
        raise ValueError(f"Required runtime verification failed: {', '.join(selection.missing)}")
    if "roslyn" in {package.id for package in requested} and context is None and not args.csharp_loose:
        # A just-installed compiler may enable a new project-context plan. Replan rather
        # than treating download approval as approval for newly discovered assumptions.
        args.approve = None
        return _execute(mode, args, inputs, program)
    _describe(selection, [], draft=draft)
    return _source_map(inputs, selection, PROFILES, context)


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
