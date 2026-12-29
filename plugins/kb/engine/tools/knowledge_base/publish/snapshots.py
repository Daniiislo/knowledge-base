"""Turn an approved review into an immutable, portable snapshot and a local index."""

from collections.abc import Callable
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from unicodedata import normalize
from urllib.parse import unquote

from tools.knowledge_base.build.drafts import validate_draft
from tools.knowledge_base.contracts import (
    NOT_APPLICABLE, SCHEMA, SNAPSHOT_SCHEMA, UNKNOWN, canonical_digest, digest as checked_digest, parse_locator,
    read_json, snapshot_identity, validate, validate_coverage,
)
from tools.knowledge_base.sources.catalog import is_link, read_source
from tools.source_map.identity import package_digest


_ENGINE = Path(__file__).resolve().parents[1]
_SNAPSHOT_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_MARKDOWN = re.compile(r"([\\`*_\[\]<>#|~&]|^[-+=])")
# Web and mail addresses, without the punctuation that ends a sentence.
_ADDRESS = re.compile(r"(?:[a-z][a-z0-9+.-]{0,20}://|www\.|mailto:|[\w.+-]{1,64}@(?=[\w-]+\.))"
                      r"[^\s`|<>\[\]\\]*[^\s`|<>\[\]\\.,;:!?)'\"]", re.IGNORECASE)
# The same addresses written without a scheme: a host name, an IP address, or a host with a port.
_HOST = re.compile(r"(?<![\w.@-])(?:(?:[\w-]+\.)+[a-z][\w-]+(?![\w-])|\d{1,3}(?:\.\d{1,3}){3}|[\w-]+(?=:\d{2,5}/))"
                   r"(?::\d+)?(?:/[^\s`|<>\[\]\\]*)?", re.IGNORECASE)
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*://|mailto:")
_ESCAPE = re.compile(r"\\.")
_ESCAPE_OR_CODE = re.compile(r"\\(.)|`[^`\n]*`")
_ANCHOR = re.compile(r'<a id="([A-Za-z0-9._-]+)"></a>')
_LINK = re.compile(r"\]\(([^)]*)\)")
# The renderer never writes these forms, so finding one means that the page was not produced here.
_FOREIGN_LINK = re.compile(r"\]:|\]\[|<(?!a id=\"[A-Za-z0-9._-]+\"></a>|/a>)")
_SNAPSHOT_LINK = re.compile(r"snapshots/([0-9a-f]{32})/index\.md", re.ASCII)
_NOT_COVERED = "## Not covered yet"
_PLANNED = re.compile(r"- (\S+): (.+)")
_EXCERPT = 30
_QUOTED_WORDS = 8
_SENTENCE = re.compile(r"(?<=[.!?;])\s+")
_WORD = re.compile(r"\w+")
_ROLES = (("prerequisite", "Prerequisites"), ("blocker", "Blockers"), ("exception", "Exceptions"),
          ("outcome", "Outcomes"), ("runtime_dependency", "Runtime dependencies"), ("description", "Description"))
_KINDS = {"observed_implementation": "Observed implementation", "intended_policy": "Intended policy",
          "confirmed_rationale": "Confirmed rationale"}
_COVERAGE = {"verified": "verified", "partial": "partial", "not_covered": "not covered",
             "needs_reverification": "needs re-verification"}


def unlinked(path: Path) -> Path:
    """Refuse a location that a symlink or junction could redirect."""
    absolute = path.absolute()
    if ".." in absolute.parts or any(is_link(part) for part in (absolute, *absolute.parents)):
        raise ValueError("Knowledge locations must not contain links or parent references")
    return absolute


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def index_digest(kb_root: Path) -> str | None:
    index = kb_root / "index.md"
    return file_digest(index) if index.is_file() else None


def expected_digest(value: str) -> str | None:
    """Translate the command-line literal `absent` into the no-file expectation."""
    return None if value == "absent" else checked_digest(value, "expected digest")


