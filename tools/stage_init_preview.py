"""Assemble an unpublished local marketplace from pre-approved Windows inputs."""

import argparse

from importlib import metadata
import json
import re
from pathlib import Path
import shutil
import sys


# Support invocation by script path or as a tools module.
if __package__:
    from .build_runtime_packages import _digest, real_path
else:
    from build_runtime_packages import _digest, real_path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.source_map.adapters.dotnet.csharp.package_references import archive_members, load_pins  # noqa: E402

PACKAGE_NAMES = ("tree_sitter", "tree_sitter_c_sharp", "tree_sitter_typescript")


# Stage only the chosen Vue compiler and its pinned npm dependency closure.
VUE_PACKAGES = {"2": ("vue-template-compiler", "2.6.14"),
                "3": ("@vue/compiler-sfc", "3.5.13")}
NPM_NAME = re.compile(r"(?:@[a-z0-9_.-]+/)?[a-z0-9_.-]+", re.ASCII)


def vue_dependencies(pack: Path, major: str) -> list[tuple[str, Path]]:
    selected, version = VUE_PACKAGES[major]
    lock = json.loads((pack / "package-lock.json").read_text(encoding="utf-8"))
    if lock.get("lockfileVersion") != 3 or not isinstance(lock.get("packages"), dict):
        raise ValueError("Use the approved flat npm lockfile for the Vue preview")
    modules = (pack / "node_modules").resolve(strict=True)
    if modules != pack / "node_modules" or not modules.is_dir():
        raise ValueError("Vue preview node_modules must be a real directory in the approved pack")
    selected_paths = {}
    pending = [selected]
    while pending:
        name = pending.pop()
        if name in selected_paths:
            continue
        if (not NPM_NAME.fullmatch(name)
                or any(part in {".", ".."} for part in name.split("/"))):
            raise ValueError("Invalid package name in the approved Vue lock")
        entry = lock["packages"].get(f"node_modules/{name}", {})
        url = entry.get("resolved", "")
        integrity = entry.get("integrity", "")
        if (not url.startswith("https://registry.npmjs.org/")
                or not re.fullmatch(r"sha(?:1|512)-[A-Za-z0-9+/]+={0,2}", integrity)
                or entry.get("link")):
            raise ValueError(f"Unapproved Vue package entry: {name}")
        src = modules / name
        if src.resolve(strict=True) != src or not src.is_dir():
            raise ValueError(f"Vue package must be a real directory: {name}")
        meta = json.loads((src / "package.json").read_text(encoding="utf-8"))
        if (meta.get("name"), meta.get("version")) != (name, entry.get("version")):
            raise ValueError(f"Installed Vue package does not match lock: {name}")
        if (name == selected and meta["version"] != version
                or meta.get("dependencies", {}) != entry.get("dependencies", {})
                or meta.get("optionalDependencies")):
            raise ValueError(f"Unapproved dependency layout or version: {name}")
        selected_paths[name] = src
        pending.extend(entry.get("dependencies", {}))
    return sorted(selected_paths.items())


