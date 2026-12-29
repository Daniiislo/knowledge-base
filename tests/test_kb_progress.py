"""The numbers that a user sees during a build must match the files on disk."""

import contextlib
import io
import json
import os
import unittest

import test_kb_repository_build as builds
from kb_test_support import review_for
from tools.knowledge_base.__main__ import main
from tools.knowledge_base.build.progress import estimate, progress, read_run
from tools.knowledge_base.build.repository import build_status, publish_ready, start_build
from tools.knowledge_base.build.settling import start_settling
from tools.knowledge_base.publish.snapshots import planned_capabilities


ARCHIVE, SHARE = builds.ARCHIVE, builds.SHARE


class EstimateTest(unittest.TestCase):
    def test_estimate_matches_the_trials_it_comes_from(self):
        sizes = [238601, 88884, 176433, 164465, 173365, 46500, 179951]
        result = estimate(sizes)
        self.assertAlmostEqual(result["tokens_with_cached_reads"] / 57_700_000, 1, delta=0.05)
        self.assertEqual({row["at_once"]: row["minutes"] for row in result["time"]},
                         {1: 105, 2: 60, 3: 45, 4: 30, 7: 15})

    def test_no_area_costs_nothing(self):
        self.assertEqual((estimate([])["tokens"], estimate([])["time"]), (0, []))


class ProgressTest(builds.BuildCase):
    def progress(self, *running, now=None):
        return progress(build_status(self.plan, self.work, self.kb), self.work, list(running), now)

    def area(self, name, *running):
        [row] = [row for row in self.progress(*running)["areas"] if row["id"] == name]
        return row

    def test_each_finished_file_moves_the_count_and_a_second_correction_never_lowers_it(self):
        self.start()
        seen = [self.area(SHARE)["steps_done"]]
        self.draft(SHARE, 1)
        seen.append(self.area(SHARE)["steps_done"])
        self.put(SHARE, "missing-1.json", [])
        seen.append(self.area(SHARE)["steps_done"])
        draft = self.draft(SHARE, 2)
        seen.append(self.area(SHARE)["steps_done"])
        self.put(SHARE, "review-2.json", review_for(draft, rejected=["extra"]))
        self.assertEqual(self.step(SHARE), "correct")
        seen.append(self.area(SHARE)["steps_done"])
        self.put(SHARE, "review-3.json", review_for(self.draft(SHARE, 3)))
        seen.append(self.area(SHARE)["steps_done"])
        publish_ready(self.plan, self.work, self.kb)
        seen.append(self.area(SHARE)["steps_done"])
        self.assertEqual(seen, [0, 1, 2, 3, 3, 4, 5])
        self.assertEqual((self.progress()["areas_done"], self.progress()["steps_total"]), (1, 10))

    def test_running_waiting_and_failed_areas_are_told_apart(self):
        self.start()
        self.assertEqual((self.area(SHARE, SHARE)["state"], self.area(ARCHIVE, SHARE)["state"]), ("running", "waiting"))
        self.put(ARCHIVE, "failed.json", {"reason": "The sources disagree."})
        self.assertEqual((self.area(ARCHIVE)["state"], self.area(ARCHIVE)["reason"]), ("failed", "The sources disagree."))

    def test_selected_area_is_built_first_and_the_other_one_later_without_repeating_anything(self):
        self.assertEqual([row["status"] for row in start_build(self.plan, self.work, "private", only=[SHARE])],
                         ["later", "started"])
        self.assertEqual(self.steps(), {ARCHIVE: "later", SHARE: "draft"})
        self.ready(SHARE)
        publish_ready(self.plan, self.work, self.kb)
        status = build_status(self.plan, self.work, self.kb)
        self.assertEqual((status["status"], self.progress()["areas_total"], self.progress()["later"]),
                         ("finished", 1, [ARCHIVE]))
        before = (self.work / SHARE / "draft-2.json").stat().st_mtime_ns
        start_build(self.plan, self.work, "private", only=[ARCHIVE])
        self.assertEqual(self.steps(), {ARCHIVE: "draft", SHARE: "done"})
        self.assertEqual(self.progress()["areas_total"], 1)
        self.assertEqual((self.work / SHARE / "draft-2.json").stat().st_mtime_ns, before)

    def test_start_lists_the_planned_areas_for_readers_and_can_be_repeated(self):
        plan = self.write("plan.json", self.plan)
        for _ in range(2):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["start-build", "--plan", str(plan), "--work", str(self.work), "--kb-root", str(self.kb),
                                       "--classification", "private", "--capability", SHARE]), 0)
            self.assertEqual(set(planned_capabilities(self.kb / "index.md")), {ARCHIVE, SHARE})

    def test_interrupted_run_keeps_its_choice_and_its_start(self):
        start_build(self.plan, self.work, "private", only=[SHARE], at_once=2)
        before = read_run(self.work)
        self.assertEqual([row["status"] for row in self.start()], ["later", "kept"])
        self.assertEqual(read_run(self.work), before)
        with self.assertRaisesRegex(ValueError, "approved plan"):
            start_build(self.plan, self.work, "private", only=["unknown"])

    def test_comparing_the_areas_is_a_stage_that_ends_only_when_it_was_done(self):
        self.start()
        self.assertEqual(self.progress()["stage"], "areas")
        for name in (ARCHIVE, SHARE):
            self.ready(name)
        publish_ready(self.plan, self.work, self.kb)
        self.assertEqual(self.progress()["stage"], "comparing")
        start_settling(self.plan, self.work, self.kb, [], [])
        self.assertEqual(self.progress()["stage"], "finished")

    def test_time_uses_the_measured_speed_and_ignores_a_long_pause(self):
        start_build(self.plan, self.work, "private", at_once=2)
        run = read_run(self.work)
        self.assertEqual(self.progress()["minutes_left_basis"], "general estimate")
        self.ready(SHARE)
        publish_ready(self.plan, self.work, self.kb)
        start = 1_800_000_000
        (self.work / "run.json").write_text(json.dumps({**run, "started_at": "2027-01-15T08:00:00+00:00"}), encoding="utf-8")
        folder = self.work / SHARE
        for minute, name in ((4, "draft-1.json"), (8, "missing-1.json"), (12, "draft-2.json"), (16, "review-2.json"),
                             (20, "published")):
            os.utime(folder / name, (start + minute * 60, start + minute * 60))
        # The other area still needs five steps of four minutes.
        result = self.progress(now=start + 21 * 60)
        self.assertEqual((result["minutes_worked"], result["minutes_left"], result["minutes_left_basis"]), (21, 20, "measured"))
        self.assertEqual(self.progress(now=start + 20 * 60 + 9 * 3600)["minutes_worked"], 20)

    def test_a_work_folder_from_an_older_version_still_shows_its_steps(self):
        self.start()
        (self.work / "run.json").unlink()
        self.draft(SHARE, 1)
        result = self.progress()
        self.assertEqual((result["areas_total"], result["steps_done"], "minutes_left" in result), (2, 1, False))


if __name__ == "__main__":
    unittest.main()
