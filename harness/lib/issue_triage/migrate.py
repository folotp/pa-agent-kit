"""One-time migration (D14), separate from ordinary triage. R6 will register command()."""

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path
from urllib.parse import quote

from github_http import Refusal, number as issue_number
from github_read import Reader

from . import adopt, config, evidence, links, plan, statuses, summary, text
from .client import OutOfScope, Scope, WorkClient
from .derive import Derivation, NextActor

MAX_BATCH = 5
MAX_MAPPING_BYTES = 64 * 1024


class MigrationClient(WorkClient):
    """Migration may remove one verified legacy label from a scoped issue."""

    def remove_label(self, number, label):
        self._check(self.repo, number)
        self._send(self._issue_path(number, "/labels/" + quote(label, safe="")), method="DELETE")

    def retire_label(self, label):
        """Called only after the batch runner reads the entire inventory."""
        self._send(f"/repos/{self.repo}/labels/" + quote(label, safe=""), method="DELETE", expected=204)

    def add_blocked_by(self, subject, blocking):
        self._check(subject[0], subject[1])
        return super().add_blocked_by(subject, blocking)


def read_mapping(path):
    """Load bounded, one-time input. No legacy label vocabulary lives in runtime configuration."""
    with open(path, "rb") as handle:
        raw = handle.read(MAX_MAPPING_BYTES + 1)
    if len(raw) > MAX_MAPPING_BYTES:
        raise Refusal("migration mapping exceeds 64 KiB")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or set(data) - {"types", "priority", "decision_label", "upstream_label", "blockers"}:
        raise Refusal("expected a migration mapping with types, priority and optional blocker instructions")
    sources = []
    for key in ("types", "priority"):
        labels = data.get(key, {})
        if not isinstance(labels, dict) or any(not valid_label(label) or not valid_label(value)
                                               for label, value in labels.items()):
            raise Refusal(f"migration {key} must map label names to native names")
        sources.extend(labels)
    for key in ("decision_label", "upstream_label"):
        if key in data:
            if not valid_label(data[key]):
                raise Refusal(f"invalid {key}")
            sources.append(data[key])
    if len(set(label.casefold() for label in sources)) != len(sources):
        raise Refusal("a legacy label can appear in only one migration rule")
    blockers = data.get("blockers", {})
    if not isinstance(blockers, dict) or any(
        not key.isascii() or not key.isdecimal() or not 0 < int(key) < 2**31 or str(int(key)) != key
        or not isinstance(action, dict) or len(action) != 1
        or not (isinstance(action.get("issue"), str) or valid_label(action.get("tracking"), limit=180)
                or action.get("keep") is True)
        for key, action in blockers.items()
    ):
        raise Refusal("blockers must map issue numbers to one of: issue, tracking, or keep: true")
    return data


def valid_label(value, limit=config.MAX_LABEL_LENGTH):
    return (isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
            and not config.CONTROL.search(value))


def legacy_labels(mapping):
    return set(mapping.get("types", {})) | set(mapping.get("priority", {})) | {
        mapping[key] for key in ("decision_label", "upstream_label") if key in mapping}


def prepare_forms(templates, destination):
    """Prepare a clean replacement directory for review. GitHub form changes go in a separate PR."""
    destination.mkdir()
    for name in sorted(adopt.FORM_FILES):
        shutil.copyfile(templates / "issue-forms" / name, destination / name)


def choose(labels, mapping, current, title, conflicts):
    """Keep both sources when rules disagree with each other or the current native value."""
    targets = {value for label, value in mapping.items() if label in labels}
    if len(targets) > 1 or (targets and current is not None and current not in targets):
        conflicts.append(f"{title}: existing {current or 'unset'}, labels indicate {', '.join(sorted(targets))}")
    return next(iter(targets)) if len(targets) == 1 else None


