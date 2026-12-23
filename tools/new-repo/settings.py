#!/usr/bin/env python3
"""Compare a repository's GitHub settings with the workshop baseline, and prepare each change for PA.

It only reads, with the session's own credential. PA changes a setting in GitHub (harness ADR 0007,
decision 3 and the "Settings" policy row): each difference, and each setting this credential cannot
read, comes with its page and the exact value.
"""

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
# Where PA changes each setting: the page under https://github.com/OWNER/NAME/settings, and GitHub's name for it.
PAGES = {
    "repository.allow_merge_commit": ("", "General → Pull Requests → Allow merge commits"),
    "repository.allow_squash_merge": ("", "General → Pull Requests → Allow squash merging"),
    "repository.allow_rebase_merge": ("", "General → Pull Requests → Allow rebase merging"),
    "repository.allow_auto_merge": ("", "General → Pull Requests → Allow auto-merge"),
    "repository.delete_branch_on_merge": ("", "General → Pull Requests → Automatically delete head branches"),
    "repository.pull_request_creation_policy": ("", "General → Features → Pull requests, who can create them"),
    "repository.security_and_analysis.secret_scanning.status":
        ("/security_analysis", "Advanced Security → Secret Protection"),
    "repository.security_and_analysis.secret_scanning_push_protection.status":
        ("/security_analysis", "Advanced Security → Secret Protection → Push protection"),
    "actions_permissions.enabled": ("/actions", "Actions → General → Actions permissions"),
    "actions_permissions.allowed_actions":
        ("/actions", "Actions → General → Actions permissions, which actions may run"),
    "actions_permissions.sha_pinning_required":
        ("/actions", "Actions → General → Require actions to be pinned to a full-length commit SHA"),
    "workflow_permissions.default_workflow_permissions": ("/actions", "Actions → General → Workflow permissions"),
    "workflow_permissions.can_approve_pull_request_reviews":
        ("/actions", "Actions → General → Allow GitHub Actions to create and approve pull requests"),
    "dependabot_alerts": ("/security_analysis", "Advanced Security → Dependabot alerts"),
    "dependabot_security_updates": ("/security_analysis", "Advanced Security → Dependabot security updates"),
    "immutable_releases": ("", "General → Releases → Enable release immutability"),
}


class SettingsError(Exception):
    pass


class GitHub:
    """Read-only by construction. It avoids emitting authentication or full API responses."""

    def get(self, endpoint):
        env = os.environ.copy()
        env.pop("GH_DEBUG", None)
        env["GH_PROMPT_DISABLED"] = "1"
        args = [
            "gh", "api", "--hostname", "github.com", "--include", "--method", "GET",
            "-H", "Accept: application/vnd.github+json",
            "-H", "X-GitHub-Api-Version: 2026-03-10", endpoint,
        ]
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env)
        headers, _, response = result.stdout.partition("\n\n")
        match = re.match(r"HTTP/\S+ (\d{3})\b", headers)
        if not match:
            raise SettingsError(f"GET {endpoint}: no GitHub HTTP response.")
        status = int(match[1])
        if response.strip():
            try:
                document = json.loads(response)
            except json.JSONDecodeError:
                raise SettingsError(f"GET {endpoint}: GitHub returned invalid JSON.") from None
        else:
            document = None
        return status, document


def expect(api, endpoint, accepted):
    status, document = api.get(endpoint)
    if status not in accepted:
        raise SettingsError(f"GET {endpoint}: GitHub returned HTTP {status}.")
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


@dataclass
class Review:
    differences: list = field(default_factory=list)
    manual: list = field(default_factory=list)
    unread: list = field(default_factory=list)
    imports: list = field(default_factory=list)

    def compare(self, label, expected, found):
        if found is MISSING:
            self.unread.append((label, expected))
            return False
        if found == expected:
            return False
        self.differences.append((label, expected, found))
        return True


def read_optional(api, endpoint, accepted, admin):
    """`(status, document)`, or None when this credential may not read the endpoint.

    GitHub answers 403, or 404 to an account without administration access, so without that access a
    404 never means "off".
    """
    status, document = api.get(endpoint)
    if status == 403 or (status == 404 and not admin):
        return None
    if status not in accepted:
        raise SettingsError(f"GET {endpoint}: GitHub returned HTTP {status}.")
    return status, document