def _index_body(active: dict[str, tuple[str, list[str], list[str]]], planned: dict[str, str]) -> bytes:
    """Render the only index of a knowledge base, in an order that does not depend on activation order."""
    lines = ["# Project knowledge", ""]
    for capability, (snapshot_id, vocabulary, questions) in sorted(active.items()):
        lines.append(f"- [{_plain(capability)}](snapshots/{snapshot_id}/index.md): "
                     + ", ".join(map(_plain, vocabulary)))
        if questions:
            # The names let a reader open only the questions it needs instead of whole pages.
            lines.append("  - " + ", ".join(f"q{number:02d} {_plain(name)}"
                                             for number, name in enumerate(questions, 1)))
    if active:
        lines += ["", "Follow a link for reviewed statements, evidence, and coverage.",
                  "A question such as q01 is the file `questions/q01.md` beside the linked index.", ""]
    missing = sorted(planned.keys() - active.keys())
    if missing:
        # Readers must be able to tell a missing page from a topic that nobody considered.
        lines += [_NOT_COVERED, "", *(f"- {_plain(name)}: {_plain(planned[name])}" for name in missing), ""]
    return "\n".join(lines).encode("utf-8")


def replace_expected(path: Path, body: bytes, expected: str | None, label: str,
                     confirm: Callable[[], None] = lambda: None) -> None:
    """Swap one file atomically, but only while it is still the version the caller saw.

    `confirm` runs right before that check and raises when another condition for the write no longer holds.
    """
    path = unlinked(path)
    handle, name = tempfile.mkstemp(prefix=f".{label}-", dir=path.parent)
    working = Path(name)
    try:
        with os.fdopen(handle, "wb") as output:
            output.write(body)
        confirm()
        # Compare right before the swap, so an owner's edit is kept instead of replaced.
        if (file_digest(path) if path.is_file() else None) != expected:
            raise ValueError(f"The {label} changed or does not match the expected digest")
        if expected is None:
            working.rename(path)
        else:
            os.replace(working, path)
    finally:
        working.unlink(missing_ok=True)


def _approved(draft: dict, review: dict) -> list[dict]:
    wanted = set(review["approved_claim_ids"])
    return sorted((claim for claim in draft["claims"] if claim["id"] in wanted), key=lambda claim: claim["id"])


def review_page_digest(draft: dict, review: dict) -> str:
    """Bind a review to the exact claims and coverage that it approves."""
    return canonical_digest({"claims": _approved(draft, review), "coverage": review["reviewed_coverage"]})


def check_review(draft: dict, catalog: dict, review: dict) -> dict:
    """Check the review against its draft and sources, and return the draft's validation result."""
    validate(review, "review")
    checked = validate_draft(draft, catalog)
    if not checked["eligible_for_review"]:
        raise ValueError("The draft no longer passes validation, so its review cannot be used")
    if (review["draft_digest"] != checked["draft_digest"]
            or review["source_manifest_digest"] != checked["source_manifest_digest"]
            or review["reviewed_page_digest"] != review_page_digest(draft, review)):
        raise ValueError("The review does not match this draft, its sources, or its reviewed page")
    approved, rejected = set(review["approved_claim_ids"]), set(review["rejected_claim_ids"])
    if approved | rejected != {claim["id"] for claim in draft["claims"]}:
        raise ValueError("The review must approve or reject every claim")
    if not approved:
        raise ValueError("The review must approve at least one claim before anything is exported")
    validate_coverage(review["reviewed_coverage"], approved, {gap["id"] for gap in draft["gaps"]})
    if {gap["id"] for gap in draft["gaps"]} != {name for entry in review["reviewed_coverage"]
                                                for name in entry["gap_ids"]}:
        raise ValueError("The review must keep every drafted gap visible; settle a gap in a new draft")
    before = {entry["question_id"]: entry for entry in draft["question_coverage"]}
    after = {entry["question_id"]: entry for entry in review["reviewed_coverage"]}
    if before.keys() != after.keys():
        raise ValueError("The review must keep every drafted question")
    conflicted = {claim["id"] for claim in draft["claims"] if set(claim["conflicts_with"]) & approved}
    for question, entry in after.items():
        lost = set(before[question]["claim_ids"]) & rejected
        if entry["status"] == "verified" and (lost or conflicted & set(entry["claim_ids"])):
            raise ValueError("A question with a rejected or conflicting claim cannot stay verified")
    return checked


