"""The generated `github-issues` plugin and its drift check (tools/workshop/issue_plugin.py), and the skill itself."""

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from triage_ids import covers

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools" / "workshop"), str(ROOT / "harness" / "lib")]
import issue_plugin
from issue_triage import actions

SKILL = ROOT / "harness/skills/github-issues/SKILL.md"


class DriftTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        shutil.copytree(ROOT / "harness/skills", self.root / "harness/skills")
        issue_plugin.write(self.root)
        self.copy = self.root / issue_plugin.PLUGIN_SKILLS / "github-issues/SKILL.md"

    @covers("AT-SK-03")
    def test_an_edited_missing_or_added_copy_is_found(self):
        self.assertEqual(issue_plugin.differences(self.root), [])
        generated = self.copy.read_text()
        self.copy.write_text(generated + "\nAn edit.\n")
        self.assertEqual(issue_plugin.differences(self.root),
                         ["github-issues/SKILL.md: differs from harness/skills/github-issues/SKILL.md"])
        self.copy.unlink()
        self.assertEqual(issue_plugin.differences(self.root), ["github-issues/SKILL.md: missing"])
        self.copy.write_text(generated)
        self.copy.with_name("extra.md").write_text("x")
        self.assertEqual(issue_plugin.differences(self.root), ["github-issues/extra.md: not a file of the core's skills"])
        issue_plugin.write(self.root)
        self.assertEqual(issue_plugin.differences(self.root), [])

    def test_a_link_out_of_the_skill_leads_to_github(self):
        text = self.copy.read_text()
        self.assertIn("](https://github.com/folotp/pa-agent-kit/blob/main/harness/templates/issue-creation-contract.md)", text)
        self.assertNotIn("](../", text)

    @covers("AT-SK-03")
    def test_the_committed_plugin_matches_and_check_runs_the_comparison(self):
        self.assertEqual(issue_plugin.differences(ROOT), [])
        self.assertIn("tools/workshop/issue_plugin.py --check", (ROOT / "harness.toml").read_text())

    @covers("AT-SK-03")
    def test_no_harness_repository_enables_the_plugin(self):
        for path in (".claude/settings.json", "harness/bindings/.claude/settings.json"):
            enabled = json.loads((ROOT / path).read_text()).get("enabledPlugins", {})
            self.assertFalse([name for name, on in enabled.items() if on and name.startswith("github-issues@")], path)


class SkillTest(unittest.TestCase):
    def setUp(self):
        self.text = SKILL.read_text()

    @covers("AT-SK-04")
    def test_the_connector_check_is_recorded_and_its_limits_are_in_the_skill(self):
        """PA checked both chat clients on 2026-12-26 (folotp/test-repo#131 and #132)."""
        chat = " ".join(self.text.split("## In a chat without a shell")[1].split())
        self.assertIn("Claude's connector sets the type and the priority. ChatGPT's sets neither", chat)
        decisions = (ROOT / "harness/docs/adr/0001-issue-triage-and-state-machine.md").read_text()
        row = next(line for line in decisions.splitlines() if line.startswith("| V31 |"))
        self.assertIn("Checked by PA (R6, 2026-12-26", row)

    @covers("AT-SK-01")
    def test_every_action_is_in_the_skill_and_no_vocabulary_is(self):
        for action in (*actions.COMMANDS, "split", "claim", "release", "ask", "complete", "request-review", "take", "queue",
                       "run"):
            with self.subTest(action):
                self.assertRegex(self.text, r"`%s[ `]" % action)
        # The repository's own words belong to its configuration: an area label, or a type or priority as a value.
        self.assertNotRegex(self.text, r"area: |\b(Urgent|High|Medium|Low|Incident)\b|--(type|priority) [A-Z][a-z]")

    @covers("AT-SK-02")
    def test_a_repository_outside_pas_goes_to_the_upstream_skill(self):
        self.assertRegex(self.text, r"A repository PA does not own:\*\* use the `dev-file-upstream` skill")

    def test_the_description_fits_the_clients(self):
        description = re.search(r"^description: (.*)$", self.text, re.M)[1]
        self.assertLessEqual(len(description), 1024)
        self.assertNotIn(": ", description)  # it would end a plain YAML value


if __name__ == "__main__":
    unittest.main()
