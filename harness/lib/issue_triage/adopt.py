"""Read-only adoption report (D12, D14). Each unread check stays visible in the report."""

import base64
import binascii
import re
from collections import Counter

from github_http import Refusal, RequestFailed

from . import config, evidence, statuses, variables, workflow
from .vocabulary import PRIORITY_LEVEL_NAMES

FORMS_DIR = ".github/ISSUE_TEMPLATE"
FORM_TYPES = ("Bug", "Incident", "Feature", "Task")
RISK_LEVELS = ("Low", "Medium", "High")
FORM_FILES = {"bug.yml", "incident.yml", "feature.yml", "task.yml", "config.yml"}
VARIABLE = "TRIAGE_AUTONOMY"
WORKFLOW, RETRY_WORKFLOW = workflow.WORKFLOW, workflow.RETRY_WORKFLOW


class Report:
    def __init__(self, repo):
        self.repo, self.lines, self.errors, self.pending = repo, [], [], set()

    @property
    def ok(self):
        return not self.errors

    def note(self, title, detail, *, step=None, error=False):
        self.lines.append(f"{title}: {detail}")
        if step is not None:
            self.pending.add(step)
        if error:
            self.errors.append(f"{title}: {detail}")

    def read(self, title, fetch, *, step=None, required=False):
        """Keep checking independent settings when GitHub refuses or returns an incomplete read."""
        try:
            return fetch()
        except (Refusal, config.ConfigError, evidence.EvidenceError) as exc:
            self.note(title, f"unavailable ({exc})", step=step, error=required)
            return None

    def render(self):
        steps = adoption_steps(self.repo)
        next_step = steps[min(self.pending) - 1] if self.pending else (
            "Prepare the backtest in propose mode. PA reviews ten live decisions before the apply PR.")
        result = "native prerequisites verified" if self.ok else "refused (" + "; ".join(self.errors) + ")"
        return "\n".join([f"Adoption check for {self.repo}", *self.lines, f"Result: {result}", "",
                          "Adoption steps", *(f"{n}. {step}" for n, step in enumerate(steps, 1)),
                          f"Next: {next_step}"])


def adoption_steps(repo):
    """Exact settings and destinations for the owner, with the workflow in an agent PR."""
    owner = repo.split("/")[0]
    base = f"https://github.com/{repo}"
    return (
        f"PA: in https://github.com/settings/profile under Planning → Issue types, enable Bug, Feature and Task "
        "and create or enable Incident. Under Planning → Issue fields, create Public single-select fields "
        "Priority (Urgent, High, Medium, Low) and "
        "Risk (Low, Medium, High).",
        f"PA: at {base}/settings, enable Issues and “Auto-close issues with merged linked pull requests”.",
        f"Agent: sync with /dev-harness-sync and open a configuration PR for {base} with "
        "`.github/issue-triage.json` from the core template in propose mode.",
        f"PA: at {base}/settings/variables/actions, set repository variable TRIAGE_AUTONOMY to off "
        "during adoption.",
        f"PA: create the public repository {owner}/.github at https://github.com/new. "
        f"The agent prepares its .github/ISSUE_TEMPLATE files for review, or a local replacement PR at {base}.",
        f"PA: at https://github.com/issues, create a saved view with the filter "
        "`is:issue is:open assignee:@me`.",
        "Agent: prepare each migration batch with its one-time mapping and resolve listed conflicts with PA. "
        "PA approves each batch. The agent prepares the replacement forms and any legacy workflow retirement.",
        f"Agent: open the workflow PR at {base} and give PA its link to merge. PA adds the "
        f"`CLAUDE_CODE_OAUTH_TOKEN` Actions secret at {base}/settings/secrets/actions.",
    )


def listing(reader, repo, path):
    try:
        items = reader.read("file", repo, path=path)["items"]
    except RequestFailed as exc:
        if exc.status == 404 and exc.headers.get("x-ratelimit-remaining") != "0":
            return []
        raise
    if not isinstance(items, list) or len(items) >= 1000:
        raise evidence.EvidenceError(f"incomplete directory listing for {path}")
    return items


def forms(reader, repo):
    """A local form or its config suppresses the owner's entire default directory."""
    owner_repo = repo.split("/")[0] + "/.github"
    for source in dict.fromkeys((repo, owner_repo)):
        entries = {item["name"] for item in listing(reader, source, FORMS_DIR)
                   if item.get("type") == "file" and item["name"].lower().endswith((".yml", ".yaml", ".md"))
                   and item["name"].lower() != "readme.md"}
        if entries:
            return source, entries
    return None, set()


