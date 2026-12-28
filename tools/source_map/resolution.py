"""Count what a saved map settles. Only recorded facts are used, so an older map needs no new scan."""

from collections import Counter


# One vocabulary for all adapters. A reason that is missing here counts as unknown and is never guessed.
CATEGORIES = {
    # The compiler named a declaration in a library that it loaded.
    "external_metadata_target": "external_known", "standard_library_target": "external_known",
    # The call names something outside the scope, but nobody confirmed that it exists there.
    "external_target": "external_reference_unverified", "external_or_unconfigured_module": "external_reference_unverified",
    # Older C# helpers used one reason for a library member and for a member that the compiler adds.
    "external_or_implicit_target": "external_or_implicit_legacy",
    **dict.fromkeys(("outside_scope", "outside_output_scope", "outside_supplied_trees", "batch_target_unavailable"),
                    "outside_scope"),
    **dict.fromkeys(("dynamic_call", "dynamic_or_computed_target", "reassigned_binding", "reassigned_class_member"),
                    "dynamic"),
    **dict.fromkeys(("ambiguous_compiler_target", "multiple_source_declarations", "ambiguous_lexical_binding",
                     "ambiguous_class_member", "ambiguous_constructor"), "ambiguous"),
    # An error stopped the binding. It can come from the source or from a context that is not complete.
    **dict.fromkeys(("call_has_compilation_error", "inapplicable_compiler_candidate", "compiler_diagnostic",
                     "file_has_syntax_errors", "javascript_syntax_not_verified"), "analysis_error"),
    **dict.fromkeys(("missing_type_information", "unknown_build_configuration"), "missing_context"),
    # The source may settle the target, but this adapter does not follow or index it.
    **dict.fromkeys(("implicit_member", "target_declaration_not_indexed", "binding_not_initialized",
                     "binding_target_not_statically_known", "class_member_not_statically_callable",
                     "constructor_target_not_known_as_class", "declaration_file_no_runtime",
                     "declaration_not_callable", "inline_handler", "instance_constructor_not_statically_known",
                     "receiver_not_known_as_class", "runtime_declaration_not_verified", "type_only_binding",
                     "unknown_module_source"), "adapter_limit"),
    **dict.fromkeys(("unresolved", "no_compiler_target", "no_scoped_compiler_target", "no_lexical_binding"), "unknown"),
}
OUTSIDE = ("external_known", "external_reference_unverified", "external_or_implicit_legacy")
# Links that are not calls. Each kind has its own total, so none of them changes the number of calls.
_REFERENCES = ("module_references", "vue_imports", "vue_components", "component_references", "markup_references",
               "source_references", "dot_source_references", "stylesheet_imports", "document_links",
               "project_references", "script_references", "ci_references")


def summarize(graph: dict, callers: set[str] | None = None) -> dict:
    """Count every outcome once, for the whole map or for the given nodes and the files that hold them."""
    nodes = {node["id"]: node for node in graph["nodes"]}
    paths = None if callers is None else {nodes[name].get("path") for name in callers if name in nodes}
    references = {}
    for node in nodes.values():
        for family in _REFERENCES if paths is None or node.get("path") in paths else ():
            for entry in node.get(family, ()):
                row = references.setdefault(family, {"total": 0, "resolved": 0, "unresolved": 0, "reasons": Counter()})
                row["total"] += 1
                if entry.get("resolution") == "resolved":
                    row["resolved"] += 1
                else:
                    row["unresolved"] += 1
                    row["reasons"][entry.get("reason") or "unresolved"] += 1
    if "call_sites" not in graph:
        # Zero would look like a map without calls.
        return {"schema": 1, "calls": {"available": False}, "references": references}

    calls = {"available": True, "total": 0, "resolved_source": 0, "resolved_declaration_only": 0,
             "unresolved": Counter(), "languages": {}}
    for site in graph["call_sites"]:
        if callers is not None and site["caller"] not in callers:
            continue
        language = calls["languages"].setdefault(nodes.get(site["caller"], {}).get("language") or "unknown", {
            "total": 0, "resolved_source": 0, "resolved_declaration_only": 0, "unresolved": Counter(),
            "reasons": Counter(), "kinds": Counter()})
        language["kinds"][site.get("kind", "invocation")] += 1
        for row in (calls, language):
            row["total"] += 1
            if site.get("resolution") != "resolved":
                row["unresolved"][CATEGORIES.get(site.get("reason"), "unknown")] += 1
            elif site.get("target_evidence") == "declaration_only":
                row["resolved_declaration_only"] += 1
            else:
                row["resolved_source"] += 1
        if site.get("resolution") != "resolved":
            language["reasons"][site.get("reason") or "unresolved"] += 1
    return {"schema": 1, "calls": calls, "references": references}
