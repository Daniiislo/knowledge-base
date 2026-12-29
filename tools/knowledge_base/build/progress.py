"""Estimate a build before it starts and measure how far it is, from the files that agents have written."""

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
from statistics import median


RUN = "run.json"
# Names the areas that were published when an agent last compared the pages.
COMPARED = "compared.json"
STEPS = ("draft", "find missing rules", "correct", "review", "publish")
# Two trials: a tiny area used about 300,000 tokens and one of 150 kB about 600,000, as hosts report them.
_TOKENS_PER_AREA, _TOKENS_PER_BYTE = 300_000, 2
# In the only complete run of seven areas, cached text that was read again made the total about 14 times larger.
_WITH_CACHED_READS = 14
_MINUTES_PER_AREA = 15
# A longer silence means that nobody worked, for example overnight after an interruption.
_LONGEST_STEP_MINUTES = 45
_ARTIFACT = re.compile(r"(?:draft|missing|review)-\d+\.json")
_DONE_BEFORE = {"start": 0, "restart": 0, "draft": 0, "find_missing_rules": 1, "correct": 2, "settle": 0,
                "review": 3, "publish": 4, "done": 5, "failed": 0, "later": 0}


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


def _round(value: int) -> int:
    return round(value, -5) if value >= 1_000_000 else round(value, -4)


def _write(path: Path, value: dict) -> None:
    working = path.with_name(f".{path.name}.new")
    working.write_text(json.dumps(value, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    os.replace(working, path)


def read_run(work: Path) -> dict | None:
    path = work / RUN
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _published(work: Path, name: str) -> bool:
    return (work / name / "published").is_dir()


def choose_areas(work: Path, planned: list[str], only: list[str] | None, at_once: int | None) -> list[str]:
    """Record which areas this run builds. Without a choice, an unfinished run goes on with its own areas."""
    if only is not None and (not only or set(only) - set(planned)):
        raise ValueError("Name areas of the approved plan")
    if at_once is not None and at_once < 1:
        raise ValueError("Build at least one area at a time")
    before = read_run(work)
    open_before = [name for name in (before or {}).get("areas", []) if name in planned and not _published(work, name)]
    wanted = {*open_before, *only} if only is not None else set(open_before) or set(planned)
    areas = [name for name in planned if name in wanted and not _published(work, name)]
    if before is not None and open_before and set(areas) == set(open_before):
        if at_once is not None and at_once != before["at_once"]:
            _write(work / RUN, {**before, "at_once": at_once})
        return areas
    if areas:
        _write(work / RUN, {"schema": 1, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "areas": areas, "at_once": at_once or 1})
    return areas


def _times(work: Path, name: str) -> list[float]:
    """Return when each finished step of an area was written."""
    folder = work / name
    if not folder.is_dir():
        return []
    times = [path.stat().st_mtime for path in folder.iterdir() if _ARTIFACT.fullmatch(path.name)]
    published = folder / "published"
    return sorted(times + ([published.stat().st_mtime] if published.is_dir() else []))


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
    areas, left = [], []
    for name in names:
        row = rows[name]
        action = row["next"]
        settling = "snapshot_id" in row and action != "done"
        # After the first review an area is corrected at most once more. That repeats step 4, so the count never drops.
        done = 5 if settling else 3 if action == "correct" and row.get("draft", 0) > 2 else _DONE_BEFORE[action]
        state = ("done" if done == 5 else "failed" if action == "failed" else
                 "running" if name in running else "waiting")
        areas.append({"id": name, "state": state, "steps_done": done,
                      **({"step": done + 1, "doing": STEPS[done]} if done < 5 and state != "failed" else {}),
                      **({"reason": row["detail"]} if state == "failed" and "detail" in row else {})})
        if state not in ("done", "failed"):
            left.append(5 - done)
    finished = [area for area in areas if area["state"] == "done"]
    published = {name for name, row in rows.items() if "snapshot_id" in row}
    path = work / COMPARED
    compared = set(json.loads(path.read_text(encoding="utf-8"))["areas"]) if path.is_file() else set()
    settling = any("snapshot_id" in row and row["next"] != "done" for row in rows.values())
    stage = ("areas" if left else "comparing" if settling or (len(published) > 1 and published - compared) else "finished")
    result = {"areas_done": len(finished), "areas_total": len(areas), "steps_done": sum(area["steps_done"] for area in areas),
              "steps_total": 5 * len(areas), "stage": stage, "areas": areas,
              "later": [name for name, row in rows.items() if row["next"] == "later"]}
    if run is None:
        return result
    started, now = datetime.fromisoformat(run["started_at"]).timestamp(), now or datetime.now(timezone.utc).timestamp()
    moments = sorted([started, now, *(time for name in names for time in _times(work, name) if time >= started)])
    result["minutes_worked"] = round(sum(_minutes(moments)))
    if left:
        # Use the measured speed once one area is complete, and the general estimate until then.
        measured = [step for area in finished for step in _minutes(_times(work, area["id"]))]
        per_step = median(measured) if measured else _MINUTES_PER_AREA / 5
        result["minutes_left"] = max(1, round(max(max(left), sum(left) / min(run["at_once"], len(left))) * per_step))
        result["minutes_left_basis"] = "measured" if measured else "general estimate"
    return result
