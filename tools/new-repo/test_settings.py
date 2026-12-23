"""Verify requests and read-back against a fake GitHub with realistic REST responses."""

import base64
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from unittest.mock import patch

import settings

REPO = "example-owner/example-repo"
ROOT = f"repos/{REPO}"


class FakeGitHub:
    def __init__(self):
        upgrade = (403, {"message": "Upgrade to GitHub Pro or make this repository public."})
        self.records = {
            ROOT: (200, {
                "private": True, "full_name": REPO, "owner": {"login": "example-owner"},
                "permissions": {"admin": True},
                "allow_merge_commit": True, "allow_squash_merge": True,
                "allow_rebase_merge": False, "allow_auto_merge": False,
                "delete_branch_on_merge": False,
            }),
            f"{ROOT}/actions/workflows/mise-bump.yml": (404, {}),
            f"{ROOT}/actions/permissions": (200, {
                "enabled": True, "allowed_actions": "all", "sha_pinning_required": False,
            }),
            f"{ROOT}/actions/permissions/workflow": (200, {
                "default_workflow_permissions": "write", "can_approve_pull_request_reviews": False,
            }),
            f"{ROOT}/vulnerability-alerts": (404, {}),
            f"{ROOT}/automated-security-fixes": (200, {"enabled": True, "paused": False}),
            f"{ROOT}/immutable-releases": (200, {"enabled": True}),
            f"{ROOT}/branches/main/protection": upgrade,
            f"{ROOT}/rulesets?includes_parents=false&per_page=100": upgrade,
            f"{ROOT}/contents/.github/CODEOWNERS": (200, {
                "content": base64.b64encode(b"* @example-owner\n").decode(), "encoding": "base64",
            }),
        }
        self.calls = []

    def get(self, endpoint):
        self.calls.append(endpoint)
        return deepcopy(self.records[endpoint])


