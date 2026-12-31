"""The single issue actions of the `github-issues` skill (ADR 0001, D1, D6, D7): create, edit, comment, relate,
close, reopen and duplicate.

A session runs one of these instead of a raw `gh` call, so the repository's configuration, the creation contract,
D7's link checks and the read-back apply without the skill repeating any of them. What they never do:

- post outside PA's repositories, or on an outsider's issue (D8);
- replace what a person set: a type or priority that has a value, or a text that a person edited last, stays, and
  the refusal says so;
- close, or mark as a duplicate, an issue that an agent did not open. That needs PA's yes, which the guard asks for
  on `gh issue close <n>`; this command cannot ask, so it refuses and names that form;
- close an issue as completed: a merged pull request, `complete` or PA does that (D4).

A Claude Code cloud session has no GraphQL (root ADR 0003). A priority, a text edit and `duplicate` need it, and read it
before their first write, so there they stop with nothing written. The rest uses only the REST API.

Every text goes through `sanitize_own`: no hidden comment, so no summary marker, and no live mention; code stays as
written. The agent account is a trusted identity, so without this a comment could pass for a triage summary.
"""

import argparse
import re
import sys

from github_http import NO_GRAPHQL, Refusal, RequestFailed, repo_name

from . import apply, client, config, evidence, facts, lint, links, plan, rules, statuses, text
from .migrate import MARKER_PREFIX
from .sanitize import sanitize_own
from .vocabulary import MACHINE, OUTSIDER
from .work import STEP_PREFIX

COMMANDS = ("create", "edit", "comment", "relate", "close", "reopen", "duplicate")
MAX_BODY = 60_000  # below GitHub's 65,536 characters, with room for what sanitizing adds
MAX_TITLE = 256