def ignore_vue_links(folder: str, names: list[str]) -> set[str]:
    # The pinned trial lock is flat. Do not copy .bin wrappers, caches or nested packages.
    ignored = {"node_modules", "__pycache__"}.intersection(names)
    for name in names:
        child = Path(folder) / name
        if child.is_symlink() or child.is_junction():
            raise ValueError(f"Unexpected link in approved Vue package: {name}")
    return ignored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--site-packages", type=Path, required=True)
    parser.add_argument("--runtime-catalog", type=Path, help="stage a slim plugin with a reviewed runtime catalog")
    parser.add_argument("--reference-catalog", type=Path,
                        help="add a reviewed references.json; matching archives in its assets folder are bundled")
    parser.add_argument("--roslyn-bundle", type=Path)
    parser.add_argument("--node-bundle", type=Path)
    parser.add_argument("--typescript-package", type=Path)
    parser.add_argument("--vue-compiler-pack", type=Path)
    parser.add_argument("--vue-major", choices=tuple(VUE_PACKAGES))
    args = parser.parse_args()
    destination = args.destination.resolve()
    installed = args.site_packages.resolve()
    roslyn = args.roslyn_bundle.resolve() if args.roslyn_bundle else None
    node = args.node_bundle.resolve() if args.node_bundle else None
    typescript = args.typescript_package.resolve() if args.typescript_package else None
    vue_pack = args.vue_compiler_pack.resolve() if args.vue_compiler_pack else None
    if bool(vue_pack) != bool(args.vue_major) or (vue_pack and not (node and typescript)):
        parser.error("Select a Vue major, its approved package tree, and the Node + TypeScript pair")
    try:
        vue_packages = vue_dependencies(vue_pack, args.vue_major) if vue_pack else []
    except (OSError, TypeError, ValueError) as exc:
        parser.error(f"Invalid Vue compiler pack: {exc}")
    if args.runtime_catalog and (roslyn or node or typescript or vue_pack):
        parser.error("The slim runtime catalog cannot be combined with embedded compiler bundles")
    if bool(node) != bool(typescript) or not (roslyn or node or args.runtime_catalog):
        parser.error("Select Roslyn, a Node + TypeScript pair, or both")
    if sys.platform != "win32" or sys.version_info[:2] != (3, 14):
        parser.error("Use Windows with the project's Python 3.14 environment")
    if (destination.exists() or destination.is_relative_to(ROOT)
            or any(destination.is_relative_to(item) for item in (installed, roslyn, node, typescript, vue_pack) if item)):
        parser.error("Use a new destination outside the checkout and input directories")
    if roslyn and not all((roslyn / name).is_file()
                          for name in ("RoslynHelper.exe", "coreclr.dll", "refs/net8.0/System.Runtime.dll")):
        parser.error("Use the approved self-contained Roslyn bundle with .NET 8 references")

    if node and typescript:
        for folder, files in ((node, ("node.exe", "LICENSE")),
                              (typescript, ("package.json", "LICENSE.txt", "ThirdPartyNoticeText.txt",
                                            "lib/typescript.js", "lib/lib.es2022.full.d.ts"))):
            if not all((folder / name).is_file() for name in files):
                parser.error("Use approved official Node and TypeScript bundles with notices")
        package = json.loads((typescript / "package.json").read_text(encoding="utf-8"))
        if (package.get("name"), package.get("version")) != ("typescript", "5.9.3"):
            parser.error("Use the approved TypeScript 5.9.3 trial package")

    # Preserve the reviewed dependency versions and their accompanying notices.
    requirements = (ROOT / "tools/source_map/requirements.txt").read_text().splitlines()
    allowed = dict(line.split("==") for line in requirements if line.strip())
    installed_metadata = {d.metadata["Name"].lower().replace("_", "-"): d
                          for d in metadata.distributions(path=[str(installed)])}
    package_paths = []
    for name in PACKAGE_NAMES:
        dist = installed_metadata.get(name.replace("_", "-"))
        folders = [p for p in installed.glob(f"{name}-*.dist-info") if p.is_dir()]
        if (dist is None or dist.version != allowed[name.replace("_", "-")]
                or len(folders) != 1 or not (installed / name).is_dir()):
            parser.error(f"Missing pinned package or metadata for {name}")
        package_paths.extend((installed / name, folders[0]))

    # Copy only named offline archives, never the entire maintainer output folder.
    assets = {}
    if args.runtime_catalog:
        try:
            catalog = real_path(args.runtime_catalog, directory=False)
            if catalog.name != "catalog.json" or destination.is_relative_to(catalog.parent):
                raise ValueError("Use a separately built runtime/catalog.json input")
            runtime = json.loads(catalog.read_text(encoding="utf-8"))
            if runtime.get("schema") != 1 or not isinstance(runtime.get("packages"), list):
                raise ValueError("Expected a schema-1 runtime catalog")
            for package in runtime["packages"]:
                source = package["source"]
                if source.startswith("assets/"):
                    if not re.fullmatch(r"assets/[A-Za-z0-9_.-]+\.zip", source):
                        raise ValueError("Invalid local asset path in runtime catalog")
                    asset = real_path(catalog.parent / source, directory=False)
                    if asset.stat().st_size != package["size"] or _digest(asset) != package["sha256"]:
                        raise ValueError("Local asset size or hash differs from runtime catalog")
                    assets[source] = asset
        except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
            parser.error(f"Invalid runtime catalog: {exc}")

    # Compile references follow the same rule: a reviewed list, and only archives that match it.
    reference_assets = []
    if args.reference_catalog:
        try:
            references = real_path(args.reference_catalog, directory=False)
            if references.name != "references.json" or destination.is_relative_to(references.parent):
                raise ValueError("Use a separately reviewed references.json input")
            for pin in load_pins(references).values():
                archive = references.parent / "assets" / pin.filename
                if archive.exists():
                    archive_members(real_path(archive, directory=False).read_bytes(), pin)
                    reference_assets.append(archive)
        except (OSError, ValueError) as exc:
            parser.error(f"Invalid reference catalog: {exc}")

    destination.mkdir()
    for marketplace in (".agents/plugins", ".claude-plugin"):
        target = destination / marketplace
        target.mkdir(parents=True)
        manifest = ROOT / marketplace / "marketplace.json"
        if marketplace == ".agents/plugins":
            # A staged marketplace installs its own payload, not the published package.
            catalog_data = json.loads(manifest.read_text(encoding="utf-8"))
            entry = next(entry for entry in catalog_data["plugins"] if entry["name"] == "kb")
            entry["source"] = {"source": "local", "path": "./plugins/kb"}
            (target / "marketplace.json").write_text(
                json.dumps(catalog_data, indent=2) + "\n", encoding="utf-8"
            )
        else:
            shutil.copy2(manifest, target / "marketplace.json")
    plugin = destination / "plugins/kb"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(ROOT / "plugins/kb", plugin, ignore=ignore)
    if args.runtime_catalog:
        runtime = plugin / "runtime"
        runtime.mkdir(exist_ok=True)
        shutil.copy2(catalog, runtime / "catalog.json")
        if assets:
            (runtime / "assets").mkdir()
        for relative, asset in sorted(assets.items()):
            shutil.copy2(asset, runtime / relative)
    if args.reference_catalog:
        shutil.copy2(references, plugin / "runtime/references.json")
        for archive in reference_assets:
            (plugin / "runtime/assets").mkdir(exist_ok=True)
            shutil.copy2(archive, plugin / "runtime/assets" / archive.name)
    preview = plugin / "preview"
    # Keep JS/Vue compiler adapters; only the C# native project source is unnecessary.
    csharp_source = ROOT / "tools/source_map/adapters/dotnet/csharp"
    def engine_ignore(folder: str, names: list[str]) -> set[str]:
        ignored = set(ignore(folder, names))
        if Path(folder) == csharp_source:
            ignored.update({"helper", "compiler"}.intersection(names))
        return ignored

    shutil.copytree(ROOT / "tools/source_map", preview / "engine/tools/source_map", ignore=engine_ignore)
    # Ship the production knowledge engine only; the evaluator and its keys stay with the tester.
    shutil.copytree(ROOT / "tools/knowledge_base", preview / "engine/tools/knowledge_base", ignore=ignore)
    for package in package_paths:
        shutil.copytree(package, preview / "python-packages" / package.name, ignore=ignore)
    if roslyn:
        shutil.copytree(roslyn, preview / "roslyn")
    if node and typescript:
        target = preview / "jsx-compiler"
        target.mkdir()
        shutil.copy2(node / "node.exe", target / "node.exe")
        shutil.copy2(node / "LICENSE", target / "NODE-LICENSE")
        compiler = target / "typescript"
        compiler.mkdir()
        for notice in ("package.json", "LICENSE.txt", "ThirdPartyNoticeText.txt"):
            shutil.copy2(typescript / notice, compiler / notice)
        lib = compiler / "lib"
        lib.mkdir()
        shutil.copy2(typescript / "lib/typescript.js", lib)
        for declaration in (typescript / "lib").glob("lib*.d.ts"):
            shutil.copy2(declaration, lib)
    if vue_packages:
        modules = preview / f"vue-{args.vue_major}" / "node_modules"
        for name, source in vue_packages:
            shutil.copytree(source, modules / name, ignore=ignore_vue_links)
    print(destination)


if __name__ == "__main__":
    main()
