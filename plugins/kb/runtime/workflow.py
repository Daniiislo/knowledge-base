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
from .references import CATALOG as REFERENCE_CATALOG, bundled_archive, install_reference
from .requirements import cache_path, load_catalog, offerable, public_package, select_runtimes, system_program_files


KB_FOLDER = "docs/kb"
OUTPUT = f"{KB_FOLDER}/source-map.json"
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
    support_allow: tuple[str, ...] = ()
    replace_map: bool = False


def _args(mode, argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--allow", required=True, action="append")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--support-allow", action="append", default=[],
                        help="repository-relative path approved for C# compilation support only; never emitted in the graph")
    parser.add_argument("--cache", type=Path, help="trusted absolute runtime cache outside the repository and plugin")
    parser.add_argument("--vue-major", choices=("2", "3"), help="select an already prebundled Vue preview")
    parser.add_argument("--csharp-loose", action="store_true",
                        help="explicitly scan C# without project context")
    parser.add_argument("--output-name", default=OUTPUT, help="kb-*.json basename in the project root instead of the shared map")
    parser.add_argument("--replace-map", action="store_true", help="replace the existing map after a code change")
    parser.add_argument("--csharp-context", type=Path,
                        help="reviewed absolute local C# project-context manifest")
    if mode == "setup":
        parser.add_argument("--approve", metavar="ID", help="resume exactly the requested download plan")
        parser.add_argument("--no-reference-downloads", action="store_true",
                            help="plan a partial C# context instead of downloading missing package references")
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
    if args.support_allow and args.csharp_loose:
        raise ValueError("Compilation support requires C# project context, not --csharp-loose")
    repo = args.repo.resolve(strict=True)
    if not repo.is_dir() or plugin.is_relative_to(repo):
        raise ValueError("The installed plugin must be outside the inspected Git repository")
    engine, packages = plugin / "preview/engine", plugin / "preview/python-packages"
    if (any(path.resolve() != path for path in (engine, packages))
            or not (engine / "tools/source_map/__main__.py").is_file()
            or not (packages / "tree_sitter").is_dir()):
        raise ValueError("The preview engine is missing; use an assembled Windows x64 plugin")
    if args.output_name != OUTPUT and not re.fullmatch(r"kb-[a-z0-9][a-z0-9-]{0,79}\.json", args.output_name, re.ASCII):
        raise ValueError("Output must be a new kb-*.json basename")
    inputs = Inputs(plugin, repo, cache_path(args.cache, repo, plugin),
                    tuple(sorted(set(args.allow))), _exclusions(args), args.vue_major,
                    args.csharp_context, args.output_name, tuple(sorted(set(args.support_allow))), args.replace_map)
    _check_output(inputs)
    return inputs, engine, packages


def _exclusions(args):
    """Leave the knowledge base out of its own map, but only when the approved scope would include it."""
    inside = any(KB_FOLDER == path or KB_FOLDER.startswith(path.rstrip("/") + "/") for path in args.allow)
    return tuple(sorted({*args.exclude, *((KB_FOLDER,) if inside else ())}))


def _check_output(inputs):
    output = inputs.repo / inputs.output_name
    if any(folder.exists() and folder.resolve() != folder for folder in output.parents):
        raise ValueError(f"{KB_FOLDER} must not be a link")
    if os.path.lexists(output) and not (inputs.replace_map and output.is_file() and output.resolve() == output):
        raise ValueError(f"{inputs.output_name} already exists; use --replace-map to update it after a code change")


@contextmanager
def _trusted_git(program, inputs):
    # Ignore checkout PATH entries and preexisting Git variables. Disable repo fsmonitor commands.
    # Outside Windows only the map commands get here, and the system folder takes the place of Program Files.
    options = ((program / "Git/cmd/git.exe", program / "Git/bin/git.exe") if sys.platform == "win32"
               else (Path("/usr/bin/git"),))
    git = next((item for item in options if item.resolve() == item and item.is_file()
                and not item.is_relative_to(inputs.repo)), None)
    if git is None:
        raise ValueError("Install trusted Git for Windows in Program Files before continuing" if sys.platform == "win32"
                         else "Install Git at /usr/bin/git before continuing")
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