class Actions(apply.Writer):
    """One action by the agent account `identity`, with the reconcile writer's reads, link checks and read-backs."""

    def __init__(self, reader, make_client, repo, configuration, identity, **options):
        super().__init__(reader, make_client, repo, configuration, **options)
        logins, _ = evidence.resolve_identities(reader, repo, configuration["machine_identities"],
                                                allow_unreadable_bots=True)
        if identity.casefold() not in {login.casefold() for login in logins}:
            raise Refusal("%s is not a machine identity of the configuration of %s" % (identity, repo))
        self.machine_logins, self.machine_ids = {login.casefold() for login in logins}, tuple(logins.values())
        self.owner_id = evidence.owner_of(self.read("repository"))

    # -- what an action may touch ------------------------------------------------------------------------------

    def client_for(self, number):
        return self.make_client(client.Scope(self.repo, number))

    def known_issue(self, number):
        """The issue `number`, refused when it cannot be read, is a pull request, or is an outsider's (D8)."""
        issue = self.raw_issue(number)
        if issue is None:
            raise Refusal("#%d is not an issue that this session can read" % number)
        if self.trust.of(issue.get("user")) == OUTSIDER:
            raise Refusal("#%d is an outsider's issue: only PA acts on it" % number)
        return issue

    def opened_by_agent(self, issue):
        """Whether a session opened the issue. The workflow's account is a trusted machine too, but no session."""
        login = (issue.get("user") or {}).get("login") or ""
        return self.trust.of(issue.get("user")) == MACHINE and login.casefold() != client.WORKFLOW_LOGIN

    def require_closable(self, issue):
        """An open issue that an agent opened, that nobody works on and that has no open sub-issue: the closures that
        need no yes from PA."""
        number = issue["number"]
        if issue.get("state") != "open":
            raise Refusal("#%d is already closed" % number)
        if not self.opened_by_agent(issue):
            raise Refusal("an agent did not open #%d, so closing it needs PA's yes: run `gh issue close %d -R %s` alone, "
                          "and the guard asks PA" % (number, number, self.repo))
        self.require_idle(issue)
        relationships = self.relationships(number)
        if relationships is None or links.hidden(relationships, "sub_issues"):
            raise Refusal("the sub-issues of #%d cannot all be read" % number)
        if links.open_refs(relationships, "sub_issues"):
            raise Refusal("#%d still has open sub-issues" % number)

    def require_idle(self, issue):
        """Refuse an issue that somebody works on: its status says started, as a claim sets it, or it has an open
        pull request. A cloud session cannot read the pull requests, so there the status decides alone."""
        number = issue["number"]
        if (issue.get("status") or {}).get("category") == "started":
            raise Refusal("#%d is %s: `issue-triage release %d` first, or ask PA"
                          % (number, issue["status"].get("name") or "in progress", number))
        try:
            pulls = self.read("issue-development", number).get("pull_requests", [])
        except RequestFailed as exc:
            if str(exc) != NO_GRAPHQL:
                raise
            return
        for pull in pulls:
            if pull.get("state") == "OPEN" and not pull.get("merged"):
                raise Refusal("#%d has an open pull request (%s): ask PA" % (number, pull.get("ref") or "not readable"))

    def must_write(self, issue, kind, value=None, accept=("done", "skipped: already")):
        """One write through the reconcile writer, which reads it back. Refusal when the result is another one."""
        result = self.write(self.client_for(issue["number"]), issue["number"], issue, rules.Write(kind, value), {})
        if not result.startswith(accept):
            raise Refusal("%s on #%d: %s" % (kind.replace("_", " "), issue["number"], result))

    # -- text --------------------------------------------------------------------------------------------------

    def contract_body(self, raw):
        """`raw` as an issue body, refused with every finding when it does not follow the creation contract."""
        body, findings = clean(raw, "body"), []
        lint.check_sections(text.sections(body), findings, self.repo)
        if findings:
            raise Refusal("the body does not follow the creation contract: "
                          + "; ".join(item["message"] for item in findings))
        return body

    def post(self, number, body):
        posted = self.client_for(number).comment(number, body)
        if posted.get("body") != body:
            raise Refusal("the comment on #%d did not read back as written" % number)
        return posted.get("html_url") or "#%d" % number

    def record(self, number, done, body):
        """The comment that explains a change already made. A failure says so, because the action cannot run again."""
        try:
            self.post(number, body)
        except Refusal as exc:
            raise Refusal("#%d is %s, but its comment did not post: %s. If the issue does not show it, post it with "
                          "`issue-triage comment %d --repo %s`" % (number, done, exc, number, self.repo)) from exc

    # -- values from the configuration -------------------------------------------------------------------------

    def check_type(self, name):
        if name not in self.configuration["types"]:
            raise Refusal("unknown type %r: use one of %s" % (name, ", ".join(sorted(self.configuration["types"]))))

    def check_areas(self, areas):
        """Refuse a label that is not a configured area, or that the repository does not have: adding it would
        create the label."""
        if not areas:
            return
        configured = [re.escape(area.get("label") or area["label_pattern"]).replace(re.escape("{name}"), ".+")
                      for area in self.configuration["areas"]]
        usable = {label["name"] for label in evidence.read_pages(self.reader, "labels", self.repo)[0]
                  if any(re.fullmatch(pattern, label["name"]) for pattern in configured)}
        for area in areas:
            if area not in usable:
                raise Refusal("unknown area %r: use one of %s"
                              % (area, ", ".join(sorted(usable)) or "none (this repository has none)"))

    def check_priority(self, level):
        """Resolve the field and its option before any write, so that a session without GraphQL stops here."""
        levels = self.configuration["priority"]["levels"]
        if level not in levels:
            raise Refusal("unknown priority %r: use one of %s" % (level, ", ".join(levels)))
        if self.field_option(self.configuration["priority"]["field"], levels[level])[0] is None:
            raise Refusal("the repository does not have the configured priority field or option")

    # -- links -------------------------------------------------------------------------------------------------

    def target(self, reference):
        found = plan.parse_ref(reference, self.repo) or plan.parse_ref("#" + reference, self.repo)
        if found is None:
            raise Refusal("%r is not an issue: write a number or OWNER/NAME#number" % reference)
        return self.canonical(found)

    def check_edge(self, kind, reference, subject):
        """The write value of one link from the read end `subject`, or None when it is already there."""
        repo, number = self.target(reference)
        if kind in plan.SAME_REPOSITORY_EDGES and repo != self.repo:
            raise Refusal("%s: only a blocker may be an issue of another repository; name this one in the text" % reference)
        other = self.end(repo, number)
        chain = self.chain(other) if kind == "add_blocked_by" and other["relationships"] else ()
        action, why = links.edge(kind, subject, other, chain)
        if action == links.PROPOSE:
            raise Refusal("%s: %s" % (reference, why))
        return None if action == links.SKIP else (other["repo"], other["number"], other["issue"]["id"])

    def check_parent(self, reference, subject):
        """The number of the parent to link, or None when it is already the parent."""
        repo, number = self.target(reference)
        if repo != self.repo:
            raise Refusal("a parent is an issue of the same repository")
        parent = self.known_issue(number)
        relationships = subject["relationships"]
        current = ((relationships.get("parent") or {}).get("ref") or "").casefold()
        if relationships.get("parent") and current != links.ref({"repo": repo, "number": number}):
            raise Refusal("#%d already has a parent (%s)" % (subject["number"], current or "one that cannot be read"))
        if current:
            return None
        if parent.get("state") != "open":
            raise Refusal("#%d is closed, so it cannot become a parent" % number)
        if number == subject["number"] or links.ref({"repo": repo, "number": number}) in links.refs(relationships, "sub_issues"):
            raise Refusal("#%d cannot be the parent of #%d" % (number, subject["number"]))
        return number

    def plan_links(self, subject, parent, blocked_by, relates_to):
        """Every link checked before the first write: `(parent number or None, [(kind, other)])`."""
        parent = self.check_parent(parent, subject) if parent else None
        if parent:  # the edges are judged with the parent that this action adds
            subject = dict(subject, relationships=dict(subject["relationships"], parent={
                "ref": links.ref({"repo": self.repo, "number": parent})}))
        edges = [(kind, self.check_edge(kind, reference, subject))
                 for kind, references in (("add_blocked_by", blocked_by), ("add_relates_to", relates_to))
                 for reference in references]
        return parent, [edge for edge in edges if edge[1]]

    def write_links(self, issue, parent, edges):
        number = issue["number"]
        if parent:
            self.send(self.client_for(parent).add_step, parent, issue["id"])
            linked = ((self.relationships(number) or {}).get("parent") or {}).get("ref") or ""
            if linked.casefold() != links.ref({"repo": self.repo, "number": parent}):
                raise Refusal("the parent #%d did not read back" % parent)
        for kind, other in edges:
            self.must_write(issue, kind, {"subject": (self.repo, number), "other": other})

    # -- the actions -------------------------------------------------------------------------------------------

    def create(self, title, body, type_name, areas=(), priority=None, parent=None, blocked_by=(), relates_to=()):
        """Create one issue that follows the contract, with its native values and links; its reference.

        Everything is checked before the issue exists. A failure after that names the issue, because running
        `create` again would make a second one.
        """
        title, body = clean_title(title), self.contract_body(body)
        self.check_type(type_name)
        self.check_areas(areas)
        if priority:
            self.check_priority(priority)
        new = {"repo": self.repo, "number": 0, "issue": {"state": "open"}, "relationships": {}, "provenance": MACHINE}
        parent, edges = self.plan_links(new, parent, blocked_by, relates_to)
        issue = self.request_issue(title, body, type_name)
        number = issue["number"]
        try:
            live = self.live_issue(number)
            if (live["title"], live.get("body"), (live.get("type") or {}).get("name")) != (title, body, type_name):
                raise Refusal("its title, body or type did not read back as written")
            self.set_values(issue, areas, priority)
            self.write_links(issue, parent, edges)
        except (Refusal, statuses.UnknownStatus) as exc:
            raise Refusal("#%d was created, but the rest is not finished: %s. Do not create it again: use `edit %d` or "
                          "`relate %d`, with `--repo %s`" % (number, exc, number, number, self.repo)) from exc
        return "%s#%d" % (self.repo, number)

    def request_issue(self, title, body, type_name):
        """The creation request. Without a clear answer from GitHub, the refusal says that the issue may exist."""
        try:
            return self.make_client(client.Scope(self.repo, 0)).create_issue(title, body, type_name)
        except RequestFailed as exc:
            if exc.status and 400 <= exc.status < 500:
                raise
            raise Refusal("GitHub did not confirm the creation: %s The issue may exist: look for its title in the newest "
                          "issues of %s before you create it again" % (exc, self.repo)) from exc

    def set_values(self, issue, areas, priority):
        for area in areas:
            self.must_write(issue, "add_label", area)
        if priority:
            self.must_write(issue, "set_priority", {"value": priority})

    def edit(self, number, title=None, body=None, type_name=None, areas=(), priority=None):
        """Change the text of an agent's issue, or fill in a type, priority or area that is not set."""
        issue = self.known_issue(number)
        current_type = (issue.get("type") or {}).get("name")
        if type_name:
            self.check_type(type_name)
            if current_type not in (None, type_name):
                raise Refusal("#%d already has the type %s: ask PA before changing it" % (number, current_type))
        self.check_areas(areas)
        if priority:
            self.check_priority(priority)
            live = self.priority_value(number)
            if live not in (None, self.configuration["priority"]["levels"][priority]):
                raise Refusal("#%d already has the priority %s: ask PA before changing it" % (number, live))
        changes = {}
        if title is not None:
            changes["title"] = clean_title(title)
        if body is not None:
            first = (issue.get("body") or "").partition("\n")[0]  # `split` and `migrate` find their issue by this line
            marked = first.startswith((STEP_PREFIX, MARKER_PREFIX))
            changes["body"] = (first + "\n\n" if marked else "") + self.contract_body(body)
        if changes:
            self.require_own_text(issue)
            self.client_for(number).edit_text(number, changes)
            live = self.live_issue(number)
            if any(live.get(key) != value for key, value in changes.items()):
                raise Refusal("the text of #%d did not read back as written" % number)
        if type_name and current_type is None:
            self.must_write(issue, "set_type", {"value": type_name})
        self.set_values(issue, areas, priority)
        return "#%d" % number

    def require_own_text(self, issue):
        """Refuse to replace a text that a person wrote or edited last."""
        edit = evidence.editor_of(self.read("issue-editor", issue["number"]))
        if not self.opened_by_agent(issue) or (edit and self.trust.of(edit["editor"]) != MACHINE):
            raise Refusal("a person wrote or last edited the text of #%d: propose the change in a comment"
                          % issue["number"])

    def comment(self, number, body):
        self.known_issue(number)
        return self.post(number, clean(body, "comment"))

    def relate(self, number, parent=None, blocked_by=(), relates_to=()):
        issue = self.known_issue(number)
        subject = self.end(self.repo, number)
        if subject["relationships"] is None:
            raise Refusal("the relationships of #%d cannot be read" % number)
        self.write_links(issue, *self.plan_links(subject, parent, blocked_by, relates_to))
        return "#%d" % number

    def close_unplanned(self, number, why):
        """Close an agent's own issue as not planned, then record why."""
        issue, why = self.known_issue(number), clean(why, "reason")
        self.require_closable(issue)
        self.must_write(issue, "close", {"reason": "not_planned"}, accept="done")
        if self.live_issue(number).get("state_reason") != "not_planned":
            raise Refusal("#%d was closed, but its reason did not read back as not planned" % number)
        self.record(number, "closed as not planned", "Closed as not planned: " + why)
        return "#%d" % number

    def reopen(self, number, why):
        """Reopen an issue that a machine closed. What a person closed stays closed until that person says so."""
        issue, why = self.known_issue(number), clean(why, "reason")
        if issue.get("state") != "closed":
            raise Refusal("#%d is not closed" % number)
        if self.trust.of(issue.get("closed_by")) != MACHINE:
            raise Refusal("a person closed #%d: ask PA before reopening it" % number)
        self.must_write(issue, "reopen", accept="done")
        self.record(number, "open again", "Reopened: " + why)
        return "#%d" % number

    def duplicate(self, number, of, why):
        """Close an agent's issue as an exact duplicate, under all of D7's conditions."""
        why = clean(why, "reason")
        self.require_closable(self.known_issue(number))
        bundle = evidence.gather(self.reader, self.repo, number, self.configuration)
        issue, target = self.live_issue(number), self.end(self.repo, of)
        timeline, complete = evidence.read_pages(self.reader, "issue-timeline", self.repo, number=number,
                                                 by_cursor=True, limit=facts.TIMELINE_PAGES)
        if not complete:
            raise Refusal("the history of #%d is too long to check whether a person reopened it" % number)
        action, reason = links.duplicate(self.run_end(number, issue, bundle), target, "exact", bundle["candidates"], (),
                                         links.reopened_after_machine_duplicate(timeline, self.machine_logins))
        if action != links.WRITE:
            raise Refusal("%s. Comment with what you found and ask PA" % reason)
        self.live_status(number)  # the read-back needs the status: stop before the closure if it cannot be read
        self.must_write(issue, "close", {"reason": "duplicate", "duplicate_of": of,
                                         "duplicate_id": target["issue"]["id"]}, accept="done")
        self.record(number, "closed as a duplicate", "Duplicate of #%d: %s" % (of, why))
        return "#%d" % number


