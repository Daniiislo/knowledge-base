"""Copy the synthetic knowledge fixture into a disposable Git project."""

import base64
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

from tools.knowledge_base.contracts import canonical_digest


FIXTURE = Path(__file__).parent / "fixtures/kb_pilot"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def nupkg(name, files, dependencies="", framework_references=""):
    """Build a synthetic package that also carries files KB must never extract."""
    output = BytesIO()
    fw = f"<frameworkReferences>{framework_references}</frameworkReferences>" if framework_references else ""
    with ZipFile(output, "w") as archive:
        archive.writestr(f"{name}.nuspec", f"<package><metadata><dependencies>"
                                           f"{dependencies}</dependencies>{fw}</metadata></package>")
        for path, body in files.items():
            archive.writestr(path, body)
    return output.getvalue()


def pin(name, version, body, *assets, **changes):
    return {"id": name, "version": version, "size": len(body), "assets": list(assets),
            "sha512": base64.b64encode(hashlib.sha512(body).digest()).decode("ascii"), **changes}


def helper_options():
    """Return the Roslyn helper supplied for tests, with a host when it is a DLL."""
    names = {"helper": "KB_TEST_ROSLYN_HELPER", "references": "KB_TEST_ROSLYN_REFERENCES", "dotnet": "KB_TEST_DOTNET"}
    return {key: os.environ[name] for key, name in names.items() if os.environ.get(name)}


def project_helper_gap():
    """Say why a test that needs a project-aware compiler cannot run, or return None."""
    from tools.source_map.adapters.dotnet.csharp.roslyn import accepts_project_context

    options = helper_options()
    if os.name != "nt" or not {"helper", "references"} <= options.keys():
        return "Provide a Roslyn helper and its references"
    return None if accepts_project_context(options) else "The Roslyn helper does not support C# project context"


CAPABILITY = "archive-notebook"


def claim(name, kind, role, locators, conflicts=(), text=None, decisive=True):
    return {"id": name, "text": text or f"Synthetic statement for {name}.", "kind": kind, "role": role,
            "evidence_ids": sorted({ref.split("#")[0] for ref in locators}), "locator_refs": list(locators),
            "decisive": decisive, "conflicts_with": list(conflicts)}


def draft_for(catalog):
    """One code-only, one document-only, one combined claim, and an explicit conflict."""
    return {
        "schema": 1, "capability_id": CAPABILITY, "source_manifest_digest": canonical_digest(catalog),
        "claims": [
            claim("owner-required", "observed_implementation", "prerequisite", ["code-policy#L17-L17"]),
            claim("retention", "intended_policy", "outcome", ["doc-rule#H2P1"]),
            claim("undo-window", "confirmed_rationale", "description", ["doc-rule#H2P2"], decisive=False),
            claim("no-delegation", "observed_implementation", "blocker", ["code-action#L12-L12", "doc-guide#H0P2"]),
            claim("comments-block", "observed_implementation", "blocker", ["code-policy#L16-L16"],
                  ["comments-allowed"]),
            claim("comments-allowed", "intended_policy", "exception", ["doc-rule#H3P1"], ["comments-block"]),
        ],
        "question_coverage": [
            {"question_id": "Q1", "status": "verified", "claim_ids": ["owner-required"], "gap_ids": []},
            {"question_id": "Q4", "status": "partial", "claim_ids": ["comments-block", "comments-allowed"],
             "gap_ids": ["intent"]},
            {"question_id": "Q6", "status": "not_covered", "claim_ids": [], "gap_ids": ["state"]}],
        "gaps": [{"id": "intent", "text": "No source says which comment rule is current."},
                 {"id": "state", "text": "Current notebook state is not available."}],
    }


def map_for(code, **provenance):
    """A hand-written map of the fixture whose provenance names every version. No compiler is involved."""
    paths = ("src/Action.cs", "src/Policy.cs")
    return {"nodes": [{"id": path, "kind": "file", "name": path, "path": path} for path in paths], "edges": [],
            "skipped": [], "diagnostics": [], "call_sites": [],
            "provenance": {"schema": 2, "code_revision": "a" * 40, "dirty": {"src/Policy.cs": "b" * 64},
                           "sources": {path: sha256(code / path) for path in paths},
                           "scope": {"allow": ["src"], "exclude": []},
                           "context": {"adapters": [{"language": "csharp", "identity": "compiler-1"}],
                                       "digest": "c" * 64},
                           "tool": {"name": "source_map", "digest": "d" * 64}, **provenance}}