class SettingsTest(unittest.TestCase):
    def run_cli(self, api, operation, *flags):
        with redirect_stdout(io.StringIO()) as report:
            status = settings.run([operation, REPO, "--profile", "plain", *flags], api=api)
        return status, report.getvalue()

    def test_check_reads_and_reports_private_plan_limits_without_writes(self):
        api = FakeGitHub()
        status, report = self.run_cli(api, "check")
        self.assertEqual(status, 1)
        self.assertIn("requires a plan", report)
        self.assertIn("Grouped", report.title())
        self.assertNotIn("Limit issue creation", report)

    def test_each_difference_names_its_page_and_value_and_nothing_is_written(self):
        api = FakeGitHub()
        api.records[f"{ROOT}/actions/workflows/mise-bump.yml"] = (200, {})
        status, report = self.run_cli(api, "check")
        self.assertEqual(status, 1)
        page = f"https://github.com/{REPO}/settings"
        self.assertIn(f"PA sets: General → Pull Requests → Allow merge commits: false — {page} (now true)", report)
        self.assertIn("PA sets: Actions → General → Allow GitHub Actions to create and approve pull requests: "
                      f"true — {page}/actions (now false)", report)
        self.assertIn(f"PA sets: Advanced Security → Dependabot alerts: true — {page}/security_analysis (now false)", report)
        self.assertNotIn("cannot read it", report)

    def test_every_api_setting_of_the_baseline_has_a_page(self):
        api = settings.load_baseline()["api"]
        labels = {f"{category}.{path}" for category in ("repository", "actions_permissions", "workflow_permissions")
                  for path in api[category]} | set(settings.BOOL_ENDPOINTS)
        self.assertEqual(labels, set(settings.PAGES))

    def test_a_collaborator_gets_unreadable_settings_as_checks_never_as_a_match_or_as_off(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        repository = api.records[ROOT][1]
        repository["permissions"] = {"admin": False}
        repository.update(allow_merge_commit=False, delete_branch_on_merge=True)
        del repository["security_and_analysis"]
        for suffix in ("actions/permissions", "actions/permissions/workflow"):
            api.records[f"{ROOT}/{suffix}"] = (403, {"message": "Must have admin rights"})
        for suffix in ("vulnerability-alerts", "automated-security-fixes", "immutable-releases"):
            api.records[f"{ROOT}/{suffix}"] = (404, {"message": "Not Found"})
        for index in (1, 2):
            del api.records[f"{ROOT}/rulesets/{index}"][1]["bypass_actors"]
        status, report = self.run_cli(api, "check")
        self.assertEqual(status, 0, report)
        self.assertNotIn("PA sets", report)
        for name in ("Secret Protection:", "Push protection:", "Dependabot alerts:", "Dependabot security updates:",
                     "Enable release immutability:", "Workflow permissions:", "main ruleset bypass list:",
                     "release-tags ruleset bypass list:"):
            self.assertRegex(report, f"PA checks \\(this credential cannot read it\\): .*{name}")
        self.assertIn("main has no classic branch protection", report)
        self.assertIn("setting(s) not readable", report)
        self.assertNotIn(f"{ROOT}/branches/main/protection", api.calls)

    def test_dry_run_does_not_call_github(self):
        with patch.object(settings, "GitHub", side_effect=AssertionError("GitHub invoked")):
            status, report = self.run_cli(None, "check", "--dry-run")
        self.assertEqual(status, 0)
        self.assertIn(f"GET {ROOT}/vulnerability-alerts", report)
        self.assertNotIn("PUT", report)

    def test_there_is_no_write_operation(self):
        api = FakeGitHub()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli(api, "apply")
        self.assertEqual(api.calls, [])

    def test_unexpected_permission_denial_is_an_error(self):
        api = FakeGitHub()
        api.records[f"{ROOT}/branches/main/protection"] = (403, {"message": "Resource not accessible"})
        with self.assertRaisesRegex(settings.SettingsError, "HTTP 403"):
            self.run_cli(api, "check")

    def public(self, api, rulesets=()):
        api.records[ROOT][1].update({
            "private": False, "pull_request_creation_policy": "collaborators_only",
            "security_and_analysis": {
                "secret_scanning": {"status": "enabled"},
                "secret_scanning_push_protection": {"status": "enabled"},
            },
        })
        api.records[f"{ROOT}/branches/main/protection"] = (404, {"message": "Branch not protected"})
        api.records[f"{ROOT}/rulesets?includes_parents=false&per_page=100"] = (
            200, [{"id": index, "name": rule["name"]} for index, rule in enumerate(rulesets, 1)],
        )
        for index, rule in enumerate(rulesets, 1):
            api.records[f"{ROOT}/rulesets/{index}"] = (200, {"id": index, **deepcopy(rule)})
        return api

    def live_main_ruleset(self):
        """The main ruleset as GitHub returns it, with fields the baseline does not decide."""
        expected = settings.rules_payload(settings.load_baseline()["api"]["branch_ruleset"]["value"])
        for rule in expected["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["required_status_checks"] = [{"context": "Core checks", "integration_id": 15368}]
            if rule["type"] == "pull_request":
                rule["parameters"].update({"required_reviewers": [], "require_extra_approval_for_unattributed_changes": True})
        expected["rules"].append({"type": "code_scanning", "parameters": {"code_scanning_tools": []}})
        expected["source"] = REPO
        return expected

    def tag_ruleset(self):
        return settings.rules_payload(settings.load_baseline()["api"]["tag_ruleset"]["value"])

    def test_missing_rulesets_are_printed_for_import_with_a_pull_request_only_main_bypass(self):
        api = self.public(FakeGitHub())
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        imports = {ruleset["name"]: ruleset for ruleset in review.imports}
        self.assertEqual(set(imports), {"main", "release-tags"})
        self.assertEqual(imports["main"]["bypass_actors"], [
            {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "pull_request"},
        ])
        self.assertEqual(imports["main"]["conditions"]["ref_name"]["include"], ["refs/heads/main"])
        rules = {rule["type"]: rule.get("parameters") for rule in imports["main"]["rules"]}
        self.assertEqual(rules["required_status_checks"]["required_status_checks"], [{"context": "Core checks"}])
        self.assertTrue(rules["pull_request"]["required_review_thread_resolution"])
        self.assertEqual(imports["release-tags"]["bypass_actors"], [
            {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "always"},
        ])
        _, report = self.run_cli(api, "check")
        self.assertIn("Import the main ruleset", report)

    def test_matching_ruleset_with_live_extras_is_not_drift(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        self.assertFalse([key for key, *_ in review.differences if "ruleset" in key])
        self.assertEqual((review.imports, review.unread), ([], []))

    def test_ruleset_drift_in_the_bypass_list_or_a_rule_is_reported(self):
        for drift in ("bypass", "rule"):
            with self.subTest(drift=drift):
                live = self.live_main_ruleset()
                if drift == "bypass":
                    live["bypass_actors"] = [{"actor_id": 1, "actor_type": "User", "bypass_mode": "always"}]
                else:
                    for rule in live["rules"]:
                        if rule["type"] == "pull_request":
                            rule["parameters"]["required_review_thread_resolution"] = False
                api = self.public(FakeGitHub(), [live, self.tag_ruleset()])
                review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
                self.assertEqual([key for key, *_ in review.differences if "ruleset" in key], ["main ruleset"])

    def test_required_check_override_names_the_ruleset_check(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline(), required_check="Marketplace validation")
        expected = next(expected for key, expected, _ in review.differences if key == "main ruleset")
        checks = next(rule for rule in expected["rules"] if rule["type"] == "required_status_checks")
        self.assertEqual(checks["parameters"]["required_status_checks"], ["Marketplace validation"])

    def test_leftover_classic_protection_is_reported_and_never_written(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        endpoint = f"{ROOT}/branches/main/protection"
        api.records[endpoint] = (200, {"enforce_admins": {"enabled": True}})
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        self.assertTrue(any("Classic branch protection is still set on main" in item for item in review.manual))

    def test_contents_drift_does_not_emit_file_contents_or_edit_them(self):
        api = FakeGitHub()
        path = f"{ROOT}/contents/.github/CODEOWNERS"
        api.records[path][1]["content"] = base64.b64encode(b"private-file-text").decode()
        status, report = self.run_cli(api, "check")
        self.assertEqual(status, 1)
        self.assertIn("pull request to correct", report)
        self.assertNotIn("private-file-text", report)


if __name__ == "__main__":
    unittest.main()