class Batch:
    """Apply selected issues in order. Every conversion is verified before its source label is removed."""

    def __init__(self, reader, writer, repo, configuration, mapping, actor, *, related_reader=None):
        self.reader, self.writer, self.repo = reader, writer, repo
        self.related_reader = related_reader or reader
        self.configuration, self.mapping, self.actor = configuration, mapping, actor.casefold()
        self.priority_field = configuration["priority"]["field"]
        levels = configuration["priority"]["levels"]
        self.priority = {label: levels.get(level, level) for label, level in mapping.get("priority", {}).items()}
        self.blockers = {int(key): action for key, action in mapping.get("blockers", {}).items()}

    def read(self, operation, number=None, repo=None):
        args = {} if number is None else {"number": number}
        reader = self.reader if repo in (None, self.repo) else self.related_reader
        return reader.read(operation, repo or self.repo, **args)["items"]

    def issue(self, number, repo=None):
        item = self.read("issue", number, repo)
        if not evidence.is_issue(item) or item["number"] != number:
            raise Refusal(f"#{number} is not an issue of {repo or self.repo}")
        return item

    def field(self, number):
        data = self.read("issue-fields", number)
        if data["truncated"]:
            raise Refusal(f"#{number}: field read is incomplete")
        return data

    def field_value(self, data):
        return next((value["value"] for value in data["values"] if value["field"] == self.priority_field), None)

    def field_ids(self, data, option):
        for field in data["definitions"]:
            if field["name"] == self.priority_field and field["__typename"] == "IssueFieldSingleSelect":
                for entry in field["options"]:
                    if entry["name"] == option:
                        return field["id"], entry["id"]
        raise Refusal(f"{self.priority_field} has no single-select option {option}")

    def live_status(self, number):
        data = self.read("planning-statuses", number)
        if data["truncated"]:
            raise Refusal(f"#{number}: status definitions are incomplete")
        adapter = adopt.status_mapping(data["definitions"], self.configuration.get("in_review_status_id"))
        return adapter, adapter.canonical(data["status"])

    def apply(self, numbers, *, preview=False, on_result=None):
        numbers = tuple(issue_number(number) for number in numbers)
        if not 1 <= len(set(numbers)) == len(numbers) <= MAX_BATCH:
            raise Refusal(f"a migration batch names 1–{MAX_BATCH} different issue numbers")
        self.blocker_inventory = None
        results = []
        for number in numbers:
            result = self.convert(number, preview=preview)
            results.append(result)
            if on_result is not None:
                on_result(result)
        return results

    def convert(self, number, *, preview=False):
        issue = self.issue(number)
        labels = {label["name"] for label in issue["labels"]}
        retired = labels & legacy_labels(self.mapping)
        report = dict(issue=number, type=None, priority=None, status=None, scope_pending=False,
                      labels=sorted(retired), blockers=None, conflicts=[])
        if not retired and number not in self.blockers:
            return report  # a completed conversion is a no-op, even on a previously status-less issue
        current_type = (issue.get("type") or {}).get("name")
        fields = self.field(number)
        current_priority = self.field_value(fields)
        report["priority"] = choose(labels, self.priority, current_priority, self.priority_field, report["conflicts"])
        report["type"] = choose(labels, self.mapping.get("types", {}), current_type, "type", report["conflicts"])
        if report["conflicts"]:
            return report

        adapter, before = self.live_status(number)
        report["status"] = "Backlog" if issue["state"] == "open" and before is None else before
        report["scope_pending"] = issue["state"] == "open" and report["status"] == "Backlog"
        targets = self.blocker_targets(number, issue, labels, report)
        if report["conflicts"]:
            return report
        priority = report["priority"]
        ids = self.field_ids(fields, priority) if priority is not None and current_priority != priority else None
        type_name = report["type"]
        if type_name is not None and current_type != type_name:
            enabled, _ = evidence.read_pages(self.reader, "issue-types", self.repo)
            if not any(item["name"] == type_name and item.get("is_enabled") is True for item in enabled):
                report["conflicts"].append(f"type {type_name} is missing or disabled")
                return report
        if preview:
            return report

        if report["scope_pending"]:
            self.prepare_summary_trust()
            self.existing_scope_summary(number, issue)
        writer = self.writer(number)
        if type_name is not None and current_type != type_name:
            fresh = (self.issue(number).get("type") or {}).get("name")
            if fresh not in (current_type, type_name):
                raise Refusal(f"#{number}: type changed after inspection")
            if fresh != type_name:
                writer.set_type(number, type_name)
        if ids is not None:
            fresh = self.field_value(self.field(number))
            if fresh not in (current_priority, priority):
                raise Refusal(f"#{number}: {self.priority_field} changed after inspection")
            if fresh != priority:
                writer.set_field(number, issue["node_id"], *ids)
        if before is None and report["status"] == "Backlog":
            fresh_issue, (_, fresh_status) = self.issue(number), self.live_status(number)
            if fresh_issue["state"] != "open" or fresh_status not in (None, "Backlog"):
                raise Refusal(f"#{number}: issue state or status changed after inspection")
            if fresh_status is None:
                writer.set_status(number, issue["node_id"], adapter.status_id("Backlog"))

        self.verify(number, report)
        for target in targets:
            self.ensure_blocker(number, target, writer)
        if report["scope_pending"]:
            self.record_scope(number, writer, report)
        self.verify(number, report)
        present = {label["name"] for label in self.issue(number)["labels"]}
        for label in sorted(retired & present):
            writer.remove_label(number, label)
        if retired & {label["name"] for label in self.issue(number)["labels"]}:
            raise Refusal(f"#{number}: read-back still shows a converted legacy label")
        return report

    def verify(self, number, report):
        issue = self.issue(number)
        if (report["type"] is not None and (issue.get("type") or {}).get("name") != report["type"]
                or report["priority"] is not None and self.field_value(self.field(number)) != report["priority"]
                or report["scope_pending"] and (issue["state"] != "open" or self.live_status(number)[1] != "Backlog")):
            raise Refusal(f"#{number}: read-back differs from the approved type, priority or status")

    def edges(self, number):
        related = self.read("issue-relationships", number)
        links = related["blocked_by"]
        if "blocked_by" in related["truncated"] or any(not edge["readable"] for edge in links):
            raise Refusal(f"#{number}: blockers are incomplete or unavailable")
        return {edge["ref"].casefold() for edge in links}

    def blocker_targets(self, number, issue, labels, report):
        targets = []
        decision = self.mapping.get("decision_label") in labels
        if issue["state"] == "open" and decision:
            targets.append({"decision": f"Decide the design for #{number}"})
        target = self.upstream_blocker(number, issue, labels, report)
        if target is not None:
            targets.append(target)
        if decision and issue["state"] == "open":
            report["blockers"] = [targets[0]["decision"], *([report["blockers"]] if report["blockers"] else [])]
        return targets

    def upstream_blocker(self, number, issue, labels, report):
        if issue["state"] != "open":
            return None
        action = self.blockers.get(number)
        if action is None and self.mapping.get("upstream_label") not in labels:
            return None
        edges = self.edges(number)
        if action is None:
            report["conflicts"].append("blocker: supply the upstream issue, a tracking issue, or keep the existing link")
            return None
        if action.get("keep") is True:
            if not edges:
                report["conflicts"].append("blocker: no existing link to keep")
            report["blockers"] = "keep existing links"
            return None
        if "issue" in action:
            ref = plan.parse_ref(action["issue"], self.repo)
            if ref is None or (ref[0].casefold(), ref[1]) == (self.repo.casefold(), number):
                raise Refusal(f"#{number}: expected a different GitHub issue as the blocker")
            report["blockers"] = f"{ref[0]}#{ref[1]}"
            target = self.issue(ref[1], ref[0])
            return ref[0], ref[1], target["id"]
        report["blockers"] = next(iter(action.values()))
        return action

    def ensure_blocker(self, number, target, writer):
        """Recover a previously created local blocker using the acting account and its exact marker."""
        if isinstance(target, dict):
            kind, title = next(iter(target.items()))
            marker = f"<!-- harness-triage: migration {kind} #{number} -->"
            if self.blocker_inventory is None:
                self.blocker_inventory, _ = evidence.read_pages(self.reader, "issues", self.repo)
            candidates = [issue for issue in self.blocker_inventory if evidence.is_issue(issue)
                          and (issue.get("user") or {}).get("login", "").casefold() == self.actor
                          and (issue.get("body") or "").startswith(marker + "\n")]
            if len(candidates) > 1:
                raise Refusal(f"#{number}: multiple migration blockers have the same marker")
            if candidates:
                created = candidates[0]
            else:
                body = (f"{marker}\n\n## Scope\n{title}. This issue blocks #{number}.\n\n"
                        "## Acceptance criteria\n- [ ] Record the outcome for the blocked issue.\n\n"
                        f"## Deliverable\n{'design' if kind == 'decision' else 'operation'}\n\n"
                        "## Duplicate candidates\n"
                        f"none: checked migration blockers for #{number} before creating this issue.")
                created = writer.create_step(number, title, body, "Task")
                created = self.issue(created["number"])
                if created.get("body") != body or (created.get("type") or {}).get("name") != "Task":
                    raise Refusal(f"#{number}: read-back did not confirm the created blocker")
                self.blocker_inventory.append(created)
            target = self.repo, created["number"], created["id"]
        ref = f"{target[0]}#{target[1]}".casefold()
        if ref not in self.edges(number):
            writer.add_blocked_by((self.repo, number), target)
        if ref not in self.edges(number):
            raise Refusal(f"#{number}: read-back does not show the blocker")

    def prepare_summary_trust(self):
        if not hasattr(self, "summary_trust"):
            identities, _ = evidence.resolve_identities(self.reader, self.repo, self.configuration["machine_identities"])
            if self.actor not in {login.casefold() for login in identities}:
                raise Refusal("the migration actor must be a configured machine identity")
            self.summary_trust = evidence.Trust(evidence.owner_of(self.read("repository")), identities.values())

    def existing_scope_summary(self, number, issue):
        comment = evidence.latest_machine_summary(self.reader, self.repo, number, self.summary_trust)
        revision = text.revision(issue["title"], issue.get("body") or "")
        if comment and (evidence.summary_data(comment.get("body", "")) or {}).get("revision") != revision:
            raise Refusal(f"#{number}: reconcile the existing triage summary before migrating")
        return comment

    def record_scope(self, number, writer, report):
        """Record lazy scope in the existing summary format without replacing a current summary."""
        issue = self.issue(number)
        revision = text.revision(issue["title"], issue.get("body") or "")
        def present():
            comment = evidence.latest_machine_summary(self.reader, self.repo, number, self.summary_trust)
            return (evidence.summary_data(comment.get("body", "")) or {}).get("revision") == revision

        if self.existing_scope_summary(number, issue):
            return
        relationships = self.read("issue-relationships", number)
        open_edges = sorted(links.open_refs(relationships, "blocked_by"))
        state = "blocked" if open_edges else "ready-to-schedule"
        body = summary.render(Derivation(state, 0, False, NextActor("owner", False)),
                              {"blockers": open_edges, "total": len(relationships["blocked_by"])}, since=date.today().isoformat(),
                              values={key: (value, None) for key, value in
                                      (("Type", report["type"]), ("Priority", report["priority"])) if value},
                              sections=[("Scope", "scope pending")],
                              details={"revision": revision, "migrated": True, "scope_pending": True, "scope": "scope pending"})
        posted = writer.comment(number, body)
        if posted.get("body") != body or not present():
            raise Refusal(f"#{number}: read-back did not confirm the migration summary")

    def retire(self, label, writer):
        """Delete a repository label only after every issue and pull request has released it."""
        if label not in legacy_labels(self.mapping):
            raise OutOfScope(f"{label} is absent from the approved migration mapping")
        issues, _ = evidence.read_pages(self.reader, "issues", self.repo)
        if any(any(item["name"] == label for item in issue.get("labels", [])) for issue in issues):
            raise Refusal(f"{label} still has issues or pull requests attached")
        labels, _ = evidence.read_pages(self.reader, "labels", self.repo)
        if any(item["name"] == label for item in labels):
            writer.retire_label(label)
        labels, _ = evidence.read_pages(self.reader, "labels", self.repo)
        if any(item["name"] == label for item in labels):
            raise Refusal(f"read-back still shows repository label {label}")


