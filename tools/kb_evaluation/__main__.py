"""Validate a restricted pilot manifest or write one aggregate gate report."""

import argparse
import json
from pathlib import Path

from tools.kb_evaluation.contracts import load, validate_pilot, validate_records
from tools.kb_evaluation.sessions import schedule, summarize


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="check the frozen run manifest")
    check.add_argument("--manifest", type=Path, required=True)
    report = commands.add_parser("report", help="write a new key-free report")
    report.add_argument("--manifest", type=Path, required=True)
    report.add_argument("--records", type=Path, required=True)
    report.add_argument("--truth", type=Path, required=True, help="tester-held answer keys and graph cases")
    report.add_argument("--graph", type=Path, action="append", default=[], help="source map that was scored; repeat")
    report.add_argument("--output", type=Path, required=True, help="new JSON file; never overwritten")
    args = parser.parse_args(argv)
    try:
        manifest = validate_pilot(load(args.manifest))
        if args.command == "validate":
            print(json.dumps({"status": "valid", "sessions": len(schedule(manifest))}))
            return 0
        result = summarize(manifest, validate_records(load(args.records)), load(args.truth),
                           [load(path) for path in args.graph])
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print(json.dumps({"status": "written", "gates": {k: v["status"] for k, v in result["gates"].items()}}))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        # Type names are enough to diagnose a malformed record without echoing its contents.
        detail = str(error) if type(error) is ValueError else type(error).__name__
        parser.exit(1, f"kb evaluation: {detail}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
