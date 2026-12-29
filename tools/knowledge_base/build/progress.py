"""Estimate a build before it starts and measure how far it is, from the files that agents have written."""

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
from statistics import median


RUN = "run.json"
# Names the pages that an agent last compared with each other, by area and snapshot.
COMPARED = "compared.json"
STEPS = ("draft", "find missing rules", "correct", "review", "publish")
# A page that already exists needs only the rules behind changed files.
UPDATE_STEPS = ("correct", "review", "publish")
# Two trials: a tiny area used about 300,000 tokens and one of 150 kB about 600,000, as hosts report them.
_TOKENS_PER_AREA, _TOKENS_PER_BYTE = 300_000, 2
# In the only complete run of seven areas, cached text that was read again made the total about 14 times larger.
_WITH_CACHED_READS = 14
_MINUTES_PER_AREA = 15
_TOKENS_PER_UPDATE, _MINUTES_PER_UPDATE = 250_000, 5
# A longer silence means that nobody worked, for example overnight after an interruption.
_LONGEST_STEP_MINUTES = 45
_ARTIFACT = re.compile(r"(?:draft|missing|review)-\d+\.json")
_DONE_BEFORE = {"start": 0, "restart": 0, "draft": 0, "find_missing_rules": 1, "correct": 2, "settle": 0,
                "review": 3, "publish": 4, "done": 5, "failed": 0, "later": 0}
_UPDATE_DONE_BEFORE = {"update": 0, "correct": 1, "review": 1, "publish": 2, "done": 3}


def estimate(sizes: list[int]) -> dict:
    """Name the approximate cost of building areas with these numbers of source bytes."""
    tokens = sum(_TOKENS_PER_AREA + _TOKENS_PER_BYTE * size for size in sizes)
    choices, rounds = [], None
    for at_once in range(1, len(sizes) + 1):
        # Another agent helps only when it saves a whole round.
        if (needed := math.ceil(len(sizes) / at_once)) != rounds:
            choices.append({"at_once": at_once, "minutes": needed * _MINUTES_PER_AREA})
            rounds = needed
    return {"areas": len(sizes), "tokens": _round(tokens), "tokens_with_cached_reads": _round(tokens * _WITH_CACHED_READS),
            "time": choices, "basis": "approximate, from two earlier trials; comparing the areas afterwards is not included"}


def estimate_update(sizes: list[int]) -> dict:
    """Name the approximate cost of correcting pages whose changed files have these numbers of bytes."""
    tokens = sum(_TOKENS_PER_UPDATE + _TOKENS_PER_BYTE * size for size in sizes)
    return {"areas": len(sizes), "tokens": _round(tokens), "minutes_one_at_a_time": len(sizes) * _MINUTES_PER_UPDATE,
            "basis": "approximate, from one trial; comparing the areas afterwards is not included"}


def _round(value: int) -> int:
    return round(value, -5) if value >= 1_000_000 else round(value, -4)