def command(args, *, reader=None, repository=None):
    """R6 entry point. Its caller must enforce the client's ask row before applying a batch."""
    parser = argparse.ArgumentParser(prog="issue-triage migrate")
    parser.add_argument("numbers", type=int, nargs="+")
    parser.add_argument("--mapping", required=True)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--retire-label", action="append", default=[])
    parser.add_argument("--forms-output", type=Path, help="new directory for replacement forms for the adoption PR")
    parsed = parser.parse_args(args)
    if parsed.forms_output and (parsed.preview or parsed.forms_output.exists() or parsed.forms_output.is_symlink()):
        parser.error("--forms-output requires a new directory and an apply run")
    origin = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    fetched = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?",
                           origin.stdout.strip()) if origin.returncode == 0 else None
    repo = repository or os.environ.get("HARNESS_BOT_REPO")
    token, actor = os.environ.get("GH_TOKEN"), os.environ.get("HARNESS_BOT_LOGIN")
    if not (token and actor and repo and fetched and fetched[1].casefold() == repo.casefold()):
        parser.error("use the session's repository-scoped GitHub access from the target checkout")
    try:
        mapping = read_mapping(parsed.mapping)
        reader = reader or Reader(credential=lambda _: token, token_first=True)
        loaded = config.load_remote(reader, repo)
        if not loaded:
            raise Refusal("install the repository configuration before migrating")
        writer = lambda n: MigrationClient(token, repo, repo.split("/")[0], Scope(repo, n))
        # Upstream blockers are public issues; the local App's write token stays on this repository.
        upstream = Reader(budget=reader.budget)
        batch = Batch(reader, writer, repo, loaded, mapping, actor, related_reader=upstream)
        results = batch.apply(parsed.numbers, preview=parsed.preview,
                              on_result=lambda result: print(json.dumps(result), flush=True))
        if any(result["conflicts"] for result in results):
            return 1
        if not parsed.preview:
            for label in parsed.retire_label:
                batch.retire(label, writer(parsed.numbers[0]))
                print(f"Repository label retired and read back: {label}")
            if parsed.forms_output:
                prepare_forms(Path(__file__).resolve().parents[2] / "templates", parsed.forms_output)
                print(f"Replacement forms ready for the adoption PR: {parsed.forms_output}")
        return 0
    except (OSError, ValueError, Refusal, config.ConfigError, evidence.EvidenceError, statuses.UnknownStatus) as exc:
        parser.exit(1, f"issue-triage: migration stopped: {exc}\n")
