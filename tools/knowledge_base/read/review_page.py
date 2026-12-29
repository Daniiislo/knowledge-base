"""Write one page that shows each drafted or published rule beside the exact text that it cites."""

import json
from pathlib import Path
from textwrap import dedent

from tools.knowledge_base.build.drafts import validate_draft
from tools.knowledge_base.contracts import parse_locator, read_json, validate
from tools.knowledge_base.sources.catalog import load_catalog, private_output, read_source
from tools.knowledge_base.sources.ingest import blocks, locate


# Code is hard to judge without the lines around it. These lines are marked as context on the page.
_CONTEXT_LINES = 3

LABELS = {
    "en": {
        "page_name": "KB check", "code_map": "Code map",
        "view_points": "Needs a decision",
        "points_none": "Nothing needs a decision from a person.",
        "points_help": "Only people who know the project can settle these points. The knowledge base already works "
                       "without them. Answer by number, for example “1 follows the document, skip 2”.",
        "point_conflict": "The sources disagree. Which one is intended?", "point_question": "No source answers this.",
        "point_disputed": "The author and the reviewer read the source differently. This rule was left out.",
        "point_reason": "Reviewer: {reason}", "point_affects": "Affects {count} questions",
        "code_findings": "For developers: places in the code that contradict each other",
        "code_findings_note": "The behavior is known. Often only a comment is out of date.",
        "other_gaps": "Other open matters", "settled_library_or_runtime": "A library or a running system can answer",
        "settled_outside_scope": "A file outside the approved scope can answer",
        "settled_not_recorded": "Not recorded who can answer",
        "view_overview": "Overview", "view_rules": "Rules", "view_links": "Links", "view_sources": "Sources",
        "checked": "Checked automatically",
        "check_citations": "{ok} of {all} citations point to text that exists in the reviewed file",
        "check_sources": "{ok} of {all} source files are unchanged since the rules were written",
        "check_structure": "The draft passes every structure check",
        "check_structure_failed": "The draft fails {count} structure checks",
        "check_structure_skipped": "The structure check needs unchanged sources. Compare the changed files first",
        "limit": "These checks do not judge meaning. Open each rule and compare it with the text beside it.",
        "support": "What the rules rest on",
        "both": "Documents and code", "document": "Documents only", "code": "Code only",
        "both_note": "The rule cites both sides. Check that they say the same thing.",
        "document_note": "The rule cites no code. This does not show that the code lacks it.",
        "code_note": "The rule cites no document. The requirement may be missing or not registered.",
        "all": "All", "conflict": "In conflict", "unconfirmed": "Unconfirmed citation",
        "conflicts": "Where sources disagree", "conflicts_none": "No rules are marked as conflicting.",
        "gaps": "Still unknown", "gaps_none": "No open points are recorded.",
        "conflict_with": "Conflicts with",
        "search": "Search rules", "no_match": "No rule matches. Clear the search or choose another filter.",
        "unassigned": "Not linked to a question", "count_rules": "{count} rules",
        "previous": "Previous rule", "next": "Next rule",
        "lane_comment": "Comment", "lane_document": "Document", "lane_code": "Code",
        "lane_document_empty": "This rule cites no document.", "lane_code_empty": "This rule cites no code.",
        "line": "line {first}", "lines": "lines {first}–{last}",
        "state_changed": "This file changed or cannot be read, so its text is not shown. Compare the versions first.",
        "state_missing": "This citation points to text that does not exist.",
        "links_help": "Point at a document section, a rule or a file to see its links. Open a rule to read the text.",
        "source_ok": "Unchanged", "source_changed": "Changed or unreadable",
        "source_use": "{rules} rules, {citations} citations", "source_unused": "No rule cites this file",
        "source_version": "Version {version}",
        "paragraphs": "Rules use {cited} of {all} paragraphs in this document",
        "unused": "{count} paragraphs in cited sections that no rule uses",
        "unused_note": "Look here for a missing rule. An unused paragraph is not always an error.",
        "kind_observed_implementation": "What the code does", "kind_intended_policy": "What the document requires",
        "kind_confirmed_rationale": "Reason stated in a document",
        "role_prerequisite": "Prerequisite", "role_blocker": "Blocker", "role_exception": "Exception",
        "role_outcome": "Outcome", "role_runtime_dependency": "Runtime dependency", "role_description": "Description",
        "status_verified": "Answered", "status_partial": "Partly answered", "status_not_covered": "Not answered",
        "status_needs_reverification": "Needs another check",
    },
    "vi": {
        "page_name": "Kiểm tra KB", "code_map": "Bản đồ code",
        "view_points": "Cần người quyết định",
        "points_none": "Không có điểm nào cần người quyết định.",
        "points_help": "Chỉ người hiểu dự án mới trả lời được các điểm này. KB vẫn dùng được khi chưa trả lời. "
                       "Hãy trả lời theo số, ví dụ “1 theo tài liệu, bỏ qua 2”.",
        "point_conflict": "Các nguồn nói khác nhau. Bên nào mới là ý định đúng?", "point_question": "Không nguồn nào trả lời.",
        "point_disputed": "Người soạn và người kiểm tra hiểu nguồn khác nhau. Quy tắc này đã bị bỏ ra.",
        "point_reason": "Người kiểm tra: {reason}", "point_affects": "Ảnh hưởng {count} câu hỏi",
        "code_findings": "Cho lập trình viên: các chỗ trong code nói ngược nhau",
        "code_findings_note": "Đã biết code chạy thế nào. Thường chỉ là một chú thích đã cũ.",
        "other_gaps": "Các điểm chưa rõ khác", "settled_library_or_runtime": "Thư viện hoặc hệ thống đang chạy trả lời được",
        "settled_outside_scope": "File ngoài phạm vi đã duyệt trả lời được",
        "settled_not_recorded": "Chưa ghi ai trả lời được",
        "view_overview": "Tổng quan", "view_rules": "Quy tắc", "view_links": "Liên kết", "view_sources": "Nguồn",
        "checked": "Máy đã kiểm tra",
        "check_citations": "{ok}/{all} trích dẫn trỏ tới đoạn có thật trong file đã xem",
        "check_sources": "{ok}/{all} file nguồn chưa đổi từ lúc soạn quy tắc",
        "check_structure": "Bản nháp đạt mọi kiểm tra cấu trúc",
        "check_structure_failed": "Bản nháp có {count} lỗi cấu trúc",
        "check_structure_skipped": "Chưa kiểm tra được cấu trúc vì có nguồn đã đổi. Hãy so các file đã đổi trước",
        "limit": "Máy không biết quy tắc có đúng nghĩa hay không. Hãy mở từng quy tắc và so với đoạn trích bên cạnh.",
        "support": "Quy tắc dựa vào đâu",
        "both": "Tài liệu và code", "document": "Chỉ tài liệu", "code": "Chỉ code",
        "both_note": "Quy tắc trích cả hai bên. Hãy xem hai bên có nói cùng một điều không.",
        "document_note": "Quy tắc không trích code. Điều này không có nghĩa là code chưa làm.",
        "code_note": "Quy tắc không trích tài liệu. Có thể tài liệu chưa nói tới hoặc chưa được đăng ký.",
        "all": "Tất cả", "conflict": "Mâu thuẫn", "unconfirmed": "Trích dẫn chưa xác nhận",
        "conflicts": "Chỗ các nguồn nói khác nhau", "conflicts_none": "Chưa có quy tắc nào được đánh dấu mâu thuẫn.",
        "gaps": "Còn chưa rõ", "gaps_none": "Chưa ghi nhận điểm nào chưa rõ.",
        "conflict_with": "Mâu thuẫn với",
        "search": "Tìm quy tắc", "no_match": "Không có quy tắc nào khớp. Hãy xóa từ khóa hoặc chọn bộ lọc khác.",
        "unassigned": "Chưa gắn với câu hỏi nào", "count_rules": "{count} quy tắc",
        "previous": "Quy tắc trước", "next": "Quy tắc sau",
        "lane_comment": "Chú thích", "lane_document": "Tài liệu", "lane_code": "Code",
        "lane_document_empty": "Quy tắc này không trích tài liệu.", "lane_code_empty": "Quy tắc này không trích code.",
        "line": "dòng {first}", "lines": "dòng {first}–{last}",
        "state_changed": "File đã đổi hoặc không đọc được, nên không hiện nội dung. Hãy so hai phiên bản trước.",
        "state_missing": "Trích dẫn này trỏ tới đoạn không tồn tại.",
        "links_help": "Trỏ vào một mục tài liệu, một quy tắc hoặc một file để thấy các liên kết của nó. "
                      "Bấm vào quy tắc để đọc nội dung.",
        "source_ok": "Chưa đổi", "source_changed": "Đã đổi hoặc không đọc được",
        "source_use": "{rules} quy tắc, {citations} trích dẫn", "source_unused": "Chưa có quy tắc nào trích file này",
        "source_version": "Phiên bản {version}",
        "paragraphs": "Quy tắc dùng {cited}/{all} đoạn của tài liệu này",
        "unused": "{count} đoạn trong các mục đã trích mà chưa quy tắc nào dùng",
        "unused_note": "Hãy tìm quy tắc còn sót ở đây. Một đoạn chưa dùng không hẳn là lỗi.",
        "kind_observed_implementation": "Code đang làm", "kind_intended_policy": "Tài liệu yêu cầu",
        "kind_confirmed_rationale": "Lý do nêu trong tài liệu",
        "role_prerequisite": "Điều kiện", "role_blocker": "Chặn", "role_exception": "Ngoại lệ",
        "role_outcome": "Kết quả", "role_runtime_dependency": "Phụ thuộc lúc chạy", "role_description": "Mô tả",
        "status_verified": "Đã trả lời", "status_partial": "Trả lời một phần", "status_not_covered": "Chưa trả lời",
        "status_needs_reverification": "Cần xác minh lại",
    },
}