def review_for(draft, *, rejected=(), coverage=None, **changes):
    """A synthetic process record; it does not prove that an independent person reviewed anything."""
    from tools.knowledge_base.publish.snapshots import review_page_digest

    approved = [entry["id"] for entry in draft["claims"] if entry["id"] not in rejected]
    review = {"schema": 1, "draft_digest": canonical_digest(draft),
              "source_manifest_digest": draft["source_manifest_digest"],
              "approved_claim_ids": approved, "rejected_claim_ids": list(rejected),
              "reviewed_coverage": draft["question_coverage"] if coverage is None else coverage,
              "reviewer_role": "synthetic-reviewer", "reviewed_page_digest": "0" * 64,
              "reviewed_at": "2026-12-22T00:00:00Z", **changes}
    if "reviewed_page_digest" not in changes:
        review["reviewed_page_digest"] = review_page_digest(draft, review)
    return review


def investigation_for(draft, catalog, **changes):
    """Build a complete private investigation ledger bound to a synthetic draft and catalog."""
    from tools.knowledge_base.sources.catalog import read_source
    from tools.knowledge_base.sources.ingest import blocks

    def first_locator(source: dict) -> str:
        sid = source["id"]
        if source["kind"] != "document":
            return f"{sid}#L1-L1"
        first_block = blocks(read_source(catalog, sid))[0]
        return f"{sid}#H{first_block['heading']}P{first_block['paragraph']}"

    cited_by_source: dict[str, list[str]] = {}
    for entry in draft["claims"]:
        for source_id in entry["evidence_ids"]:
            cited_by_source.setdefault(source_id, []).append(entry["id"])
    sources = []
    for source in catalog["sources"]:
        sid = source["id"]
        citing = sorted(set(cited_by_source.get(sid, ())))
        if citing:
            sources.append({
                "source_id": sid, "sha256": source["sha256"], "disposition": "cited",
                "claim_ids": citing, "gap_ids": [], "inspected_locators": [],
                "reason": f"Cited by {len(citing)} claim(s).",
            })
        else:
            sources.append({
                "source_id": sid, "sha256": source["sha256"], "disposition": "inspected_no_claim",
                "claim_ids": [], "gap_ids": [], "inspected_locators": [first_locator(source)],
                "reason": "Inspected; no additional capability rule required.",
            })
    gap_ids = [gap["id"] for gap in draft["gaps"]]
    has_docs = any(source["kind"] == "document" for source in catalog["sources"])
    first_claim = draft["claims"][0]["id"] if draft["claims"] else None
    first_code = next((s for s in catalog["sources"] if s["kind"] != "document"), None)
    first_doc = next((s for s in catalog["sources"] if s["kind"] == "document"), None)
    code_loc = [first_locator(first_code)] if first_code else []
    doc_loc = [first_locator(first_doc)] if first_doc else []
    dimensions = [
        {"dimension": "prerequisites_permissions", "status": "checked",
         "claim_ids": [first_claim] if first_claim else [], "gap_ids": [], "inspected_locators": code_loc,
         "reason": "Checked action prerequisites and ownership checks."},
        {"dimension": "configuration_settings", "status": "checked",
         "claim_ids": [], "gap_ids": [], "inspected_locators": code_loc or doc_loc,
         "reason": "Checked configuration toggles in approved scope."},
        {"dimension": "blockers_denied_paths", "status": "checked",
         "claim_ids": [first_claim] if first_claim else [], "gap_ids": [], "inspected_locators": code_loc,
         "reason": "Checked denied branches and blockers."},
        {"dimension": "exceptions_bypasses", "status": "checked",
         "claim_ids": [], "gap_ids": [], "inspected_locators": code_loc or doc_loc,
         "reason": "Checked exception and bypass paths."},
        {"dimension": "outcomes_runtime_dependencies", "status": "open_gap" if gap_ids else "checked",
         "claim_ids": [], "gap_ids": gap_ids[:1] if gap_ids else [],
         "inspected_locators": [] if gap_ids else (code_loc or doc_loc),
         "reason": "Runtime state remains an open gap." if gap_ids else "Checked outcomes."},
        {"dimension": "document_policy_rationale", "status": "checked" if has_docs else "not_applicable",
         "claim_ids": [], "gap_ids": [], "inspected_locators": doc_loc if has_docs else [],
         "reason": "Checked approved documents for policy and rationale." if has_docs else "No approved documents."},
        {"dimension": "cross_source_conflicts", "status": "open_gap" if gap_ids else "checked",
         "claim_ids": [], "gap_ids": gap_ids[:1] if gap_ids else [],
         "inspected_locators": [] if gap_ids else (code_loc or doc_loc),
         "reason": "Recorded open conflict gap." if gap_ids else "Checked for cross-source conflicts."},
        {"dimension": "tests_and_verification_limits", "status": "open_gap" if gap_ids else "checked",
         "claim_ids": [], "gap_ids": gap_ids[:1] if gap_ids else [],
         "inspected_locators": [] if gap_ids else (code_loc or doc_loc),
         "reason": "Recorded verification limits." if gap_ids else "Checked approved tests."},
    ]
    base = {
        "schema": 1,
        "capability_id": draft["capability_id"],
        "source_manifest_digest": canonical_digest(catalog),
        "draft_digest": canonical_digest(draft),
        "sources": sources,
        "dimensions": dimensions,
        "omissions_audit": {
            "performed": True,
            "checked_all_documents": True,
            "checked_unmapped_sources": True,
            "checked_denied_and_exception_paths": True,
            "checked_conflicts": True,
            "open_gap_ids": gap_ids,
            "notes": "Completed final omissions audit across all registered sources and decision dimensions.",
        },
    }
    base.update(changes)
    return base


