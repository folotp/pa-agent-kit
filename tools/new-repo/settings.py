#!/usr/bin/env python3
"""Compare or apply the workshop GitHub settings baseline with an owner token."""

import argparse
import base64
import binascii
import json
import os
import re
import subprocess
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
# GitHub's base RepositoryRole IDs are the same for personal repositories.
REPOSITORY_ROLES = {"repository_admin": 5}
BOOL_ENDPOINTS = {
    "dependabot_alerts": "vulnerability-alerts",
    "dependabot_security_updates": "automated-security-fixes",
    "immutable_releases": "immutable-releases",
}
MISSING = object()


class SettingsError(Exception):
    pass


class GitHub:
    """Keep request data on stdin and avoid emitting authentication or full API responses."""

    def request(self, method, endpoint, payload=None):
        env = os.environ.copy()
        env.pop("GH_DEBUG", None)
        env["GH_PROMPT_DISABLED"] = "1"
        args = [
            "gh", "api", "--hostname", "github.com", "--include", "--method", method,
            "-H", "Accept: application/vnd.github+json",
            "-H", "X-GitHub-Api-Version: 2026-03-10", endpoint,
        ]
        body = None
        if payload is not None:
            args.extend(["--input", "-"])
            body = json.dumps(payload)
        result = subprocess.run(args, input=body, capture_output=True, text=True, env=env)
        headers, _, response = result.stdout.partition("\n\n")
        match = re.match(r"HTTP/\S+ (\d{3})\b", headers)
        if not match:
            raise SettingsError(f"{method} {endpoint}: no GitHub HTTP response.")
        status = int(match[1])
        if response.strip():
            try:
                document = json.loads(response)
            except json.JSONDecodeError:
                raise SettingsError(f"{method} {endpoint}: GitHub returned invalid JSON.") from None
        else:
            document = None
        return status, document


def expect(api, method, endpoint, accepted, payload=None):
    status, document = api.request(method, endpoint, payload)
    if status not in accepted:
        raise SettingsError(f"{method} {endpoint}: GitHub returned HTTP {status}.")
    return status, document


def load_baseline():
    return json.loads((HERE / "baseline.json").read_text(encoding="utf-8"))


def at(document, path):
    value = document
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return MISSING
        value = value[key]
    return value


def assign(document, path, value):
    *parents, key = path.split(".")
    for parent in parents:
        document = document.setdefault(parent, {})
    document[key] = value


@dataclass
class Review:
    differences: list = field(default_factory=list)
    manual: list = field(default_factory=list)
    changes: list = field(default_factory=list)

    def compare(self, label, expected, found):
        if found is MISSING:
            raise SettingsError(f"GitHub did not return {label}. Check owner administration access.")
        if found == expected:
            return False
        self.differences.append((label, expected, found))
        return True

    def change(self, method, endpoint, payload=None):
        self.changes.append((method, endpoint, payload))


def grouped_fields(review, endpoint, category, fields, found, applies, method):
    changed = {}
    for path, field in fields.items():
        if not applies(field):
            continue
        value = field["value"]
        if review.compare(f"{category}.{path}", value, at(found, path)):
            assign(changed, path, value)
    if changed:
        if method == "PUT":
            # These endpoints express the whole repository-level policy. Retain the live
            # value of any conditional field that isn't part of this repository's baseline.
            payload = {key: found[key] for key in fields if key in found}
            payload.update(changed)
        else:
            payload = changed
        review.change(method, endpoint, payload)


def plan_unavailable(status, document, private):
    return (
        private and status == 403 and isinstance(document, dict)
        and "upgrade to github" in document.get("message", "").lower()
    )


def review_classic_protection(api, review, root, branch, private):
    """Report classic branch protection left on a branch that a ruleset now protects.

    The baseline protects branches with rulesets only. Classic protection is never
    written or deleted here: removing it is PA's step once the ruleset is verified.
    """
    endpoint = f"{root}/branches/{branch}/protection"
    status, current = api.request("GET", endpoint)
    if status == 404 or plan_unavailable(status, current, private):
        return
    if status != 200:
        raise SettingsError(f"GET {endpoint}: GitHub returned HTTP {status}.")
    review.manual.append(
        f"Classic branch protection is still set on {branch}. Remove it in Settings → Branches "
        "once the ruleset read-back matches."
    )


