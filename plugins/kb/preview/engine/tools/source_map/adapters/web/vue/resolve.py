"""Resolve Vue SFC imports and Vue 2 local registration without runtime execution."""

from collections import defaultdict
import posixpath
import re

from tools.source_map.adapters.web.vue.extract import VueFacts
from tools.source_map.models import ResolvedFile


_EXTENSIONS = {".vue", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"}
_PATH_SEGMENT = re.compile(r"[\w. -]+")
_CAMEL = re.compile(r"-([A-Za-z0-9_])")


def _local_target(files: dict[str, dict], source: str, reference: str | None) -> tuple[str | None, str | None]:
    if reference is None or not reference.startswith(("./", "../")):
        return None, "unverified_or_external_module"
    if not all(_PATH_SEGMENT.fullmatch(part) for part in reference.split("/")):
        return None, "non_literal_module"
    target = posixpath.normpath(posixpath.join(posixpath.dirname(source), reference))
    if target in {".", ".."} or target.startswith(("../", "/")):
        return None, "outside_scan_root"
    if posixpath.splitext(target)[1] not in _EXTENSIONS:
        return None, "unsupported_module_extension"
    if target not in files:
        return None, "module_not_in_scan"
    return target, None


def _vue_names(name: str) -> tuple[str, ...]:
    # Mirror Vue 2's lookup direction (tag -> exact/camelized/PascalCase registry key).
    camel = _CAMEL.sub(lambda hit: hit[1].upper(), name)
    return tuple(dict.fromkeys((name, camel, camel[:1].upper() + camel[1:])))


def _edges_for(path: str, facts: VueFacts, files: dict[str, dict],
               vue_inventory: dict[str, VueFacts]) -> list[dict]:
    source = files[path]
    edges: list[dict] = []
    module_notes: list[dict] = []
    template_notes: list[dict] = []
    bindings: dict[str, list[tuple[str | None, str | None]]] = defaultdict(list)

    def edge(kind: str, target: str, location: tuple[int, int], **metadata) -> None:
        line, column = location
        edges.append({"source": source["id"], "target": files[target]["id"], "path": path,
                      "relation": kind, "line": line, "byte_column": column, "confidence": "INFERRED",
                      **metadata})

    for reference in facts.imports:
        target, reason = _local_target(files, path, reference.specifier)
        line, column = reference.location
        note = {"line": line, "byte_column": column}
        if reference.type_only:
            note["type_only"] = True
        if target is None:
            note.update(resolution="unresolved", reason=reason)
        else:
            note.update(resolution="resolved", target=files[target]["id"])
            edge("vue_import", target, reference.location, **({"type_only": True} if reference.type_only else {}))
        if reference.default_binding is not None and not reference.type_only:
            bindings[reference.default_binding].append((target, reason))
        module_notes.append(note)

    for tag in facts.tags:
        line, column = tag.location
        note = {"tag": tag.name, "line": line, "byte_column": column}
        if tag.conditional:
            note["conditional"] = True
        target = None
        registrations = facts.registrations
        if facts.malformed:
            reason = "template_not_verified"
        elif tag.reason is not None:
            reason = tag.reason
        elif registrations is None:
            reason = "script_registration_not_verified"
        else:
            names = _vue_names(tag.name)
            if facts.compiler_version is not None:
                # Resolve exact spelling before Vue’s camel/Pascal variants, never across duplicate keys.
                names = tuple(name for name in names if name in registrations)[:1]
            candidates = [entry for name in names for entry in registrations.get(name, [])]
            if len(candidates) != 1:
                reason = "ambiguous_local_registration" if candidates else "no_local_registration"
            else:
                register = candidates[0]
                imports = bindings.get(register.binding, [])
                if register.binding is None:
                    reason = "dynamic_local_registration"
                elif len(imports) != 1:
                    reason = "ambiguous_local_import" if imports else "no_default_vue_import"
                else:
                    target, reason = imports[0]
                    if target is not None and files[target].get("language") != "vue":
                        target, reason = None, "import_target_not_a_vue_file"
                    if target is not None and facts.compiler_version is not None:
                        destination = vue_inventory.get(target)
                        if (destination is None or destination.compiler_version != facts.compiler_version
                                or destination.malformed or not destination.blocks):
                            target, reason = None, "vue_target_not_verified"
                    if target is not None:
                        reg_line, reg_column = register.location
                        note.update(registration_name=register.name, registration_line=reg_line,
                                    registration_byte_column=reg_column)
        if target is None:
            note.update(resolution="unresolved", reason=reason)
        else:
            note.update(resolution="resolved", target=files[target]["id"])
            evidence = {key: value for key, value in note.items() if key.startswith("registration_")}
            if tag.conditional:
                evidence["conditional"] = True
            edge("uses_vue_component", target, tag.location, **evidence)
        template_notes.append(note)

    if facts.blocks:
        source["vue_blocks"] = [
            {"kind": block.kind, "line": block.location[0], "byte_column": block.location[1], "status": block.status}
            for block in facts.blocks
        ]
    if module_notes:
        source["vue_imports"] = module_notes
    if template_notes:
        source["vue_components"] = template_notes
    return edges


def resolve_files(graph: dict, files: list[ResolvedFile]) -> list[dict]:
    """Bind against exact authorized graph inventory paths, never the bundler."""
    by_path = {node["path"]: node for node in graph["nodes"] if node["kind"] == "file"}
    edges = []
    vue_inventory = {file.path: file.facts.resolver_data for file in files
                     if isinstance(file.facts.resolver_data, VueFacts)}
    for path, facts in vue_inventory.items():
        edges.extend(_edges_for(path, facts, by_path, vue_inventory))
    return edges