def clean(raw, what):
    """`raw` sanitized, refused when nothing is left, it is too long, or part of it would be dropped unsaid."""
    found = sanitize_own(raw or "")
    if found is None:
        raise Refusal("the %s opens an HTML comment (`<!--`) and does not close it, which hides the rest: write it as "
                      "code, or remove it" % what)
    found = found.strip()
    if not found:
        raise Refusal("the %s is empty" % what)
    if len(found) > MAX_BODY:
        raise Refusal("the %s is longer than %d characters" % (what, MAX_BODY))
    return found


def clean_title(raw):
    title = " ".join(clean(raw, "title").split())
    if len(title) > MAX_TITLE:
        raise Refusal("the title is longer than %d characters" % MAX_TITLE)
    return title


# -- command line ----------------------------------------------------------------------------------------------


def issue_number(value):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", value) or int(value) >= 2**31:
        raise argparse.ArgumentTypeError("use a positive GitHub issue number")
    return int(value)


def parser_of(command):
    parser = argparse.ArgumentParser(prog="issue-triage " + command, allow_abbrev=False)
    if command != "create":
        parser.add_argument("number", type=issue_number)
    parser.add_argument("--repo", metavar="OWNER/NAME", help="one of PA's repositories; default: the checkout's")
    if command in ("create", "edit"):
        parser.add_argument("--title", required=command == "create")
        parser.add_argument("--type", required=command == "create", help="an issue type of the configuration")
        parser.add_argument("--area", action="append", default=[], help="an area label of the configuration; repeatable")
        parser.add_argument("--priority", help="a priority level of the configuration (needs GraphQL)")
    if command in ("create", "edit", "comment"):
        parser.add_argument("--body-file", required=command != "edit", metavar="PATH", help="a text file, or - for stdin")
    if command in ("create", "relate"):
        parser.add_argument("--parent", metavar="ISSUE")
        parser.add_argument("--blocked-by", action="append", default=[], metavar="ISSUE", help="repeatable")
        parser.add_argument("--relates-to", action="append", default=[], metavar="ISSUE", help="repeatable")
    if command == "duplicate":
        parser.add_argument("--of", type=issue_number, required=True)
    if command in ("close", "reopen", "duplicate"):
        parser.add_argument("--why", required=True, help="posted as a comment")
    return parser