def _scope(inputs, paths, catalog, context=None, support_inventory=()):
    # Bind approval to Git-tracked scope/support inventory, actual compiled support bytes, and catalog pins.
    compiled_hashes = (context.support_hashes or {}) if context is not None else {}
    return {
        "repo": str(inputs.repo), "cache": str(inputs.cache), "plugin": str(inputs.plugin),
        "allow": inputs.allow, "exclude": inputs.exclude, "support_allow": inputs.support_allow,
        "support_inventory": tuple(support_inventory), "support_hashes": compiled_hashes,
        "vue_major": inputs.vue_major,
        "csharp_context": (str(context.path), context.digest) if context else None,
        "output_name": inputs.output_name, "replace_map": inputs.replace_map,
        "inventory": paths, "catalog": {key: asdict(package) for key, package in catalog.items()},
    }


def _reference_plan(inputs, draft):
    """Show each reviewed download with the origin that would really be used."""
    from tools.source_map.adapters.dotnet.csharp.package_references import load_pins

    pins = load_pins(inputs.plugin / "runtime" / REFERENCE_CATALOG)
    return [{**row, "origin": "bundled" if bundled_archive(inputs.plugin, pins[row["id"], row["version"]])
             else "registry"} for row in draft.downloads]


def _describe(inputs, selection, packages, approval=None, draft=None):
    response = {
        "status": "approval_required" if approval is not None else "ready",
        "required": list(selection.required),
        "available": {key: runtime.origin for key, runtime in selection.available.items()},
        "packages": [public_package(package) for package in packages],
    }
    if draft is not None:
        is_partial = bool(draft.warnings or draft.downloads or draft.unresolved
                          or draft.omitted_metadata or draft.support_proposals)
        response["csharp_context"] = {
            "mode": "partial" if is_partial else "project",
            "targets": [{"project": project, "framework": framework} for project, framework in draft.targets],
            "warnings": list(draft.warnings),
            "downloads": _reference_plan(inputs, draft),
            "unresolved": list(draft.unresolved),
            "omitted_metadata": list(draft.omitted_metadata),
            "support_proposals": list(draft.support_proposals),
            "compilation_support": {
                "allow": list(inputs.support_allow),
                "file_count": len(draft.support_hashes),
                "projects": [row["name"] for row in draft.projects if row.get("support_paths")],
                "digest": _fingerprint(draft.support_hashes) if draft.support_hashes else None,
            },
        }
    if approval is not None:
        response["approval_id"] = approval
    print(json.dumps(response, sort_keys=True, ensure_ascii=True), flush=True)


def _source_map(inputs, selection, profiles, context=None):
    from tools.source_map.__main__ import main as source_map

    _check_output(inputs)
    # Explicit empty compiled support must stay empty; never fall back to raw --support-allow folders.
    compiled_support = (
        tuple(sorted(context.support_hashes)) if (context is not None and context.support_hashes) else ()
    )
    adapters = []
    for name, options in selection.profiles:
        if name == "csharp-roslyn" and context is not None:
            from tools.source_map.adapters.dotnet.csharp.profile import explicit_adapter
            adapters.append(explicit_adapter(
                options, projects=context.projects,
                support_scope=inputs.support_allow if compiled_support else (),
                support_hashes=context.support_hashes if compiled_support else None,
            ))
        else:
            adapters.append(profiles[name].explicit(options))
    output = inputs.repo / inputs.output_name
    output.parent.mkdir(parents=True, exist_ok=True)
    # Build beside the map and swap it in, so a failed run keeps the last good map.
    working = output.with_name(f".{output.name}.new")
    working.unlink(missing_ok=True)
    command = ["build", "--repo", str(inputs.repo), "--output", str(working)]
    for flag, paths in (("--allow", inputs.allow), ("--exclude", inputs.exclude),
                        ("--support-allow", compiled_support)):
        command.extend(f"{flag}={path}" for path in paths)
    try:
        result = source_map(command, bundled_adapters=tuple(adapters))
        if result == 0:
            _check_output(inputs)
            os.replace(working, output)
    finally:
        working.unlink(missing_ok=True)
    if result == 0:
        print(f"Created {inputs.output_name}")
    return result


