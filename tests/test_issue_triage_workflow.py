"""Offline contracts for the portable Actions workflow (D11 and D16)."""

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_workflows import check_pins
from triage_ids import covers
import triage_support  # noqa: F401  (adds the core package to the import path)
from github_http import AGENT_ACCOUNT

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "harness/templates/issue-triage.yml"
RETRY_TEMPLATE = ROOT / "harness/templates/issue-triage-retry.yml"
INSTALLED_HEADER = ("# The core's starter harness/templates/%s, with the core at harness/: "
                    "change it there first (tests/test_issue_triage_workflow.py).")


def parsed(path):
    return json.loads(subprocess.check_output(
        ["ruby", "-rpsych", "-rjson", "-e", "puts Psych.safe_load(File.read(ARGV.first)).to_json", str(path)], text=True))


class InstalledCopyTest(unittest.TestCase):
    """The workshop runs its own templates, so what the other tests prove of one holds for both."""

    @staticmethod
    def without_pins(text):
        """Dependabot raises the pins of the installed copy only; check-pins checks their form."""
        return re.sub(r"(?m)(uses: [^@\s]+)@[0-9a-f]{40} # v[0-9.]+$", r"\1", text)

    def test_only_the_header_the_core_path_and_the_pins_differ(self):
        for template in (TEMPLATE, RETRY_TEMPLATE):
            with self.subTest(template.name):
                installed = ROOT / ".github/workflows" / template.name
                _, body = template.read_text(encoding="utf-8").split("\n", 1)
                expected = (INSTALLED_HEADER % template.name + "\n"
                            + body.replace(" .harness/issue-triage ", " harness/issue-triage "))
                self.assertEqual(self.without_pins(installed.read_text(encoding="utf-8")), self.without_pins(expected))


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = parsed(TEMPLATE)
        cls.jobs = cls.workflow["jobs"]

    @covers("AT-AC-01")
    def test_permission_and_expression_boundaries(self):
        self.assertEqual(self.workflow["permissions"], {})
        self.assertEqual(set(self.jobs), {"judge", "reconcile"})
        self.assertEqual(self.jobs["judge"]["permissions"],
                         dict(contents="read", issues="read", actions="read"))
        self.assertEqual(self.jobs["reconcile"]["permissions"],
                         {"contents": "read", "issues": "write", "pull-requests": "read", "checks": "read"})
        for job in self.jobs.values():
            checkout = job["steps"][0]
            self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
            self.assertEqual(checkout["with"], {
                "ref": "${{ format('refs/heads/{0}', github.event.repository.default_branch) }}",
                "persist-credentials": False,
            })
            for step in job["steps"]:
                script = step.get("run", "")
                self.assertNotIn("${{", script)
                if "issue-triage actions" in script:
                    self.assertEqual(step["env"]["GH_TOKEN"], "${{ github.token }}")
        self.assertNotIn("vars.", json.dumps(self.jobs["judge"].get("timeout-minutes")))
        self.assertEqual(self.workflow["concurrency"]["queue"], "max")
        self.assertIs(self.workflow["concurrency"]["cancel-in-progress"], False)

    @covers("AT-AC-15")
    def test_trigger_types_and_owner_gate(self):
        events = self.workflow.get("on") or self.workflow["true"]
        self.assertEqual(set(events), {"issues", "issue_comment", "workflow_dispatch", "schedule"})
        self.assertEqual(set(events["issues"]["types"]), {
            "opened", "reopened", "edited", "closed", "assigned", "unassigned", "status_changed",
            "typed", "untyped", "field_added", "field_removed",
        })
        self.assertEqual(events["issue_comment"]["types"], ["created"])
        for job in self.jobs.values():
            self.assertIn("github.event.comment.user.id == github.event.repository.owner.id", job["if"])
            self.assertIn("!github.event.issue.pull_request", job["if"])
            self.assertIn("github.ref == format('refs/heads/{0}', github.event.repository.default_branch)", job["if"])

    @covers("AT-AC-23")
    def test_only_the_owner_the_agent_account_and_the_retry_can_dispatch(self):
        for name, job in self.jobs.items():
            with self.subTest(name):
                gate = " ".join(job["if"].split()).split("(github.event_name != 'workflow_dispatch' || ")[1]
                self.assertEqual(gate, "github.event.sender.id == github.event.repository.owner.id || "
                                       "github.event.sender.login == '%s' || "
                                       "github.event.sender.login == 'github-actions[bot]')" % AGENT_ACCOUNT)

    @covers("AT-AC-03", "AT-AC-17")
    def test_sweep_and_model_boundaries(self):
        judge, reconcile = self.jobs["judge"], self.jobs["reconcile"]
        self.assertIn("github.event_name != 'schedule'", judge["if"])
        self.assertIn("!cancelled()", reconcile["if"])
        self.assertEqual(reconcile["needs"], "judge")
        self.assertEqual(reconcile["concurrency"]["group"], "issue-triage-writer")
        self.assertEqual(reconcile["concurrency"]["queue"], "max")
        preparation = next(step for step in judge["steps"] if step.get("id") == "prepare")
        self.assertEqual(preparation["if"], "steps.setup.outputs.has_secret == 'true'")
        self.assertNotIn("secrets.", json.dumps(reconcile))
        model = next(step for step in judge["steps"] if step.get("id") == "model")
        self.assertIn("anthropics/claude-code-action/base-action@", model["uses"])
        self.assertEqual(model["if"], "steps.prepare.outputs.model != ''")
        self.assertEqual(model["with"]["claude_code_oauth_token"], "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}")
        self.assertEqual(model["env"]["CLAUDE_WORKING_DIR"], "${{ steps.setup.outputs.workdir }}")
        with tempfile.TemporaryDirectory() as root:
            copy = Path(root) / ".github/workflows/issue-triage.yml"
            copy.parent.mkdir(parents=True)
            copy.write_bytes(TEMPLATE.read_bytes())
            self.assertEqual(check_pins(root), (0, ""))

    @covers("AT-AC-20")
    def test_the_judge_hands_a_reached_cap_to_the_writer(self):
        self.assertIn("steps.prepare.outputs.plan", self.jobs["judge"]["outputs"]["plan"])