def _fold(value: str) -> str:
    """Compare text without regard to case, spacing, or how its accents are encoded."""
    return " ".join(normalize("NFC", normalize("NFC", value).casefold()).split())


def _word_runs(value: str) -> set[tuple[str, ...]]:
    words = _WORD.findall(value)
    return {tuple(words[start:start + _QUOTED_WORDS]) for start in range(len(words) - _QUOTED_WORDS + 1)}


def _address_key(raw: str) -> str:
    """Reduce an address to its host and path. The scheme, port, login, and query do not change what it reveals."""
    value = _fold(unquote(raw)).rstrip(".,;:!?)'\"")
    scheme = _SCHEME.match(value)
    host, _, path = re.split(r"[?#]", value[scheme.end():] if scheme else value)[0].partition("/")
    if scheme and scheme[0] != "mailto:":
        host = host.rpartition("@")[2]
    host = re.sub(r":\d*$", "", host).removeprefix("www.").rstrip(".")
    return "/".join([host, *(part for part in path.split("/") if part)])


def _addresses(value: str, *, hosts: bool) -> set[str]:
    """Find addresses with or without a scheme. A bare dotted name counts as a host only when `hosts` is set,
    because private code is full of names such as `notebook.Archive`."""
    bare = {key for key in map(_address_key, _HOST.findall(value)) if hosts or "/" in key}
    return ({_address_key(match) for match in _ADDRESS.findall(value)} | bare) - {""}


def _same_place(first: str, second: str) -> bool:
    """Tell whether one address equals the other or contains it. A bare host contains all of its pages."""
    short, long = sorted((first, second), key=len)
    return long.startswith(short) and ("/" in short or long[len(short):][:1] in ("", "/"))


def refuse_private_text(catalog: dict, published: list[str]) -> None:
    """Block private paths and literal quotes. A paraphrase still needs the reviewer's judgment."""
    published = [_fold(value) for value in published]
    body = " ".join(published)
    runs = set().union(*map(_word_runs, published))
    addresses = set().union(*(_addresses(value, hosts=True) for value in published))
    secrets = set()
    for root in catalog["roots"].values():
        secrets.update({root, root.replace("\\", "/")})
    for source in catalog["sources"]:
        if source["classification"] == "private":
            secrets.update({source["relative_path"], Path(source["relative_path"]).name})
            content = read_source(catalog, source["id"])["text"]
            if runs & _word_runs(_fold(content)):
                raise ValueError("A published statement quotes a private source; describe it in other words")
            # An address is short enough to pass the quote checks, but it can expose a private system or person.
            private = _addresses(_fold(content), hosts=False)
            if any(_same_place(address, known) for address in addresses for known in private):
                raise ValueError("A published statement contains an address from a private source")
            # This also finds a host without a dot, which looks like an ordinary word when it has no scheme.
            secrets.update(known for known in private if "/" in known)
            parts = (_fold(part) for line in content.splitlines() for part in _SENTENCE.split(line))
            secrets.update(part for part in parts if len(part) >= _EXCERPT)
    if any(_fold(secret) in body for secret in secrets):
        raise ValueError("A published statement contains a private path or source excerpt")


def _plain(value: str) -> str:
    """Keep reviewed text as text: it cannot introduce a heading, code fence, link, or HTML element."""
    value, parts, end = " ".join(value.split()), [], 0
    for match in _ADDRESS.finditer(value):
        # Markdown viewers turn a bare address into a link; a code span shows it unchanged instead.
        parts += [_MARKDOWN.sub(r"\\\1", value[end:match.start()]), f"`{match[0]}`"]
        end = match.end()
    return "".join(parts) + _MARKDOWN.sub(r"\\\1", value[end:])