def parse(command, args):
    parser = parser_of(command)
    options = parser.parse_args(args)
    if command == "relate" and not (options.parent or options.blocked_by or options.relates_to):
        parser.error("name at least one of --parent, --blocked-by and --relates-to")
    if command == "edit" and not (options.title or options.body_file or options.type or options.area or options.priority):
        parser.error("name at least one change")
    return options


def read_body(path):
    """The text of `--body-file`; Refusal when it is not UTF-8 text."""
    try:
        if path == "-":
            return sys.stdin.read()
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refusal("cannot read the body file: %s" % (getattr(exc, "strerror", None) or exc)) from None


def run(actions, command, options):
    """The action of `command`; the line to print."""
    if command == "create":
        return "Created " + actions.create(options.title, read_body(options.body_file), options.type, options.area,
                                           options.priority, options.parent, options.blocked_by, options.relates_to)
    number = options.number
    if command == "edit":
        body = read_body(options.body_file) if options.body_file else None
        return "Edited " + actions.edit(number, options.title, body, options.type, options.area, options.priority)
    if command == "comment":
        return "Commented: " + actions.comment(number, read_body(options.body_file))
    if command == "relate":
        return "Linked " + actions.relate(number, options.parent, options.blocked_by, options.relates_to)
    if command == "close":
        return "Closed %s as not planned" % actions.close_unplanned(number, options.why)
    if command == "reopen":
        return "Reopened " + actions.reopen(number, options.why)
    return "Closed %s as a duplicate of #%d" % (actions.duplicate(number, options.of, options.why), options.of)


def command(name, args):
    """Run one action from the command line; the exit status."""
    options = parse(name, args)
    try:
        repo = repo_name(options.repo) if options.repo else evidence.checkout_repository()
        identity = client.writing_account(repo)
        reader, repo = evidence.run_reader(repo)
        loaded = config.load_remote(reader, repo)
        if loaded is None:
            raise Refusal("%s has no %s, so triage is not installed there: use the `gh api` issue calls of AGENTS.md"
                          % (repo, config.CONFIG_PATH))
        actions = Actions(reader, lambda scope: client.ActionClient(repo, repo.split("/")[0], scope), repo, loaded,
                          identity)
        print(run(actions, name, options))
    except (Refusal, config.ConfigError, evidence.EvidenceError, statuses.UnknownStatus) as exc:
        print("issue-triage: %s stopped: %s" % (name, exc), file=sys.stderr)
        return 1
    return 0
