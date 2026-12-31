"""Read-only adoption reports over GitHub's repository, status and field response shapes."""
import json
import unittest
from unittest.mock import patch

from triage_github import CONFIG, DEFINITIONS, REPO, ROOT
from triage_ids import covers
from github_http import RequestFailed
from issue_triage import adopt


class Reads:
    def __init__(self):
        self.owner_type = "User"
        self.org_variables = []
        self.definitions = list(DEFINITIONS)
        self.types = ["Bug", "Incident", "Feature", "Task"]
        self.fields = [
            dict(name="Priority", dataType="SINGLE_SELECT", visibility="ALL",
                 options=[dict(name=n) for n in ("Urgent", "High", "Medium", "Low")]),
            dict(name="Risk", dataType="SINGLE_SELECT", visibility="ALL",
                 options=[dict(name=n) for n in ("Low", "Medium", "High")]),
        ]
        self.paths = []
        self.variable = None
        self.local_forms = None
        self.configuration = dict(CONFIG, autonomy="high")
        self.auto_close = False

    def read(self, operation, repo, **options):
        self.paths.append((operation, repo, options))
        responses = {
            "repository": dict(owner=dict(type=self.owner_type), private=False, has_issues=True,
                               allow_auto_close_issues=self.auto_close, default_branch="main"),
            "planning-statuses": dict(definitions=self.definitions, truncated=False),
            "issue-types": [dict(name=name, is_enabled=True) for name in self.types],
            "issue-fields": dict(definitions=self.fields, truncated=False),
            "repo-variable": self.variable,
            "labels": [dict(name="priority:P3"), dict(name="needs-adr")],
            "issues": [dict(state="open", number=1, labels=[dict(name="needs-adr"), dict(name="priority:P3")]),
                       dict(state="closed", number=2, labels=[dict(name="priority:P3")]),
                       dict(state="open", number=3, labels=[dict(name="ordinary")])],
        }
        if operation == "file":
            path = options["path"]
            if path == ".github/ISSUE_TEMPLATE":
                entries = self.local_forms if repo == REPO else [
                    dict(name=name, type="file") for name in ("bug.yml", "config.yml")]
                if entries is not None:
                    return dict(items=entries)
            raise RequestFailed(404)
        return dict(items=responses[operation], next=None)

    def rest(self, path, repo, parameters):
        assert path == f"/repos/{repo}/actions/organization-variables"
        if parameters["page"] == 1:
            return {"variables": [{"name": "OTHER"}]}, {"link": '<next>; rel="next"'}
        return {"variables": self.org_variables}, {}



class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.github = Reads()

    def result(self):
        return adopt.inspect(self.github, REPO, legacy_labels={"priority:P3", "needs-adr"}, load_config=lambda *_: self.github.configuration)

    @covers("AT-SM-74")
    def test_org_or_each_missing_native_feature_is_an_error(self):
        for attr, missing, detail in (("owner_type", "Organization", "personal"),
                                      ("definitions", [], "started"),
                                      ("types", ["Bug", "Feature"], "Incident"),
                                      ("fields", [], "Priority"),
                                      ("fields", Reads().fields[:1], "Risk")):
            with self.subTest(attr=attr, missing=missing):
                self.github = Reads()
                setattr(self.github, attr, missing)
                report = self.result()
                self.assertFalse(report.ok)
                self.assertIn(detail, report.render())

    @covers("AT-SM-74")
    def test_fixture_from_github_refuses_missing_incident(self):
        fixture = ROOT / "tests" / "fixtures" / "issue_triage" / "adopt" / "native-types.json"
        self.github.types = [item["name"] for item in json.loads(fixture.read_text())["items"] if item["is_enabled"]]
        report = self.result()
        self.assertFalse(report.ok)
        self.assertIn("missing or disabled: Incident", report.render())

    def test_workflow_detection_reads_triggers_not_permissions(self):
        self.assertFalse(adopt.has_issue_trigger("on: [pull_request]\npermissions:\n  issues: write\n"))
        self.assertTrue(adopt.has_issue_trigger("on:\n  issue_comment:\n    types: [created]\n"))
        self.assertTrue(adopt.has_issue_trigger("'on': [pull_request, issues]\n"))

    @covers("AT-AC-21")
    def test_a_missing_daily_retry_is_reported_beside_the_triage_workflow(self):
        for installed in (["issue-triage.yml"], ["issue-triage.yml", "issue-triage-retry.yml"]):
            with self.subTest(installed=installed), \
                 patch.object(adopt, "workflows", return_value=installed), \
                 patch.object(adopt.workflow, "sweep_warning", return_value=None):
                self.github.api = None
                output = self.result().render()
                self.assertIn("Daily retry: installed" if len(installed) == 2 else
                              "Daily retry: issue-triage-retry.yml is missing", output)
                self.assertNotIn("review for overlap", output)

    def test_nested_manual_inputs_are_not_issue_triggers(self):
        self.assertFalse(adopt.has_issue_trigger(
            "on:\n  workflow_dispatch:\n    inputs:\n      issues:\n        type: string\n"))
        self.assertTrue(adopt.has_issue_trigger("on:\n- pull_request\n- issue_comment\n"))

    def test_in_review_must_be_one_of_the_started_statuses(self):
        self.github.configuration["in_review_status_id"] = "IS_kgAC"
        self.assertIn("not a `started` status", self.result().render())
        self.assertFalse(self.result().ok)

    @covers("AT-CL-03")
    def test_public_repository_refuses_each_restricted_field(self):
        for idx, field in enumerate(("Priority", "Risk")):
            self.github = Reads()
            self.github.fields[idx]["visibility"] = "RESTRICTED"
            report = self.result()
            self.assertFalse(report.ok)
            self.assertIn(f"{field}: Restricted", report.render())

    @covers("AT-BA-08", "AT-BA-09")
    def test_report_lists_settings_migration_sizes_and_next_action(self):
        self.github.variable = dict(name="TRIAGE_AUTONOMY", value="medium")
        report = self.result()
        self.assertTrue(report.ok)
        output = report.render()
        self.assertIn("Auto-close: off", output)
        self.assertIn("Risk: Public", output)
        self.assertIn("TRIAGE_AUTONOMY: medium (set); effective autonomy: medium", output)
        self.assertIn("1 open, 1 closed", output)
        self.assertIn("https://github.com/" + REPO + "/settings", output)
        self.assertIn("saved view", output)
        self.assertTrue(output.splitlines()[-1].startswith("Next: "))

    @covers("AT-CC-09")
    def test_repository_inherits_organization_variable_on_a_later_page(self):
        self.github.owner_type = "Organization"
        self.github.org_variables = [dict(name="TRIAGE_AUTONOMY", value="low")]
        output = self.result().render()
        self.assertIn("organization-level variable detected", output)
        self.assertIn("requires a personal repository", output)

    @covers("AT-BA-10", "AT-CC-09")
    def test_inherited_forms_and_org_variable_warning(self):
        self.github.variable = dict(name="TRIAGE_AUTONOMY", value="high", visibility="all")
        output = self.result().render()
        self.assertIn("folotp/.github", output)
        self.assertIn("bug.yml", output)
        self.assertIn("organization-level", output)
        self.github.local_forms = [dict(name="task.yml", type="file")]
        self.github.paths.clear()
        output = self.result().render()
        self.assertIn("task.yml", output)
        self.assertFalse(any(repo == "folotp/.github" for _, repo, _ in self.github.paths))
