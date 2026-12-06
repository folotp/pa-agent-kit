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
            "user": (200, {"login": "example-owner"}),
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

    def request(self, method, endpoint, payload=None):
        self.calls.append((method, endpoint, payload))
        if method == "GET":
            return deepcopy(self.records[endpoint])
        if endpoint.endswith("/vulnerability-alerts"):
            self.records[endpoint] = (204, None)
        else:
            self.records[endpoint][1].update(payload)
        return 204, None


class SettingsTest(unittest.TestCase):
    def run_cli(self, api, operation, *flags):
        with redirect_stdout(io.StringIO()) as report:
            status = settings.run([operation, REPO, "--profile", "plain", *flags], api=api)
        return status, report.getvalue()

    def test_check_reads_and_reports_private_plan_limits_without_writes(self):
        api = FakeGitHub()
        status, report = self.run_cli(api, "check")
        self.assertEqual(status, 1)
        self.assertTrue(all(call[0] == "GET" for call in api.calls))
        self.assertIn("requires a plan", report)
        self.assertIn("Grouped", report.title())
        self.assertNotIn("Limit issue creation", report)

    def test_apply_reconciles_drift_then_reads_back_and_second_run_writes_nothing(self):
        api = FakeGitHub()
        status, report = self.run_cli(api, "apply", "--yes", "--planned-mise-bump")
        self.assertEqual(status, 0, report)
        writes = [call for call in api.calls if call[0] != "GET"]
        self.assertEqual(writes, [
            ("PATCH", ROOT, {"allow_merge_commit": False, "delete_branch_on_merge": True}),
            ("PUT", f"{ROOT}/actions/permissions",
             {"enabled": True, "allowed_actions": "all", "sha_pinning_required": True}),
            ("PUT", f"{ROOT}/actions/permissions/workflow",
             {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": True}),
            ("PUT", f"{ROOT}/vulnerability-alerts", None),
        ])
        self.assertGreater(api.calls.count(("GET", ROOT, None)), 1)
        api.calls.clear()
        status, _ = self.run_cli(api, "apply", "--yes", "--planned-mise-bump")
        self.assertEqual(status, 0)
        self.assertTrue(all(call[0] == "GET" for call in api.calls))

    def test_apply_without_bump_does_not_set_approval_policy(self):
        api = FakeGitHub()
        self.run_cli(api, "apply", "--yes")
        self.assertIn(
            ("PUT", f"{ROOT}/actions/permissions/workflow",
             {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False}),
            api.calls,
        )

    def test_dry_run_does_not_call_github(self):
        with patch.object(settings, "GitHub", side_effect=AssertionError("GitHub invoked")):
            status, report = self.run_cli(None, "apply", "--dry-run")
        self.assertEqual(status, 0)
        self.assertIn(f"GET {ROOT}/vulnerability-alerts", report)
        self.assertIn(f"PUT {ROOT}/vulnerability-alerts", report)

    def test_apply_requires_approval_and_the_personal_owner(self):
        api = FakeGitHub()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli(api, "apply")
        self.assertEqual(api.calls, [])
        api.records["user"] = (200, {"login": "another-owner"})
        with self.assertRaisesRegex(settings.SettingsError, "personal repository owner"):
            self.run_cli(api, "apply", "--yes")
        self.assertEqual(api.calls, [("GET", "user", None)])

    def test_unexpected_permission_denial_is_an_error_before_any_write(self):
        api = FakeGitHub()
        api.records[f"{ROOT}/branches/main/protection"] = (403, {"message": "Resource not accessible"})
        with self.assertRaisesRegex(settings.SettingsError, "HTTP 403"):
            self.run_cli(api, "apply", "--yes")
        self.assertTrue(all(call[0] == "GET" for call in api.calls))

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

    def test_public_review_creates_both_rulesets_with_a_pull_request_only_main_bypass(self):
        api = self.public(FakeGitHub())
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        posted = {body["name"]: body for method, _, body in review.changes if method == "POST"}
        self.assertEqual(set(posted), {"main", "release-tags"})
        self.assertEqual(posted["main"]["bypass_actors"], [
            {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "pull_request"},
        ])
        self.assertEqual(posted["main"]["conditions"]["ref_name"]["include"], ["refs/heads/main"])
        rules = {rule["type"]: rule.get("parameters") for rule in posted["main"]["rules"]}
        self.assertEqual(rules["required_status_checks"]["required_status_checks"], [{"context": "Core checks"}])
        self.assertTrue(rules["pull_request"]["required_review_thread_resolution"])
        self.assertEqual(posted["release-tags"]["bypass_actors"], [
            {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "always"},
        ])
        self.assertFalse(any("protection" in resource for _, resource, _ in review.changes))

    def test_matching_ruleset_with_live_extras_is_not_drift(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        self.assertFalse([change for change in review.changes if "rulesets" in change[1]])
        self.assertFalse([key for key, *_ in review.differences if "ruleset" in key])

    def test_ruleset_drift_is_corrected_and_live_extras_are_kept(self):
        live = self.live_main_ruleset()
        live["bypass_actors"] = [{"actor_id": 1, "actor_type": "User", "bypass_mode": "always"}]
        for rule in live["rules"]:
            if rule["type"] == "pull_request":
                rule["parameters"]["required_review_thread_resolution"] = False
        api = self.public(FakeGitHub(), [live, self.tag_ruleset()])
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        self.assertEqual([key for key, *_ in review.differences if "ruleset" in key], ["main ruleset"])
        method, resource, body = next(change for change in review.changes if "rulesets" in change[1])
        self.assertEqual((method, resource), ("PUT", f"{ROOT}/rulesets/1"))
        self.assertEqual(body["bypass_actors"], [
            {"actor_type": "RepositoryRole", "actor_id": 5, "bypass_mode": "pull_request"},
        ])
        rules = {rule["type"]: rule.get("parameters") for rule in body["rules"]}
        self.assertTrue(rules["pull_request"]["required_review_thread_resolution"])
        self.assertTrue(rules["pull_request"]["require_extra_approval_for_unattributed_changes"])
        self.assertEqual(rules["required_status_checks"]["required_status_checks"],
                         [{"context": "Core checks", "integration_id": 15368}])
        self.assertIn("code_scanning", rules)

    def test_required_check_override_names_the_ruleset_check(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline(), required_check="Marketplace validation")
        _, _, body = next(change for change in review.changes if "rulesets" in change[1])
        checks = next(rule for rule in body["rules"] if rule["type"] == "required_status_checks")
        self.assertEqual(checks["parameters"]["required_status_checks"], [{"context": "Marketplace validation"}])

    def test_leftover_classic_protection_is_reported_and_never_written(self):
        api = self.public(FakeGitHub(), [self.live_main_ruleset(), self.tag_ruleset()])
        endpoint = f"{ROOT}/branches/main/protection"
        api.records[endpoint] = (200, {"enforce_admins": {"enabled": True}})
        review, _, _ = settings.inspect(api, REPO, settings.load_baseline())
        self.assertTrue(any("Classic branch protection is still set on main" in item for item in review.manual))
        self.assertFalse([change for change in review.changes if change[1] == endpoint])

    def test_contents_drift_does_not_emit_file_contents_or_edit_them(self):
        api = FakeGitHub()
        path = f"{ROOT}/contents/.github/CODEOWNERS"
        api.records[path][1]["content"] = base64.b64encode(b"private-file-text").decode()
        status, report = self.run_cli(api, "apply", "--yes")
        self.assertEqual(status, 1)
        self.assertIn("pull request to correct", report)
        self.assertNotIn("private-file-text", report)
        self.assertTrue(all(method == "GET" for method, target, _ in api.calls if target == path))


if __name__ == "__main__":
    unittest.main()
