"""Assemble an unpublished local marketplace from pre-approved Windows inputs."""

import argparse
from importlib import metadata
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAMES = ("tree_sitter", "tree_sitter_c_sharp", "tree_sitter_typescript")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--site-packages", type=Path, required=True)
    parser.add_argument("--roslyn-bundle", type=Path, required=True)
    args = parser.parse_args()
    destination = args.destination.resolve()
    installed = args.site_packages.resolve()
    roslyn = args.roslyn_bundle.resolve()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 14):
        parser.error("Use Windows with the project's Python 3.14 environment")
    if (destination.exists() or destination.is_relative_to(ROOT)
            or destination.is_relative_to(installed) or destination.is_relative_to(roslyn)):
        parser.error("Use a new destination outside the checkout and input directories")
    if not all((roslyn / name).is_file()
               for name in ("RoslynHelper.exe", "coreclr.dll", "refs/net8.0/System.Runtime.dll")):
        parser.error("Use the approved self-contained Roslyn bundle with .NET 8 references")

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

    destination.mkdir()
    for catalog in (".agents/plugins", ".claude-plugin"):
        target = destination / catalog
        target.mkdir(parents=True)
        shutil.copy2(ROOT / catalog / "marketplace.json", target / "marketplace.json")
    plugin = destination / "plugins/kb"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(ROOT / "plugins/kb", plugin, ignore=ignore)
    preview = plugin / "preview"
    # Copy source-map Python code, excluding the helper project and build caches.
    shutil.copytree(ROOT / "tools/source_map", preview / "engine/tools/source_map",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "helper"))
    for package in package_paths:
        shutil.copytree(package, preview / "python-packages" / package.name, ignore=ignore)
    shutil.copytree(roslyn, preview / "roslyn")
    print(destination)


if __name__ == "__main__":
    main()