def _write(path: Path, value: dict) -> None:
    working = path.with_name(f".{path.name}.new")
    working.write_text(json.dumps(value, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    os.replace(working, path)


def read_run(work: Path) -> dict | None:
    path = work / RUN
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def compared_pages(work: Path) -> dict[str, str]:
    path = work / COMPARED
    return json.loads(path.read_text(encoding="utf-8"))["pages"] if path.is_file() else {}


def record_compared(work: Path, pages: dict[str, str]) -> None:
    _write(work / COMPARED, {"schema": 1, "pages": pages})


def not_compared(work: Path, active: dict[str, str]) -> list[str]:
    """Name the areas whose page is new or was replaced after the last comparison."""
    compared = compared_pages(work)
    return sorted(name for name, snapshot in active.items() if compared.get(name) != snapshot)


def _published(work: Path, name: str) -> bool:
    return (work / name / "published").is_dir()


def _unfinished(work: Path, run: dict | None) -> list[str]:
    """Name the areas of a run that still need an agent: new ones without a page, and open updates."""
    def open_update(name: str) -> bool:
        folder = work / name / "updating"
        return folder.is_dir() and not any((folder / file).is_file() for file in ("updated.json", "failed.json"))

    return [name for name in (run or {}).get("areas", [])
            if (open_update(name) if name in run.get("updates", []) else not _published(work, name))]


def _started() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_update(work: Path, names: list[str], at_once: int | None) -> None:
    """Add reopened pages to an unfinished run, or start a new one with them."""
    before = read_run(work)
    left = _unfinished(work, before)
    updates = [name for name in left if name in before.get("updates", [])] if left else []
    _write(work / RUN, {"schema": 1, "started_at": before["started_at"] if left else _started(),
                        "areas": list(dict.fromkeys([*left, *names])),
                        "at_once": at_once or (before["at_once"] if left else 1),
                        "updates": list(dict.fromkeys([*updates, *names]))})


def choose_areas(work: Path, planned: list[str], only: list[str] | None, at_once: int | None) -> list[str]:
    """Record which areas this run builds. Without a choice, an unfinished run goes on with its own areas."""
    if only is not None and (not only or set(only) - set(planned)):
        raise ValueError("Name areas of the approved plan")
    if at_once is not None and at_once < 1:
        raise ValueError("Build at least one area at a time")
    before = read_run(work)
    open_before = [name for name in _unfinished(work, before) if name in planned]
    wanted = {*open_before, *only} if only is not None else set(open_before) or set(planned)
    areas = [name for name in planned if name in wanted and (name in open_before or not _published(work, name))]
    if before is not None and open_before and set(areas) == set(open_before):
        if at_once is not None and at_once != before["at_once"]:
            _write(work / RUN, {**before, "at_once": at_once})
        return areas
    if areas:
        updates = [name for name in (before or {}).get("updates", []) if name in areas]
        _write(work / RUN, {"schema": 1, "started_at": _started(), "areas": areas, "at_once": at_once or 1,
                            **({"updates": updates} if updates else {})})
    return areas


def _times(work: Path, name: str, update: bool = False) -> list[float]:
    """Return when each finished step of an area was written."""
    folder = work / name / ("updating" if update else "")
    if not folder.is_dir():
        return []
    times = [path.stat().st_mtime for path in folder.iterdir() if _ARTIFACT.fullmatch(path.name)]
    finished = folder / ("updated.json" if update else "published")
    return sorted(times + ([finished.stat().st_mtime] if finished.exists() else []))


def _minutes(times: list[float]) -> list[float]:
    gaps = [(after - before) / 60 for before, after in zip(times, times[1:])]
    return [gap for gap in gaps if gap <= _LONGEST_STEP_MINUTES]


def progress(status: dict, work: Path, running: list[str] = (), now: float | None = None) -> dict:
    """Describe the current run. `status` is the result of `build_status`, which reads the same files."""
    run = read_run(work)
    rows = {row["id"]: row for row in status["capabilities"]}
    names = [name for name in (run["areas"] if run else rows) if name in rows]
    if set(running) - rows.keys():
        raise ValueError("Name areas of the approved plan as running")
    areas, left, updates = [], [], set((run or {}).get("updates", []))
    for name in names:
        row = rows[name]
        action = row["next"]
        steps = UPDATE_STEPS if name in updates else STEPS
        settling = row.get("reopened") == "settling" and action != "done"
        # After the first review an area is corrected at most once more. That repeats step 4, so the count never drops.
        if name in updates:
            done = 0 if "update_failed" in row else len(steps) if settling else _UPDATE_DONE_BEFORE[action]
        else:
            done = 5 if settling else 3 if action == "correct" and row.get("draft", 0) > 2 else _DONE_BEFORE[action]
        reason = row.get("update_failed", row.get("detail"))
        state = ("done" if done == len(steps) else "failed" if action == "failed" or "update_failed" in row else
                 "running" if name in running else "waiting")
        areas.append({"id": name, "state": state, "steps_done": done, "steps_total": len(steps),
                      **({"step": done + 1, "doing": steps[done]} if state not in ("done", "failed") else {}),
                      **({"reason": reason} if state == "failed" and reason else {})})
        if state not in ("done", "failed"):
            left.append(len(steps) - done)
    finished = [area for area in areas if area["state"] == "done"]
    published = {name: row["snapshot_id"] for name, row in rows.items() if "snapshot_id" in row}
    to_compare = not_compared(work, published) if len(published) > 1 else []
    settling = any(row.get("reopened") == "settling" and row["next"] != "done" for row in rows.values())
    stage = ("areas" if left else
             "comparing" if settling or to_compare else "finished")
    result = {"areas_done": len(finished), "areas_total": len(areas), "steps_done": sum(area["steps_done"] for area in areas),
              "steps_total": sum(area["steps_total"] for area in areas), "stage": stage, "areas": areas,
              "to_compare": to_compare,
              "later": [name for name, row in rows.items() if row["next"] == "later"]}
    if run is None:
        return result
    started, now = datetime.fromisoformat(run["started_at"]).timestamp(), now or datetime.now(timezone.utc).timestamp()
    moments = sorted([started, now, *(time for name in names for time in _times(work, name, name in updates) if time >= started)])
    result["minutes_worked"] = round(sum(_minutes(moments)))
    if left:
        # Use the measured speed once one area is complete, and the general estimate until then.
        measured = [step for area in finished for step in _minutes(_times(work, area["id"], area["id"] in updates))]
        per_step = median(measured) if measured else _MINUTES_PER_AREA / 5
        result["minutes_left"] = max(1, round(max(max(left), sum(left) / min(run["at_once"], len(left))) * per_step))
        result["minutes_left_basis"] = "measured" if measured else "general estimate"
    return result