def _place(reference: str) -> str:
    _, form, first, second = parse_locator(reference)
    if form == "lines":
        return f"lines {first}-{second}"
    return f"section {first}, paragraph {second}" if first else f"paragraph {second}"


def _public_ids(draft: dict, review: dict) -> dict[str, str]:
    """Give each cited source an ordinal ID, because a source ID could describe private material."""
    cited = sorted({name for claim in _approved(draft, review) for name in claim["evidence_ids"]})
    return {name: f"e{number:02d}" for number, name in enumerate(cited, 1)}


def location_digest(path: str) -> str:
    """Identify a file of the project without naming it."""
    return hashlib.sha256(path.encode("utf-8", "surrogateescape")).hexdigest()


def _location(catalog: dict, source: dict) -> dict:
    """Let a reader with the project find the same file again.

    A private file has no location, because somebody could test guessed names against it.
    """
    root = Path(catalog["roots"][catalog["code_root"]])
    path = Path(catalog["roots"][source["root_id"]], source["relative_path"])
    if source["classification"] == "private" or not path.is_relative_to(root) or not catalog["allow"]:
        return {}
    return {"location": location_digest(path.relative_to(root).as_posix())}


def _provenance(catalog: dict, evidence: dict[str, str]) -> dict:
    """Name the versions behind a snapshot. A missing record is published as unknown, never guessed."""
    code = any(source["kind"] != "document" for source in catalog["sources"])
    absent = UNKNOWN if code else NOT_APPLICABLE
    source_map, context = catalog["map"] or {}, catalog["context"]
    dirty = source_map.get("dirty")
    return {
        "code_revision": source_map.get("code_revision") or absent,
        # Changed file names stay private, so readers get their number and one digest.
        "working_tree": ({"changed_files": len(dirty), "digest": canonical_digest(dirty)} if dirty is not None
                         else absent),
        "source_map": ({"digest": source_map["digest"], "coverage": source_map["coverage"],
                        "tool_digest": source_map["tool_digest"] or UNKNOWN} if source_map else absent),
        "compiler_context": source_map.get("compiler_context") or absent,
        "approved_context": canonical_digest(context) if context is not None else absent,
        "tool_identity": catalog["tool_identity"], "engine_digest": package_digest(_ENGINE),
        "sources": {evidence[source["id"]]: {**{key: source[key] for key in ("kind", "version", "sha256")},
                                             **_location(catalog, source)}
                    for source in catalog["sources"] if source["id"] in evidence}}


def _questions(content: dict) -> list[tuple[str, str, list[str], list[str]]]:
    """List each question with its status, claims, and gaps. The position gives the file its number."""
    rows = [(entry["question_id"], _COVERAGE[entry["status"]], entry["claim_ids"], entry["gap_ids"])
            for entry in content["questions"]]
    linked = {name for _, _, claims, _ in rows for name in claims}
    # A reader who opens only questions must still be able to find a claim that answers none of them.
    if other := [claim["id"] for claim in content["claims"] if claim["id"] not in linked]:
        rows.append(("other-statements", "no question", other, []))
    return rows


def _question_files(content: dict) -> dict[str, str]:
    """Repeat the statements of each question in one small file, because whole pages are expensive to read."""
    claims = {claim["id"]: claim for claim in content["claims"]}

    def statement(name: str) -> str:
        claim = claims[name]
        basis = f"{_KINDS[claim['kind']]}; {', '.join(claim['evidence'])}"
        line = f"- {_plain(name)}: {_plain(claim['text'])} ({basis})"
        if claim["conflicts_with"]:
            line += " Conflicts with: " + ", ".join(map(_plain, claim["conflicts_with"]))
        return line

    files, capability = {}, content["capability_id"]
    for number, (question, status, names, gaps) in enumerate(_questions(content), 1):
        lines = [f"# {_plain(question)}", "", f"Status: {status}. Cite [{_plain(capability)}]"
                 f"(../pages/{capability}.md) with the statement name as anchor.", "", *map(statement, names)]
        # A conflict is only visible when the reader also sees the other side.
        if others := sorted({other for name in names for other in claims[name]["conflicts_with"]} - set(names)):
            lines += ["", "## Conflicting statements of other questions", "", *map(statement, others)]
        if gaps:
            lines += ["", "## Not established", "", *(f"- {_plain(content['gaps'][name])}" for name in gaps)]
        files[f"questions/q{number:02d}.md"] = "\n".join(lines) + "\n"
    return files