def rules_payload(baseline, required_check=None):
    expected = deepcopy(baseline)
    expected["bypass_actors"] = [
        {"actor_type": "RepositoryRole", "actor_id": REPOSITORY_ROLES[rule["role"]], "bypass_mode": rule["mode"]}
        for rule in baseline["bypass_actors"]
    ]
    if required_check:
        for rule in expected["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["required_status_checks"] = [{"context": required_check}]
    return expected


def comparable_rule(rule, keys):
    """Keep the baseline's parameter keys; a required check compares by its context name.

    GitHub adds defaulted parameters and the app that reports a check (`integration_id`).
    Those are not baseline decisions, so they neither count as drift nor get reset.
    """
    parameters = {key: rule.get("parameters", {}).get(key) for key in keys}
    if "required_status_checks" in parameters:
        parameters["required_status_checks"] = sorted(
            check["context"] for check in parameters["required_status_checks"] or []
        )
    if "allowed_merge_methods" in parameters and parameters["allowed_merge_methods"] is not None:
        parameters["allowed_merge_methods"] = sorted(parameters["allowed_merge_methods"])
    return {"type": rule["type"], **({"parameters": parameters} if keys else {})}


def comparable_rules(expected, actual):
    """Project a ruleset onto what the baseline decides.

    The baseline's rules are a floor: each must be present with its parameters. A rule
    the baseline does not name (PA may add one, such as code scanning) is kept. GitHub's
    list ordering is immaterial, and server-assigned top-level fields are ignored.
    """
    by_type = {rule["type"]: rule for rule in actual["rules"]}
    rules = []
    for rule in expected["rules"]:
        keys = list(rule.get("parameters", {}))
        found = by_type.get(rule["type"])
        rules.append(comparable_rule(found, keys) if found else {"type": rule["type"], "missing": True})
    return {
        **{key: actual[key] for key in expected if key not in ("rules", "conditions", "bypass_actors")},
        "conditions": {"ref_name": {key: sorted(items) for key, items in actual["conditions"]["ref_name"].items()}},
        "rules": sorted(rules, key=lambda rule: rule["type"]),
        "bypass_actors": sorted(actual["bypass_actors"], key=lambda actor: json.dumps(actor, sort_keys=True)),
    }


def merged_rules(expected, actual):
    """Build the PUT body: baseline rules over the live ones, live extras preserved.

    A PUT replaces the whole rules list, so a rule or parameter the baseline does not
    name is copied from the live ruleset, and a required check keeps its reporting app.
    """
    payload = deepcopy(expected)
    live = {rule["type"]: rule for rule in actual.get("rules", [])}
    rules = []
    for rule in payload["rules"]:
        found = live.pop(rule["type"], None)
        if found and "parameters" in rule:
            parameters = {**found.get("parameters", {}), **rule["parameters"]}
            if rule["type"] == "required_status_checks":
                apps = {
                    check["context"]: check["integration_id"]
                    for check in found.get("parameters", {}).get("required_status_checks", [])
                    if check.get("integration_id") is not None
                }
                parameters["required_status_checks"] = [
                    {**check, **({"integration_id": apps[check["context"]]} if check["context"] in apps else {})}
                    for check in rule["parameters"]["required_status_checks"]
                ]
            rule = {**rule, "parameters": parameters}
        rules.append(rule)
    payload["rules"] = rules + list(live.values())
    return payload


def review_rulesets(api, review, root, specs, private, required_check=None):
    """Compare each named repository ruleset with the baseline; plan a POST or PUT."""
    endpoint = f"{root}/rulesets"
    status, listing = api.request("GET", f"{endpoint}?includes_parents=false&per_page=100")
    if plan_unavailable(status, listing, private):
        for spec in specs:
            review.manual.append(f"The {spec['name']} ruleset requires a plan that supports private repositories.")
        return
    if status != 200:
        raise SettingsError(f"GET {endpoint}: GitHub returned HTTP {status}.")
    if len(listing) == 100:
        raise SettingsError("Too many repository rulesets to verify the recorded rulesets.")
    for spec in specs:
        expected = rules_payload(spec, required_check if spec["target"] == "branch" else None)
        label = f"{expected['name']} ruleset"
        matches = [rule["id"] for rule in listing if rule.get("name") == expected["name"]]
        if len(matches) > 1:
            raise SettingsError(f"More than one repository ruleset is named {expected['name']}.")
        if not matches:
            review.compare(label, comparable_rules(expected, expected), None)
            review.change("POST", endpoint, expected)
            continue
        resource = f"{endpoint}/{matches[0]}"
        _, rule = expect(api, "GET", resource, {200})
        missing = expected.keys() - rule.keys()
        if missing:
            raise SettingsError(f"The {label} read-back is missing {', '.join(sorted(missing))}. Check owner access.")
        if review.compare(label, comparable_rules(expected, expected), comparable_rules(expected, rule)):
            review.change("PUT", resource, merged_rules(expected, rule))


def review_codeowners(api, review, root, file_spec, owner, before_first_push):
    status, document = expect(api, "GET", f"{root}/contents/.github/CODEOWNERS", {200, 404, 409})
    if status in (404, 409) and before_first_push:
        review.manual.append("Verify CODEOWNERS after the owner pushes the initial files.")
        return
    expected = file_spec["value"].format(repository_owner=owner).encode()
    try:
        content = base64.b64decode(document["content"]) if status == 200 and document["encoding"] == "base64" else None
    except (KeyError, binascii.Error):
        raise SettingsError("GitHub returned an invalid CODEOWNERS response.") from None
    if review.compare("CODEOWNERS matches the owner rule", True, content == expected):
        review.manual.append("Submit a regular pull request to correct the repository’s CODEOWNERS file.")


def inspect(api, repo, baseline, planned_bump=False, required_check=None):
    root = f"repos/{repo}"
    _, repository = expect(api, "GET", root, {200})
    if repository.get("full_name", "").casefold() != repo.casefold():
        raise SettingsError("GitHub resolved the request to a different repository.")
    if not repository.get("permissions", {}).get("admin"):
        raise SettingsError("The baseline read-back requires repository administration access.")
    private = repository["private"]
    api_fields = baseline["api"]
    review = Review()
    workflow = f"{root}/actions/workflows/mise-bump.yml"
    bump_status, _ = expect(api, "GET", workflow, {200, 404})
    bump = planned_bump or bump_status == 200

    def applies(item):
        return {
            None: True,
            "public": not private,
            "mise_bump_installed": bump,
        }[item.get("when")]

    grouped_fields(review, root, "repository", api_fields["repository"], repository, applies, "PATCH")
    for category, suffix in (("actions_permissions", "actions/permissions"),
                             ("workflow_permissions", "actions/permissions/workflow")):
        endpoint = f"{root}/{suffix}"
        _, found = expect(api, "GET", endpoint, {200})
        grouped_fields(review, endpoint, category, api_fields[category], found, applies, "PUT")
    for setting, suffix in BOOL_ENDPOINTS.items():
        endpoint = f"{root}/{suffix}"
        success = 204 if setting == "dependabot_alerts" else 200
        status, actual = expect(api, "GET", endpoint, {success, 404})
        expected = api_fields[setting]["value"]
        if setting == "dependabot_alerts":
            actual = status == 204
        elif setting == "immutable_releases":
            actual = at(actual, "enabled") if status == 200 else False
        elif status == 200:
            actual = {key: at(actual, key) for key in expected}
            if MISSING in actual.values():
                raise SettingsError("GitHub returned an incomplete Dependabot security updates status.")
        else:
            actual = None
        if review.compare(setting, expected, actual):
            review.change("PUT", endpoint)
    branch_ruleset = api_fields["branch_ruleset"]["value"]
    for branch in branch_ruleset_branches(branch_ruleset):
        review_classic_protection(api, review, root, branch, private)
    specs = [branch_ruleset, api_fields["tag_ruleset"]["value"]]
    review_rulesets(api, review, root, specs, private, required_check)
    review_codeowners(api, review, root, baseline["files"][".github/CODEOWNERS"],
                      repository["owner"]["login"], planned_bump)
    return review, private, bump


def branch_ruleset_branches(spec):
    """Branch names the branch ruleset targets, for the classic protection check."""
    return [ref.removeprefix("refs/heads/") for ref in spec["conditions"]["ref_name"]["include"]]


def browser_checks(baseline, profile, private=None, bump=True):
    print("Browser checklist")
    checks = baseline["browser_checks"] + baseline["profiles"][profile]["browser_checks"]
    for check in checks:
        when = check.get("when")
        if (when == "public" and private is True) or (when == "mise_bump_installed" and not bump):
            continue
        qualifier = " (public repositories)" if when == "public" and private is None else ""
        print(f"  - {check['page']}{qualifier} — {check['value']}")


def dry_plan(repo, profile, baseline, apply=False, handoff=True):
    root = f"repos/{repo}"
    if apply:
        print("  GET user (verify the repository owner)")
    branches = branch_ruleset_branches(baseline["api"]["branch_ruleset"]["value"])
    checks = (
        (root, "PATCH"),
        (f"{root}/actions/workflows/mise-bump.yml", None),
        (f"{root}/actions/permissions", "PUT"),
        (f"{root}/actions/permissions/workflow", "PUT"),
        *((f"{root}/{suffix}", "PUT") for suffix in BOOL_ENDPOINTS.values()),
        (f"{root}/contents/.github/CODEOWNERS", None),
    )
    for endpoint, method in checks:
        print(f"  GET {endpoint}")
        if apply and method:
            print(f"    If changed: {method} {endpoint}; then GET to verify")
    for branch in branches:
        print(f"  GET {root}/branches/{branch}/protection")
        print("    If classic protection is set: report it for PA to remove; never written")
    print(f"  GET {root}/rulesets?includes_parents=false&per_page=100")
    print(f"  For each named ruleset that exists: GET {root}/rulesets/<id>")
    if apply:
        print(f"    If missing: POST {root}/rulesets; then GET to verify")
        print(f"    If changed: PUT {root}/rulesets/<id>; then GET to verify")
    browser_checks(baseline, profile)
    if handoff:
        print("done: settings plan printed")
        print("left for PA: approve the settings write and release the owner token")
        print("next: /dev-github-settings-fix-drift")


def report(review, private, bump, baseline, profile):
    for key, expected, actual in review.differences:
        print(f"  {key}: expected {json.dumps(expected, sort_keys=True)}, found {json.dumps(actual, sort_keys=True)}")
    for item in review.manual:
        print(f"  Check by hand: {item}")
    browser_checks(baseline, profile, private, bump)
    if review.differences:
        print(f"done: read-back found {len(review.differences)} difference(s)")
        print("left for PA: review the differences and complete the browser checklist")
        print("next: /dev-github-settings-fix-drift")
    else:
        print("done: verifiable settings match the baseline")
        print("left for PA: complete the browser checklist")
        print("next: /dev-repo-create")
    return bool(review.differences)


def run(argv=None, api=None):
    baseline = load_baseline()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check", "apply"))
    parser.add_argument("repository", help="GitHub repository in owner/name form")
    parser.add_argument("--profile", required=True, choices=baseline["profiles"])
    parser.add_argument("--dry-run", action="store_true", help="print calls without contacting GitHub")
    parser.add_argument("--planned-mise-bump", action="store_true", help="include the bump workflow prepared for first push")
    parser.add_argument("--required-check", help="CI check name if this repository uses a different name than the starter")
    parser.add_argument("--yes", action="store_true", help="confirm the owner approved the settings write")
    args = parser.parse_args(argv)
    if not REPOSITORY.fullmatch(args.repository) or args.repository.split("/")[1] in (".", ".."):
        parser.error("repository must be a GitHub owner/name")
    applying = args.operation == "apply"
    if args.dry_run:
        dry_plan(args.repository, args.profile, baseline, applying)
        return 0
    if applying and not args.yes:
        parser.error("apply requires explicit owner approval (--yes)")
    if api is None:
        if not os.environ.get("GH_TOKEN"):
            raise SettingsError("Run through the owner token command in your own terminal.")
        api = GitHub()
    if applying:
        _, actor = expect(api, "GET", "user", {200})
        if actor.get("login", "").lower() != args.repository.split("/")[0].lower():
            raise SettingsError("Run the settings write as the personal repository owner.")
    review_args = (api, args.repository, baseline, args.planned_mise_bump, args.required_check)
    review, private, bump = inspect(*review_args)
    if applying and review.changes:
        for method, endpoint, payload in review.changes:
            expect(api, method, endpoint, {200, 201, 204}, payload)
        review, private, bump = inspect(*review_args)
    return int(report(review, private, bump, baseline, args.profile))


if __name__ == "__main__":
    try:
        sys.exit(run())
    except (SettingsError, OSError) as error:
        print(f"settings: {error}", file=sys.stderr)
        sys.exit(2)
