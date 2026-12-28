"""Join the finished maps of several repositories and link each HTTP request to the route that receives it."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import re


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_PREFIX = re.compile(r"(?:/[^/?#{}]+)*")
_PART = re.compile(r"[^/]+|(?<=/)(?=/)")
# What a route parameter accepts. None stands for a rule that this command cannot check.
_ACCEPTED = {"integer": r"[+-]?\d+", "boolean": "(?i:true|false)", "letters": "[A-Za-z]+", "version": r"\d[\w.-]*",
             "guid": r"[{(]?[0-9A-Fa-f]{8}(?:-?[0-9A-Fa-f]{4}){3}-?[0-9A-Fa-f]{12}[)}]?", "other": None}


def _receivers(routes: list[tuple[str, str, str, dict]], method: str | None, address: str) -> tuple[list[str], bool]:
    """Return the routes that can receive a request, and whether it is certain that the first one does."""
    wanted = _PART.findall(address.strip("/"))
    certain, possible = [], []
    for verb, pattern, name, rules in routes:
        if method is not None and verb not in (method, "ANY"):
            continue
        parts = _PART.findall(pattern.strip("/"))
        # The last parts of a route can be optional, as in {id?}, or take the whole rest, as in {*path}.
        rest = bool(parts) and parts[-1].startswith("{*")
        parts = parts[:-1] if rest else parts
        omitted = []
        while len(parts) > len(wanted) and parts[-1].endswith("?}"):
            omitted.insert(0, parts[-1])
            parts = parts[:-1]
        if len(parts) > len(wanted) or len(parts) < len(wanted) and not rest:
            continue
        flags = re.IGNORECASE if rules.get("ignore_case") else 0
        rank, sure = [], method is not None
        for have, want in zip(parts, wanted):
            # The pieces of fixed text around the parameters. Without a parameter there is only one piece.
            pieces = re.split(r"\{[^{}]*\}", have)
            limits = [_ACCEPTED.get(rules["accepts"].get(key)) if key in rules.get("accepts", {}) else ".+"
                      for key in re.findall(r"\{([^{}?]*)\??\}", have)]
            shape = re.escape(pieces[0]) + "".join(f"({limit or '.+'})" + re.escape(piece) for limit, piece in zip(limits, pieces[1:]))
            specificity = 0 if len(pieces) == 1 else 1 if any(pieces) or have.strip("{}?") in rules.get("accepts", {}) else 2
            if not want:
                break
            if re.fullmatch(shape, want, flags) and "{}" not in want or re.fullmatch("{}".join(map(re.escape, pieces)), want, flags):
                rank.append(specificity)
                # Nobody checked this text against a rule that is not known.
                sure = sure and None not in limits and not ("{}" in want and any(limit != ".+" for limit in limits))
            elif "{}" in want and (pieces == ["", ""] or re.fullmatch(".*".join(map(re.escape, want.split("{}"))), have, flags)):
                # The run-time value can be this text, but nobody knows.
                rank.append(specificity)
                sure = sure and limits == [".+"]
            else:
                break
        else:
            # ASP.NET ranks the original template, including segments omitted for this request.
            rank.extend(1 if part.strip("{}?") in rules.get("accepts", {}) else 2 for part in omitted)
            if rest:
                rank.append(3)
            # A router prefers fixed text at the first difference. A slash at the end decides only between equals.
            rank.append(pattern.endswith("/") != address.endswith("/"))
            (certain if sure else possible).append((rank, name))
    if not certain:
        return [name for _, name in possible], False
    best = min(rank for rank, _ in certain)
    names = [name for rank, name in certain if rank == best]
    # A dynamic value can pick a competing literal or constrained route at run time.
    alternatives = [name for rank, name in possible if rank <= best]
    return names + alternatives, len(names) == 1 and not alternatives


def link_maps(config_path: Path) -> tuple[dict, dict]:
    """Return the joined map and a summary of what was linked. No repository is opened."""
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not config.keys() <= {"repositories", "connections"}:
        raise ValueError('The connection file must hold only "repositories" and "connections"')
    repositories, connections = config.get("repositories"), config.get("connections", [])
    if not isinstance(repositories, dict) or not repositories or any(
            not _NAME.fullmatch(name) or not isinstance(path, str) for name, path in repositories.items()):
        raise ValueError('"repositories" must name at least one map, with letters, digits, ".", "_" and "-" in each name')
    if not isinstance(connections, list):
        raise ValueError('"connections" must be a list')
    connected = {}
    for entry in connections:
        if (not isinstance(entry, dict) or not {"from", "base", "to"} <= entry.keys() <= {"from", "base", "to", "prefix"}
                or any(not isinstance(value, str) for value in entry.values())):
            raise ValueError('Each connection needs the texts "from", "base" and "to", and can have a "prefix"')
        if not {entry["from"], entry["to"]} <= repositories.keys():
            raise ValueError(f"A connection names an unknown repository: {entry['from']} to {entry['to']}")
        if not _PREFIX.fullmatch(entry.get("prefix", "")):
            raise ValueError(f"A prefix must look like /v1, not {entry['prefix']}")
        if (entry["from"], entry["base"]) in connected:
            raise ValueError(f"The base {entry['base']} of {entry['from']} is connected twice")
        connected[entry["from"], entry["base"]] = entry["to"], entry.get("prefix", "")

    joined = {"nodes": [], "edges": [], "skipped": [], "call_sites": [], "diagnostics": [], "http_calls": []}
    origin, sources, routes, looked = {}, {}, {}, {}
    for name, relative in repositories.items():
        data = (config_path.parent / relative).read_bytes()
        graph = json.loads(data)
        if not isinstance(graph, dict) or any(not isinstance(graph.get(key), list) for key in ("nodes", "edges")):
            raise ValueError(f"The file of {name} is not a source map")
        renamed = {node["id"]: json.dumps([name, *json.loads(node["id"])], separators=(",", ":")) for node in graph["nodes"]}

        # An adapter can keep IDs and paths inside the details of a node, so rename them at any depth.
        def rename(value, key=None):
            if isinstance(value, dict):
                return {inner: rename(item, inner) for inner, item in value.items()}
            if isinstance(value, list):
                return [rename(item, key) for item in value]
            if key in ("path", "target_path") and isinstance(value, str):
                return f"{name}/{value}"
            return renamed.get(value, value) if isinstance(value, str) else value

        for key, entries in joined.items():
            entries.extend(rename(graph.get(key, [])))
        for node in joined["nodes"][-len(graph["nodes"]):] if graph["nodes"] else ():
            node["repository"] = name
        routes[name] = [(*node["name"].split(" ", 1), renamed[node["id"]], node) for node in graph["nodes"] if node["kind"] == "route"]
        looked[name] = "http_calls" in graph
        provenance = graph.get("provenance")
        origin[name] = {"map": hashlib.sha256(data).hexdigest(), "provenance": provenance}
        sources.update({f"{name}/{path}": digest for path, digest in (provenance or {}).get("sources", {}).items()})
    joined["provenance"] = {"repositories": origin, "sources": sources}

    owner = {node["id"]: node["repository"] for node in joined["nodes"]}
    counts = {key: Counter() for key in connected}
    requested, dynamic, missing, open_bases = set(), Counter(), [], {}
    for call in joined["http_calls"]:
        sender, base = owner[call["caller"]], call["base"]
        if base is None:
            dynamic[sender] += 1
            call.update(resolution="unresolved", reason="dynamic_address")
            continue
        if (sender, base) not in connected:
            open_bases.setdefault((sender, base), []).append(call)
            call.update(resolution="unresolved", reason="not_connected")
            continue
        receiver, prefix = connected[sender, base]
        found, certain = _receivers(routes[receiver], call["method"], prefix + call["address"])
        counts[sender, base]["requests"] += 1
        if certain:
            counts[sender, base]["linked"] += 1
            requested.add(found[0])
            call["resolution"] = "resolved"
            joined["edges"].append({
                "source": call["caller"], "target": found[0], "relation": "requests", "path": call["path"],
                "line": call["line"], "byte_column": call["byte_column"], "confidence": "INFERRED",
                **({"conditional": True} if call.get("conditional") else {})})
            continue
        reason = "uncertain_route" if found else "no_route"
        counts[sender, base][reason] += 1
        call.update(resolution="unresolved", reason=reason, **({"candidates": found} if found else {}))
        if not found:
            missing.append({"at": f"{call['path']}:{call['line']}", "to": receiver,
                            "request": f"{call['method'] or 'unknown method'} {call['address']}"})

    # A maintainer decides which server answers. Count what each choice would link, so that the choice is easy to check.
    suggestions = []
    for (sender, base), calls in open_bases.items():
        best = None
        for receiver, known in routes.items():
            patterns = {route: pattern for _, pattern, route, _ in known}
            prefixes = {""}
            for _, pattern, _, _ in known:
                parts = pattern.split("/")
                prefixes |= {"/".join(parts[:end]) for end in (2, 3) if end < len(parts) and "{" not in "".join(parts[:end])}
            for prefix in sorted(prefixes, key=lambda text: (len(text), text)):
                linked = 0
                for call in calls:
                    found, certain = _receivers(known, call["method"], prefix + call["address"])
                    # A route parameter accepts any text, so it is no sign that this is the right server.
                    start = f"{prefix}/{call['address'].split('/')[1]}"
                    linked += certain and f"{patterns[found[0]]}/".casefold().startswith(f"{start}/".casefold())
                if linked and (best is None or linked > best["would_link"]):
                    best = {"to": receiver, "prefix": prefix, "would_link": linked}
        suggestions.append({"from": sender, "base": base, "requests": len(calls), "suggestion": best})

    senders = Counter(owner[call["caller"]] for call in joined["http_calls"])
    summary = {
        "status": "created",
        "repositories": {name: {"requests": senders[name] if looked[name] else None, "routes": len(routes[name]),
                                "routes_requested": sum(route in requested for _, _, route, _ in routes[name])}
                         for name in repositories},
        "connections": [{"from": sender, "base": base, "to": connected[sender, base][0], "prefix": connected[sender, base][1],
                         "requests": 0, "linked": 0, **count} for (sender, base), count in counts.items()],
        "not_connected": suggestions, "dynamic_address": dict(dynamic), "no_route": missing,
    }
    return joined, summary