def compare_fields(review, category, fields, found, applies):
    for path, item in fields.items():
        if applies(item):
            review.compare(f"{category}.{path}", item["value"], at(found, path))


def plan_unavailable(status, document, private):
    return (
        private and status == 403 and isinstance(document, dict)
        and "upgrade to github" in document.get("message", "").lower()
    )


def review_classic_protection(api, review, root, branch, private, admin):
    """Report classic branch protection left on a branch that a ruleset now protects.

    The baseline protects branches with rulesets only. Removing classic protection is PA's step
    once the ruleset is verified.
    """
    endpoint = f"{root}/branches/{branch}/protection"
    if not admin:
        review.manual.append(f"Confirm in Settings → Branches that {branch} has no classic branch protection.")
        return
    status, current = api.get(endpoint)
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
        **({"bypass_actors": sorted(actual["bypass_actors"], key=lambda actor: json.dumps(actor, sort_keys=True))}
           if "bypass_actors" in expected else {}),
    }


def review_rulesets(api, review, root, specs, private, required_check=None):
    """Compare each named repository ruleset with the baseline; prepare an import for a missing one."""
    endpoint = f"{root}/rulesets"
    status, listing = api.get(f"{endpoint}?includes_parents=false&per_page=100")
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
            review.imports.append(expected)
            continue
        resource = f"{endpoint}/{matches[0]}"
        _, rule = expect(api, resource, {200})
        if "bypass_actors" not in rule:  # GitHub shows them only to an account that can edit the ruleset.
            review.unread.append((f"{label} bypass list", spec["bypass_actors"]))
            expected.pop("bypass_actors")
        missing = expected.keys() - rule.keys()
        if missing:
            raise SettingsError(f"The {label} read-back is missing {', '.join(sorted(missing))}. ")
        review.compare(label, comparable_rules(expected, expected), comparable_rules(expected, rule))


def review_codeowners(api, review, root, file_spec, owner):
    status, document = expect(api, f"{root}/contents/.github/CODEOWNERS", {200, 404, 409})
    expected = file_spec["value"].format(repository_owner=owner).encode()
    try:
        content = base64.b64decode(document["content"]) if status == 200 and document["encoding"] == "base64" else None
    except (KeyError, binascii.Error):
        raise SettingsError("GitHub returned an invalid CODEOWNERS response.") from None
    if review.compare("CODEOWNERS matches the owner rule", True, content == expected):
        review.manual.append("Submit a regular pull request to correct the repository’s CODEOWNERS file.")


def inspect(api, repo, baseline, required_check=None):
    root = f"repos/{repo}"
    _, repository = expect(api, root, {200})
    if repository.get("full_name", "").casefold() != repo.casefold():
        raise SettingsError("GitHub resolved the request to a different repository.")
    admin = repository.get("permissions", {}).get("admin") is True
    private = repository["private"]
    api_fields = baseline["api"]
    review = Review()
    workflow = f"{root}/actions/workflows/mise-bump.yml"
    bump_status, _ = expect(api, workflow, {200, 404})
    bump = bump_status == 200

    def applies(item):
        return {
            None: True,
            "public": not private,
            "mise_bump_installed": bump,
        }[item.get("when")]

    compare_fields(review, "repository", api_fields["repository"], repository, applies)
    for category, suffix in (("actions_permissions", "actions/permissions"),
                             ("workflow_permissions", "actions/permissions/workflow")):
        answer = read_optional(api, f"{root}/{suffix}", {200}, admin)
        compare_fields(review, category, api_fields[category], answer[1] if answer else {}, applies)
    for setting, suffix in BOOL_ENDPOINTS.items():
        success = 204 if setting == "dependabot_alerts" else 200
        answer = read_optional(api, f"{root}/{suffix}", {success, 404}, admin)
        expected = api_fields[setting]["value"]
        if answer is None:
            actual = MISSING
        elif setting == "dependabot_alerts":
            actual = answer[0] == 204
        elif setting == "immutable_releases":
            actual = at(answer[1], "enabled") if answer[0] == 200 else False
        elif answer[0] == 200:
            actual = {key: at(answer[1], key) for key in expected}
            if MISSING in actual.values():
                raise SettingsError("GitHub returned an incomplete Dependabot security updates status.")
        else:
            actual = None
        review.compare(setting, expected, actual)
    branch_ruleset = api_fields["branch_ruleset"]["value"]
    for branch in branch_ruleset_branches(branch_ruleset):
        review_classic_protection(api, review, root, branch, private, admin)
    specs = [branch_ruleset, api_fields["tag_ruleset"]["value"]]
    review_rulesets(api, review, root, specs, private, required_check)
    review_codeowners(api, review, root, baseline["files"][".github/CODEOWNERS"],
                      repository["owner"]["login"])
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


