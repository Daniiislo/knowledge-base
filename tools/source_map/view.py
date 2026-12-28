"""Write one private page that draws a saved source map and shows the source line of every call."""

from collections import Counter, defaultdict
from fnmatch import fnmatch
import hashlib
import json
import os
from pathlib import Path
import tempfile

from tools.source_map.pipeline.inventory import list_tracked_paths
from tools.source_map.pipeline.revision import checked_out, matches_blob
from tools.source_map.resolution import OUTSIDE, summarize


# Other declarations, such as a property or a callable variable, are drawn only when a call uses them.
_FUNCTIONS = frozenset({"function", "method", "constructor", "local_function"})
# The one place inside a repository: beside the knowledge base that the team shares through Git.
_SHARED_PAGE = "docs/kb/code-map.html"
# The page there that shows each rule beside its source.
_REVIEW_PAGE = "review.html"
_OWNERSHIP = frozenset({"method", "defines", "declares_local", "property", "field"})

LABELS = {
    "en": {
        "title": "Code map", "review_page": "KB check", "view_all": "Whole map", "view_network": "Network", "view_list": "List",
        "search": "Find a function", "search_none": "No function matches. Try a shorter name.",
        "search_top": "Good places to start",
        "direction_out": "What it calls", "direction_in": "Who calls it", "depth": "Levels",
        "fit": "Fit", "zoom_in": "Zoom in", "zoom_out": "Zoom out",
        "total": "{functions} functions in {files} files, {calls} calls.",
        "help_all": "A dot is a function, a small circle is a file and a large circle is a folder. "
                    "Scroll to zoom. Select a dot to read its code.",
        "help_selected": "{name} calls {out} functions (violet) and is called by {into} (orange). "
                         "Select an empty area to see everything again.",
        "help_network": "{count} functions. Select a box to read its code, a line to see the call, or +N to open more.",
        "network_cut": "Only the first {count} functions are drawn. Choose fewer levels, or start from a closer function.",
        "alone_out": "This function calls no other mapped function.",
        "alone_in": "The map has no caller. A framework, a route or reflection can still call this function.",
        "canvas": "All {functions} functions, grouped by folder. Use the search or the list view with a keyboard.",
        "group_other": "Other folders", "folder_root": "(root)", "count_functions": "{count} functions",
        "current": "Selected function", "callers": "Called by", "callees": "Calls, in source order",
        "behind": "Code behind this interface",
        "implementation": "Implemented by", "implements": "Implements", "through": "Called through {name}",
        "interface": "interface", "line": "line {line}", "see_line": "Show line {line}",
        "unresolved": "{count} more calls have no target in the map",
        "resolution": "The code has {total} calls: {source} reach this source, {outside} leave it, {open} are not settled.",
        "call_at": "Calls {name} at line {lines}",
        "pass_at": "Passes {name} to other code at line {lines}",
        "request_at": "Sends a request to {name} at line {lines}",
        "requests": "Requests between repositories",
        "requests_total": "{linked} HTTP requests reach a route, {open} are not linked.",
        "no_route": "no route receives it", "uncertain_route": "{count} routes can receive it",
        "dynamic_address": "address known only at run time", "not_connected": "server not named in the connection file",
        "back": "Back", "start_here": "Start the network here", "open_target": "Open {name}",
        "open_more": "Open {count} more functions of {name}",
        "changed": "This file changed after the map was built, or it cannot be read. Build the map again to see its code.",
        "code": "Code",
    },
    "vi": {
        "title": "Bản đồ code", "review_page": "Kiểm tra KB", "view_all": "Toàn bộ", "view_network": "Mạng", "view_list": "Danh sách",
        "search": "Tìm hàm", "search_none": "Không có hàm nào khớp. Thử tên ngắn hơn.",
        "search_top": "Nên bắt đầu từ",
        "direction_out": "Nó gọi tới đâu", "direction_in": "Ai gọi tới nó", "depth": "Số tầng",
        "fit": "Vừa khung", "zoom_in": "Phóng to", "zoom_out": "Thu nhỏ",
        "total": "{functions} hàm trong {files} file, {calls} lời gọi.",
        "help_all": "Mỗi chấm là một hàm, vòng nhỏ là file, vòng lớn là thư mục. "
                    "Cuộn để phóng to. Bấm một chấm để đọc code.",
        "help_selected": "{name} gọi tới {out} hàm (đường tím) và được {into} hàm gọi (đường cam). "
                         "Bấm chỗ trống để xem lại toàn bộ.",
        "help_network": "{count} hàm. Bấm ô để đọc code, bấm đường nối để xem dòng gọi, bấm +N để mở thêm.",
        "network_cut": "Chỉ vẽ {count} hàm đầu tiên. Hãy giảm số tầng, hoặc bắt đầu từ một hàm gần hơn.",
        "alone_out": "Hàm này không gọi hàm nào khác có trong map.",
        "alone_in": "Map chưa thấy ai gọi hàm này. Framework, route hoặc reflection vẫn có thể gọi nó.",
        "canvas": "Toàn bộ {functions} hàm, gom theo thư mục. Hãy dùng ô tìm hoặc kiểu danh sách nếu dùng bàn phím.",
        "group_other": "Thư mục khác", "folder_root": "(gốc)", "count_functions": "{count} hàm",
        "current": "Hàm đang xem", "callers": "Ai gọi tới", "callees": "Nó gọi tới, theo thứ tự trong mã",
        "behind": "Code đứng sau interface này",
        "implementation": "Code hiện thực", "implements": "Hiện thực", "through": "Gọi qua {name}",
        "interface": "interface", "line": "dòng {line}", "see_line": "Xem dòng {line}",
        "unresolved": "Còn {count} lời gọi không có đích trong map",
        "resolution": "Trong mã có {total} lời gọi: {source} tới mã trong repo, {outside} ra ngoài, {open} chưa xác định.",
        "call_at": "Gọi {name} ở dòng {lines}",
        "pass_at": "Đưa {name} cho code khác gọi, ở dòng {lines}",
        "request_at": "Gửi yêu cầu tới {name} ở dòng {lines}",
        "requests": "Yêu cầu giữa các repo",
        "requests_total": "{linked} yêu cầu HTTP tới được route, {open} chưa nối được.",
        "no_route": "không có route nào nhận", "uncertain_route": "có {count} route có thể nhận",
        "dynamic_address": "địa chỉ chỉ biết lúc chạy", "not_connected": "chưa khai báo server nào nhận",
        "back": "Quay lại", "start_here": "Xem mạng từ hàm này", "open_target": "Mở {name}",
        "open_more": "Mở thêm {count} hàm của {name}",
        "changed": "File này đã đổi sau khi tạo map, hoặc không đọc được. Hãy tạo lại map để xem code.",
        "code": "Code",
    },
}


