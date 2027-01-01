"""The typed command and the plain sentence must not compete (harness ADR 0010)."""
from pathlib import Path
import re
import unittest

SKILLS = Path(__file__).resolve().parents[1] / "harness" / "skills"


def text(name):
    return (SKILLS / name / "SKILL.md").read_text()


def description(name):
    return re.search(r"(?m)^description: (.*)$", text(name))[1]


class DevIssueTriageTest(unittest.TestCase):
    def test_only_the_issues_skill_answers_a_plain_sentence(self):
        _, command, _ = text("dev-issue-triage").split("---", 2)
        self.assertIn("disable-model-invocation: true", command.splitlines())
        policy = (SKILLS / "dev-issue-triage/agents/openai.yaml").read_text()
        self.assertIn("allow_implicit_invocation: false", policy)
        self.assertNotIn("disable-model-invocation", text("github-issues"))
        self.assertIn('"triage all open issues about X"', description("github-issues"))

    def test_the_command_points_to_the_one_copy_of_the_rules(self):
        heading = "Issues that PA names by a criterion"
        self.assertIn("### " + heading, text("github-issues"))
        self.assertIn(heading, text("dev-issue-triage"))


if __name__ == "__main__":
    unittest.main()
