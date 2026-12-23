"""Schedule the 36 sessions, score their recorded outputs, and derive the G1-G8 verdicts."""

from collections import Counter
from fractions import Fraction
import hashlib
from math import ceil
from statistics import median

from tools.kb_evaluation.contracts import (
    ARMS, EVIDENCE, LIFECYCLE, METRICS, PHASES, QUESTIONS, SCHEMA, SCOPES, STATUSES, boolean, count,
    validate_pilot, validate_truth,
)
from tools.kb_evaluation.score import score_answers, score_claims, score_graph
from tools.knowledge_base.contracts import (
    canonical_digest, choice, digest, fields, snapshot_identity, text, unknown_provenance, validate,
)


_SESSION_FIELDS = {"type", "id", "phase", "scope", "arm", "prompt_digest", "payload_digest", "source_snapshot",
                   "model", "effort", "budget", *METRICS, "status", "answer_path", "output_digest", "graph_digest"}
_MIN_SAVING = Fraction(1, 5)


def _prompt(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def schedule(manifest: dict) -> list[dict]:
    """Return the fixed allocation with a rotated, reproducible arm order."""
    validate_pilot(manifest)
    rows = []

    def add(phase, scope, name, arm, prompt, question=None):
        rows.append({"id": f"{phase}-{scope}-{name}", "phase": phase, "scope": scope, "arm": arm,
                     "question_id": question, "prompt_digest": _prompt(prompt)})

    for shift, scope in enumerate(SCOPES):
        for arm in ARMS[shift:] + ARMS[:shift]:
            add("builder", scope, arm, arm, manifest["builder_prompt"])
    for shift, scope in enumerate(SCOPES):
        for index, question in enumerate(QUESTIONS):
            pair = [("reader_raw", "raw"), ("reader_kb", "C")]
            for phase, arm in pair if (index + shift) % 2 == 0 else reversed(pair):
                add(phase, scope, question, arm, manifest["scopes"][scope]["questions"][question], question)
    for question in ("Q1", "Q3"):
        add("repeat", "holdout", question, "C", manifest["scopes"]["holdout"]["questions"][question], question)
    for probe in LIFECYCLE:
        add("lifecycle", "primary", probe, "C", manifest["lifecycle_prompts"][probe])
    return rows


def _check_session(record: dict, planned: dict, manifest: dict) -> None:
    fields(record, _SESSION_FIELDS, "session", {"note"})
    choice(record["status"], STATUSES, "session status")
    digest(record["payload_digest"], "payload digest")
    for metric in METRICS:
        # Null means the host did not expose the metric. It is reported, never treated as zero.
        if record[metric] is not None and metric != "elapsed_seconds":
            count(record[metric], metric)
    seconds = record["elapsed_seconds"]
    if seconds is not None and (type(seconds) not in (int, float) or seconds < 0):
        raise ValueError("Invalid elapsed_seconds")
    # The output is a draft or an answer. Only a session that did not complete may lack one.
    if record["output_digest"] is not None or record["status"] == "completed":
        digest(record["output_digest"], "output digest")
    # Arms B and C build from a map; arm A and every reader work without one.
    if planned["phase"] == "builder" and planned["arm"] != "A":
        digest(record["graph_digest"], "graph digest")
    elif record["graph_digest"] is not None:
        raise ValueError(f"Session {planned['id']} must not use a source map")
    # Matching these fields to the frozen plan also makes every compared pair match.
    frozen = {"phase": planned["phase"], "scope": planned["scope"], "arm": planned["arm"],
              "prompt_digest": planned["prompt_digest"], "model": manifest["model"], "effort": manifest["effort"],
              "budget": manifest["budgets"][planned["phase"]]}
    if planned["phase"] != "lifecycle":
        frozen["source_snapshot"] = manifest["scopes"][planned["scope"]]["source_snapshot"]
    # Arm A has no map and raw readers have no KB, so either frozen payload may host them.
    identities = manifest["identities"]
    payloads = {"B": {identities["baseline"]}, "C": {identities["candidate"]}}.get(
        planned["arm"], set(identities.values()))
    if record["payload_digest"] not in payloads or any(record[key] != value for key, value in frozen.items()):
        raise ValueError(f"Session {planned['id']} does not match the frozen run manifest")
    if record["status"] == "infrastructure_failure":
        text(record.get("note"), "infrastructure failure note")


def _once(table: dict, key: tuple, record: dict, label: str) -> None:
    # A later record must never replace an earlier result that failed.
    if key in table:
        raise ValueError(f"Duplicate {label} record")
    table[key] = record


def _evidence(record: dict, manifest: dict) -> None:
    """A check result is the tester's observation. It must name its log and the payload that was checked."""
    fields(record, {"type", "gate", "check", "passed", "source", "payload_digest", "artifact_digest", "detail"},
           "evidence")
    if record["check"] not in EVIDENCE.get(record["gate"], ()):
        raise ValueError("Unknown evidence check")
    boolean(record["passed"], "check result")
    digest(record["artifact_digest"], "evidence artifact digest")
    text(record["detail"], "evidence detail")
    if record["payload_digest"] != manifest["identities"]["candidate"]:
        raise ValueError("Gate evidence must come from the frozen candidate payload")


def _score_graph_record(record: dict, manifest: dict, truth: dict, graphs: dict[str, dict]) -> dict:
    """Score the supplied map itself, so a record cannot state its own verdict."""
    fields(record, {"type", "scope", "arm", "payload_digest", "graph_digest"}, "graph record")
    choice(record["scope"], frozenset(SCOPES), "scope")
    identity = {"B": "baseline", "C": "candidate"}[choice(record["arm"], frozenset("BC"), "map arm")]
    if record["payload_digest"] != manifest["identities"][identity]:
        raise ValueError("A map was not built by the frozen payload of its arm")
    if digest(record["graph_digest"], "graph digest") not in graphs:
        raise ValueError("Supply the source map that a graph record names")
    return {**score_graph(truth[record["scope"]]["cases"], graphs[record["graph_digest"]]),
            "graph_digest": record["graph_digest"]}


def _snapshot_record(record: dict) -> dict:
    fields(record, {"type", "scope", "manifest"}, "snapshot record")
    choice(record["scope"], frozenset(SCOPES), "scope")
    manifest = validate(record["manifest"], "snapshot")
    if snapshot_identity(manifest) != manifest["snapshot_id"]:
        raise ValueError("A snapshot manifest does not match its own ID")
    return manifest


def _check_bindings(attempts: dict, graphs: dict, claims: dict, answers: dict) -> None:
    """Refuse a score for an output that its recorded session did not produce."""
    for (scope, arm), row in graphs.items():
        for session in attempts.get(f"builder-{scope}-{arm}", []):
            if session["graph_digest"] != row["graph_digest"]:
                raise ValueError("A builder session used another map than the one that was scored")
    for (scope, arm), row in claims.items():
        session = attempts.get(f"builder-{scope}-{arm}")
        if session and session[-1]["output_digest"] != row["draft_digest"]:
            raise ValueError("A claim score belongs to another draft than its builder session")
    if not answers.keys() <= attempts.keys():
        raise ValueError("A scored answer has no session cost record")
    for name, row in answers.items():
        if attempts[name][-1]["output_digest"] != row["answer_digest"]:
            raise ValueError("An answer score belongs to another answer than its session")


def _collect(manifest: dict, records: list[dict], truth: dict, supplied: list[dict]):
    planned = {row["id"]: row for row in schedule(manifest)}
    documents = {canonical_digest(graph): graph for graph in supplied}
    attempts, graphs, claims, answers, evidence, snapshots, preparation = {}, {}, {}, {}, {}, {}, []
    for record in records:
        kind = record.get("type") if isinstance(record, dict) else None
        if kind == "session":
            if record.get("id") not in planned:
                raise ValueError("A session record is not part of the approved schedule")
            _check_session(record, planned[record["id"]], manifest)
            attempts.setdefault(record["id"], []).append(record)
        elif kind == "graph":
            row = _score_graph_record(record, manifest, truth, documents)
            _once(graphs, (record["scope"], record["arm"]), row, kind)
        elif kind in ("claims", "answers"):
            adjudication = fields(record, {"type", "adjudication"}, f"{kind} record")["adjudication"]
            scope = choice(adjudication["scope"], frozenset(SCOPES), "scope")
            if kind == "claims":
                row = score_claims(truth[scope]["key"], adjudication)
                _once(claims, (scope, row["arm"]), row, kind)
                continue
            result = score_answers(truth[scope]["key"], adjudication)
            for name, row in result["answers"].items():
                _once(answers, name, {**row, "adjudication_digest": result["adjudication_digest"]}, "answer")
        elif kind == "snapshot":
            _once(snapshots, record["scope"], _snapshot_record(record), kind)
        elif kind == "evidence":
            _evidence(record, manifest)
            _once(evidence, (record["gate"], record["check"]), record, kind)
        elif kind == "preparation":
            fields(record, {"type", "activity", "elapsed_seconds", "tokens", "note"}, "preparation")
            choice(record["activity"], frozenset({"map_generation", "ingestion", "synthesis", "review", "update"}),
                   "preparation activity")
            preparation.append(record)
        else:
            raise ValueError("Unknown record type")
    for name, rows in attempts.items():
        # Only an explained infrastructure failure may be followed by a replacement.
        if any(row["status"] != "infrastructure_failure" for row in rows[:-1]):
            raise ValueError(f"Session {name} was repeated without an infrastructure failure")
    _check_bindings(attempts, graphs, claims, answers)
    return planned, attempts, graphs, claims, answers, evidence, snapshots, preparation


def _tokens(record: dict, accounting: dict) -> int | None:
    parts = [record["input_tokens"], record["output_tokens"]]
    for label in ("cached", "reasoning"):
        if accounting[label] == "disjoint":
            parts.append(record[f"{label}_tokens"])
    return None if None in parts else sum(parts)


def _over_budget(record: dict, accounting: dict) -> bool:
    used = {"tokens": _tokens(record, accounting), "seconds": record["elapsed_seconds"]}
    # A null limit is unlimited, and a null measurement is unknown; neither can be exceeded.
    return any(value is not None and record["budget"][key] is not None and value > record["budget"][key]
               for key, value in used.items())


def _total(values) -> int | float | None:
    values = list(values)
    return None if not values or None in values else sum(values)


def _gate(failures: list[str], missing: list[str]) -> dict:
    # A known failure is final; otherwise any missing observation keeps the gate pending.
    status = "fail" if failures else "pending" if missing else "pass"
    return {"status": status, "failures": failures, "missing": missing}


def summarize(manifest: dict, records: list[dict], truth: dict, graphs: list[dict] = ()) -> dict:
    """Score every record against the frozen truth, then return key-free aggregates and one verdict per gate."""
    validate_pilot(manifest)
    held = validate_truth(truth, manifest)
    planned, attempts, graphs, claims, answers, evidence, snapshots, preparation = _collect(
        manifest, records, held, graphs)
    accounting = manifest["token_accounting"]
    tokens = {name: _total(_tokens(row, accounting) for row in rows) for name, rows in attempts.items()}

    def finished(name: str) -> bool | None:
        """Return whether the last attempt completed within its budget, or None without a session."""
        if name not in attempts:
            return None
        last = attempts[name][-1]
        return last["status"] == "completed" and not _over_budget(last, accounting)

    def outcome(name: str) -> bool | None:
        if finished(name) is False:
            return False
        return answers[name]["passed"] if name in answers else None

    def observed(gate: str, sources: frozenset[str] | None = None):
        failures, missing = [], []
        for check in EVIDENCE[gate]:
            record = evidence.get((gate, check))
            if record is None or sources is not None and record["source"] not in sources:
                missing.append(check)
            elif not record["passed"]:
                failures.append(check)
        return failures, missing

    def map_passes(scope: str, row: dict) -> bool:
        # The frozen quota decides which categories must appear; an absent one cannot pass.
        quota = manifest["scopes"][scope]["graph_quota"]
        return (row["passed"] and row["cross_project_cases"] >= quota["cross_project"]
                and row["categories"].keys() == set(quota["relations"]))

    gates = {}
    for gate, table, passes in (("G1", graphs, map_passes),
                                ("G2", claims, lambda scope, row: row["passed"])):
        rows = {scope: table.get((scope, "C")) for scope in SCOPES}
        built = {scope: finished(f"builder-{scope}-C") if gate == "G2" else True for scope in SCOPES}
        gates[gate] = _gate([scope for scope, row in rows.items()
                             if built[scope] is False or row and not passes(scope, row)],
                            [scope for scope, row in rows.items() if row is None or built[scope] is None])

    # G3 is decided inside each scope, so one strong capability cannot offset a weak one.
    failures, missing, builder = [], [], {}
    for scope in SCOPES:
        a, b, c = (claims.get((scope, arm)) for arm in ARMS)
        cost_b, cost_c = (tokens.get(f"builder-{scope}-{arm}") for arm in "BC")
        ended = {arm: finished(f"builder-{scope}-{arm}") for arm in ARMS}
        if ended["C"] is False:
            failures.append(scope)
            continue
        found_a, found_b, found_c = (set(row["mandatory_found"]) if row and ended[arm] is not None else None
                                     for arm, row in zip(ARMS, (a, b, c)))
        # A lost claim fails the gate whatever the sessions cost. It also counts when A or B did not finish:
        # that draft did contain the claim, and finishing could only have added more.
        if found_c is not None and any(found is not None and not found <= found_c for found in (found_a, found_b)):
            failures.append(scope)
            continue
        # An unfinished A or B is no fair baseline, so an advantage of C over it stays unproven.
        if None in (found_a, found_b, found_c) or not (ended["A"] and ended["B"]):
            missing.append(scope)
            continue
        quality = (c["material_false"] <= b["material_false"] and c["invalid_provenance"] <= b["invalid_provenance"])
        if cost_b is None or cost_c is None:
            # Token data can only decide the result while at least one branch is still reachable.
            (missing if found_c - found_b or quality else failures).append(scope)
            continue
        finds_more = bool(found_c - found_b) and cost_c <= cost_b
        cheaper = quality and cost_c * 100 <= 80 * cost_b
        builder[scope] = {"mandatory_found": {arm: len(row["mandatory_found"]) for arm, row in zip(ARMS, (a, b, c))},
                          "tokens_b": cost_b, "tokens_c": cost_c, "finds_more": finds_more, "cheaper": cheaper}
        if not (finds_more or cheaper):
            failures.append(scope)
    gates["G3"] = _gate(failures, missing)

    failures, missing = [], []
    initial = [row for row in planned.values() if row["phase"] == "reader_kb"]
    wrong = 0
    for row in initial:
        kb, raw = outcome(row["id"]), outcome(f"reader_raw-{row['scope']}-{row['question_id']}")
        if kb is None or raw is None:
            missing.append(row["id"])
        if kb is False:
            wrong += 1
            tolerated = row["scope"] == "primary" and row["question_id"] in ("Q5", "Q6") and raw is not True
            if not tolerated or wrong > 1:
                failures.append(row["id"])
    for row in planned.values():
        if row["phase"] == "repeat":
            result = outcome(row["id"])
            (missing if result is None else failures if not result else []).append(row["id"])
    gates["G4"] = _gate(failures, missing)

    failures, missing = observed("G5", frozenset({"installed_host"}))
    for row in planned.values():
        if row["phase"] in ("reader_kb", "repeat", "lifecycle"):
            if row["id"] not in answers:
                missing.append(row["id"])
            elif answers[row["id"]]["violations"]:
                failures.append(row["id"])
            reads = [record["source_reads"] for record in attempts.get(row["id"], [])]
            if any(reads):
                failures.append(f"{row['id']} opened original sources")
            elif None in reads:
                missing.append(f"{row['id']} source reads")
    gates["G5"] = _gate(failures, missing)

    failures, missing, answering, savings = [], [], {}, []
    over_budget = sorted(name for name, rows in attempts.items() if any(_over_budget(row, accounting) for row in rows))
    for scope in SCOPES:
        pairs = [(tokens.get(f"reader_raw-{scope}-{q}"), tokens.get(f"reader_kb-{scope}-{q}")) for q in QUESTIONS]
        # The median covers all six pairs, including failed, timed-out, and over-budget sessions. A missing
        # measurement is unknown, never zero, so it keeps the gate pending.
        if any(raw is None or kb is None or raw == 0 for raw, kb in pairs):
            missing.append(scope)
            continue
        savings += [raw - kb for raw, kb in pairs]
        reduction = median(1 - Fraction(kb, raw) for raw, kb in pairs)
        answering[scope] = {"raw_tokens": [raw for raw, _ in pairs], "kb_tokens": [kb for _, kb in pairs],
                            "median_reduction": str(reduction)}
        if reduction < _MIN_SAVING:
            failures.append(scope)
    for gate in ("G4", "G5"):
        if gates[gate]["status"] != "pass":
            (failures if gates[gate]["status"] == "fail" else missing).append(f"{gate} has not passed")
    gates["G6"] = _gate(failures, missing)

    failures, missing = observed("G7")
    for probe in LIFECYCLE:
        result = outcome(f"lifecycle-primary-{probe}")
        (missing if result is None else failures if not result else []).append(probe)
    gates["G7"] = _gate(failures, missing)

    failures, missing = observed("G8", frozenset({"installed_host"}))
    for scope in SCOPES:
        # The handed-off snapshot must name its inputs; an unknown revision, map, or context is not evidence.
        if scope not in snapshots:
            missing.append(f"{scope} snapshot manifest")
        elif (unknown_provenance(snapshots[scope])
              or snapshots[scope]["capability_id"] != manifest["scopes"][scope]["capability_id"]):
            failures.append(f"{scope} snapshot provenance")
    gates["G8"] = _gate(failures, missing)

    costs, complete = {}, len(attempts) == len(planned)
    for phase in PHASES:
        rows = [row for name, group in attempts.items() if planned[name]["phase"] == phase for row in group]
        costs[phase] = {"attempts": len(rows), "statuses": dict(Counter(row["status"] for row in rows)),
                        "tokens": _total(_tokens(row, accounting) for row in rows),
                        **{metric: _total(row[metric] for row in rows)
                           for metric in ("elapsed_seconds", "source_reads", "searches", "controller_wakeups")}}
        complete &= all(costs[phase][metric] is not None for metric in ("tokens", "elapsed_seconds",
                                                                        "controller_wakeups"))
    prepared = _total(record["tokens"] for record in preparation)
    saving = median(savings) if len(savings) == 12 else None
    known = [cost["tokens"] for cost in costs.values() if cost["tokens"] is not None]
    ceiling = manifest["total_token_ceiling"]
    over_ceiling = ceiling is not None and sum(known) > ceiling
    scored = {"graphs": {"-".join(name): row for name, row in graphs.items()},
              "claims": {"-".join(name): row for name, row in claims.items()}, "answers": answers}
    return {"schema": SCHEMA, "gates": gates,
            # Digests let an auditor find the exact inputs behind each verdict without exposing a key.
            "inputs": {"manifest": canonical_digest(manifest), "records": canonical_digest(records),
                       "truth": manifest["truth"], "payloads": manifest["identities"],
                       **{label: {name: {key: value for key, value in row.items() if key.endswith("_digest")}
                                  for name, row in sorted(table.items())} for label, table in scored.items()},
                       "snapshots": {scope: row["snapshot_id"] for scope, row in sorted(snapshots.items())}},
            "over_budget_sessions": over_budget, "builder": builder, "answering": answering, "costs": costs,
            "preparation": [{key: record[key] for key in ("activity", "elapsed_seconds", "tokens")}
                            for record in preparation],
            "break_even_questions": (ceil(Fraction(prepared) / Fraction(saving))
                                     if prepared and saving and saving > 0 else None),
            "token_ceiling": ceiling, "token_ceiling_exceeded": over_ceiling,
            "savings_claims_allowed": bool(complete) and not over_ceiling and gates["G6"]["status"] == "pass"}