def create_view(graph: dict, repos: list[str], output: Path, *, exclude: list[str], language: str) -> dict:
    """Turn the language-neutral map into page data. Nothing here depends on one language or adapter."""
    # A joined map starts each path with the name of its repository.
    joined = list((graph.get("provenance") or {}).get("repositories", ()))
    roots = {}
    for entry in repos:
        name, separator, folder = entry.partition("=") if joined else ("", "=", entry)
        if not separator or joined and name not in joined:
            raise ValueError(f"A joined graph needs --repo NAME=FOLDER with one of these names: {', '.join(joined)}")
        if name in roots:
            raise ValueError(f"The repository {name} is named twice" if joined else "This graph describes one repository")
        roots[name] = Path(folder).resolve(strict=True)
    target = output.parent.resolve(strict=True) / output.name
    # A page that Git shares may quote only its own repository.
    shared = not joined and target == roots[""] / _SHARED_PAGE
    if any(target.is_relative_to(root) for root in roots.values()) and not shared:
        raise ValueError("Write the page outside the repository" + ("" if joined else f" or to {_SHARED_PAGE}")
                         + ", because it contains source text")

    nodes = {node["id"]: node for node in graph["nodes"]
             if "path" in node and not any(fnmatch(node["path"], pattern) for pattern in exclude)}
    calls = [edge for edge in graph["edges"] if edge["relation"] in ("calls", "requests")
             and edge["source"] in nodes and edge["target"] in nodes]
    # Only a joined map knows what became of a request.
    waiting = [call for call in graph.get("http_calls", ()) if call.get("resolution") == "unresolved" and call["caller"] in nodes]
    sites = graph.get("call_sites", [])
    unresolved = [site["caller"] for site in sites if site.get("resolution") == "unresolved" and site["caller"] in nodes]
    named = {name for name, node in nodes.items() if node["kind"] in _FUNCTIONS and not node["name"].startswith("<")}
    if not named:
        raise ValueError("This map has no functions to draw")

    # Positions belong to the mapped bytes, so a file that differs is drawn without its text.
    recorded = (graph.get("provenance") or {}).get("sources", {})
    contents: dict[str, bytes | None] = {}
    for path in dict.fromkeys(node["path"] for node in nodes.values()):
        name, _, relative = path.partition("/") if joined else ("", "", path)
        root, data = roots.get(name), None
        try:
            if root and (root / relative).is_relative_to(root) and (root / relative).resolve(strict=True) == root / relative \
                    and (root / relative).is_file():
                data = (root / relative).read_bytes()
        except OSError:
            pass
        contents[path] = data if data is not None and hashlib.sha256(data).hexdigest() == recorded.get(path) else None
    lines = {path: (data or b"").split(b"\n") for path, data in contents.items()}

    # The map does not say which function contains an unnamed one, such as a click handler. Walk up from its first
    # line to the nearest named function whose block is still open there. Without one, the call belongs to the file.
    whole_file = {node["path"]: name for name, node in nodes.items() if node["kind"] == "file"}
    starts: dict[str, dict[int, str]] = defaultdict(dict)
    for name in nodes:
        if name in named:
            starts[nodes[name]["path"]].setdefault(nodes[name]["line"], name)
    shown = {name: name for name in nodes}
    asking = [call["caller"] for call in waiting]
    for name in {*(edge["source"] for edge in calls), *unresolved, *asking}:
        node = nodes[name]
        if not node["name"].startswith("<"):
            continue
        shown[name] = whole_file[node["path"]]
        limit = None
        for number in range(node["line"], 0, -1):
            line = lines[node["path"]][number - 1] if number <= len(lines[node["path"]]) else b""
            text = line.lstrip(b" \t")
            depth = len(line) - len(text)
            if not text.strip() or limit is not None and depth >= limit:
                continue
            if number in starts[node["path"]]:
                shown[name] = starts[node["path"]][number]
                break
            # A line such as ") => {" continues a statement that starts above it at the same depth.
            limit = depth + 1 if text[:1] in b")}]" else depth
            if limit == 0:
                break

    # A caller that has only unresolved calls is drawn too. Otherwise its count would be missing from the page.
    used = {shown[edge[end]] for edge in calls for end in ("source", "target")} | {shown[name] for name in [*unresolved, *asking]}
    drawn = [name for name in nodes if name in named or name in used]
    number_of = {name: number for number, name in enumerate(drawn)}
    paths = list(dict.fromkeys(nodes[name]["path"] for name in drawn))
    place = {path: number for number, path in enumerate(paths)}
    owners = {edge["target"]: nodes[edge["source"]] for edge in graph["edges"]
              if edge["relation"] in _OWNERSHIP and edge["source"] in nodes}
    missing = Counter(shown[name] for name in unresolved)
    functions = []
    for name in drawn:
        node, owner = nodes[name], owners.get(name)
        label = node["name"]
        if node["kind"] == "constructor":
            label = "new " + (owner or node)["name"]
        elif owner:
            label = f"{owner['name']}.{label}"
        elif node["kind"] == "method":
            # A method can be declared in another file than its type. Its qualified name still holds the type.
            label = ".".join(node.get("qualified_name", label).rsplit(".", 2)[-2:])
        functions.append({"name": label, "file": place[node["path"]], "line": node.get("line", 1),
                          "interface": owner is not None and owner["kind"] == "interface", "unresolved": missing[name]})

    # Mark a called name only where the source really holds it. The page counts UTF-16 units, the map counts bytes.
    called = {(site["path"], site["line"], site["byte_column"]): site["name"] for site in sites}
    rows, passed, requests = [], [], []
    for edge in calls:
        if edge.get("kind") == "method_reference":
            passed.append(len(rows))
        start, column, length = edge.get("byte_column", 0) - 1, 0, 0
        name = called.get((edge["path"], edge["line"], start + 1), "")
        if edge["relation"] == "requests":
            # The name in the source belongs to the function that sends the request, not to the route.
            requests.append(len(rows))
            name = ""
        text = lines[edge["path"]][edge["line"] - 1] if edge["line"] <= len(lines[edge["path"]]) else b""
        if name and start >= 0 and text[start:].startswith(name.encode("utf-8")):
            column = len(text[:start].decode("utf-8", "replace").encode("utf-16-le")) // 2
            length = len(name.encode("utf-16-le")) // 2
        rows.append([number_of[shown[edge["source"]]], number_of[shown[edge["target"]]], edge["line"], column, length])
    implements = [[number_of[edge["source"]], number_of[edge["target"]]] for edge in graph["edges"]
                  if edge["relation"] in ("implements", "overrides") and edge["source"] in named and edge["target"] in named]

    open_requests = []
    for call in waiting:
        address = (call["base"] if call["reason"] == "not_connected" else "") + (call["address"] or "")
        open_requests.append([number_of[shown[call["caller"]]], call["line"], f"{call['method'] or '?'} {address}".strip(),
                              call["reason"], len(call.get("candidates", ()))])

    # A page that Git shares may quote only files that Git already shares.
    if shared and not set(paths) <= set(list_tracked_paths(roots[""])):
        raise ValueError("The map names files that the repository does not track; write the page outside it")
    if shared:
        # Compare the exact bytes already selected for rendering, without running repository filters.
        _, blobs = checked_out(roots[""])
        if blobs is None or any(path not in blobs or (contents[path] is not None
                and not matches_blob(contents[path], blobs[path])) for path in paths):
            raise ValueError("The page quotes source text that is not committed; write the page outside the repository")
    files = [{"path": path, "text": None if contents[path] is None else contents[path].decode("utf-8", "replace")}
             for path in paths]
    summary = summarize(graph, set(nodes))
    counted, resolution = summary["calls"], None
    if counted["available"]:
        outside = sum(counted["unresolved"].get(name, 0) for name in OUTSIDE)
        resolution = {"total": counted["total"], "outside": outside,
                      "source": counted["resolved_source"] + counted["resolved_declaration_only"],
                      "open": sum(counted["unresolved"].values()) - outside}
    # An escaped "<" keeps source text from ending the data block. The page then shows it only as text.
    data = json.dumps({"labels": LABELS[language], "files": files, "functions": functions, "calls": rows,
                       "implements": implements, "passed": passed, "resolution": resolution,
                       "repositories": joined, "requests": requests, "open_requests": open_requests,
                       "review_page": _REVIEW_PAGE if shared and (target.parent / _REVIEW_PAGE).is_file() else None}, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    page = page.replace("{{language}}", language).replace("{{data}}", data)
    if shared:
        # This page is generated, so a new one replaces it, but only after it was written completely.
        handle, name = tempfile.mkstemp(prefix=".code-map-", dir=target.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as working:
                working.write(page)
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)
    else:
        with output.open("x", encoding="utf-8", newline="\n") as created:
            created.write(page)
    return {"status": "created", "functions": len(functions), "calls": len(rows) - len(requests), "unresolved_calls": len(unresolved),
            "requests": len(requests), "open_requests": len(open_requests),
            "files": len(files), "changed_files": sum(entry["text"] is None for entry in files),
            "resolution_summary": summary}