class RetryWorkflowTest(unittest.TestCase):
    """The daily retry of capped issues (#522)."""

    @covers("AT-AC-07", "AT-AC-21")
    def test_it_only_starts_runs_with_no_model_no_secret_and_no_issue_write(self):
        workflow = parsed(RETRY_TEMPLATE)
        events = workflow.get("on") or workflow["true"]
        self.assertEqual(set(events), {"schedule", "workflow_dispatch"})
        minute, hour, *days = events["schedule"][0]["cron"].split()
        self.assertEqual((hour, days), ("0", ["*", "*", "*"]))  # daily, in the hour after the count resets at 00:00 UTC
        self.assertNotEqual(minute, "0")
        self.assertEqual(workflow["permissions"], {})
        self.assertEqual(list(workflow["jobs"]), ["retry"])
        job = workflow["jobs"]["retry"]
        self.assertEqual(job["permissions"], {"contents": "read", "issues": "read", "actions": "write"})
        self.assertEqual(job["if"], "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)")
        self.assertNotIn("secrets.", json.dumps(workflow))
        checkout, start = job["steps"]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertIs(checkout["with"]["persist-credentials"], False)
        self.assertEqual(start["run"], ".harness/issue-triage actions retry")
        # The runs it starts come from the workflow's own token, which both jobs of issue-triage.yml admit.
        for name, admitted in parsed(TEMPLATE)["jobs"].items():
            self.assertIn("github.event.sender.login == 'github-actions[bot]'", admitted["if"], name)
            self.assertNotEqual(admitted["permissions"].get("actions"), "write")
        with tempfile.TemporaryDirectory() as root:
            copy = Path(root) / ".github/workflows" / RETRY_TEMPLATE.name
            copy.parent.mkdir(parents=True)
            copy.write_bytes(RETRY_TEMPLATE.read_bytes())
            self.assertEqual(check_pins(root), (0, ""))