def dry_plan(repo, profile, baseline):
    """The reads of a check, without contacting GitHub."""
    root = f"repos/{repo}"
    suffixes = ["", "/actions/workflows/mise-bump.yml", "/actions/permissions", "/actions/permissions/workflow",
                *(f"/{suffix}" for suffix in BOOL_ENDPOINTS.values()), "/contents/.github/CODEOWNERS",
                *(f"/branches/{branch}/protection"
                  for branch in branch_ruleset_branches(baseline["api"]["branch_ruleset"]["value"])),
                "/rulesets?includes_parents=false&per_page=100", "/rulesets/<id>"]
    for suffix in suffixes:
        print(f"  GET {root}{suffix}")
    browser_checks(baseline, profile)


def setting_step(repo, label, expected):
    """One setting for PA: GitHub's name for it, the value, and the link to its page."""
    page, name = ("/rules", f"Rules → Rulesets → {label}") if "ruleset" in label else PAGES[label]
    return f"{name}: {json.dumps(expected, sort_keys=True)} — https://github.com/{repo}/settings{page}"


def report(review, private, bump, baseline, profile, repo):
    for label, expected, actual in review.differences:
        found = json.dumps(actual, sort_keys=True)
        if label.startswith("CODEOWNERS"):
            print(f"  Differs: {label}")
        else:
            print(f"  PA sets: {setting_step(repo, label, expected)} (now {found})")
    for label, expected in review.unread:
        print(f"  PA checks (this credential cannot read it): {setting_step(repo, label, expected)}")
    for ruleset in review.imports:
        print(f"  Import the {ruleset['name']} ruleset (Rules → Rulesets → New ruleset → Import a ruleset) from this JSON:")
        print(json.dumps(ruleset, indent=2))
    for item in review.manual:
        print(f"  Check by hand: {item}")
    browser_checks(baseline, profile, private, bump)
    unread = f"; {len(review.unread)} setting(s) not readable with this credential" if review.unread else ""
    if review.differences:
        print(f"done: read-back found {len(review.differences)} difference(s){unread}")
        print("left for PA: set and check the listed settings in GitHub, then complete the browser checklist")
        print("next: /dev-github-settings-fix-drift")
    else:
        print(f"done: every setting read matches the baseline{unread}")
        print("left for PA: " + ("check the listed settings and " if review.unread else "") + "complete the browser checklist")
        print("next: /dev-help")
    return bool(review.differences)


def run(argv=None, api=None):
    baseline = load_baseline()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("operation", choices=("check",))
    parser.add_argument("repository", help="GitHub repository in owner/name form")
    parser.add_argument("--profile", required=True, choices=baseline["profiles"])
    parser.add_argument("--dry-run", action="store_true", help="print calls without contacting GitHub")
    parser.add_argument("--required-check", help="CI check name if this repository uses a different name than the starter")
    args = parser.parse_args(argv)
    if not REPOSITORY.fullmatch(args.repository) or args.repository.split("/")[1] in (".", ".."):
        parser.error("repository must be a GitHub owner/name")
    if args.dry_run:
        dry_plan(args.repository, args.profile, baseline)
        print("done: settings plan printed")
        print("left for PA: nothing")
        print("next: /dev-github-settings-check-drift")
        return 0
    review, private, bump = inspect(api or GitHub(), args.repository, baseline, args.required_check)
    return int(report(review, private, bump, baseline, args.profile, args.repository))


if __name__ == "__main__":
    try:
        sys.exit(run())
    except (SettingsError, OSError) as error:
        print(f"settings: {error}", file=sys.stderr)
        sys.exit(2)