def _render(draft: dict, catalog: dict, review: dict) -> dict[str, str]:
    capability = draft["capability_id"]
    claims = _approved(draft, review)
    public = {claim["id"] for claim in claims}
    sources = {source["id"]: source for source in catalog["sources"]}
    evidence = _public_ids(draft, review)
    gaps = {gap["id"]: gap["text"] for gap in draft["gaps"]}
    used_gaps = {name for entry in review["reviewed_coverage"] for name in entry["gap_ids"]}
    refuse_private_text(catalog, [
        capability, catalog["tool_identity"], review["reviewer_role"], *catalog["vocabulary"], *gaps.values(),
        *(claim["text"] for claim in claims), *public, *gaps,
        *(entry["question_id"] for entry in review["reviewed_coverage"]),
        *(sources[name][key] for name in evidence for key in ("reader_label", "version"))])

    page = [f"# {_plain(capability)}", "", "Vocabulary: " + ", ".join(map(_plain, catalog["vocabulary"])), ""]
    for role, title in _ROLES:
        rows = [claim for claim in claims if claim["role"] == role]
        if rows:
            page += [f"## {title}", ""]
        for claim in rows:
            # Keep a statement and everything needed to cite it on one line, so a text search returns it whole.
            basis = "; ".join([_KINDS[claim["kind"]], ", ".join(sorted(evidence[name] for name in
                                                                         claim["evidence_ids"]))])
            others = sorted(set(claim["conflicts_with"]) & public)
            conflict = (" Conflicts with: " + ", ".join(f"[{name}](#{name})" for name in others)) if others else ""
            page.append(f'- <a id="{claim["id"]}"></a>{_plain(claim["text"])} ({basis}){conflict}')
        if rows:
            page.append("")
    page += ["## Coverage", ""]
    page += [f"- {_plain(entry['question_id'])}: {_COVERAGE[entry['status']]}" for entry in review["reviewed_coverage"]]
    if used_gaps:
        page += ["", "## Not established", ""]
    for name in sorted(used_gaps):
        # Several questions can share a gap, so its text appears once with the questions it affects.
        asked = ", ".join(_plain(entry["question_id"]) for entry in review["reviewed_coverage"]
                          if name in entry["gap_ids"])
        page.append(f"- {_plain(gaps[name])} ({asked})")
    page += ["", "## Evidence", ""]
    page += [f"- [{public_id}](../evidence/{public_id}.md): {_plain(sources[name]['reader_label'])}"
             for name, public_id in evidence.items()]

    files = {f"pages/{capability}.md": "\n".join(page) + "\n"}
    for name, public_id in evidence.items():
        source = sources[name]
        shared = source["classification"] == "reader_approved"
        lines = [f"# {_plain(source['reader_label'])}", "", f"- Evidence ID: {public_id}",
                 f"- Type: {source['kind']}", f"- Version: {_plain(source['version'])}",
                 "- Original: " + ("approved for readers; ask the maintainer for a copy" if shared else
                                   "restricted; the linked statements are self-contained"),
                 "", "## Reviewed statements", ""]
        for claim in claims:
            places = [_place(ref) for ref in claim["locator_refs"] if parse_locator(ref)[0] == name]
            if places:
                where = f" ({'; '.join(places)})" if shared else ""
                lines.append(f"- [{_plain(claim['id'])}](../pages/{capability}.md#{claim['id']}){where}")
        files[f"evidence/{public_id}.md"] = "\n".join(lines) + "\n"
    content = {
        "schema": SCHEMA, "capability_id": capability, "vocabulary": catalog["vocabulary"],
        "questions": review["reviewed_coverage"], "gaps": {name: gaps[name] for name in sorted(used_gaps)},
        "claims": [{"id": claim["id"], "text": claim["text"], "kind": claim["kind"], "role": claim["role"],
                    "evidence": [evidence[name] for name in sorted(claim["evidence_ids"])],
                    "conflicts_with": sorted(set(claim["conflicts_with"]) & public)} for claim in claims],
    }
    files["coverage.json"] = json.dumps(content, indent=2, sort_keys=True) + "\n"
    files |= _question_files(content)
    files["index.md"] = "\n".join([
        "# Knowledge snapshot", "", f"- [{_plain(capability)}](pages/{capability}.md): "
        + ", ".join(map(_plain, catalog["vocabulary"])), "- [Coverage](coverage.json)", "- [Manifest](manifest.json)",
        ""])
    return files