def inherits_windows_permissions(folder: Path) -> bool:
    """Tell whether a folder still takes its access rules from its parent. It works on Windows only."""
    # Python 3.13+ tempfile.mkdtemp sets SE_DACL_PROTECTED on Windows, stripping restricted-token sandbox SIDs.
    import ctypes
    import ctypes.wintypes as wt

    advapi32, descriptor = ctypes.windll.advapi32, ctypes.c_void_p()
    if advapi32.GetNamedSecurityInfoW(str(folder), 1, 0x00000004, None, None, None, None, ctypes.byref(descriptor)):
        raise OSError("The access rules of the folder cannot be read")
    try:
        control, revision = wt.WORD(), wt.DWORD()
        if not advapi32.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise OSError("The access rules of the folder cannot be read")
        return not control.value & 0x1000
    finally:
        ctypes.windll.kernel32.LocalFree(descriptor)


class KnowledgeWorkspace(unittest.TestCase):
    """Each test owns a code repository, a separate document root, and a private folder."""

    @classmethod
    def setUpClass(cls):
        # Build the Git index once per class; every test still gets its own copy to change.
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.template = Path(temporary.name).resolve() / "code"
        shutil.copytree(FIXTURE / "src", cls.template / "src")
        subprocess.run(["git", "-C", str(cls.template), "init", "--quiet", "--template="], check=True)
        subprocess.run(["git", "-C", str(cls.template), "add", "--", "src"], check=True, capture_output=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.code, self.docs = self.root / "code", self.root / "documents"
        self.private = self.root / "private"
        self.private.mkdir()
        shutil.copytree(self.template, self.code)
        shutil.copytree(FIXTURE / "docs", self.docs)

    def manifest(self) -> dict:
        """Fill in machine paths and content hashes that a tracked fixture cannot hold."""
        manifest = json.loads((FIXTURE / "inputs.json").read_text(encoding="utf-8"))
        manifest["roots"] = {"code": str(self.code), "documents": str(self.docs)}
        for source in manifest["sources"]:
            source["sha256"] = sha256(self.path_of(source))
        return manifest

    def path_of(self, source: dict) -> Path:
        return {"code": self.code, "documents": self.docs}[source["root_id"]] / source["relative_path"]

    def write(self, name: str, document: dict) -> Path:
        path = self.private / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def catalog(self, manifest: dict | None = None, name: str = "catalog.json") -> dict:
        from tools.knowledge_base.sources.catalog import load_catalog

        return load_catalog(self.write(name, manifest or self.manifest()))