def workflows(reader, repo):
    """Read default-branch workflows and flag issue handlers for manual comparison."""
    directory = ".github/workflows"
    found = []
    for entry in listing(reader, repo, directory):
        name = entry["name"]
        if entry.get("type") != "file" or not name.endswith((".yml", ".yaml")):
            continue
        if name in (WORKFLOW, RETRY_WORKFLOW):
            found.append(name)
            continue
        path = f"{directory}/{name}"
        item = reader.read("file", repo, path=path)["items"]
        try:
            body = base64.b64decode(item["content"], validate=False).decode("utf-8")
        except (KeyError, TypeError, UnicodeError, binascii.Error) as exc:
            raise evidence.EvidenceError(f"could not read {path}") from exc
        if has_issue_trigger(body):
            found.append(name)
    return found


def has_issue_trigger(body):
    """Find ordinary top-level on blocks and flow forms, excluding permissions and job content."""
    lines = iter(body.splitlines())
    for line in lines:
        on = re.match(r"""^['"]?on['"]?:[ ]*([^#]*)""", line)
        if not on:
            continue
        if re.search(r"\b(?:issues|issue_comment)\b", on[1]):
            return True
        event_indent = None
        for event in lines:
            if not event.strip() or event.lstrip().startswith("#"):
                continue
            indent = len(event) - len(event.lstrip(" "))
            if event_indent is None:
                event_indent = indent
            if indent != event_indent:
                continue
            if re.match(r"""^ *- +['"]?(?:issues|issue_comment)['"]? *(?:#.*)?$""", event):
                return True
            if event.strip() and not event.startswith((" ", "#", "- ")):
                return False
            if re.match(r"""^ +['"]?(?:issues|issue_comment)['"]? *:""", event):
                return True
        return False
    return False



def field_check(report, field, name, options, public):
    visibility = {"ALL": "Public", "RESTRICTED": "Restricted"}.get(field.get("visibility"), "unknown")
    available = {entry["name"] for entry in field.get("options", [])}
    missing = sorted(set(options) - available)
    problems = []
    if not field:
        problems.append("missing")
    elif field.get("dataType") != "SINGLE_SELECT":
        problems.append("expected a single-select field")
    if field and missing:
        problems.append("missing options " + ", ".join(missing))
    if field and public and visibility != "Public":
        problems.append("a public repository requires a Public field")
    detail = visibility + ("; options: " + ", ".join(sorted(available)) if available else "")
    if problems:
        detail += "; " + "; ".join(problems)
    report.note(name, detail, step=1 if problems else None, error=bool(problems))


def inherits_pause(reader, repo):
    """Check only the name of the organization variable visible to this repository."""
    page = 1
    while True:
        result, headers = reader.rest(f"/repos/{repo}/actions/organization-variables", repo,
                                      parameters={"page": page, "per_page": 30})
        if any(item["name"] == VARIABLE for item in result["variables"]):
            return True
        if 'rel="next"' not in headers.get("link", ""):
            return False
        page += 1


def inventory(reader, repo, labels):
    catalog, _ = evidence.read_pages(reader, "labels", repo)
    known = {label["name"] for label in catalog}
    issues, _ = evidence.read_pages(reader, "issues", repo)
    counts = Counter((issue["state"], label["name"]) for issue in issues if evidence.is_issue(issue)
                     for label in issue.get("labels", []))
    return ((sum(evidence.is_issue(issue) and issue["state"] == "open" for issue in issues),
             sum(evidence.is_issue(issue) and issue["state"] == "closed" for issue in issues)),
            [(label, counts["open", label], counts["closed", label]) for label in sorted(labels & known)])


