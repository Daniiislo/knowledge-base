"""Find entry points and follow bounded relationships in a saved source map."""

import re
from unicodedata import normalize

from tools.source_map.resolution import summarize


_TOKEN = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_WORD = re.compile(r"[^\W_]+")
# English words that carry no topic. They must not decide whether a page or symbol is relevant.
_COMMON = frozenset("""a an and any are as at be been being but by can could did do does for from had has have how i if
in into is it its may me might must my no not of on or our should so than that the their them then there these they this
those to under was we were what when where which who whom whose why will with would you your s t""".split())
_OWNERSHIP = frozenset({"method", "defines", "declares_local"})
_MATCH_ORDER = ("exact", "name", "path")


def tokens(value: str) -> set[str]:
    """Split identifiers and prose into comparable lower-case words."""
    words = _WORD.findall(normalize("NFC", value))
    # Camel case is split for ASCII names; an accented word stays whole instead of breaking at each accent.
    return {part.lower() for word in words for part in (_TOKEN.findall(word) if word.isascii() else (word,))}


def search_words(value: str) -> set[str]:
    """Return the words of a question or phrase that can identify a topic."""
    return tokens(value) - _COMMON


def _positive(**limits: int) -> None:
    for label, value in limits.items():
        if type(value) is not int or value < 1:
            raise ValueError(f"{label} must be a positive integer")


def _scope(graph: dict, paths: set[str] | None = None) -> dict:
    """Describe what the map cannot establish, limited to the visited files when known."""
    provenance = graph.get("provenance")
    diagnostics = graph.get("diagnostics", [])
    if paths is not None:
        diagnostics = [entry for entry in diagnostics if entry["path"] in paths]
    return {"freshness": "recorded" if provenance else "unknown",
            "code_revision": provenance.get("code_revision") if provenance else None,
            "diagnostics": diagnostics, "skipped": graph.get("skipped", [])}


def _owners(graph: dict, nodes: dict[str, dict]) -> dict[str, list[str]]:
    owners: dict[str, set[str]] = {}
    for edge in graph["edges"]:
        if edge["relation"] in _OWNERSHIP and edge["source"] in nodes:
            owners.setdefault(edge["target"], set()).add(nodes[edge["source"]]["name"])
    return {name: sorted(values) for name, values in owners.items()}


def find_nodes(graph: dict, text: str, limit: int = 20) -> dict:
    """Rank exact names first, then word overlap in names and owners, then paths."""
    _positive(limit=limit)
    # A symbol may consist of common words only, so keep them when nothing else is left.
    wanted = search_words(text) or tokens(text)
    if not text.strip():
        raise ValueError("Search text must not be empty")
    nodes = {node["id"]: node for node in graph["nodes"]}
    owners = _owners(graph, nodes)
    ranked = []
    for node in nodes.values():
        name, qualified = node["name"], node.get("qualified_name") or ""
        parents = owners.get(node["id"], [])
        named = len(wanted & tokens(" ".join((name, qualified, *parents))))
        located = len(wanted & tokens(node.get("path", "")))
        if text in (name, qualified, node["id"]):
            match = "exact"
        elif named:
            match = "name"
        elif located:
            match = "path"
        else:
            continue
        ranked.append(((_MATCH_ORDER.index(match), -named, -located, node.get("path", ""), node["id"]),
                       {"node": node, "owners": parents, "match": match}))
    ranked.sort(key=lambda entry: entry[0])
    return {"matches": [entry for _, entry in ranked[:limit]], "total": len(ranked),
            "truncated": len(ranked) > limit, "scope": _scope(graph)}


def walk(graph: dict, seeds: list[str], direction: str, relations: list[str], depth: int = 3,
         max_nodes: int = 100, max_edges: int = 200, behind_interfaces: bool = False) -> dict:
    """Breadth-first traversal that reports every cap, unresolved call, and missing endpoint."""
    _positive(depth=depth, max_nodes=max_nodes, max_edges=max_edges)
    if direction not in ("in", "out", "both"):
        raise ValueError("Direction must be in, out, or both")
    nodes = {node["id"]: node for node in graph["nodes"]}
    seeds = list(dict.fromkeys(seeds))
    if not seeds or any(seed not in nodes for seed in seeds):
        raise ValueError("Every seed must be a node ID in this graph")

    # Edge positions keep parallel evidence apart while preventing repeats inside a cycle.
    adjacent: dict[str, list[tuple[int, str]]] = {}
    for position, edge in enumerate(graph["edges"]):
        forward, backward = direction != "in", direction != "out"
        if behind_interfaces and edge["relation"] in ("implements", "overrides"):
            # The edge starts at the code that runs, but a caller names the interface and reaches that code from there.
            forward, backward = backward, forward
        elif relations and edge["relation"] not in relations:
            continue
        if forward:
            adjacent.setdefault(edge["source"], []).append((position, edge["target"]))
        if backward:
            adjacent.setdefault(edge["target"], []).append((position, edge["source"]))

    depths = {seed: 0 for seed in seeds[:max_nodes]}
    truncated = {"nodes"} if len(seeds) > max_nodes else set()
    used: dict[int, None] = {}
    missing: dict[str, None] = {}
    frontier = list(depths)
    for level in range(1, depth + 2):
        following = []
        for current in frontier:
            for position, neighbor in adjacent.get(current, []):
                if position in used:
                    continue
                # One extra level only checks whether the depth limit hid a relationship.
                if level > depth:
                    truncated.add("depth")
                    continue
                if len(used) >= max_edges:
                    truncated.add("edges")
                    continue
                if neighbor not in nodes:
                    missing[neighbor] = None
                elif neighbor not in depths:
                    if len(depths) >= max_nodes:
                        truncated.add("nodes")
                        continue
                    depths[neighbor] = level
                    following.append(neighbor)
                used[position] = None
        frontier = following

    paths = {nodes[name]["path"] for name in depths if "path" in nodes[name]}
    return {"nodes": [{"node": nodes[name], "depth": level} for name, level in depths.items()],
            "edges": [graph["edges"][position] for position in used],
            "missing_endpoints": list(missing),
            "unresolved": [site for site in graph.get("call_sites", [])
                           if site.get("resolution") == "unresolved" and site["caller"] in depths],
            "resolution_summary": summarize(graph, set(depths)),
            "truncated": bool(truncated), "truncated_by": sorted(truncated), "scope": _scope(graph, paths)}
