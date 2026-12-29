"""Build and inspect a local source map without running the scanned project."""

import argparse
from collections import Counter
import json
from pathlib import Path
from subprocess import CalledProcessError

from tools.source_map.link import link_maps
from tools.source_map.navigation import find_nodes, walk
from tools.source_map.resolution import summarize
from tools.source_map.sources import open_repositories, read_mapped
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


def _placed(entry: dict) -> str:
    """Return the file and line of a node or an edge in the form that editors open."""
    return f"{entry['path']}:{entry['line']}" if "line" in entry else entry.get("path", "")


def _named(graph: dict, symbol: str) -> list[str]:
    """Return the nodes with this ID or exact name. The end of a full name, such as Client.Pay, is also a name.

    A name can be followed by its place, as _labels prints it.
    """
    found = []
    for node in graph["nodes"]:
        name = symbol.removesuffix(f" {_placed(node)}")
        if name in (node["id"], node["name"], node.get("qualified_name")) \
                or (node.get("qualified_name") or "").endswith((f".{name}", f"/{name}")):
            found.append(node["id"])
    return found


def _labels(graph: dict) -> dict[str, str]:
    """Give each node the shortest name that _named finds again, so that a printed name can start the next search."""
    # Every end of a full name is a name of its node, and so it has to be counted.
    ends = Counter()
    for node in graph["nodes"]:
        full = node.get("qualified_name") or ""
        ends.update({node["name"], full, *(full[index + 1:] for index, sign in enumerate(full) if sign in "./")})
    labels = {}
    for node in graph["nodes"]:
        # Folders are added only while the name is not clear, for example in contracts/disk.File.Read.
        parts = node["qualified_name"].split("/") if node.get("qualified_name") else [node["name"]]
        choices = ["/".join(parts[index:]) for index in range(len(parts) - 1, -1, -1)]
        labels[node["id"]] = next((name for name in choices if ends[name] == 1), f"{choices[0]} {_placed(node)}")
    # Two functions without a name can start on one line. Only the ID tells them apart.
    used = Counter(labels.values())
    return {key: label if used[label] == 1 else key for key, label in labels.items()}


def _query(graph: dict, symbol: str, direction: str, relation: str | None) -> dict:
    # Return separate matches for duplicate names instead of guessing which one the user meant.
    nodes = {node["id"]: node for node in graph["nodes"]}
    matches = {key: {"node": nodes[key], "incoming": [], "outgoing": []} for key in _named(graph, symbol)}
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="write a graph for approved Git-tracked paths")
    build.add_argument("--repo", type=Path, default=Path.cwd())
    build.add_argument("--allow", action="append", required=True, help="repository-relative path; repeat as needed")
    build.add_argument("--exclude", action="append", default=[], help="repository-relative path; repeat as needed")
    build.add_argument("--support-allow", action="append", default=[],
                       help="repository-relative path used only for compilation support; never emitted in the graph")
    build.add_argument("--output", type=Path, required=True, help="new JSON file; never overwritten")
    build.add_argument("--adapter", help="explicit experimental batch adapter, for example go-types or jsx-tsx-compiler")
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

    follow = commands.add_parser("walk", help="follow relationships from known nodes within limits")
    follow.add_argument("--graph", type=Path, required=True)
    follow.add_argument("--seed", action="append", required=True, help="node ID, or a name that means one node; repeat as needed")
    follow.add_argument("--direction", choices=("in", "out", "both"), default="out")
    follow.add_argument("--relation", action="append", default=[], help="repeat as needed; default is all")
    follow.add_argument("--behind-interfaces", action="store_true",
                        help="continue from an interface method to the code that implements it, and back when walking in")
    follow.add_argument("--depth", type=int, default=3)
    follow.add_argument("--max-nodes", type=int, default=100)
    follow.add_argument("--max-edges", type=int, default=200)

    for reader in (query, find, follow):
        reader.add_argument("--brief", action="store_true",
                            help="print compact JSON with names, places and counts instead of whole records")
    for reader in (query, follow):
        reader.add_argument("--repo", action="append", default=[], metavar="FOLDER",
                            help="with --brief, show the source line of each step; NAME=FOLDER for a joined graph")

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
    link.add_argument("--output", type=Path, help="new JSON file; never overwritten. Without it, only the summary is printed")
    return parser