def inspect(reader, repo, *, legacy_labels=(), load_config=config.load_remote):
    """The repository's readiness, from one reader; the owner's default forms are read when they are public."""
    report = Report(repo)

    def read(operation, **options):
        return reader.read(operation, repo, **options)["items"]

    repository = report.read("Repository", lambda: read("repository"), step=2, required=True) or {}
    personal = repository.get("owner", {}).get("type") == "User"
    if repository:
        report.note("Repository", "personal" if personal else "requires a personal repository",
                    step=None if personal else 2, error=not personal)
        if repository.get("has_issues") is not True:
            report.note("Issues", "disabled or unavailable", step=2, error=True)
    auto = repository.get("allow_auto_close_issues")
    report.note("Auto-close", {True: "on", False: "off"}.get(auto, "unavailable in the API; verify in Settings"),
                step=2 if auto is False else None)

    loaded = report.read("Configuration", lambda: load_config(reader, repo), step=3)
    if loaded:
        report.note("Configuration", f"{config.CONFIG_PATH}; v{loaded['version']}; mode {loaded['mode']}")
    elif 3 not in report.pending:
        report.note("Configuration", f"{config.CONFIG_PATH} absent on the default branch; triage inactive", step=3)

    types = report.read("Types", lambda: evidence.read_pages(reader, "issue-types", repo)[0], step=1, required=True)
    if types is not None:
        enabled = {item["name"] for item in types if item.get("is_enabled") is True}
        missing = sorted((set(FORM_TYPES) | set((loaded or {}).get("types", {}))) - enabled)
        report.note("Types", (", ".join(sorted(enabled)) or "none") +
                    ("; missing or disabled: " + ", ".join(missing) if missing else ""),
                    step=1 if missing else None, error=bool(missing))

    def checked(operation):
        result = read(operation)
        if result["truncated"]:
            raise evidence.EvidenceError(f"{operation} returned incomplete definitions")
        return result["definitions"]

    definitions = report.read("Statuses", lambda: checked("planning-statuses"), step=2, required=True)
    if definitions is not None:
        report.note("Statuses", ", ".join(f"{entry.get('name')} ({entry.get('id')})" for entry in definitions) or "none")
        adapter = report.read("Status mapping",
                              lambda: status_mapping(definitions, (loaded or {}).get("in_review_status_id")),
                              step=2, required=True)
        if adapter:
            report.note("Status mapping", f"In review = {adapter.status_id('In review')}")

    fields = report.read("Issue fields", lambda: checked("issue-fields"), step=1, required=True)
    if fields is not None:
        fields = {field["name"]: field for field in fields}
        priority = (loaded or {}).get("priority") or {
            "field": "Priority", "levels": {level: level for level in PRIORITY_LEVEL_NAMES}}
        for name, options in ((priority["field"], priority["levels"].values()), ("Risk", RISK_LEVELS)):
            field_check(report, fields.get(name, {}), name, options, repository.get("private") is False)

    variable = report.read(VARIABLE, lambda: read("repo-variable", name=VARIABLE), step=4)
    value = (variable or {}).get("value")
    if (variable or {}).get("visibility") or (variable or {}).get("scope") == "organization":
        report.note(VARIABLE, "organization-level variable detected; use the repository setting", step=4)
        value = None
    unavailable = 4 in report.pending
    if repository.get("owner", {}).get("type") == "Organization":
        owner = repo.split("/")[0]
        inherited = report.read("Organization variable", lambda: inherits_pause(reader, repo), step=4)
        if inherited:
            report.note(VARIABLE, "organization-level variable detected; use the repository setting at "
                        f"https://github.com/{repo}/settings/variables/actions", step=4)
        elif inherited is None:
            report.note(VARIABLE, "verify organization-level variables at "
                        f"https://github.com/organizations/{owner}/settings/variables/actions", step=4)
    values = {VARIABLE: value}
    effective, = variables.effective(values)
    level = variables.effective_level((loaded or {}).get("autonomy"), values, unreadable=unavailable)
    level_text = "unknown; fail closed" if unavailable else f"{effective.value} ({effective.status})"
    report.note(VARIABLE, f"{level_text}; effective autonomy: {level}",
                step=4 if unavailable or effective.status != "set" or effective.value != "off" else None)

    selected = report.read("Forms", lambda: forms(reader, repo), step=5)
    if selected is not None:
        source, entries = selected
        report.note("Forms", (f"{source}: " + ", ".join(sorted(entries))) if source else "no local or owner-wide forms",
                    step=5 if not FORM_FILES <= entries else None)

    active = report.read("Issue workflows", lambda: workflows(reader, repo), step=8)
    if active is not None:
        others = [name for name in active if name not in (WORKFLOW, RETRY_WORKFLOW)]
        report.note("Issue workflows", (", ".join(active) or "none") +
                    ("; review for overlap: " + ", ".join(others) if others else ""),
                    step=8 if WORKFLOW not in active or others else None)
        if WORKFLOW in active:
            warning = workflow.sweep_warning(reader.api, repo)
            report.note("Weekly sweep", warning or "successful within the last 8 days", step=8 if warning else None)
            retried = RETRY_WORKFLOW in active
            report.note("Daily retry", "installed" if retried else f"{RETRY_WORKFLOW} is missing, so an issue that the "
                        "daily AI cap stops waits for its next event", step=None if retried else 8)

    sizes = report.read("Migration inventory", lambda: inventory(reader, repo, set(legacy_labels)), step=7)
    if sizes is not None:
        (opened, closed), by_label = sizes
        report.note("Migration inventory", f"{opened} open, {closed} closed issues scanned" +
                    ("; supply a one-time mapping to size the legacy batches" if not legacy_labels else ""))
        for label, opened, closed in by_label:
            report.note(f"  {label}", f"{opened} open, {closed} closed", step=7 if opened or closed else None)
    return report



def status_mapping(definitions, in_review_id):
    try:
        return statuses.Adapter(definitions, in_review_id=in_review_id)
    except statuses.UnknownStatus as exc:
        raise evidence.EvidenceError(str(exc)) from exc
