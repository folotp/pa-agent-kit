"""A simulated GitHub for the writer's replay tests (ADR 0001, D9; plan session R4). Not a test module.

`Sim` holds a few issues of `folotp/test-repo` in memory and answers the reader's operations in the shapes
`github_read` returns (recorded from test-repo in R1 to R3: see tests/fixtures/issue_triage/evidence), and the
write client's REST and GraphQL requests at the transport level, so `client.Client` runs unchanged, its scope
and assignee checks included. It also plays GitHub's own automation that matters to the writer (D3): assigning
a person to an issue in Backlog or with no status moves it to Todo, with an automated status event.

Every request is logged in `sim.log` as `(kind, detail)`, so a test can assert that a second run writes
nothing (idempotency) or that a refused write never reached GitHub.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import itertools
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness" / "lib"))

from github_http import Refusal, RequestFailed  # noqa: E402
from issue_triage import apply as writer, client as client_module  # noqa: E402

REPO = "folotp/test-repo"
EPOCH = datetime(2026, 12, 13, tzinfo=timezone.utc)  # the day of `Sim.now`'s stamps
BASE_OID, BASE_TREE = "a" * 40, "b" * 40
OWNER = {"id": 425038, "login": "folotp", "type": "User"}
CLAUDE = {"id": 356433820, "login": "folotp-claude[bot]", "type": "Bot"}
CODEX = {"id": 356462494, "login": "folotp-codex[bot]", "type": "Bot"}
AGENT = {"id": 999002, "login": "folotp-agent", "type": "User"}
OUTSIDER = {"id": 999001, "login": "pafjunk", "type": "User"}
CONFIG = {
    "version": 1, "mode": "propose", "autonomy": "off",
    "machine_identities": ["folotp-claude[bot]", "folotp-codex[bot]"],
    "types": {"Bug": "defect", "Feature": "change", "Task": "work"},
    "priority": {"field": "Priority", "levels": {"Urgent": "Urgent", "High": "High", "Medium": "Medium", "Low": "Low"}},
    "areas": [{"label": "area: export", "description": "Exporting notes"},
              {"label": "area: storage", "description": "Where notes are stored"}],
}
STATUSES = [("IS_kgAC", "Backlog", "backlog"), ("IS_kgAD", "Todo", "planned"), ("IS_kgAE", "In progress", "started"),
            ("IS_kgAI", "In review", "started"), ("IS_kgAF", "Done", "completed"),
            ("IS_kgAG", "Not planned", "not_planned"), ("IS_kgAH", "Duplicate", "duplicate")]
STATUS_ID = {name: status_id for status_id, name, _ in STATUSES}
STATUS_CATEGORY = {name: category for _, name, category in STATUSES}
DEFINITIONS = [{"id": i, "name": n, "category": {"key": k}} for i, n, k in STATUSES]
PRIORITY_FIELD = {"__typename": "IssueFieldSingleSelect", "id": "IFSS_priority", "name": "Priority",
                  "options": [{"id": "IFSSO_" + n, "name": n} for n in ("Urgent", "High", "Medium", "Low")]}
CONTRACT = ("## Scope\n{scope}\n\n## Acceptance criteria\n- [ ] It works.\n\n## Deliverable\nimplementation\n\n"
            "## Duplicate candidates\nnone: {why}")


class Sim:
    """In-memory issues, comments, links and statuses of one repository, with GitHub's assignment automation."""

    def __init__(self, mode="propose", labels=("area: export", "area: storage")):
        self.issues, self.labels, self.log = {}, list(labels), []
        self.config = dict(CONFIG, mode=mode)
        self.write_actor = CLAUDE
        self.ids = itertools.count(7_000_000_001)
        self.ticks = 0  # seconds after EPOCH of the newest stamp
        self.foreign = {}  # "owner/repo#n" -> issue of another repository the reader can see
        self.variable = None
        self.refs = {}  # full ref name -> oid; created only through createRef (reservations and their markers)
        self.commits = {BASE_OID: {"message": "Base commit", "committedDate": "2026-12-01T00:00:00Z", "tree": BASE_TREE}}
        self.pulls = {}  # number -> pull request (REST)
        # operation -> page size, as GitHub pages it ("issues": 30, "issue-timeline": 50); unset reads one page
        self.pages = {}

    # -- setup ------------------------------------------------------------------------------------------------

    def now(self):
        self.ticks += 1
        tick = self.ticks
        return "2026-12-13T%02d:%02d:%02dZ" % (tick // 3600 % 24, tick // 60 % 60, tick % 60)

    def instant(self, later=0):
        """The simulated time `later` seconds after the newest stamp: what a run's clock reads."""
        return EPOCH + timedelta(seconds=self.ticks + later)

    def issue(self, number, author=CLAUDE, title=None, body=None, type_name="Bug", status=None, state="open",
              created=None):
        self.issues[number] = {
            "number": number, "id": 6_800_000_000 + number, "node_id": "I_%d" % number,
            "title": title or "Issue %d" % number,
            "body": body if body is not None else CONTRACT.format(scope="Thing %d." % number, why="fixture"),
            "user": author, "state": state, "state_reason": None, "type": {"name": type_name} if type_name else None,
            "labels": [], "assignees": [], "status": status, "created_at": created or "2026-12-01T00:00:%02dZ" % (number % 60),
            "updated_at": "2026-12-01T00:00:00Z", "closed_by": None, "pinned": None, "comments": [], "timeline": [],
            "sub_issues": [], "parent": None, "blocked_by": [], "relates_to": [], "priority": None,
            "development": {"linked_branches": [], "pull_requests": []}, "duplicate_of": None,
        }
        return self.issues[number]

    def ref(self, number):
        return "%s#%d" % (REPO, number)

    def act(self, actor, number, kind, **detail):
        """A person's or a bot's act outside the writer: a status change, a closure, a comment..."""
        issue = self.issues[number]
        at = self.now()
        if kind == "status":
            event = {"__typename": "ProjectV2ItemStatusChangedEvent", "actor": {"login": actor["login"]},
                     "previousStatus": issue["status"], "status": detail["to"], "wasAutomated": False, "createdAt": at}
            issue["status"] = detail["to"]
            issue["timeline"].append(event)
        elif kind == "close":
            issue.update(state="closed", state_reason=detail.get("reason", "completed"), closed_by=actor, closed_at=at)
            issue["status"] = {"completed": "Done", "not_planned": "Not planned", "duplicate": "Duplicate"}[issue["state_reason"]]
            issue["timeline"].append({"__typename": "ClosedEvent", "actor": {"login": actor["login"]},
                                      "stateReason": issue["state_reason"].upper(), "createdAt": at})
        elif kind == "reopen":
            issue.update(state="open", state_reason="reopened", closed_by=None, status="Backlog")
            issue["timeline"].append({"__typename": "ReopenedEvent", "actor": {"login": actor["login"]}, "createdAt": at})
        elif kind == "comment":
            return self.add_comment(number, actor, detail["body"])
        elif kind == "unassign":
            issue["assignees"] = [a for a in issue["assignees"] if a["login"] != actor["login"]]
            issue["timeline"].append({"__typename": "UnassignedEvent", "actor": {"login": actor["login"]},
                                      "assignee": {"login": actor["login"]}, "createdAt": at})
        elif kind == "assign":
            self.assign(number, actor, detail["login"])
        elif kind == "edit":
            issue["body"] = detail["body"]
        return None

    def add_comment(self, number, author, body):
        comment = {"id": next(self.ids), "node_id": "IC_%d" % len(self.log), "body": body, "user": author,
                   "created_at": self.now(), "updated_at": None, "author_association": "OWNER"}
        comment["updated_at"] = comment["created_at"]
        self.issues[number]["comments"].append(comment)
        return comment

    def assign(self, number, actor, login):
        issue = self.issues[number]
        if any(a["login"] == login for a in issue["assignees"]):
            return
        at = self.now()
        issue["assignees"].append({"login": login})
        issue["timeline"].append({"__typename": "AssignedEvent", "actor": {"login": actor["login"]},
                                  "assignee": {"login": login}, "createdAt": at})
        if issue["status"] in (None, "Backlog") and issue["state"] == "open":  # GitHub's automation (D3)
            issue["timeline"].append({"__typename": "ProjectV2ItemStatusChangedEvent", "actor": {"login": "github"},
                                      "previousStatus": issue["status"], "status": "Todo", "wasAutomated": True,
                                      "createdAt": at})
            issue["status"] = "Todo"

    def link_parent(self, parent, step):
        self.issues[parent]["sub_issues"].append(step)
        self.issues[step]["parent"] = parent

    # -- reads -----------------------------------------------------------------------------------------------

    def raw(self, issue):
        return {key: issue[key] for key in ("number", "id", "node_id", "title", "body", "user", "state", "state_reason",
                                             "type", "created_at", "updated_at", "closed_by")} | {
            "closed_at": issue.get("closed_at"),
            "labels": [{"name": n} for n in issue["labels"]], "assignees": [dict(a) for a in issue["assignees"]],
            "pinned_comment": {"id": issue["pinned"]} if issue["pinned"] else None,
            "status": {"name": issue["status"], "category": STATUS_CATEGORY[issue["status"]]} if issue["status"] else None}

    def link_state(self, number):
        """One relationship entry; an issue in `hidden` is listed as GitHub lists one the reader cannot see."""
        if number in getattr(self, "hidden", ()):
            return {"ref": None, "state": None, "readable": False}
        issue = self.issues.get(number)
        return {"ref": self.ref(number), "state": issue["state"].upper(), "readable": True}

    def read(self, operation, repo, **options):
        self.log.append(("read", operation, options.get("number")))
        number = options.get("number")
        if repo != REPO:
            found = self.foreign.get("%s#%s" % (repo, number))
            if found is None:
                raise RequestFailed(404)
            items = {"issue": found["issue"], "issue-relationships": found["relationships"]}.get(operation)
            return {"items": items, "next": None}
        issue = self.issues.get(number) if number is not None else None
        if number is not None and issue is None and operation not in ("pull",):
            raise RequestFailed(404)
        if operation == "repo-variable":
            items = {"name": options["name"], "value": self.variable, "set": self.variable is not None}
        elif operation == "repository":
            items = {"full_name": REPO, "owner": OWNER, "default_branch": "main"}
        elif operation == "user":
            items = next((u for u in (CLAUDE, CODEX, AGENT, OWNER, OUTSIDER) if u["login"] == options["login"]), None)
            if items is None:
                raise RequestFailed(404)
        elif operation == "issue":
            items = self.raw(issue)
        elif operation == "issue-editor":
            items = {"number": number, "lastEditedAt": None, "editor": None}
        elif operation == "issue-comments":
            items = [dict(c) for c in issue["comments"]]
        elif operation == "issue-comment-editors":
            items = self.graph_comments(issue)
        elif operation == "issue-relationships":
            items = {"number": number, "state": issue["state"].upper(), "truncated": [],
                     "sub_issues": [self.link_state(n) for n in issue["sub_issues"]],
                     "parent": self.link_state(issue["parent"]) if issue["parent"] else None,
                     "blocked_by": [self.ref_state(r) for r in issue["blocked_by"]],
                     "blocking": [self.link_state(n) for n, i in sorted(self.issues.items())
                                  if self.ref(number) in i["blocked_by"]],
                     "relates_to": [self.link_state(n) for n in issue["relates_to"]]}
        elif operation == "issues":
            items = [self.raw(i) for _, i in sorted(self.issues.items(), reverse=True)]
        elif operation == "planning-statuses":
            items = {"definitions": DEFINITIONS, "truncated": False}
            if number is not None:
                items["status"] = {"id": STATUS_ID[issue["status"]]} if issue["status"] else None
        elif operation == "issue-development":
            items = {"kind": "Issue", "ref": self.ref(number), "state": issue["state"].upper(), "truncated": False,
                     "linked_branches": issue["development"]["linked_branches"],
                     "pull_requests": issue["development"]["pull_requests"]}
        elif operation == "issue-timeline":
            items = list(reversed(issue["timeline"]))
        elif operation == "pull":
            items = self.pulls[number]
        elif operation == "pull-reviews":
            items = []
        elif operation == "labels":
            items = [{"name": n} for n in self.labels]
        elif operation == "issue-fields":
            items = {"definitions": [PRIORITY_FIELD], "truncated": False,
                     "values": [{"field": "Priority", "type": "IssueFieldSingleSelectValue", "value": issue["priority"]}]
                     if issue["priority"] else []}
            if issue.get("risk"):
                items["definitions"].append({"name": "Risk", "__typename": "IssueFieldSingleSelect"})
                items["values"].append({"field": "Risk", "type": "IssueFieldSingleSelectValue",
                                        "value": issue["risk"]})
        else:
            raise AssertionError("the simulation has no read %s" % operation)
        size = self.pages.get(operation)
        if size and operation == "issues":  # REST: by page number
            page = options.get("page", 1)
            return {"items": items[(page - 1) * size:page * size], "next": page + 1 if page * size < len(items) else None}
        if size and operation == "issue-timeline":  # GraphQL, read backward: the cursor is the count already read
            start = int(options.get("cursor") or 0)
            return {"items": items[start:start + size], "next": str(start + size) if start + size < len(items) else None}
        return {"items": items, "next": None}

    def graph_issue(self, number):
        """An issue as a GraphQL `issue(number:)` selection returns it, or None when there is none."""
        issue = self.issues.get(number)
        if issue is None:
            return None
        user = issue["user"]
        return {"number": number, "databaseId": issue["id"], "id": issue["node_id"], "title": issue["title"],
                "body": issue["body"], "state": issue["state"].upper(), "createdAt": issue["created_at"],
                "issueType": issue["type"], "author": {"login": user["login"], "databaseId": user["id"],
                                                       "__typename": user["type"]}}

    def ref_state(self, ref):
        repo, number = ref.rsplit("#", 1)
        if repo == REPO:
            return self.link_state(int(number))
        found = self.foreign.get(ref)
        return {"ref": ref, "state": found["issue"]["state"].upper(), "readable": True} if found else \
            {"ref": None, "state": None, "readable": False}

    @staticmethod
    def graph_comments(issue):
        return [
            dict(databaseId=c["id"], body=c["body"], createdAt=c["created_at"], updatedAt=c["updated_at"],
                 author={"login": c["user"]["login"], "databaseId": c["user"]["id"],
                         "__typename": c["user"]["type"]}, lastEditedAt=c.get("lastEditedAt"), editor=c.get("editor"))
            for c in issue["comments"]
        ]

    def graphql(self, query, variables, repo, partial_ok=False):
        self.log.append(("read", "graphql", None))
        if "issueFields" in query:
            return {"repository": {"issueFields": {"nodes": [PRIORITY_FIELD]}}}
        if "duplicateOf" in query:
            of = self.issues[variables["n"]]["duplicate_of"]
            return {"repository": {"issue": {"duplicateOf": {"number": of} if of else None}}}
        if "comments(last:100)" in query:
            def snapshot(number):
                issue = self.issues[number]
                status = next((definition for definition in DEFINITIONS if definition["name"] == issue["status"]), None)
                comments = self.graph_comments(issue)
                return {
                    "title": issue["title"], "body": issue["body"], "state": issue["state"].upper(),
                    "author": {"login": issue["user"]["login"], "databaseId": issue["user"]["id"], "__typename": issue["user"]["type"]},
                    "issueType": issue["type"], "status": status, "comments": {"nodes": comments[-100:], "pageInfo": {"hasPreviousPage": len(comments) > 100}},
                }
            repository = {"nameWithOwner": REPO, "issue": snapshot(variables["number"])}
            if "step" in variables:
                repository["step"] = snapshot(variables["step"])
            return {"repository": repository}
        candidates = re.findall(r"\b(c\d+):issue\(number:(\d+)\)", query)
        if candidates:
            found = {alias: self.graph_issue(int(number)) for alias, number in candidates}
            if None in found.values() and not partial_ok:  # GitHub answers NOT_FOUND for that alias
                raise Refusal("GitHub refused the GraphQL read. Check the reader's access and rate limit.")
            return {"repository": found}
        if "defaultBranchRef" in query:
            return {"repository": {"id": "R_example", "nameWithOwner": REPO,
                                   "defaultBranchRef": {"target": {"oid": BASE_OID, "tree": {"oid": BASE_TREE}}}}}
        if "refs(refPrefix" in query:
            nodes = [{"name": name.removeprefix("refs/heads/"),
                      "target": {"oid": oid, "message": self.commits[oid]["message"],
                                 "committedDate": self.commits[oid]["committedDate"]}}
                     for name, oid in sorted(self.refs.items()) if variables["query"] in name]
            return {"repository": {"refs": {"nodes": nodes, "pageInfo": {"hasNextPage": False}}}}
        raise AssertionError("the simulation has no query %s" % query)

    def rest(self, path, repo, **kwargs):
        if repo == REPO and path == "/repos/%s/actions/runs/123" % REPO:
            return {"id": 123}, {}
        raise RequestFailed(404)

    # -- the write transport (the real `client.Client` sends here) ---------------------------------------------

    def request(self, path, *, data=None, method=None, expected=200, **_):
        verb = method or ("GET" if data is None else "POST")
        self.log.append(("write", verb, path))
        if path == "/graphql":
            return self.mutation(data["query"], data["variables"]), {}
        if path == "/repos/%s/git/commits" % REPO and verb == "POST":
            # Named by content, as git does, but without the date: two runs' identical intents collide.
            sha = hashlib.sha1(json.dumps([data["message"], data["tree"], data["parents"]]).encode()).hexdigest()
            self.commits[sha] = {"message": data["message"], "committedDate": self.now(), "tree": data["tree"]}
            return {"sha": sha, "message": data["message"], "parents": [{"sha": p} for p in data["parents"]]}, {}
        if path == "/repos/%s/issues" % REPO:
            number = max(self.issues, default=0) + 1
            return self.raw(self.issue(number, title=data["title"], body=data["body"],
                                       type_name=data["type"], status="Backlog", created=self.now())), {}
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues/(\d+)(/.*)?", path)
        comment = re.fullmatch(r"/repos/[^/]+/[^/]+/issues/comments/(\d+)", path)
        if comment:
            found = next(c for i in self.issues.values() for c in i["comments"] if c["id"] == int(comment.group(1)))
            if found["user"]["id"] != self.write_actor["id"]:
                raise RequestFailed(403)
            found["body"], found["updated_at"] = data["body"], self.now()
            return dict(found), {}
        repo, number, rest = match.group(1), int(match.group(2)), match.group(3) or ""
        issue = self.issues[number] if repo == REPO else self.foreign["%s#%d" % (repo, number)]["issue"]
        if rest == "/assignees":
            for login in data["assignees"]:
                if verb == "POST":
                    self.assign(number, self.write_actor, login)
                else:
                    issue["assignees"] = [a for a in issue["assignees"] if a["login"] != login]
            return self.raw(issue), {}
        if rest == "/labels":
            issue["labels"] += [n for n in data["labels"] if n not in issue["labels"]]
            return [{"name": n} for n in issue["labels"]], {}
        if rest == "/comments":
            return dict(self.add_comment(number, self.write_actor, data["body"])), {}
        if rest == "/sub_issues":
            step = int(self.by_id(data["sub_issue_id"]).rsplit("#", 1)[1])
            self.link_parent(number, step)
            return self.raw(issue), {}
        if rest == "/dependencies/blocked_by":
            other = self.by_id(data["issue_id"])
            issue["blocked_by"].append(other)
            return self.raw(issue), {}
        if rest == "/relates_to":
            other = int(self.by_id(data["issue_id"]).rsplit("#", 1)[1])
            issue["relates_to"].append(other)
            self.issues[other]["relates_to"].append(number)
            return self.raw(issue), {}
        if rest == "" and verb == "PATCH":
            if "type" in data:
                issue["type"] = {"name": data["type"]}
            issue.update({key: data[key] for key in ("title", "body") if key in data})
            if data.get("state") == "closed":
                issue.update(state="closed", state_reason=data["state_reason"], closed_by=self.write_actor)
                if data["state_reason"] == "duplicate":
                    issue["duplicate_of"] = int(self.by_id(data["duplicate_issue_id"]).rsplit("#", 1)[1])
                issue["status"] = {"completed": "Done", "duplicate": "Duplicate",
                                   "not_planned": "Not planned"}[data["state_reason"]]
                issue["timeline"].append({"__typename": "ClosedEvent", "actor": {"login": self.write_actor["login"]},
                                          "stateReason": data["state_reason"].upper(), "createdAt": self.now()})
            elif data.get("state") == "open":
                issue.update(state="open", state_reason="reopened", closed_by=None, status="Backlog", duplicate_of=None)
                issue["timeline"].append({"__typename": "ReopenedEvent", "actor": {"login": self.write_actor["login"]},
                                          "createdAt": self.now()})
            return self.raw(issue), {}
        raise AssertionError("the simulation has no endpoint %s %s" % (verb, path))

    def by_id(self, issue_id):
        for number, issue in self.issues.items():
            if issue["id"] == issue_id:
                return self.ref(number)
        for ref, found in self.foreign.items():
            if found["issue"]["id"] == issue_id:
                return ref
        raise RequestFailed(422)

    def mutation(self, query, variables):
        number = int(variables.get("issue", "I_0").split("_")[1]) if "issue" in variables else None
        if "createRef" in query:
            ref = variables["ref"]
            if ref in self.refs:
                return {"errors": [{"message": "Reference already exists"}]}
            self.refs[ref] = variables["oid"]
            return {"data": {"createRef": {"ref": {"name": ref.removeprefix("refs/heads/")}}}}
        if "createLinkedBranch" in query:
            branches = self.issues[number]["development"]["linked_branches"]
            name = variables["name"]
            if any(b["name"] == name for b in branches):
                return {"data": {"createLinkedBranch": {"linkedBranch": None}}}
            branches.append({"name": name, "committed_at": self.now(), "oid": variables["oid"]})
            return {"data": {"createLinkedBranch": {"linkedBranch": {"ref": {"name": name}}}}}
        if "setIssueStatus" in query:
            name = next(n for i, n, _ in STATUSES if i == variables["status"])
            issue = self.issues[number]
            issue["timeline"].append({"__typename": "ProjectV2ItemStatusChangedEvent",
                                      "actor": {"login": self.write_actor["login"]}, "previousStatus": issue["status"],
                                      "status": name, "wasAutomated": False, "createdAt": self.now()})
            issue["status"] = name
        elif "setIssueFieldValue" in query:
            self.issues[number]["priority"] = variables["option"].split("_", 1)[1]
        elif "pinIssueComment" in query:
            for issue in self.issues.values():
                for comment in issue["comments"]:
                    if comment["node_id"] == variables["id"]:
                        issue["pinned"] = comment["id"]
        else:
            raise AssertionError("the simulation has no mutation %s" % query)
        return {"data": {"ok": True}}

    # -- running the writer -----------------------------------------------------------------------------------

    def run(self, number, plan=None, mode=None):
        """One `apply` run as the simulated credential: the report."""
        configuration = dict(self.config, mode=mode or self.config["mode"])
        run = writer.Writer(self, lambda scope: client_module.Client(REPO, OWNER["login"], scope, api=self),
                            REPO, configuration, today=self.instant().date(),
                            sleep=lambda _seconds: None)
        return run.apply(number, plan)

    def writes(self):
        return [entry for entry in self.log if entry[0] == "write"]

    def summary_of(self, number):
        """The newest summary comment's body, or None."""
        found = [c for c in self.issues[number]["comments"] if c["body"].startswith("<!-- harness-triage:summary")]
        return found[-1]["body"] if found else None