def main(argv: list[str] | None = None, *, bundled_adapters=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            # Only a scan needs the parser packages. A reader of a finished map works without them.
            from tools.source_map.adapters.catalog import load_batch_profiles
            from tools.source_map.pipeline.build import build_graph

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
            if args.output is None:
                result["status"] = "checked"
            else:
                with args.output.open("x", encoding="utf-8", newline="\n") as output:
                    output.write(_json(graph))
            print(_json(result), end="")
        else:
            graph = _read_graph(args.graph)
            if args.command == "find":
                result = find_nodes(graph, args.text, args.limit)
            elif args.command == "walk":
                seeds = []
                for seed in args.seed:
                    found = _named(graph, seed)
                    if len(found) != 1:
                        raise ValueError(f"The graph has no node called {seed}; use find to search" if not found else
                                         f"{len(found)} nodes are called {seed}; use one of these names: "
                                         + "; ".join(_labels(graph)[key] for key in found[:10]))
                    seeds += found
                result = walk(graph, seeds, args.direction, args.relation, args.depth,
                              args.max_nodes, args.max_edges, args.behind_interfaces)
            elif args.command == "view":
                result = create_view(graph, args.repo, args.output, exclude=args.exclude, language=args.language)
            else:
                result = _query(graph, args.symbol, args.direction, args.relation)
            if getattr(args, "brief", False):
                # A reader needs the name and the place of each step. The line itself often answers the question, so that
                # nobody has to open the file.
                joined, roots = open_repositories(graph, getattr(args, "repo", []))
                texts, labels = {}, _labels(graph)

                def step(edge, **shown):
                    path = edge.get("path")
                    if roots and path not in texts:
                        texts[path] = path and read_mapped(graph, joined, roots, path)
                    lines = (texts.get(path) or b"").split(b"\n")
                    code = lines[edge["line"] - 1].decode("utf-8", "replace").strip()[:160] if 0 < edge.get("line", 0) <= len(lines) else ""
                    return {**shown, "relation": edge["relation"], "at": _placed(edge), **({"code": code} if code else {})}

                scope = result.get("coverage", result.get("scope"))
                short = {key: Counter(entry["reason"] for entry in scope[key]) for key in ("diagnostics", "skipped")}
                if args.command == "query":
                    short.update(unresolved_call_sites=scope["unresolved_call_sites"], matches=[
                        {"name": labels[match["node"]["id"]], "at": _placed(match["node"]), "kind": match["node"]["kind"], **{
                            side: [step(entry["edge"], name=labels[entry["neighbor"]["id"]], defined=_placed(entry["neighbor"]))
                                   for entry in match[side] if args.relation or entry["edge"]["relation"] != "contains"]
                            for side in ("incoming", "outgoing")}} for match in result["matches"]])
                elif args.command == "find":
                    short.update(total=result["total"], truncated=result["truncated"], code_revision=scope["code_revision"], matches=[
                        {"name": labels[match["node"]["id"]], "at": _placed(match["node"]), "kind": match["node"]["kind"], "match": match["match"]}
                        for match in result["matches"]])
                else:
                    shown = {entry["node"]["id"] for entry in result["nodes"]}
                    short.update(
                        truncated=result["truncated"], truncated_by=result["truncated_by"], code_revision=scope["code_revision"],
                        missing_endpoints=len(result["missing_endpoints"]), unresolved=Counter(site["reason"] for site in result["unresolved"]),
                        nodes=[{"name": labels[entry["node"]["id"]], "at": _placed(entry["node"]), "depth": entry["depth"]}
                               for entry in result["nodes"]],
                        edges=[step(edge, **{"from": labels[edge["source"]], "to": labels[edge["target"]]})
                               for edge in result["edges"] if edge["source"] in shown and edge["target"] in shown])
                if roots:
                    # A joined map starts each path with the name of its repository.
                    short.update({"changed_files": 0, **Counter(
                        "files_without_folder" if joined and path.partition("/")[0] not in roots else "changed_files"
                        for path, text in texts.items() if path and text is None)})
                print(json.dumps(short, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            else:
                if args.command != "view" and getattr(args, "repo", []):
                    raise ValueError("Use --repo together with --brief, which shows the source lines")
                print(_json(result), end="")
    except (OSError, ValueError, KeyError, TypeError, CalledProcessError) as error:
        parser.exit(1, f"source map: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
