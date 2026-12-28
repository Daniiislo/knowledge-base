"""Build and inspect a local source map without running the scanned project."""

import argparse
import json
from pathlib import Path
from subprocess import CalledProcessError

from tools.source_map.adapters.catalog import PROFILES, load_batch_profiles
from tools.source_map.link import link_maps
from tools.source_map.navigation import find_nodes, walk
from tools.source_map.pipeline.build import build_graph
from tools.source_map.resolution import summarize
from tools.source_map.view import LABELS, create_view


def _json(value: dict) -> str:
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def _read_graph(path: Path) -> dict:
    graph = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(graph, dict) or any(
        not isinstance(graph.get(key), list) for key in ("nodes", "edges")
    ):
        raise ValueError("Expected a source map JSON object with nodes and edges")
    return graph


def _query(graph: dict, symbol: str, direction: str, relation: str | None) -> dict:
    # Return separate matches for duplicate names instead of guessing which one the user meant.
    nodes = {node["id"]: node for node in graph["nodes"]}
    matches = {
        key: {"node": node, "incoming": [], "outgoing": []}
        for key, node in nodes.items()
        if symbol in (key, node["name"], node.get("qualified_name"))
    }
    for edge in graph["edges"]:
        if relation is not None and edge["relation"] != relation:
            continue
        source, target = edge["source"], edge["target"]
        if direction != "out" and target in matches:
            matches[target]["incoming"].append({"edge": edge, "neighbor": nodes[source]})
        if direction != "in" and source in matches:
            matches[source]["outgoing"].append({"edge": edge, "neighbor": nodes[target]})
    # An omitted site might be a caller of any match, so expose corpus-wide limits.
    return {
        "matches": list(matches.values()),
        "coverage": {
            "diagnostics_available": "diagnostics" in graph,
            "diagnostics": graph.get("diagnostics", []),
            "skipped": graph.get("skipped", []),
            "unresolved_call_sites": sum(
                site.get("resolution") == "unresolved" for site in graph.get("call_sites", [])
            ),
            # The number above mixes library calls with links that are missing, so say what it consists of.
            "resolution_summary": summarize(graph),
        },
    }


def main(argv: list[str] | None = None, *, bundled_adapters=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="write a graph for approved Git-tracked paths")
    build.add_argument("--repo", type=Path, default=Path.cwd())
    build.add_argument("--allow", action="append", required=True, help="repository-relative path; repeat as needed")
    build.add_argument("--exclude", action="append", default=[], help="repository-relative path; repeat as needed")
    build.add_argument("--support-allow", action="append", default=[],
                       help="repository-relative path used only for compilation support; never emitted in the graph")
    build.add_argument("--output", type=Path, required=True, help="new JSON file; never overwritten")
    build.add_argument("--adapter", choices=tuple(PROFILES), help="explicit experimental batch adapter")
    build.add_argument("--adapter-option", action="append", default=[], help="adapter setting key=value")

    query = commands.add_parser("query", help="find an exact symbol and its adjacent edges")
    query.add_argument("--graph", type=Path, required=True)
    query.add_argument("--symbol", required=True, help="exact name, qualified name, or node ID")
    query.add_argument("--direction", choices=("in", "out", "both"), default="both")
    query.add_argument("--relation", help="filter adjacent edges, for example calls")

    find = commands.add_parser("find", help="rank possible entry points for a word or phrase")
    find.add_argument("--graph", type=Path, required=True)
    find.add_argument("--text", required=True)
    find.add_argument("--limit", type=int, default=20)

    follow = commands.add_parser("walk", help="follow relationships from known node IDs within limits")
    follow.add_argument("--graph", type=Path, required=True)
    follow.add_argument("--seed", action="append", required=True, help="node ID; repeat as needed")
    follow.add_argument("--direction", choices=("in", "out", "both"), default="out")
    follow.add_argument("--relation", action="append", default=[], help="repeat as needed; default is all")
    follow.add_argument("--depth", type=int, default=3)
    follow.add_argument("--max-nodes", type=int, default=100)
    follow.add_argument("--max-edges", type=int, default=200)

    view = commands.add_parser("view", help="write one private page that draws the graph and shows each call in its source")
    view.add_argument("--graph", type=Path, required=True)
    view.add_argument("--repo", action="append", required=True, metavar="FOLDER",
                      help="repository that the graph describes; NAME=FOLDER for each repository of a joined graph")
    view.add_argument("--output", type=Path, required=True, help="new HTML file outside the repository, or its docs/kb/code-map.html")
    view.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                      help="leave out matching paths, for example *_test.go; repeat as needed")
    view.add_argument("--language", choices=sorted(LABELS), default="en", help="language of the page labels")

    link = commands.add_parser("link", help="join the maps of several repositories by their HTTP requests and routes")
    link.add_argument("--config", type=Path, required=True,
                      help="JSON file with the map of each repository and the repository behind each server address")
    link.add_argument("--output", type=Path, required=True, help="new JSON file; never overwritten")

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            adapters = bundled_adapters if bundled_adapters is not None else load_batch_profiles(
                args.adapter, args.adapter_option, repo_root=args.repo,
            )
            graph = build_graph(args.repo, allow=tuple(args.allow), exclude=tuple(args.exclude),
                                support_allow=tuple(args.support_allow), batch_adapters=adapters)
            # Use exclusive creation so a generated snapshot cannot replace an existing file.
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(_json(graph))
        elif args.command == "link":
            graph, result = link_maps(args.config)
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(_json(graph))
            print(_json(result), end="")
        else:
            graph = _read_graph(args.graph)
            if args.command == "find":
                result = find_nodes(graph, args.text, args.limit)
            elif args.command == "walk":
                result = walk(graph, args.seed, args.direction, args.relation, args.depth,
                              args.max_nodes, args.max_edges)
            elif args.command == "view":
                result = create_view(graph, args.repo, args.output, exclude=args.exclude, language=args.language)
            else:
                result = _query(graph, args.symbol, args.direction, args.relation)
            print(_json(result), end="")
    except (OSError, ValueError, KeyError, TypeError, CalledProcessError) as error:
        parser.exit(1, f"source map: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
