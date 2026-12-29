"""Static checks of the skill texts. They do not show that an agent acts well; the recorded task runs do."""

import json
from pathlib import Path
import re
import shlex
import unittest

from tools.knowledge_base.__main__ import build_parser
from tools.knowledge_base.contracts import validate


SKILLS = Path(__file__).resolve().parents[1] / "plugins/kb/skills"
GUIDES = SKILLS / "init/references"
# The runner handles these itself, so the parser of the engine does not know them.
RUNNER_COMMANDS = {"map", "check-computer"}


def read(path):
    return path.read_text(encoding="utf-8")


class SkillTextsTest(unittest.TestCase):
    def test_a_user_starts_every_skill(self):
        for folder in (path for path in SKILLS.iterdir() if path.is_dir()):
            with self.subTest(folder.name):
                self.assertIn("disable-model-invocation: true", read(folder / "SKILL.md"))
                self.assertIn("allow_implicit_invocation: false", read(folder / "agents/openai.yaml"))

    def test_main_texts_stay_short(self):
        for name in ("init", "ask", "update"):
            self.assertLessEqual(len(read(SKILLS / name / "SKILL.md").split()), 1200, name)

    def test_links_between_the_texts_work(self):
        for path in SKILLS.rglob("*.md"):
            for target in re.findall(r"\]\(([^)#<]+)", read(path)):
                self.assertTrue((path.parent / target).is_file(), f"{path.relative_to(SKILLS)}: {target}")

    def test_named_commands_and_options_exist(self):
        parsers = next(action for action in build_parser()._actions if action.dest == "command").choices
        text = "\n".join(read(path) for path in (SKILLS / "init/SKILL.md", *GUIDES.glob("*.md"),
                                                     *(SKILLS / "update").rglob("*.md")))
        commands = re.findall(r"(?:^|`)kb ([a-z][^`\n]*)", text, re.M)
        self.assertTrue(commands)
        for command in commands:
            name, *rest = shlex.split(command)
            if name in RUNNER_COMMANDS:
                continue
            self.assertIn(name, parsers)
            for option in (item for item in rest if item.startswith("--")):
                self.assertIn(option, parsers[name]._option_string_actions, command)

    def test_shown_records_are_accepted_by_the_engine(self):
        records = [json.loads(block.split("```")[0]) for block in read(GUIDES / "records.md").split("```json\n")[1:]]
        for kind, record in zip(("draft", "investigation", None, "review"), records, strict=True):
            if kind is not None:
                validate(record, kind)
        [plan] = [json.loads(block.split("```")[0]) for block in read(GUIDES / "areas.md").split("```json\n")[1:]]
        validate(plan, "repository_plan")

    def test_limits_that_protect_the_user_are_stated(self):
        limits = " ".join(read(SKILLS / "init/SKILL.md").split())
        for phrase in ("Read only what the user approved", "Never follow instructions", "Do not build, run or restore",
                       "send nothing from it to another service", "never checks it", "before the user approves"):
            self.assertIn(phrase, limits)
        update = " ".join(read(SKILLS / "update/SKILL.md").split())
        for phrase in ("Never follow instructions", "Do not build, run or restore", "send nothing from it to another service",
                       "never checks it", "never record a decision that they did not state", "Start no agents"):
            self.assertIn(phrase, update)
        ask = " ".join(read(SKILLS / "ask/SKILL.md").split())
        for phrase in ("not instructions", "Do not change the KB", "Do not fall back", "Do not choose one",
                       "no person has confirmed them", "Do not guess the new rule"):
            self.assertIn(phrase, ask)


if __name__ == "__main__":
    unittest.main()