def create_review_page(args) -> tuple[int, dict]:
    """Show drafts that nobody published yet. The page is new and stays in a private folder."""
    rules = []
    for catalog_path, draft_path in zip(args.rules[::2], args.rules[1::2]):
        catalog, draft = load_catalog(catalog_path), validate(read_json(draft_path), "draft")
        private_output(args.output, catalog)
        rules.append((catalog, draft, None))
    page, result = render_review_page(rules, args.language or "en")
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(page)
    return 0, result


def render_review_page(rules: list[tuple[dict, dict, dict | None]], language: str,
                       code_map: str | None = None, points: dict | None = None) -> tuple[str, dict]:
    """Collect every rule, citation, and source state of (catalog, draft, review) and return the page.

    A broken draft still produces a page, because the page is where a reviewer looks for the fault.
    With a review, the page shows only what readers see. `code_map` is the page beside it that draws the code.
    With `points`, the page opens with what only a person can settle.
    """
    capabilities = []
    for catalog, draft, review in rules:
        evidence, passages = {}, {}
        for entry in catalog["sources"]:
            try:
                source = evidence[entry["id"]] = read_source(catalog, entry["id"])
            except ValueError:
                # Its current text may not be what the rules were written from, so the page never shows it.
                continue
            if source["kind"] == "document":
                lines = source["text"].splitlines()
                headings: list[tuple[int, str]] = []
                for block in blocks(source):
                    if block["paragraph"] == 0:
                        title = lines[block["start"] - 1].strip()
                        level = len(title) - len(title.lstrip("#"))
                        headings = [*(row for row in headings if row[0] < level), (level, title.strip("#").strip())]
                    # Headings such as "Requirements" repeat, so name the parent too. The document title adds nothing.
                    passages[f"{entry['id']}#H{block['heading']}P{block['paragraph']}"] = {
                        "section": headings[-1][1] if headings else "", "first": block["start"],
                        "parent": headings[-2][1] if len(headings) > 1 and headings[-2][0] > 1 else "",
                        "text": "\n".join(lines[block["start"] - 1:block["end"]])}

        claims, coverage = draft["claims"], draft["question_coverage"]
        if review is not None:
            approved = set(review["approved_claim_ids"])
            claims = [{**claim, "conflicts_with": [name for name in claim["conflicts_with"] if name in approved]}
                      for claim in claims if claim["id"] in approved]
            coverage = review["reviewed_coverage"]
        registered = {entry["id"] for entry in catalog["sources"]}
        # A claim that the reviewer rejected covers nothing, so its paragraphs count as unused again.
        cited = {reference for claim in claims for reference in claim["locator_refs"]}
        citations = {}
        for reference in cited:
            name, form, first, last = parse_locator(reference)
            row = citations[reference] = {"ref": reference, "source": name, "state": "ok"}
            if name not in evidence:
                row["state"] = "changed" if name in registered else "missing"
                continue
            try:
                locate(evidence[name], reference)
            except ValueError:
                row["state"] = "missing"
                continue
            if form == "block":
                row.update(passages[reference])
            else:
                lines, start = evidence[name]["text"].splitlines(), max(1, first - _CONTEXT_LINES)
                row.update(first=start, cited=[first, last],
                           text=dedent("\n".join(lines[start - 1:last + _CONTEXT_LINES])))

        findings, status, unused = [], "sources_changed", []
        if evidence.keys() == registered:
            result = validate_draft(draft, catalog)
            findings, status = result["findings"], result["status"]
            unused = [name for name in passages if not name.endswith("P0") and name not in cited]
        gaps = {gap["id"]: gap["text"] for gap in draft["gaps"]}
        # A long document covers many topics. Only a section that some rule cites is likely to hide a missed rule.
        sections = {reference.rsplit("P", 1)[0] for reference in cited if reference in passages}
        capabilities.append({
            "id": draft["capability_id"], "vocabulary": catalog["vocabulary"], "status": status, "findings": findings,
            "claims": [{**{key: claim[key] for key in ("id", "text", "kind", "role", "conflicts_with")},
                        "refs": [citations[reference] for reference in claim["locator_refs"]]}
                       for claim in claims],
            "questions": [{"id": entry["question_id"], "status": entry["status"], "claims": entry["claim_ids"],
                           "gaps": [gaps[name] for name in entry["gap_ids"]]} for entry in coverage],
            "sources": [{
                "id": entry["id"], "kind": entry["kind"], "label": entry["reader_label"], "path": entry["relative_path"],
                "version": entry["version"], "state": "ok" if entry["id"] in evidence else "changed",
                "paragraphs": sum(name.startswith(f"{entry['id']}#") and not name.endswith("P0") for name in passages),
                "cited_paragraphs": sum(name.startswith(f"{entry['id']}#") and not name.endswith("P0")
                                        for name in cited & passages.keys()),
                "unused": [passages[name] for name in unused
                           if name.startswith(f"{entry['id']}#") and name.rsplit("P", 1)[0] in sections],
            } for entry in catalog["sources"]]})

    # An escaped "<" keeps source text from ending the data block. The page then shows it only as text.
    data = json.dumps({"code_map": code_map, "points": points, "labels": LABELS[language], "capabilities": capabilities},
                      ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    page = page.replace("{{language}}", language).replace("{{data}}", data)
    refs = [entry for capability in capabilities for claim in capability["claims"] for entry in claim["refs"]]
    return page, {"status": "created", "capabilities": len(capabilities),
                  "claims": sum(len(capability["claims"]) for capability in capabilities), "citations": len(refs),
                  "unconfirmed_citations": sum(entry["state"] != "ok" for entry in refs),
                  "changed_sources": sum(source["state"] != "ok" for capability in capabilities
                                         for source in capability["sources"]),
                  **({"points": len(points["points"])} if points is not None else {}),
                  "findings": sum(len(capability["findings"]) for capability in capabilities)}