def _execute(mode, args, inputs, program):
    from tools.source_map.adapters.catalog import PROFILES
    from tools.source_map.pipeline.inventory import (
        list_project_metadata, list_source_paths, list_support_paths, list_tracked_csharp_paths,
    )

    def inventory():
        paths = list_source_paths(inputs.repo, allow=inputs.allow, exclude=inputs.exclude)
        # Git's index includes sparse-omitted files. Do not silently narrow an approved scope
        # or start compiler discovery with inputs that cannot be read from the working tree.
        missing = [path for path in paths if Path(path).suffix.lower() == ".cs"
                   and not os.path.lexists(inputs.repo / path)]
        if missing:
            raise ValueError(
                f"{len(missing)} approved C# files are missing from the working tree. "
                "Materialize the approved folders in your sparse checkout and rerun kb:setup. "
                "No sources were fetched"
            )
        return paths

    def csharp(paths):
        return tuple(path for path in paths if Path(path).suffix.lower() == ".cs")

    def support_inventory(emitted_paths):
        # Read Git-tracked support path names only; metadata selection precedes source hashing.
        if not inputs.support_allow:
            return ()
        found = csharp(list_support_paths(inputs.repo, support_allow=inputs.support_allow,
                                          exclude=inputs.exclude, emitted=emitted_paths))
        if not found:
            raise ValueError("No Git-tracked C# files match the approved compilation-support scope")
        return found

    def needs_projects(paths):
        """Tell whether this scope has C# projects, so the helper must understand project context."""
        from tools.source_map.adapters.dotnet.csharp.context_discovery import project_owners
        if not csharp(paths) or args.csharp_loose:
            return False
        return inputs.csharp_context is not None or bool(
            project_owners(csharp(paths), list_project_metadata(inputs.repo)))

    def discover(paths, catalog, *, csharp_support=False, csharp_private_deps=False):
        return select_runtimes(paths, inputs.plugin, inputs.repo, inputs.cache, catalog,
                               PROFILES, program, inputs.vue_major,
                               needs_projects(paths), csharp_support, csharp_private_deps)

    def references():
        # A new object on every use verifies the cached files again.
        from tools.source_map.adapters.dotnet.csharp.package_references import ReferenceCache, load_pins
        return ReferenceCache(inputs.cache, load_pins(inputs.plugin / "runtime" / REFERENCE_CATALOG),
                              offer=not getattr(args, "no_reference_downloads", False))

    # Step 1. Inspect approved Git paths only. Unapproved or noncompiled sources stay unread.
    paths, catalog = inventory(), load_catalog(inputs.plugin)
    if not paths:
        raise ValueError("No Git-tracked files match the approved scope")
    support_cs = support_inventory(paths)
    context = None
    if inputs.csharp_context is not None:
        from tools.source_map.adapters.dotnet.csharp.project_context import load_project_context
        # Authorize manifest support paths as a validated subset of Git-tracked support inventory BEFORE any read.
        context = load_project_context(
            inputs.csharp_context, inputs.repo, references(), allowed_support_paths=support_cs,
        )
        owned = {source for project in context.projects for source in project["paths"]}
        if owned != {path for path in paths if Path(path).suffix.lower() == ".cs"} or not owned:
            raise ValueError("C# context ownership does not match the approved C# source scope")
    uses_support = bool(context.support_hashes) if context is not None else bool(support_cs)
    uses_private_deps = bool(
        context is not None and any(project.get("private_dependencies") for project in context.projects)
    )
    selection = discover(paths, catalog, csharp_support=uses_support, csharp_private_deps=uses_private_deps)

    def infer_context(source_paths, runtimes, approved_support):
        ready = runtimes.available.get("roslyn")
        cs_paths = csharp(source_paths)
        if not cs_paths or inputs.csharp_context is not None or args.csharp_loose or ready is None:
            return None
        metadata = list_project_metadata(inputs.repo)
        if not any(path.lower().endswith(".csproj") for path in metadata):
            return None
        from tools.source_map.adapters.dotnet.csharp.context_discovery import discover_project_context
        reference_folder = Path(ready.options["references"])
        from tools.source_map.adapters.dotnet.csharp.roslyn import _approved_references
        bundled = _approved_references(reference_folder) if reference_folder.name == "net8.0" else ()
        tracked_cs = list_tracked_csharp_paths(inputs.repo, exclude=inputs.exclude)
        return discover_project_context(inputs.repo, cs_paths, metadata,
                                        program / "dotnet/packs", Path.home() / ".nuget/packages", bundled,
                                        references(), support_sources=approved_support, tracked_sources=tracked_cs,
                                        protos=[path for path in source_paths if path.lower().endswith(".proto")])

    draft = infer_context(paths, selection, support_cs)
    if draft is not None:
        context = draft.context()
        if any(project.get("private_dependencies") for project in draft.projects):
            uses_private_deps = True
            selection = discover(paths, catalog, csharp_support=uses_support, csharp_private_deps=True)
    if mode == "init":
        if selection.incompatible:
            detail = (
                "private C# project dependencies" if uses_private_deps
                else "compilation-support files" if uses_support
                else "C# project context"
            )
            raise ValueError(f"The installed Roslyn helper does not support {detail}. Run kb:setup")
        if selection.missing:
            raise ValueError(f"Missing runtime: {', '.join(selection.missing)}. Run kb:setup first")
        if draft is not None:
            raise ValueError("Use kb:setup to review automatic C# project context before initializing")
        return _source_map(inputs, selection, PROFILES, context)

    # Step 2. Show exactly what is missing; a plan never downloads or creates cache files.
    projects = needs_projects(paths)
    unavailable = [name for name in selection.missing
                   if name not in catalog
                   or not offerable(inputs.plugin, catalog[name],
                                    csharp_projects=projects, csharp_support=uses_support,
                                    csharp_private_deps=uses_private_deps)]
    if uses_private_deps and "roslyn" in unavailable and (selection.incompatible or "roslyn" in catalog):
        raise ValueError(
            "This scope uses private C# project dependencies, but the available Roslyn helper does not support "
            "private C# project dependencies, and this plugin has no compatible helper to offer. Install a plugin "
            "version that includes one. Nothing was downloaded and no map was created"
        )
    if uses_support and "roslyn" in unavailable and (selection.incompatible or "roslyn" in catalog):
        raise ValueError(
            "This scope uses C# compilation-support files, but the available Roslyn helper does not support "
            "compilation-support files, and this plugin has no compatible helper to offer. Install a plugin version "
            "that includes one. Nothing was downloaded and no map was created"
        )
    if projects and "roslyn" in unavailable and (selection.incompatible or "roslyn" in catalog):
        raise ValueError(
            "This scope has C# projects, but the available Roslyn helper does not support project context, and this "
            "plugin has no compatible helper to offer. Install a plugin version that includes one. "
            "Nothing was downloaded and no map was created"
        )
    if unavailable:
        raise ValueError(
            f"No approved runtime artifact is available for: {', '.join(unavailable)}. "
            "Use a maintained preview bundle or wait for a published runtime package"
        )
    requested = [catalog[name] for name in selection.missing]
    scope = _scope(inputs, paths, catalog, context, support_cs)
    approval = _fingerprint({
        "scope": scope, "required": selection.required, "missing": selection.missing,
        "csharp_loose": args.csharp_loose, "references": _reference_plan(inputs, draft) if draft else [],
        "available": {key: asdict(item) for key, item in selection.available.items()},
    })
    if args.approve is not None and not hmac.compare_digest(args.approve.encode("utf-8"), approval.encode("ascii")):
        raise ValueError("The approved runtime plan changed; run kb:setup again for a new plan")
    needs_review = bool(
        requested
        or (draft is not None and (
            draft.warnings or draft.downloads or draft.unresolved
            or draft.omitted_metadata or draft.support_proposals or uses_support
        ))
    )
    if needs_review and args.approve is None:
        _describe(inputs, selection, requested, approval, draft)
        return APPROVAL_REQUIRED

    # Step 3. Only an exact, explicit approval reaches the installer.
    for package in requested:
        install_package(inputs.cache, inputs.plugin / "runtime", package)
    if draft is not None and draft.downloads:
        approved = references()
        for row in draft.downloads:
            install_reference(approved, inputs.plugin, approved.pins[row["id"], row["version"]])
        # The installed references change the compiler context. Plan again, so that any gap they
        # reveal is shown for a new decision, and a complete context continues without a question.
        args.approve = None
        return _execute(mode, args, inputs, program)

    # Step 4. Recheck the scope, support inventory/compiled hashes, and verified runtimes, then init.
    new_paths, new_catalog = inventory(), load_catalog(inputs.plugin)
    new_support_cs = support_inventory(new_paths)
    if context is not None:
        if inputs.csharp_context is not None:
            context = load_project_context(
                context.path, inputs.repo, references(), allowed_support_paths=new_support_cs,
            )
        else:
            draft = infer_context(new_paths, selection, new_support_cs)
            context = draft.context() if draft else None
    if _scope(inputs, new_paths, new_catalog, context, new_support_cs) != scope:
        raise ValueError("The approved runtime plan changed before initialization; run kb:setup again")
    new_private_deps = bool(
        context is not None and any(project.get("private_dependencies") for project in context.projects)
    )
    new_uses_support = bool(context.support_hashes) if context is not None else bool(new_support_cs)
    selection = discover(new_paths, new_catalog, csharp_support=new_uses_support,
                         csharp_private_deps=new_private_deps)
    if selection.missing:
        raise ValueError(f"Required runtime verification failed: {', '.join(selection.missing)}")
    if "roslyn" in {package.id for package in requested} and context is None and not args.csharp_loose:
        # A just-installed compiler may enable a new project-context plan. Replan rather
        # than treating download approval as approval for newly discovered assumptions.
        args.approve = None
        return _execute(mode, args, inputs, program)
    _describe(inputs, selection, [], draft=draft)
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