def link_targets(body: str) -> list[str]:
    """List link targets, ignoring escaped text that only looks like a link."""
    return _LINK.findall(_ESCAPE.sub("", body))


def _visible_text(body: str) -> str:
    """Return the text a Markdown viewer would scan for addresses: escapes resolved, code spans removed."""
    return _ESCAPE_OR_CODE.sub(lambda match: match[1] or " ", body)


def _check_links(files: dict[str, str]) -> None:
    """Accept only links to a file and anchor of this snapshot, and no address a viewer would turn into a link."""
    known = {*files, "manifest.json"}
    anchors = {name: set(_ANCHOR.findall(body)) for name, body in files.items()}
    for name, body in files.items():
        if not name.endswith(".md"):
            continue
        if _FOREIGN_LINK.search(_ESCAPE.sub("", body)):
            raise ValueError("A page contains a link form that reviewed pages never use")
        if _ADDRESS.search(_visible_text(body)):
            raise ValueError("A page contains a web or mail address outside a code span")
        for target in link_targets(body):
            path, _, anchor = target.partition("#")
            resolved = os.path.normpath(os.path.join(os.path.dirname(name), path)).replace("\\", "/") if path else name
            if resolved not in known:
                raise ValueError("A rendered link leaves the snapshot")
            if anchor and anchor not in anchors.get(resolved, ()):
                raise ValueError("A rendered link names a missing statement")


def build_snapshot(draft: dict, catalog: dict, review: dict) -> tuple[dict, dict[str, bytes]]:
    """Check the review and return the manifest with every file, without writing anything."""
    checked = check_review(draft, catalog, review)
    files = _render(draft, catalog, review)
    _check_links(files)
    encoded = {name: body.encode("utf-8") for name, body in files.items()}
    decisions = {key: value for key, value in review.items() if key != "reviewed_at"}
    manifest = {"schema": SNAPSHOT_SCHEMA, "capability_id": draft["capability_id"],
                "source_manifest_digest": review["source_manifest_digest"],
                "provenance": _provenance(catalog, _public_ids(draft, review)),
                "draft_digest": review["draft_digest"],
                # An update must later present exactly this record, or an affected claim could be left out.
                "dependencies_digest": canonical_digest(checked["dependencies"]),
                "review_digest": canonical_digest(decisions), "reviewed_page_digest": review["reviewed_page_digest"],
                "reviewer_role": review["reviewer_role"], "reviewed_at": review["reviewed_at"],
                "files": {name: hashlib.sha256(body).hexdigest() for name, body in sorted(encoded.items())}}
    manifest["snapshot_id"] = snapshot_identity(manifest)
    validate(manifest, "snapshot")
    encoded["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return manifest, encoded


def make_staging_dir(folder: Path, prefix: str) -> Path:
    """Create an exclusive sibling staging folder that preserves inherited Windows sandbox ACLs."""
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix=prefix, dir=folder))
    for _ in range(100):
        candidate = folder / f"{prefix}{secrets.token_hex(6)}"
        try:
            # Python 3.13+ on Windows gives mode=0o700 a protected DACL that strips sandbox SIDs.
            os.mkdir(candidate)
            return candidate
        except FileExistsError:
            continue
    raise OSError("Could not create an exclusive staging directory")


