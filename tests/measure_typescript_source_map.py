"""Measure the source-map CLI on deterministic synthetic TypeScript projects.

Run from the repository root with the normal development interpreter. Timing
includes process startup; report it, but do not use it as a pass threshold.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter


def _filename(index: int) -> str:
    return f"unit{index}.tsx" if index % 4 == 1 else f"unit{index}.ts"


def _make_corpus(source: Path, count: int) -> set[tuple]:
    expected = set()
    for index in range(count):
        filename = _filename(index)
        symbol = f"call{index}"
        flavor = index % 4
        if flavor in (2, 3):
            previous = index - 1
            content = (
                f'import {{ call{previous} as prior }} from "./unit{previous}";\n'
                f"export function {symbol}() {{ return prior(); }}\n"
            )
            expected.add(((filename, symbol), (_filename(previous), f"call{previous}")))
        elif flavor == 1:
            content = f"export function {symbol}() {{ return <section data-idx={{{index}}}>entry</section>; }}\n"
        else:
            content = f"export function {symbol}() {{ function local() {{ return {index}; }} return local(); }}\n"
            expected.add(((filename, symbol), (filename, "local")))
        (source / filename).write_text(content, encoding="utf-8")
    return expected


def _run(*args: str) -> None:
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def measure(count: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="kb-ts-scale-") as directory:
        root = Path(directory)
        source = root / "src"
        source.mkdir()
        expected = _make_corpus(source, count)
        _run("git", "-C", directory, "init", "--quiet")
        _run("git", "-C", directory, "add", "--", "src")

        measurements = []
        outputs = []
        for output in (root / "first.json", root / "repeat.json"):
            start = perf_counter()
            _run(sys.executable, "-B", "-m", "tools.source_map", "build",
                 "--repo", directory, "--allow", "src", "--output", str(output))
            measurements.append(round(perf_counter() - start, 3))
            outputs.append(output.read_bytes())

        graph = json.loads(outputs[0])
        nodes = {node["id"]: (Path(node.get("path", "")).name, node["name"])
                 for node in graph["nodes"]}
        calls = [(nodes[edge["source"]], nodes[edge["target"]])
                 for edge in graph["edges"] if edge["relation"] == "calls"]
        actual = set(calls)
        return {
            "files": count,
            "expected_calls": len(expected),
            "exact_calls": len(expected & actual),
            "missing_calls": len(expected - actual),
            "wrong_calls": len(actual - expected),
            "duplicate_calls": len(calls) - len(actual),
            "diagnostics": len(graph["diagnostics"]),
            "skipped_files": len(graph["skipped"]),
            "sha256": hashlib.sha256(outputs[0]).hexdigest(),
            "repeatable": outputs[0] == outputs[1],
            "elapsed_seconds": measurements,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, nargs="+", default=(80, 800))
    args = parser.parse_args()
    if any(count < 4 or count > 10_000 for count in args.files):
        parser.error("Each file count must be between 4 and 10,000.")
    errors = ("missing_calls", "wrong_calls", "duplicate_calls", "diagnostics", "skipped_files")
    all_passed = True
    for count in args.files:
        result = measure(count)
        result["passed"] = result["repeatable"] and not any(result[key] for key in errors)
        all_passed = all_passed and result["passed"]
        print(json.dumps(result, sort_keys=True), flush=True)
    return int(not all_passed)


if __name__ == "__main__":
    raise SystemExit(main())