def create_snapshot(draft: dict, catalog: dict, review: dict, destination: Path) -> dict:
    """Write <destination>/<snapshot ID> once, after every check has passed."""
    manifest, encoded = build_snapshot(draft, catalog, review)
    folder = unlinked(destination)
    final = folder / manifest["snapshot_id"]
    if os.path.lexists(final):
        raise ValueError("This snapshot already exists and will not be overwritten")
    folder.mkdir(parents=True, exist_ok=True)
    # Build beside the final path, then rename, so readers never see a partial snapshot.
    working = make_staging_dir(folder, ".snapshot-")
    try:
        for name, body in encoded.items():
            path = working / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(body)
        # The sources must still match at the moment the snapshot becomes visible.
        check_review(draft, catalog, review)
        working.rename(final)
    except BaseException:
        shutil.rmtree(working, ignore_errors=True)
        raise
    return manifest


def verify_snapshot(kb_root: Path, snapshot_id: str) -> dict:
    """Check that a stored snapshot contains exactly the reviewed bytes."""
    if not isinstance(snapshot_id, str) or not _SNAPSHOT_ID.fullmatch(snapshot_id):
        raise ValueError("Invalid snapshot ID")
    folder = unlinked(kb_root / "snapshots" / snapshot_id)
    if not folder.is_dir():
        raise ValueError("The snapshot does not exist in this knowledge base")
    entries = list(folder.rglob("*"))
    if any(is_link(path) for path in entries):
        raise ValueError("A snapshot must not contain links")
    manifest = validate(read_json(folder / "manifest.json"), "snapshot")
    actual = {path.relative_to(folder).as_posix(): file_digest(path) for path in entries
              if path.is_file() and path != folder / "manifest.json"}
    if (actual != manifest["files"] or manifest["snapshot_id"] != snapshot_id
            or snapshot_identity(manifest) != snapshot_id):
        raise ValueError("The snapshot was changed after review")
    # Matching hashes prove consistency, not origin, so check where the content points as well.
    content = validate(read_json(folder / "coverage.json"), "content")
    cited = {ref for claim in content["claims"] for ref in claim["evidence"]}
    allowed = {"index.md", "coverage.json", f"pages/{manifest['capability_id']}.md",
               *(f"evidence/{ref}.md" for ref in cited)}
    folders = {path.relative_to(folder).as_posix() for path in entries if path.is_dir()}
    expected = {"pages", "evidence"}
    if "questions" in folders:
        # Snapshots of earlier versions have no question files and stay valid.
        expected.add("questions")
        allowed |= _question_files(content).keys()
    if (content["capability_id"] != manifest["capability_id"] or actual.keys() != allowed
            or folders != expected or manifest["provenance"]["sources"].keys() != cited):
        raise ValueError("The snapshot content does not match its files")
    _check_links({name: (folder / name).read_text(encoding="utf-8") if name.endswith(".md") else ""
                  for name in actual})
    return manifest


def load_snapshot(kb_root: Path, snapshot_id: str) -> dict:
    """Return a verified manifest together with its reader-visible claims and coverage."""
    manifest = verify_snapshot(kb_root, snapshot_id)
    return {"manifest": manifest, "content": read_json(kb_root / "snapshots" / snapshot_id / "coverage.json")}


def _read_expected_index(root: Path, expected: str | None) -> str:
    """Return the index text only if it is the version that the caller saw."""
    path = root / "index.md"
    body = path.read_bytes() if path.is_file() else None
    if (None if body is None else hashlib.sha256(body).hexdigest()) != expected:
        raise ValueError("The index changed or does not match the expected digest")
    return "" if body is None else body.decode("utf-8")


def _index_entry(root: Path, snapshot_id: str) -> tuple[str, tuple[str, list[str], list[str]]]:
    """Verify a snapshot and return what the index shows about it."""
    snapshot = load_snapshot(root, snapshot_id)
    content = snapshot["content"]
    readable = any(name.startswith("questions/") for name in snapshot["manifest"]["files"])
    names = [row[0] for row in _questions(content)] if readable else []
    return content["capability_id"], (snapshot_id, content["vocabulary"], names)


def _active_capabilities(root: Path, names: list[str],
                         replaced: str | None) -> dict[str, tuple[str, list[str], list[str]]]:
    """Verify every linked snapshot that stays active. The replaced one may be damaged; that is why it is replaced."""
    active = {}
    for name in names:
        path = root / "snapshots" / name / "manifest.json"
        if not path.is_file():
            raise ValueError("The index links a missing snapshot; restore it before you change the index")
        if replaced is not None and read_json(path).get("capability_id") == replaced:
            continue
        capability, entry = _index_entry(root, name)
        if capability in active:
            raise ValueError("The index links two snapshots of one capability")
        active[capability] = entry
    return active


def successor_index(kb_root: Path, snapshot_id: str, expected_index_digest: str | None) -> bytes:
    """Return the index after this snapshot replaces only the entry of its own capability."""
    body = _read_expected_index(kb_root, expected_index_digest)
    capability, entry = _index_entry(kb_root, snapshot_id)
    active = _active_capabilities(kb_root, _snapshot_names(body), capability)
    active[capability] = entry
    return _index_body(active, _planned(body))


def activate_snapshot(kb_root: Path, snapshot_id: str, expected_index_digest: str | None) -> None:
    """Point the index at a verified snapshot only if the index is still the expected version."""
    root = unlinked(kb_root)
    body = successor_index(root, snapshot_id, expected_index_digest)
    # On the supported Windows host, the swap also fails if another process just created the index.
    replace_expected(root / "index.md", body, expected_index_digest, "index")


def plan_capabilities(kb_root: Path, plan: dict, expected_index_digest: str | None) -> list[str]:
    """Record the approved capabilities and return those without a page. Active pages always stay."""
    validate(plan, "capability_plan")
    root = unlinked(kb_root)
    body = _read_expected_index(root, expected_index_digest)
    active = _active_capabilities(root, _snapshot_names(body), None)
    planned = {entry["id"]: entry["summary"] for entry in plan["capabilities"]}
    root.mkdir(parents=True, exist_ok=True)
    replace_expected(root / "index.md", _index_body(active, planned), expected_index_digest, "index")
    return sorted(planned.keys() - active.keys())


def _planned(body: str) -> dict[str, str]:
    """Read the capabilities that the index lists as not covered, with their original text."""
    def original(value: str) -> str:
        return _ESCAPE_OR_CODE.sub(lambda match: match[1] or match[0][1:-1], value)

    # Git may have changed the line endings of a published index.
    section = body.replace("\r\n", "\n").partition(f"{_NOT_COVERED}\n")[2]
    rows = (_PLANNED.fullmatch(line) for line in section.splitlines())
    return {original(row[1]): original(row[2]) for row in rows if row}


def planned_capabilities(index: Path) -> dict[str, str]:
    return _planned(index.read_text(encoding="utf-8"))


def _snapshot_names(body: str) -> list[str]:
    """Accept only snapshot links in the local index; web links are never followed."""
    names = []
    for target in link_targets(body):
        if target.startswith(("https://", "http://", "#")):
            continue
        match = _SNAPSHOT_LINK.fullmatch(target)
        if match is None:
            raise ValueError("The index links to a location outside its reviewed snapshots")
        names.append(match[1])
    return list(dict.fromkeys(names))


def linked_snapshots(index: Path) -> list[str]:
    return _snapshot_names(index.read_text(encoding="utf-8"))
