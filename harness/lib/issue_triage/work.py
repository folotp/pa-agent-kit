"""The explicit implementer's commands (D4 rows 3, 7–10 and 14, D5–D6).

A linked-branch mutation is the sole winner election. The loser must never write
a claim summary or status. Commands that change a step's state use the same status
adapter and read-back as reconcile. Only these commands can create issues.
"""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
import secrets
import time

from github_http import Refusal
from github_read import COMMENT_ACTOR, EDITOR, STATUS, repo_query

from .text import timestamp
from . import apply, artifacts, assignment, autonomy, derive, evidence, facts, links, rules, text
from .client import Scope
from .sanitize import sanitize

BASE = (
    "query($owner:String!,$name:String!) { repository(owner:$owner,name:$name) {"
    " id nameWithOwner defaultBranchRef { target { oid ... on Commit { tree { oid } } } } } }"
)
# A reservation and its recovery chain (#317): the ref, `-recovery-1` to `-recovery-<RECOVERIES>`, and each one's
# `-stopped` marker. The query is a substring of every name in the chain and of no other reservation's name.
RESERVATION = "triage-reservations/issue-%d-%s"
RESERVATION_CHAIN = (
    "query($owner:String!,$name:String!,$query:String!) { repository(owner:$owner,name:$name) {"
    ' refs(refPrefix:"refs/heads/",query:$query,first:20) {'
    " nodes { name target { oid ... on Commit { message committedDate } } } pageInfo { hasNextPage } } } }"
)
INTENT = "harness-reservation"
# A run holds a reservation it cannot prove stopped for this long after GitHub stamped its intent commit. It is
# far above a command's run time (250 reads, about 20 s of status settling per status write) and lets GitHub's
# reads settle a write whose response was lost. Measured against the local clock, which NTP keeps close.
LEASE = timedelta(minutes=10)
RECOVERIES = 3  # stopped recoveries in a row before PA must look
# Generated steps (#318). Every step is created under a step-group reservation (`<group>-<revision>`, with its
# recovery chain), whose intent commit GitHub stamps before the run's first create. The lookup reads every
# reservation of one group across revisions, a page of 100 refs at a time, at most `STEP_REF_PAGES` pages.
STEP_RESERVATIONS = (
    "query($owner:String!,$name:String!,$query:String!,$after:String) { repository(owner:$owner,name:$name) {"
    ' refs(refPrefix:"refs/heads/",query:$query,first:100,after:$after) {'
    " nodes { name target { oid ... on Commit { message committedDate } } } pageInfo { hasNextPage endCursor } } } }"
)
STEP_PREFIX = "<!-- harness-triage-step:"  # the first line of a step names its source and index
STEP_REF_PAGES = 2
STEP_SCAN_PAGES = 2  # pages of 30 of the issue list back to the oldest unsettled step reservation
STEP_CANDIDATES = 50  # issues read by number in one GraphQL read
STEP_CANDIDATE = f"number databaseId id title body state createdAt issueType {{ name }} author {{ {COMMENT_ACTOR} }}"
# An issue's `created_at` and a commit's `committedDate` are both GitHub's clock; the scan still reaches this far
# before the reservation, in case two of GitHub's services disagree by a little.
CREATE_SKEW = timedelta(minutes=1)
WORK_ISSUE = (
    f"title body state issueType {{ name }} author {{ {COMMENT_ACTOR} }} lastEditedAt {EDITOR}"
    f" status {{ {STATUS} }} comments(last:100) {{"
    f" nodes {{ databaseId body createdAt updatedAt author {{ {COMMENT_ACTOR} }} lastEditedAt {EDITOR} }}"
    " pageInfo { hasPreviousPage } }"
)
SPLIT_SNAPSHOT = repo_query(",$number:Int!", f"issue(number:$number) {{ {WORK_ISSUE} }}")
SPLIT_STEP_SNAPSHOT = repo_query(
    ",$number:Int!,$step:Int!", f"issue(number:$number) {{ {WORK_ISSUE} }} step:issue(number:$step) {{ {WORK_ISSUE} }}",
)
TAKE_CHOICES = "Stop, wait, or ask PA to explicitly reset the claim with take --reset-claim."


def settled_of(record):
    """{reservation name: commit} of the step reservations whose creates the source's summary records (#318)."""
    settled = (record.get("generated") or {}).get("settled")
    return {name: oid for name, oid in settled.items() if isinstance(oid, str)} if isinstance(settled, dict) else {}


def require(outcome):
    if outcome.refused:
        raise Refusal(outcome.refusal)
    return outcome


def require_write(result):
    if result not in ("done", "skipped: already") and not result.startswith("done ("):
        raise Refusal(result)


def branch_name(number, released):
    """All contenders use the same next ref. Retain old released branches for their implementers."""
    name = "issue-%d" % number
    generation = 1
    candidate = name
    while candidate in released:
        generation += 1
        candidate = "%s-%d" % (name, generation)
    return candidate


class Work(apply.Writer):
    """An explicit run as the agent account; `client_name` notes which client ran it."""

    def __init__(self, reader, make_client, repo, configuration, identity, client_name, clock=None,
                 sleep=time.sleep):
        self.clients = []  # every client of this run, so `writes_sent` counts each write the run sends

        def tracked(scope):
            self.clients.append(make_client(scope))
            return self.clients[-1]

        super().__init__(reader, tracked, repo, configuration, sleep=sleep)
        self.identity, self.client_name = identity.casefold(), client_name
        # The App login that this client had before GA9 (#308): it may still hold a claim or a reservation.
        # A session that says it is neither Claude Code nor Codex ("agent") is Antigravity.
        app = "antigravity" if client_name == "agent" else client_name
        self.identities_of_client = {self.identity, "%s-%s[bot]" % (repo.split("/")[0].casefold(), app)}
        self.identities = None
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.held = []  # reservations this run won: number, ref, intent commit, repository id, writes at the win
        self.reservation_writes = 0  # intent commits and refs: they touch no issue

    def now(self):
        """The run's clock as a GitHub stamp: what the summary records, comparable with GitHub's own stamps."""
        return timestamp(self.clock())

    def writes_sent(self):
        """The writes this run sent to issues: what can make a stop unclean (`stop_reservations`)."""
        return sum(len(client.sent) for client in self.clients) - self.reservation_writes

    def open_work(self, number):
        loaded = self.load(number, scan_duplicates=False, identities=self.identities)
        bundle, issue, _, built, _ = loaded
        if bundle["issue"]["author"]["provenance"] == "outsider":
            raise Refusal("work commands refuse an outsider's issue")
        if self.identity not in {login.casefold() for login in bundle["trust"]["machine_identities"]}:
            raise Refusal("work commands need a configured machine identity")
        if built.incomplete or any(name in (bundle["relationships"] or {}).get("truncated", ())
                                   for name in ("blocked_by", "sub_issues")):
            raise Refusal("the issue's workflow evidence is incomplete")
        if facts.mapping_of(bundle["issue"]["type"], self.configuration) != "managed":
            raise Refusal("the issue needs a managed type")
        self.revision = bundle["revision"]
        self.owner_id = bundle["trust"]["owner_id"]
        self.machine_ids = tuple(bundle["trust"]["machine_identities"].values())
        self.machine_logins = {login.casefold() for login in bundle["trust"]["machine_identities"]}
        # The configuration and its resolved accounts are fixed for this command's read budget.
        self.identities = (bundle["trust"]["machine_identities"], bundle["trust"]["unresolved_identities"])
        return loaded

    def client_for(self, number):
        return self.make_client(Scope(self.repo, number))

    def unchanged(self, bundle, closed=None):
        number = bundle["issue"]["number"]
        found = self.live_issue(number)
        if text.revision(found["title"], found.get("body") or "") != bundle["revision"]:
            raise Refusal("the issue changed after its revision was read")
        if closed is not None and (found.get("state") == "closed") != closed:
            raise Refusal("the issue opened or closed while the command was running")
        return found

    def save(self, client, loaded, final, *, confirm_summary=False, sidebar=None, pre_save=None):
        bundle, issue, extra, built, record = loaded
        number = issue["number"]
        report = apply.Applied(number, self.mode)
        if not final.closed:
            record["status_seen"] = final.status
        context = dict(built.context, claimant=(record.get("claim") or {}).get("identity"))
        if sidebar is None and extra is not None:
            sidebar = self.sidebar(number, final.closed)
        body = self.render(bundle, built._replace(context=context), record, derive.derive(final), final, report,
                           sidebar=sidebar)
        self.check_fence(bundle, required=confirm_summary)
        if pre_save:
            pre_save()
        self.upsert(client, number, bundle, body, report)
        if report.summary.startswith("failed") or report.failed:
            reason = report.failed[0]["result"] if report.failed else report.summary
            raise Refusal("summary for #%d could not be confirmed: %s" % (number, reason))
        summary_id = self.summaries[number]["comment_id"]
        selected = self.latest_summary(number)
        if selected.get("id") != summary_id or selected.get("body") != self.summaries[number]["body"]:
            raise Refusal("the summary for #%d did not read back from a machine identity" % number)

    def check_fence(self, bundle, required=False):
        """Refuse when the summary changed under this run, checked when `required` or while it holds the issue.

        Holding a reservation makes the check apply to every save and every handoff write: an adopter's fence
        save then stops a holder that resumes after its lease (#317).
        """
        number = bundle["issue"]["number"]
        if ((required or any(entry["number"] == number for entry in self.held))
                and not self.same_summary(bundle, self.latest_summary(number))):
            raise Refusal("the summary changed before the handoff could be saved")

    def latest_summary(self, number):
        trust = evidence.Trust(self.owner_id, self.machine_ids)
        return evidence.latest_machine_summary(self.reader, self.repo, number, trust)

    def confirm_claim(self, loaded, *, status=None):
        bundle, issue, extra, built, _ = loaded
        number = issue["number"]
        self.unchanged(bundle, closed=False)
        live = self.latest_summary(number)
        expected = {branch["name"] for branch in (extra.get("development") or {}).get("linked_branches", [])}
        development = self.read("issue-development", number)
        linked = {branch["name"] for branch in development["linked_branches"]}
        if (development["truncated"] or not self.same_summary(bundle, live) or linked != expected
                or self.live_status(number) != (built.facts.status if status is None else status)):
            raise Refusal("claim, summary or status changed while the command was running")
        pr = built.context.get("pr")
        if pr and not built.facts.claim:
            ref = "%s#%d" % (self.repo, pr)
            links = [link for link in development.get("pull_requests", []) if link.get("ref", "").casefold() == ref.casefold()]
            pulls = facts.read_pulls(self.reader, self.repo, {"pull_requests": links})
            if (not facts.trusted_linked_pull({"pulls": pulls}, bundle, self.repo)
                    or pulls[pr].get("state", "open") != "open"):
                raise Refusal("the pull request carrying the claim is no longer open and linked")

    def same_summary(self, bundle, live):
        number = bundle["issue"]["number"]
        written = self.summaries.get(number)
        selected = written or bundle.get("summary") or {}
        comment_id = selected.get("comment_id")
        if live.get("id") != comment_id:
            return False
        if written:
            return live.get("body") == written["body"]
        comment = next((entry for entry in bundle["comments"] if entry["id"] == comment_id), {})
        return live.get("updated_at") == selected.get("updated_at") and live.get("body") == comment.get("body")

    def status(self, client, issue, name, expected=None):
        require_write(self.set_status(client, issue["number"], issue, name, verify_wait=True, expected=expected))

    def reserve_claim_transition(self, loaded, resume=False):
        """Serialize explicit transitions from the same claim, summary and status snapshot.

        A run that adopts a stopped holder's reservation first saves the summary with a history line. That save
        fences the holder: each of its later saves re-reads the summary first (`save`) and stops on the change. `resume` is for
        a transition whose first write is already visible; its reservation must exist.
        """
        self.confirm_claim(loaded)
        _, issue, _, built, record = loaded
        snapshot = json.dumps([self.claim_generation(loaded), record.get("claim_transition", 0)])
        operation = "transition-" + sha256(snapshot.encode()).hexdigest()[:20]
        adopted = self.reserve_operation(issue["number"], operation, resume=resume)
        self.confirm_claim(loaded)
        if adopted:
            self.history(record, "%s: %s (%s) recovered %s" % (self.today, self.identity, self.client_name,
                                                               self.held[-1]["ref"]))
            self.save(self.client_for(issue["number"]), loaded, built.facts, confirm_summary=True)
            # The fence read back, so a stop from here on is still clean.
            self.held[-1]["writes"] = self.writes_sent()

    def claim_generation(self, loaded):
        # A trusted linked PR can carry a recorded branch claim after its branch disappears.
        record = loaded[4]
        claim = facts.claim_of(record)
        branch = claim.get("branch")
        if branch and branch not in (record.get("released") or ()):
            return "%s:%s" % (branch, claim.get("at"))
        return self.claim_epoch(loaded)

    @staticmethod
    def live_claim_branch(loaded):
        _, _, extra, built, record = loaded
        claim = facts.claim_of(record)
        names = {branch["name"] for branch in (extra.get("development") or {}).get("linked_branches", [])}
        branch = claim.get("branch")
        return branch if built.facts.claim and branch in names and branch not in (record.get("released") or ()) else None

    def claim_epoch(self, loaded):
        _, _, extra, built, record = loaded
        branch = self.live_claim_branch(loaded)
        if branch:
            return "%s:%s" % (branch, facts.claim_of(record).get("at"))
        if not built.facts.claim and built.context.get("pr"):
            return "pr:%s" % built.context["pr"]
        names = sorted(branch["name"] for branch in (extra["development"] or {}).get("linked_branches", []))
        return "unrecorded:%s" % ",".join(names)

    def latest_verification_result(self, loaded):
        results = loaded[4].get("results") or []
        if not results:
            return None
        latest = results[-1]
        if latest.get("claim") == self.claim_epoch(loaded):
            return latest
        if (self.is_mine(latest) and latest.get("claim") == self.claim_generation(loaded)
                and self.is_mine(facts.claim_of(loaded[4]))):
            return latest
        return None

    @staticmethod
    def advance_claim_transition(record):
        record["claim_transition"] = record.get("claim_transition", 0) + 1

    def writer_moved(self, loaded, to, since):
        """Whether the newest status change is this identity's move from the recorded status to `to`.

        That move is the visible first write of an interrupted transition (#317): it happened after `since`,
        from the status the summary saw. Only the holder's identity can adopt its reservation, so a move by
        PA, by another machine identity, or one GitHub's history cannot attribute is never one.
        """
        _, _, extra, built, record = loaded
        seen = record.get("status_seen")
        move = facts.newest_status_change(extra["timeline"]) or {}
        return bool(built.facts.status == to and seen not in (None, to)
                    and move.get("previousStatus") == seen and move.get("status") == to
                    and facts.login_of(move.get("actor")) == self.identity
                    and (move.get("createdAt") or "") > since)

    def require_settled_claim(self, loaded, interrupted=False):
        """Refuse while another transition is unfinished. `interrupted`: this command resumes its own status move."""
        _, _, _, built, record = loaded
        latest = self.latest_verification_result(loaded)
        pending = latest and not latest.get("settled")
        if ((built.facts.status != record.get("status_seen") and not interrupted) or pending
                or record.get("question_handoff") or (record.get("review") or {}).get("pending")):
            raise Refusal("the claim has an unfinished transition; finish it before changing the claim")

    def is_mine(self, record):
        """Whether this run may act on a claim or a reservation: the agent account's, whichever client made it
        (every client is one identity, ADR 0007), or that of this client's retired App login."""
        return (record.get("identity") or "").casefold() in self.identities_of_client

    def owns_claim(self, loaded):
        bundle, _, extra, built, record = loaded
        if (facts.claim_reopened(extra["timeline"], bundle.get("summary"), record)
                or facts.owner_reset(extra["timeline"], record, self.owner)):
            raise Refusal("the claim ended when the issue was reset or reopened")
        claim = facts.claim_of(record)
        if self.live_claim_branch(loaded) and self.is_mine(claim):
            return
        linked = facts.trusted_linked_pull(extra, bundle, self.repo)
        if not built.facts.claim and linked and (
            extra["pulls"][linked[0]].get("user") or {}
        ).get("login", "").casefold() in self.identities_of_client:
            return
        raise Refusal("this command needs your active claim")

    def claim(self, number, directed=False, no_split=False):
        loaded = self.open_work(number)
        bundle, issue, extra, built, record = loaded
        if (record.get("split") and not no_split) or apply.steps_of(bundle, self.repo):
            raise Refusal("the work is in the steps: use split or take")
        current = built.facts
        if not current.scheduled_recorded:
            raise Refusal("the owner's scheduling is not recorded for this revision")
        scheduling = record.get("scheduling") or {}
        if not directed and not (scheduling.get("by") == "directive" or scheduling.get("attributed") is True
                                 or self.attributed_schedule(built.schedule_event)):
            raise Refusal("owner scheduling is unattributable; use take")
        if current.deliverable == "operation":
            raise Refusal("this operation is the owner's move")
        if derive.has_claim(current):
            raise Refusal("an active claim or trusted linked PR already exists. " + TAKE_CHOICES)
        if current.blocked_by_open:
            raise Refusal("an open blocker remains. " + TAKE_CHOICES)
        if directed and record.get("directive"):
            current = current.with_(reopened=False)
        require(rules.transition(current, rules.Event("claim", actor=rules.MACHINE,
                                                         author_trusted=True, autonomy_ok=True)))
        repository, oid, _ = self.branch_base()
        fresh_development = self.read("issue-development", number)
        fresh_pull = facts.read_pulls(self.reader, self.repo, fresh_development)
        live_refs = {branch["name"] for branch in fresh_development["linked_branches"]}
        if (fresh_development["truncated"] or live_refs - set(record.get("released") or ())
                or facts.trusted_linked_pull({"pulls": fresh_pull}, bundle, self.repo)):
            raise Refusal("a linked branch or pull request appeared before the claim")
        if not directed:
            risk = autonomy.risk(self.reader, self.repo, number, self.owner)
            issue = self.unchanged(bundle, closed=False)
            level = autonomy.level(self.reader, self.repo, self.configuration)
            if not autonomy.allows(level, risk):
                raise Refusal("autonomy %s does not allow Risk %s" % (level, risk or "unset or unattributed"))
        relations = self.relationships(number)
        if (not relations or links.hidden(relations, "blocked_by") or links.open_refs(relations, "blocked_by")
                or relations.get("sub_issues")):
            raise Refusal("the issue's blockers or steps changed")
        self.require_parent(relations)
        self.check_work_snapshot(bundle, ("Todo",), "the issue is no longer Todo")
        client = self.client_for(number)
        branch = branch_name(number, record.get("released") or [])
        client.create_linked_branch(number, issue["node_id"], repository, oid, branch)
        if not self.reads_back(lambda: branch in self.linked_names(number)):
            raise Refusal("the winning branch did not read back on the issue")
        record["claim"] = {"identity": self.identity, "client": self.client_name, "at": self.now(), "branch": branch}
        record.pop("claim_transition", None)
        self.history(record, "%s: claimed %s as %s (%s)" % (self.today, branch, self.identity, self.client_name))
        self.status(client, issue, "In progress", expected="Todo")
        self.save(client, loaded, current.with_(claim=True, status="In progress"))
        return branch, issue

    def branch_base(self):
        """The repository's node ID, and its default branch's head commit and tree."""
        owner, name = self.repo.split("/")
        base = self.reader.graphql(BASE, {"owner": owner, "name": name}, self.repo).get("repository") or {}
        target = (base.get("defaultBranchRef") or {}).get("target") or {}
        oid, tree = target.get("oid", ""), (target.get("tree") or {}).get("oid", "")
        if (base.get("nameWithOwner", "").casefold() != self.repo.casefold()
                or not all(re.fullmatch(r"[a-f0-9]{40}", value) for value in (oid, tree))):
            raise Refusal("the default branch could not be resolved")
        return base["id"], oid, tree

    def require_parent(self, relations):
        link = (relations or {}).get("parent")
        if not link:
            return None
        parent = apply.ref_number(link.get("ref"), self.repo)
        if not link.get("readable") or not parent or link.get("state") != "OPEN":
            raise Refusal("the parent needs to be open and readable in this repository")
        adapter = self.adapter()
        issue = self.work_snapshot(parent)["issue"]
        summary = evidence.summary_data(self.snapshot_summary(issue).get("body") or "") or {}
        scheduling = summary.get("scheduling") or {}
        if (self.snapshot_author(issue) == "outsider" or issue.get("state") != "OPEN"
                or scheduling.get("revision") != text.revision(issue.get("title"), issue.get("body"))
                or adapter.canonical(issue.get("status")) not in rules.SCHEDULED
                or not (scheduling.get("by") == "directive" or scheduling.get("attributed") is True)):
            raise Refusal("the parent needs trusted scheduling for its current revision")
        return parent

    @staticmethod
    def attributed_schedule(event):
        return bool(event and event.get("from") in ("Backlog", None) and event.get("to") == "Todo"
                    and (event.get("actor") == rules.OWNER or event.get("via_assignment")))

    def linked_names(self, number):
        development = self.read("issue-development", number)
        if development["truncated"]:
            raise Refusal("GitHub did not return every linked branch")
        return [entry["name"] for entry in development["linked_branches"]]

    def release_record(self, record, branches):
        record["released"] = sorted(set(record.get("released") or ()) | set(branches))
        record.pop("claim", None)

    def release(self, number):
        loaded = self.open_work(number)
        bundle, issue, _, built, record = loaded
        self.owns_claim(loaded)
        # An interrupted release already moved the issue to Todo: finish it without resending that write.
        interrupted = self.writer_moved(loaded, "Todo", facts.summary_since(bundle.get("summary")))
        self.require_settled_claim(loaded, interrupted=interrupted)
        before = built.facts.with_(status=record["status_seen"]) if interrupted else built.facts
        require(rules.transition(before, rules.Event("release")))
        if built.facts.pr != "none":
            raise Refusal("close the linked PR before releasing; an open linked PR is an active claim")
        client = self.client_for(number)
        branch = facts.claim_of(record)["branch"]
        self.reserve_claim_transition(loaded, resume=interrupted)
        if not interrupted:
            # Todo with the branch still linked remains in-progress until the release is recorded.
            self.status(client, issue, "Todo", expected=built.facts.status)
        self.release_record(record, [branch])
        self.history(record, "%s: released by %s (%s)" % (self.today, self.identity, self.client_name))
        self.save(client, loaded, built.facts.with_(status="Todo", claim=False))

    def save_review(self, client, loaded, current, *, pending=None, pre_write=None):
        """Record review evidence and apply the same assignment policy as reconciliation."""
        _, issue, _, _, record = loaded
        number = issue["number"]
        assigned = self.owner_assigned(number)
        if assigned and pending:
            self.recover_assignment(loaded, pending)
        self.confirm_claim(loaded, status="In review")
        if pre_write:
            pre_write()
        final = current.with_(status="In review", review_evidence=True, pa_assigned=assigned,
                              pa_assigned_by_writer=bool(record.get("pa_assigned_by_writer")))
        for write in assignment.plan(final, derive.derive(final)):
            if write.kind != "summary":
                require_write(self.write(client, number, issue, write, record))
        self.save(client, loaded, final.with_(pa_assigned=self.owner_assigned(number),
                                             pa_assigned_by_writer=bool(record.get("pa_assigned_by_writer"))),
                  confirm_summary=True, pre_save=pre_write)

    def request_review(self, number, artifact=None):
        loaded = self.open_work(number)
        bundle, issue, _, built, record = loaded
        self.owns_claim(loaded)
        current = built.facts
        if current.deliverable not in ("design", "implementation"):
            raise Refusal("request-review needs a design or implementation deliverable; use complete for verification")
        if artifact and (current.deliverable != "design"
                         or not artifacts.design_comment(artifact, self.repo, bundle, self.identity)):
            raise Refusal("a design artifact must be a comment by the claimant on this issue")
        if not (artifact or current.pr == "ready"):
            raise Refusal("no ready, trusted pull request linked to this issue's default branch")
        client = self.client_for(number)
        review = record.get("review") or {}
        if review.get("pending"):
            if (review.get("by") not in self.identities_of_client or review.get("artifact") != artifact
                    or review.get("pr") != built.context["pr"] or current.status not in ("In progress", "In review")):
                raise Refusal("finish the recorded review request before changing it")
            rework = facts.newest_status_change(loaded[2]["timeline"])
            returned = (current.status == "In progress" and rework and rework.get("previousStatus") == "In review"
                        and facts.login_of(rework.get("actor")) == self.owner.casefold()
                        and (rework.get("createdAt") or "") > review.get("after", ""))
            if current.status == "In progress" and not returned:
                raise Refusal("review is pending and In progress may be PA's rework decision; ask PA before retrying")
            self.reserve_claim_transition(loaded)
            if returned:
                review.pop("pending")
                self.advance_claim_transition(record)
                self.save(client, loaded, current, confirm_summary=True)
                raise Refusal("PA returned this review to In progress")
        else:
            self.require_settled_claim(loaded)
            require(rules.transition(current, rules.Event("request_review", evidence=True)))
            self.reserve_claim_transition(loaded)
            if artifact:
                record["design_artifact"] = artifact
            review = {"by": self.identity, "at": self.now(), "artifact": artifact,
                      "pr": built.context["pr"], "pending": True, "after": self.timeline_checkpoint(loaded)}
            record["review"] = review
            self.save(client, loaded, current, confirm_summary=True)
        self.status(client, issue, "In review", expected=current.status)
        review.pop("pending")
        self.advance_claim_transition(record)
        self.save_review(client, loaded, current, pending=review)

    def step_type(self, defect):
        preferred, category = ("Bug", "defect") if defect else ("Task", "work")
        mapped = [name for name, kind in self.configuration["types"].items() if kind == category]
        if preferred in mapped:
            return preferred
        if len(mapped) == 1:
            return mapped[0]
        raise Refusal("configure an unambiguous %s issue type before creating steps" % category)

    def step_from_plan(self, parent, index, spec):
        """The stable marker lets retries find a step even if linking failed after creation."""
        if (not isinstance(spec, dict) or spec.get("deliverable") not in ("design", "implementation", "operation",
                                                                        "verification")
                or not all(isinstance(spec.get(key), str) and spec[key].strip() for key in ("title", "scope"))
                or not isinstance(spec.get("acceptance_criteria"), list)
                or not all(isinstance(item, str) and item.strip() for item in spec["acceptance_criteria"])):
            raise Refusal("the recorded split contains an invalid step")
        marker = STEP_PREFIX + "%d:%s -->" % (parent, index)
        title = " ".join(sanitize(spec["title"]).split())[:120]
        criteria = "\n".join("- [ ] " + sanitize(" ".join(item.split())) for item in spec["acceptance_criteria"])
        # Treat generated prose as text, so an embedded heading cannot change the deliverable.
        scope = re.sub(r"^#", r"\\#", sanitize(" ".join(spec["scope"].split())))
        body = ("## Scope\n%s\n\n## Acceptance criteria\n%s\n\n## Deliverable\n%s\n\n"
                "## Duplicate candidates\nnone: recorded work for #%d\n"
                % (scope, criteria, spec["deliverable"], parent))
        if "failure_evidence" in spec:
            body += "\n## Failure evidence\n%s\n\n## Regression test\n\n" % "\n".join(spec["failure_evidence"])
        return marker, title, "%s\n\n%s" % (marker, body), self.step_type("failure_evidence" in spec)

    def find_steps(self, source, markers, group, record, candidates):
        """`(found, finished, others)`: the generated steps of `source` already on GitHub, linked or not (#318).

        `markers` maps each expected step marker to its id; `found` maps a marker to its issue, shaped as the
        REST issue read shapes it. A step is looked for where a durable record names it, in this order:

        1. the `candidates` (`step_candidates`), read once per `create_steps`: their numbers are fixed for the
           run, and a create by a concurrent run is a new number, which step 2 finds;
        2. the issue list newest first, back to the oldest *unsettled* reservation of `group`
           (`unsettled_since`), whenever one exists: any create a run made without recording it happened after
           that reservation's intent commit, including a create whose response was lost. It is read even when
           every marker has a candidate, so a second issue with one marker still refuses. A cut scan then
           refuses only for a marker still missing, and settles nothing.

        A candidate counts only with a machine author and the marker as its first line; `create_steps` then
        checks its title, scope and native type. `finished` maps each reservation of the group whose holder could
        no longer write when the scan began (`finished`) to its commit: the scan covered all it created, so
        `create_steps` settles them. One still running then may create a step after the scan: it stays open.
        `others` maps the id of each step of this source outside `markers` (another plan's) to its number:
        `create_steps` records them, since a settled reservation no longer bounds a scan that would find them.
        Refuses on two issues with one marker, and when the scan cannot reach back far enough within
        `STEP_SCAN_PAGES`.
        """
        found, seen = {}, set()  # an issue can be both a candidate and a scanned item
        prefix = STEP_PREFIX + "%d:" % source

        def consider(item):
            marker = (item.get("body") or "").partition("\n")[0]
            if (item["number"] in seen or not marker.startswith(prefix) or not marker.endswith(" -->")
                    or not evidence.is_issue(item) or (item.get("user") or {}).get("id") not in self.machine_ids):
                return
            seen.add(item["number"])
            # Every marker of the source is checked, in the plan or not: a dropped duplicate would stay
            # hidden once its reservation settles.
            if marker in found or marker in outside:
                raise Refusal("two issues already exist for a recorded step; ask PA to resolve the duplicate")
            if marker not in markers:  # a step of another plan of this source: recorded, never reused here
                outside.add(marker)
                others[marker[len(prefix):-len(" -->")]] = item["number"]
                return
            found[marker] = item

        others, outside = {}, set()
        for item in candidates:
            consider(item)
        reservations = self.step_reservations(source, group)
        finished = {name: target.get("oid") for name, target in reservations.items()
                    if self.finished(name, reservations)}  # judged before the scan, never after it
        since = self.unsettled_since(reservations, record)
        if since is not None:
            items, complete = evidence.read_pages(
                self.reader, "issues", self.repo, limit=STEP_SCAN_PAGES,
                enough=lambda page: any((item.get("created_at") or "") < since for item in page))
            for item in items:
                consider(item)
            if not complete:
                if markers.keys() - found.keys():
                    raise Refusal("could not check for previously created steps within the two-page limit; ask PA")
                # Every step is proven by the record or a link; only a stale duplicate can hide past the scan.
                # It is not settled, so a later lookup still looks for one.
                finished = {}
        return found, finished, others

    def step_candidates(self, markers, record, linked):
        """The issues that may hold `markers`' steps, in the REST issue's shape, read `STEP_CANDIDATES` at a time.

        They are the numbers `record["generated"]["steps"]` names (a finished run's steps) and the `linked`
        numbers (the parent's sub-issues, or the source's own links: steps from before that record existed).
        """
        recorded = (record.get("generated") or {}).get("steps") or {}
        numbers = sorted({recorded[key] for key in markers.values() if isinstance(recorded.get(key), int)}
                         | set(linked))
        owner, repo = self.repo.split("/")
        found = []
        for start in range(0, len(numbers), STEP_CANDIDATES):
            chunk = numbers[start:start + STEP_CANDIDATES]
            query = repo_query("", " ".join("c%d:issue(number:%d) { %s }" % (n, n, STEP_CANDIDATE) for n in chunk))
            # A deleted or transferred step reads as NOT_FOUND beside the others: it is no candidate.
            repository = self.reader.graphql(query, {"owner": owner, "name": repo}, self.repo,
                                             partial_ok=True).get("repository") or {}
            for number in chunk:
                node = repository.get("c%d" % number)
                if isinstance(node, dict) and node.get("number") == number:
                    author = node.get("author") or {}
                    found.append({"number": number, "id": node.get("databaseId"), "node_id": node.get("id"),
                                  "title": node.get("title"), "body": node.get("body"),
                                  "state": (node.get("state") or "").lower(), "created_at": node.get("createdAt"),
                                  "type": node.get("issueType"),
                                  "user": {"id": author.get("databaseId"), "login": author.get("login")}})
        return found

    def step_reservations(self, source, group):
        """{name: {"oid", "message", "committedDate"}} of every reservation of `group` on `source`, any revision."""
        owner, repo = self.repo.split("/")
        prefix = RESERVATION % (source, group + "-")
        # `fix-a` must not match key `a-b`'s `fix-a-b-…`: the revision is 16 hex digits (`create_steps`).
        pattern = re.compile(re.escape(prefix) + r"[0-9a-f]{16}(-recovery-[1-9])?(-stopped)?")
        found, cursor = {}, None
        for _ in range(STEP_REF_PAGES):
            refs = (self.reader.graphql(STEP_RESERVATIONS, {"owner": owner, "name": repo, "query": prefix,
                                                            "after": cursor}, self.repo)
                    .get("repository") or {}).get("refs") or {}
            found.update({node["name"]: dict(node.get("target") or {}) for node in refs.get("nodes") or ()
                          if pattern.fullmatch(node.get("name") or "")})
            page = refs.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                return found
            cursor = page.get("endCursor")
        raise Refusal("GitHub did not return every reservation of %s; ask PA to inspect them" % prefix)

    def unsettled_since(self, reservations, record):
        """The stamp the step scan must reach back to, or None when no reservation can hide a step (#318).

        A reservation can hide one when a run may have created a step under it without recording it: the
        summary's `generated.settled` does not record it at its current commit (a ref made again under the same
        name is a new run), it has no `-stopped` marker at its own commit (that run sent no write), and it is not
        this run's own (which has created nothing yet).
        """
        settled = settled_of(record)
        own = {entry["commit"] for entry in self.held}
        stamps = []
        for name, target in reservations.items():
            if (name.endswith("-stopped") or settled.get(name) == target.get("oid") or target.get("oid") in own
                    or (reservations.get(name + "-stopped") or {}).get("oid") == target.get("oid")):
                continue
            started = facts.moment(target.get("committedDate"))
            if started is None:
                raise Refusal("%s has no readable start; ask PA to inspect it" % name)
            stamps.append(started - CREATE_SKEW)
        return timestamp(min(stamps)) if stamps else None

    def finished(self, name, reservations):
        """Whether the run that holds `name` can no longer write: it left its stop marker, or its lease passed."""
        target = reservations[name]
        if name.endswith("-stopped") or (reservations.get(name + "-stopped") or {}).get("oid") == target.get("oid"):
            return not name.endswith("-stopped")
        started = facts.moment(target.get("committedDate"))
        return started is not None and self.clock() >= started.replace(tzinfo=timezone.utc) + LEASE

    def link_step(self, parent, issue, created_here=False, pre_write=None):
        number = issue["number"]
        ref = "%s#%d" % (self.repo.casefold(), parent)
        relation = {} if created_here else self.relationships(number)
        linked = (relation.get("parent") or {}).get("ref")
        if linked and linked.casefold() == ref:
            return relation
        if linked:
            raise Refusal("#%d already belongs to %s" % (number, linked))
        if pre_write:
            pre_write()
        self.client_for(parent).add_step(parent, issue["id"])
        relation = None

        def linked():
            nonlocal relation
            relation = self.relationships(number)
            return (((relation or {}).get("parent") or {}).get("ref") or "").casefold() == ref

        if not self.reads_back(linked):
            raise Refusal("the sub-issue link for #%d did not read back" % number)
        return relation

    def edge(self, subject, other, kind, outgoing=None, pre_write=None):
        number, target = subject["number"], other["number"]
        reverse = "blocking" if kind == "blocked_by" else kind
        ref, reciprocal = "%s#%d" % (self.repo, target), "%s#%d" % (self.repo, number)
        def linked(relations, edge, expected):
            if not relations or links.hidden(relations, edge):
                raise Refusal("the relationship could not be verified")
            return expected.casefold() in links.refs(relations, edge)
        if outgoing is None:
            outgoing = self.relationships(number)
        if not linked(outgoing, kind, ref):
            if kind == "blocked_by":
                # A node with no reverse edges cannot be reached from the proposed blocker.
                if (not outgoing or links.hidden(outgoing, "blocking") or outgoing.get("blocking")):
                    end = {"relationships": self.relationships(target)}
                    chain = self.chain(end)
                    if any(item is None or reciprocal in links.open_refs(item, "blocked_by") for item in
                           [end["relationships"], *chain]):
                        raise Refusal("the new dependency could form a cycle")
            if pre_write:
                pre_write()
            call = getattr(self.client_for(number), "add_" + kind)
            call((self.repo, number), (self.repo, target, other["id"]))
        if not (self.reads_back(lambda: linked(self.relationships(number), kind, ref))
                and self.reads_back(lambda: linked(self.relationships(target), reverse, reciprocal))):
            raise Refusal("the relationship between #%d and #%d did not read back" % (number, target))

    def reserve_operation(self, number, operation, resume=False):
        """`contend` for the reservation, keeping its own writes out of `writes_sent`."""
        held, sent = len(self.held), self.writes_sent()
        try:
            return self.contend(number, operation, resume)
        finally:
            self.reservation_writes += self.writes_sent() - sent
            for entry in self.held[held:]:
                entry["writes"] = self.writes_sent()

    def contend(self, number, operation, resume):
        """Win `operation`'s reservation for #number, or adopt it from a run of this identity that stopped (#317).

        The ref points at an intent commit naming the run (`create_reservation_commit`); GitHub's unique ref
        creation elects one winner, also among runs that contend to adopt (`-recovery-<n>`). Returns whether
        this run adopted a stopped holder's reservation, so the caller resumes from what the issue records.
        `resume`: the reservation must already exist. Refuses while the holder may be running and whenever the
        chain does not prove a stopped run of this identity.
        """
        base = RESERVATION % (number, operation)
        repository, oid, tree = self.branch_base()
        chain = self.reservation_chain(base) if resume else {}
        if resume and base not in chain:
            raise Refusal("no reservation records this interrupted transition; ask PA to inspect #%d's status "
                          "history" % number)
        client, commit = self.client_for(number), None
        # The nonce keeps two runs' commits apart: git names a commit by its content, and two runs in the same
        # second would otherwise build the same commit and each read the winner's ref as its own.
        intent = {INTENT: 1, "issue": number, "operation": operation, "identity": self.identity,
                  "client": self.client_name, "nonce": secrets.token_hex(8)}
        for depth in range(RECOVERIES + 1):
            name = base if not depth else "%s-recovery-%d" % (base, depth)
            if name not in chain:
                # Written only when a name is free to try, and reused by every later depth.
                commit = commit or client.create_reservation_commit(number, tree, oid, json.dumps(intent, sort_keys=True))
                try:
                    client.reserve_operation(number, repository, commit, "refs/heads/" + name)
                    return self.hold(number, name, commit, repository, depth)
                except Refusal as exc:
                    chain = self.reservation_chain(base)
                    if name not in chain:
                        raise Refusal("could not reserve %s; retry (%s)" % (name, exc)) from None
            if commit and chain[name]["oid"] == commit:  # this run's own creation, whose response was lost
                return self.hold(number, name, commit, repository, depth)
            self.require_stopped(name, chain)
        raise Refusal("every recovery of %s stopped; ask PA to inspect #%d and its reservation refs" % (base, number))

    def reservation_chain(self, base):
        """{name: {"oid", "message", "committedDate"}} for the reservation `base` and its recovery chain."""
        owner, repo = self.repo.split("/")
        refs = (self.reader.graphql(RESERVATION_CHAIN, {"owner": owner, "name": repo, "query": base},
                                    self.repo).get("repository") or {}).get("refs") or {}
        if (refs.get("pageInfo") or {}).get("hasNextPage"):
            raise Refusal("GitHub did not return every ref of %s; ask PA to inspect them" % base)
        pattern = re.compile(re.escape(base) + r"(-recovery-[1-9])?(-stopped)?")
        return {node["name"]: dict(node.get("target") or {}) for node in refs.get("nodes") or ()
                if pattern.fullmatch(node.get("name") or "")}

    def require_stopped(self, name, chain):
        """Refuse unless the holder of `name` is a run of this identity that is known to have stopped.

        Stopped means a `-stopped` marker (it sent no write after its win), or a lease that has passed: by then
        any write it sent has landed or failed, so the adopter's fresh reads settle what happened.
        """
        holder = chain[name]
        try:
            intent = json.loads(holder.get("message") or "")
        except ValueError:
            intent = None
        if not isinstance(intent, dict) or intent.get(INTENT) != 1:
            raise Refusal("%s does not record its run; ask PA to confirm that run stopped, then delete the ref" % name)
        identity = str(intent.get("identity") or "").casefold()
        if not self.is_mine(intent):
            raise Refusal("%s is held by %s; wait for it, or ask PA" % (name, identity or "an unnamed run"))
        # A marker counts only at the holder's own commit: a leftover one, beside a ref made again, proves nothing.
        if (chain.get(name + "-stopped") or {}).get("oid") == holder.get("oid"):
            return
        started = facts.moment(holder.get("committedDate"))
        if started is None:
            raise Refusal("%s has no readable start; ask PA to inspect it" % name)
        until = started.replace(tzinfo=timezone.utc) + LEASE
        if self.clock() < until:
            raise Refusal("%s is an active transition by %s (%s) since %s; retry after %s"
                          % (name, identity, intent.get("client"), holder["committedDate"], timestamp(until)))

    def hold(self, number, name, commit, repository, depth):
        # `reserve_operation` records the writes at the win once its own writes are set apart.
        self.held.append({"number": number, "ref": name, "commit": commit, "repository": repository, "writes": None})
        return depth > 0

    def stop_reservations(self):
        """Mark each reservation this run won and wrote nothing after as stopped, so a retry adopts it at once.

        Best effort: a marker that cannot be written leaves the lease to end the hold. Returns the marked refs.
        """
        marked, sent = [], self.writes_sent()
        for entry in self.held:
            if sent != entry["writes"]:
                continue
            try:
                self.client_for(entry["number"]).reserve_operation(entry["number"], entry["repository"],
                                                                   entry["commit"], "refs/heads/%s-stopped" % entry["ref"])
            except Refusal:
                continue
            marked.append(entry["ref"])
        return marked

    def create_steps(self, source, source_issue, parent, specs, identifiers, scheduling, record, linked=(),
                     verification=None, check_scheduling=None):
        """Create or reuse the steps of `specs`, link, order and schedule them; return their numbers.

        `record` is the source's summary record: the caller's next save stores `generated` in it, the steps by id
        and the reservations their lookup covered, so a later lookup needs no scan for them (#318). `linked` are
        the numbers already linked to the source or its parent, which may hold steps made before that record.
        """
        planned = [self.step_from_plan(source, key, spec) for key, spec in zip(identifiers, specs)]
        markers = {entry[0]: str(key) for entry, key in zip(planned, identifiers)}
        group = "split" if not verification else identifiers[0]
        candidates = self.step_candidates(markers, record, linked)
        existing, finished, others = self.find_steps(source, markers, group, record, candidates)
        if markers.keys() - existing.keys():
            if check_scheduling:
                check_scheduling()
            # Recheck after reservation: another revision's split could have created
            # one of the same stable step markers while this run was finding steps.
            revision = text.revision(source_issue["title"], source_issue.get("body") or "")[:16]
            # A stopped holder is adopted: the lookup after the reservation finds what it created, back to that
            # holder's reservation, or refuses. A refusal there sent no write, so the stop marks it stopped (#317).
            self.reserve_operation(source, "%s-%s" % (group, revision))
            existing, finished, others = self.find_steps(source, markers, group, record, candidates)
        if check_scheduling:
            check_scheduling()
        steps = []
        for (marker, title, body, type_name), spec in zip(planned, specs):
            if steps and check_scheduling:
                check_scheduling()
            issue = existing.get(marker)
            created_here = issue is None
            if issue is not None and not self.matches_step(issue, title, body, type_name):
                raise Refusal("the existing step #%d differs from the recorded split; ask PA" % issue["number"])
            if issue is None:
                created = self.client_for(source).create_step(source, title, body, type_name)
                issue = self.live_issue(created["number"])
                if (issue.get("title") != title or issue.get("body") != body
                        or (issue.get("type") or {}).get("name") != type_name):
                    raise Refusal("the new step did not read back with its recorded title, scope and type")
            # A create or a relink preflight can outlast the initial parent check.
            relation = None
            if parent:
                relation = self.link_step(parent, issue, created_here=created_here,
                                          pre_write=check_scheduling)
            elif verification:
                outgoing = check_scheduling() if check_scheduling else None
                self.edge(verification, issue, "relates_to", outgoing=outgoing)
            if steps:
                # Linking the parent just read the step's relationships. The dependency still reads back both ends.
                self.edge(issue, steps[-1], "blocked_by", outgoing=relation, pre_write=check_scheduling)
            if verification:
                self.edge(verification, issue, "blocked_by", pre_write=check_scheduling)
            if created_here:
                previous = steps[-1] if steps else None
                self.schedule_created_step(issue, parent, scheduling, spec, previous, check_scheduling, verification)
            else:
                self.schedule_step(issue["number"], parent, scheduling, generated=True, check_scheduling=check_scheduling)
            steps.append(issue)
        generated = dict(record.get("generated") or {})
        # What this lookup found now wins over an older record of the same step: that issue may be gone.
        generated["steps"] = dict(generated.get("steps") or {}, **others)
        generated["steps"].update({markers[entry[0]]: issue["number"] for entry, issue in zip(planned, steps)})
        # Settled: this run's own reservations and those whose run is known to have finished, all of which the
        # lookup covered. A holder that may still be running could create a step after the scan: it stays open.
        own = {entry["ref"]: entry["commit"] for entry in self.held if entry["number"] == source
               and entry["ref"].startswith(RESERVATION % (source, group + "-"))}
        settled = settled_of(record)
        settled.update(finished)
        settled.update(own)
        generated["settled"] = settled
        record["generated"] = generated
        return [issue["number"] for issue in steps]

    @staticmethod
    def matches_step(issue, title, body, type_name):
        found = issue.get("body") or ""
        normalize = text.normalize_text
        fields = (*text.CONTRACT_SECTIONS, "Failure evidence")
        recorded, intended = text.sections(found, names=fields), text.sections(body, names=fields)
        return (
            normalize(issue.get("title")) == normalize(title)
            and normalize(found) == normalize(body)
            and recorded.keys() == intended.keys()
            and all(normalize(value) == normalize(intended[key]) for key, value in recorded.items())
            and (issue.get("type") or {}).get("name") == type_name
        )

    def schedule_created_step(self, issue, parent, scheduling, spec, previous, check_scheduling, verification):
        """The newly created step's read-back already proves its author, scope and native type.

        Build its initial summary from those values and the read-back of the dependency
        just linked. The next command on the step uses the ordinary full evidence read.
        """
        number = issue["number"]
        user = issue.get("user") or {}
        if user.get("id") not in self.machine_ids or issue.get("state") != "open":
            raise Refusal("the newly created step no longer has its expected author or state")
        if check_scheduling and not verification:
            snapshot = check_scheduling(step=number)
            current_summary = self.snapshot_summary(snapshot)
            observed_status = self.adapter().canonical(snapshot.get("status"))
            trust = evidence.Trust(self.owner_id, self.machine_ids)
            author = evidence.person(evidence.graph_account(snapshot.get("author")), trust, evidence.editor_of(snapshot))
            if (snapshot.get("state") != "OPEN" or author["provenance"] == "outsider"
                    or text.revision(snapshot.get("title"), snapshot.get("body")) != text.revision(issue["title"], issue["body"])):
                raise Refusal("the new step changed before it could be scheduled")
            if not current_summary and observed_status not in (None, "Backlog", "Todo"):
                raise Refusal("the new step is no longer awaiting scheduling")
        else:
            current_summary = self.latest_summary(number)
            if check_scheduling:
                check_scheduling()
            observed_status = apply.UNREAD_STATUS
        if current_summary:
            self.schedule_step(number, parent, scheduling, generated=True, check_scheduling=check_scheduling)
            return
        revision = text.revision(issue["title"], issue["body"])
        record = {"revision": revision, "deliverable": spec["deliverable"], "scope": spec["scope"],
                  "acceptance_criteria": spec["acceptance_criteria"],
                  "scheduling": dict(scheduling, revision=revision, parent=parent)}
        if scheduling.get("by") == "directive":
            record["directive"] = {"parent": parent, "by": scheduling["by"]}
        bundle = {"issue": {"number": number, "type": (issue.get("type") or {}).get("name"),
                            "labels": [label["name"] for label in issue.get("labels") or []]},
                  "revision": revision}
        blockers = [previous["number"]] if previous and previous["state"] == "open" else []
        current = derive.Facts(status="Todo", triaged=True, blocked_by_open=bool(blockers),
                               deliverable=spec["deliverable"], scheduled_recorded=True)
        built = facts.Built(current, {"blockers": blockers, "done": 0, "total": 0}, None, None)
        client = self.client_for(number)
        require_write(self.set_status(client, number, issue, "Todo", verify_wait=True, observed=observed_status))
        self.save(client, (bundle, issue, None, built, record), current)

    def schedule_step(self, number, parent, scheduling, generated=False, check_scheduling=None):
        loaded = self.open_work(number)
        bundle, issue, _, built, record = loaded
        current = built.facts
        if current.closed:
            return
        inherited = (record.get("scheduling") or {}).get("parent") == parent
        if current.scheduled_recorded and inherited and (derive.has_claim(current) or current.status == "Todo"):
            return  # an existing scheduled step does not need another status or summary write
        if derive.has_claim(current):
            raise Refusal("step #%d has an active claim. %s" % (number, TAKE_CHOICES))
        if current.status not in (None, "Backlog", "Todo"):
            raise Refusal("step #%d cannot move from %s to Todo" % (number, current.status))
        if not (current.triaged or generated):
            raise Refusal("step #%d has no triage summary for its current revision" % number)
        self.unchanged(bundle, closed=False)
        client = self.client_for(number)
        record["revision"] = bundle["revision"]
        record["scheduling"] = dict(scheduling, revision=bundle["revision"], parent=parent)
        if scheduling.get("by") == "directive":
            record["directive"] = {"parent": parent, "by": scheduling["by"]}
        if (record.get("request") or {}).get("reason") in ("parent-unscheduled", "parent-closed"):
            record.pop("request", None)
            if current.pa_assigned_by_writer:
                if check_scheduling:
                    check_scheduling()
                require_write(self.write(client, number, issue, rules.Write("unassign_pa"), record))
                current = current.with_(pa_assigned=False, pa_assigned_by_writer=False)
            current = current.with_(request="none", request_reason=None)
        record["deliverable"] = current.deliverable
        require_write(self.set_status(client, number, issue, "Todo", verify_wait=True, expected=current.status,
                                      pre_write=check_scheduling))
        self.save(client, loaded, current.with_(status="Todo", triaged=True, scheduled_recorded=True))

    def split(self, number, loaded=None):
        loaded = loaded or self.open_work(number)
        bundle, issue, _, built, record = loaded
        current = built.facts
        require(rules.transition(current, rules.Event("split")))
        scheduled = record.get("scheduling") or {}
        if not current.scheduled_recorded:
            raise Refusal("split needs recorded owner scheduling for this revision")
        if scheduled.get("by") != "directive" and scheduled.get("attributed") is not True:
            if not self.attributed_schedule(built.schedule_event):
                raise Refusal("split needs recorded owner scheduling for this revision")
            record["scheduling"] = dict(scheduled, attributed=True)
        def check_scheduling(step=None):
            return self.check_work_snapshot(bundle, rules.SCHEDULED, "the parent is no longer scheduled", step=step)

        specs = record.get("split") or []
        if not isinstance(specs, list) or len(specs) > 8:
            raise Refusal("the recorded split is invalid")
        previous = apply.steps_of(bundle, self.repo)
        made = self.create_steps(number, issue, number, specs, range(1, len(specs) + 1), record["scheduling"],
                                 record, linked=previous, check_scheduling=check_scheduling) if specs else []
        for step in previous:
            if step not in made and self.live_status(step) == "Backlog":
                self.schedule_step(step, number, record["scheduling"], check_scheduling=check_scheduling)
        all_steps = made + [n for n in previous if n not in made]
        if not all_steps:
            raise Refusal("the parent has no recorded split or existing steps")
        read_back = self.relationships(number)
        if not read_back or links.hidden(read_back, "sub_issues"):
            raise Refusal("the resulting split is incomplete")
        self.save(self.client_for(number), loaded,
                  current.with_(sub_issues_open=bool(links.open_refs(read_back, "sub_issues"))), pre_save=check_scheduling)
        return all_steps

    def work_snapshot(self, number, step=None):
        owner, repo = self.repo.split("/")
        variables = {"owner": owner, "name": repo, "number": number}
        if step is not None:
            variables["step"] = step
        result = self.reader.graphql(SPLIT_STEP_SNAPSHOT if step is not None else SPLIT_SNAPSHOT, variables, self.repo)
        repository = result.get("repository") or {}
        if repository.get("nameWithOwner", "").casefold() != self.repo.casefold() or not repository.get("issue"):
            raise Refusal("the issue is no longer readable in this repository")
        return repository

    def check_work_snapshot(self, bundle, allowed_statuses, wrong_status, step=None):
        """Read the current revision, status and trusted summary together before another write."""
        adapter = self.adapter()
        repository = self.work_snapshot(bundle["issue"]["number"], step=step)
        issue = repository["issue"]
        if issue.get("state") != "OPEN":
            raise Refusal("the issue is no longer open and readable")
        if adapter.canonical(issue.get("status")) not in allowed_statuses:
            raise Refusal(wrong_status)
        if text.revision(issue.get("title"), issue.get("body")) != bundle["revision"]:
            raise Refusal("the issue changed after its revision was read")
        if self.snapshot_author(issue) == "outsider":
            raise Refusal("the issue no longer has trusted authorship")
        if facts.mapping_of((issue.get("issueType") or {}).get("name"), self.configuration) != "managed":
            raise Refusal("the issue no longer has a managed type")
        live = self.snapshot_summary(issue)
        if not self.same_summary(bundle, live):
            raise Refusal("the trusted scheduling summary changed or is no longer visible")
        if step is not None:
            return repository.get("step") or {}

    def snapshot_author(self, issue):
        trust = evidence.Trust(self.owner_id, self.machine_ids)
        return evidence.person(evidence.graph_account(issue.get("author")), trust, evidence.editor_of(issue))["provenance"]

    def snapshot_summary(self, issue):
        comments = issue.get("comments") or {}
        trust = evidence.Trust(self.owner_id, self.machine_ids)
        live = evidence.select_machine_summary(comments.get("nodes") or [], trust)
        if not live and (comments.get("pageInfo") or {}).get("hasPreviousPage"):
            raise Refusal("the trusted scheduling summary is no longer visible")
        return live

    def take(self, number, no_split=False, reset=False, reopen=False):
        """Apply a directive that PA approved at the client's `ask` prompt (D6), and return the brief.

        The command cannot see that approval: the policy's `triage_take_or_migrate` row and the guard are what
        keep an unapproved form from running. `reopen` is part of the approved command, so a closed issue stays
        closed until PA has said yes to that.
        """
        loaded = self.open_work(number)
        bundle, issue, _, built, record = loaded
        current = built.facts
        if current.closed and not reopen:
            raise Refusal("the issue is closed; ask PA in the chat whether to reopen it, then run "
                          "`take %d --reopen`" % number)
        if record.get("scope_pending"):
            raise Refusal("scope is pending; resolve it with PA before taking this issue")
        if not current.triaged:
            raise Refusal("triage this revision first; ask PA about any unresolved scope in chat")
        if current.blocked_by_open or (not current.closed and derive.has_claim(current) and not reset):
            raise Refusal("an open blocker or active claim remains. " + TAKE_CHOICES)
        if reset and (current.closed or not current.claim or current.pr != "none"):
            raise Refusal("reset needs an open issue with a linked branch claim and no open trusted PR")
        self.require_parent(bundle.get("relationships"))
        if current.request == "open" or current.deliverable == "operation":
            raise Refusal("the issue needs PA's move before it can be taken")
        steps = apply.steps_of(bundle, self.repo)
        for step in steps:
            if self.live_issue(step)["state"] == "open" and derive.has_claim(self.open_work(step)[3].facts):
                raise Refusal("step #%d already has an active claim. %s" % (step, TAKE_CHOICES))
        has_split = bool(record.get("split") or steps)
        if no_split and steps:
            raise Refusal("existing steps must be completed through their own issues")
        require(rules.transition(current, rules.Event("take", prompted=True, author_trusted=True,
                                                       has_steps=bool(steps), split_uncreated=has_split)))
        fresh = bundle
        if steps or current.closed or reset or (bundle.get("relationships") or {}).get("parent"):
            loaded = self.open_work(number)
            fresh, issue, _, built, record = loaded
            if (fresh["revision"] != bundle["revision"] or built.facts != current
                    or apply.steps_of(fresh, self.repo) != steps or fresh.get("summary") != bundle.get("summary")):
                raise Refusal("the issue changed during preflight; read it again before taking it")
        else:
            relationships = self.relationships(number)
            development = self.read("issue-development", number)
            linked = {branch["name"] for branch in development["linked_branches"]}
            pulls = facts.read_pulls(self.reader, self.repo, development)
            if (not relationships or relationships.get("parent") or relationships.get("sub_issues")
                    or links.hidden(relationships, "blocked_by") or links.hidden(relationships, "sub_issues")
                    or links.open_refs(relationships, "blocked_by") or development["truncated"]
                    or linked - set(record.get("released") or ()) or facts.trusted_linked_pull({"pulls": pulls}, bundle, self.repo)):
                raise Refusal("the issue's relationships changed before taking it")
            self.check_work_snapshot(bundle, (current.status,), "the issue's status changed before taking it")
        client = self.client_for(number)
        if reset:
            self.reserve_claim_transition(loaded)
            self.release_record(record, self.linked_names(number))
        if current.closed:
            self.release_record(record, self.linked_names(number))
            require_write(self.write(client, number, issue, rules.Write("reopen"), record))
            record.pop("closed", None)
        record["directive"] = {"identity": self.identity, "client": self.client_name, "at": self.now()}
        record["scheduling"] = {"by": "directive", "revision": fresh["revision"], "at": record["directive"]["at"]}
        self.history(record, "%s: PA directed take" % self.today)
        if current.pa_assigned_by_writer:
            require_write(self.write(client, number, issue, rules.Write("unassign_pa"), record))
        self.status(client, issue, "Todo")
        final = current.with_(status="Todo", closed=False, claim=False, reopened=False, scheduled_recorded=True)
        self.save(client, loaded, final)
        candidate = number
        if has_split and not no_split:
            options = self.split(number, (fresh, issue, loaded[2], built._replace(facts=final), record))
            candidate = next((n for n in options if self.claimable_step(n)), None)
            if candidate is None:
                raise Refusal("there is no unblocked implementer step; check the step statuses with PA")
        branch, step = self.claim(candidate, directed=True, no_split=no_split)
        sections = text.sections(step.get("body") or "")
        return "\n".join([
            "#%d %s" % (candidate, " ".join(step["title"].split())),
            "Scope: %s" % " ".join(sections.get("Scope", "").split())[:650],
            "Acceptance criteria: %s" % " ".join(sections.get("Acceptance criteria", "").split())[:650],
            "Deliverable: %s" % " ".join(sections.get("Deliverable", "").split())[:120],
            "Branch: %s" % branch,
            "Claim: %s" % self.identity,
        ])

    def claimable_step(self, number):
        # Eligibility is checked again by claim, before the atomic mutation.
        more = self.relationships(number)
        return bool(more and more.get("state") == "OPEN"
                    and not links.hidden(more, "blocked_by") and not links.open_refs(more, "blocked_by"))

    @staticmethod
    def timeline_checkpoint(loaded):
        return max((event.get("createdAt") or "" for event in loaded[2]["timeline"]),
                   default=facts.summary_since(loaded[0].get("summary")))

    def recover_assignment(self, loaded, pending):
        """Recover a confirmed bot assignment without claiming an owner-made assignment."""
        bundle, issue, _, _, record = loaded
        owner = self.owner.casefold()
        since = pending.get("after", "")

        def owner_event(event):
            return (event.get("__typename") in ("AssignedEvent", "UnassignedEvent")
                    and facts.login_of(event.get("assignee")) == owner)

        timeline, complete = evidence.read_pages(
            self.reader, "issue-timeline", self.repo, number=issue["number"], by_cursor=True,
            limit=facts.TIMELINE_PAGES,
            enough=lambda items: any(owner_event(event) or (event.get("createdAt") or "") <= since for event in items),
        )
        if not complete:
            raise Refusal("assignment history is incomplete; leave the handoff pending")
        assigned = next((event for event in timeline if owner_event(event)), None)
        if assigned and assigned.get("__typename") == "AssignedEvent":
            actor = facts.login_of(assigned.get("actor"))
            if facts.checkpoint_assignment(assigned, pending):
                record["pa_assigned_by_writer"] = True
                return assigned
            machines = {login.casefold() for login in bundle["trust"]["machine_identities"]}
            if actor and actor not in machines:
                record.pop("pa_assigned_by_writer", None)
        return None

    def request_pa(self, number, question):
        loaded = self.open_work(number)
        bundle, issue, _, built, record = loaded
        question = sanitize(question or "").strip()
        if not question:
            raise Refusal("a question for PA is required")
        if (record.get("questions") or []) == [question] and apply.request_of(record).get("reason") == "question":
            require(rules.transition(built.facts, rules.Event("raise", reason="question")))
            if apply.request_of(record).get("after") and built.facts.pa_assigned:
                return
        pending = record.get("question_handoff")
        if pending:
            if pending["by"] not in self.identities_of_client:
                raise Refusal("the writer that reserved the question must resume it")
            if record.get("questions") != [question]:
                raise Refusal("finish the recorded question before asking a different one")
            self.reserve_claim_transition(loaded)
            marker = "<!-- harness-work-question:%s -->" % pending["key"]
            posted = next((comment for comment in bundle["comments"]
                           if comment["author"]["provenance"] == "machine"
                           and comment["author"]["login"].casefold() == pending["by"]
                           and (comment.get("body") or "").startswith(marker + "\n")), None)
            request = apply.request_of(record)
            after = request.get("after") if request.get("reason") == "question" else None
            if posted:
                after = posted["id"]
            if not after:
                raise Refusal("the reserved question has not read back; wait or ask PA to inspect it")
            record["request"] = {"reason": "question", "state": "open", "after": after}
        else:
            if derive.has_claim(built.facts):
                self.require_settled_claim(loaded)
            sidebar = self.sidebar(number, built.facts.closed)
            self.reserve_claim_transition(loaded)
            key = sha256(json.dumps([self.claim_epoch(loaded), record.get("claim_transition", 0), question]).encode())
            record["question_handoff"] = {"key": key.hexdigest()[:20], "by": self.identity,
                                          "after": self.timeline_checkpoint(loaded), "status": built.facts.status}
            if (record.get("questions") or []) != [question] or apply.request_of(record).get("reason") != "question":
                record["questions"] = [question]
                record.pop("request", None)
            self.save(self.client_for(number), loaded, built.facts, confirm_summary=True, sidebar=sidebar)
        self.handoff(loaded, "question")

    def handoff(self, loaded, reason):
        bundle, issue, _, built, record = loaded
        current = built.facts
        request = apply.request_of(record)
        if request.get("reason") != reason:
            record["request"] = {"reason": reason, "state": "open"}
            self.history(record, "%s: asked PA (%s)" % (self.today, reason))
        number = issue["number"]
        client = self.client_for(number)
        self.unchanged(bundle, closed=False)
        if (facts.claim_reopened(loaded[2]["timeline"], bundle.get("summary"), record)
                or facts.owner_reset(loaded[2]["timeline"], record, self.owner)):
            self.release_record(record, [branch["name"] for branch in (loaded[2]["development"] or {}).get("linked_branches", [])])
        if reason == "question":
            marker = "<!-- harness-work-question:%s -->" % record["question_handoff"]["key"]
            self.check_fence(bundle)
            require_write(self.ask(client, number, record, marker=marker))
        status = current.status
        if not self.owner_assigned(number):
            self.check_fence(bundle)
            require_write(self.write(client, number, issue, rules.Write("assign_pa"), record))
        elif reason == "question":
            pending = record["question_handoff"]
            assigned = self.recover_assignment(loaded, pending)
            move = facts.newest_status_change(loaded[2]["timeline"])
            if status == "Todo" and pending["status"] in (None, "Backlog"):
                if (not assigned or not move or move.get("previousStatus") != pending["status"]
                        or move.get("status") != "Todo"
                        or facts.causing_assignment(loaded[2]["timeline"], move) != assigned):
                    raise Refusal("the question is pending because the move to Todo cannot be attributed; ask PA")
                status = pending["status"]
        if status in (None, "Backlog"):
            self.check_fence(bundle)
            require_write(self.set_status(client, number, issue, status or "Backlog", settle=True))
        if reason == "question":
            record.pop("question_handoff")
            self.advance_claim_transition(record)
        self.save(client, loaded, current.with_(status=status or "Backlog", request="open",
                                                 request_reason=reason, pa_assigned=True), confirm_summary=True)

    def settle_verification_review(self, client, loaded, current, result, parent):
        bundle, issue, _, _, record = loaded

        def check_handoff():
            self.confirm_verification_parent(issue["number"], parent)
            self.check_work_snapshot(bundle, ("In review",), "the verification is no longer In review")

        pending = result.pop("review_assignment", None)
        result["settled"] = True
        self.advance_claim_transition(record)
        self.save_review(client, loaded, current, pending=pending, pre_write=check_handoff)

    def retire_verification_pass(self, loaded, result):
        # Retire the interrupted pass only when the timeline confirms PA requested rework.
        _, issue, extra, built, record = loaded
        pending = result.get("review_assignment") or {}
        checkpoint = pending.get("after")
        change = facts.newest_status_change(extra["timeline"]) or {}
        changed_after = checkpoint is not None and (change.get("createdAt") or "") > checkpoint
        if not changed_after and pending.get("status_attempted") is False:
            return
        if (not changed_after or change.get("previousStatus") != "In review"
                or change.get("status") != "In progress" or facts.login_of(change.get("actor")) != self.owner.casefold()):
            raise Refusal("verification is pending and In progress may be PA's rework decision; ask PA before retrying")
        self.reserve_claim_transition(loaded)
        result.pop("review_assignment")
        if built.facts.pa_assigned:
            self.recover_assignment(loaded, pending)
        result.update(settled=True, superseded=True)
        self.advance_claim_transition(record)
        self.save(self.client_for(issue["number"]), loaded, built.facts.with_(review_evidence=False),
                  confirm_summary=True)
        raise Refusal("PA returned this verification to In progress; submit a fresh result")

    def confirm_verification_parent(self, number, parent):
        relationships = self.relationships(number)
        if not relationships or self.require_parent(relationships) != parent:
            raise Refusal("the verification's parent changed")

    def complete(self, number, result, urls, redeploy=False):
        if not urls or len(urls) > 8 or not all(artifacts.location(url, self.repo, artifacts.EVIDENCE_PATH) for url in urls):
            raise Refusal("use one to eight GitHub evidence URLs from this repository")
        loaded = self.open_work(number)
        bundle, issue, extra, built, record = loaded
        self.owns_claim(loaded)
        results = list(record.get("results") or [])
        epoch = self.claim_epoch(loaded)
        last = self.latest_verification_result(loaded)
        prior = last if last and not last.get("settled") else None
        recorded_revision = (record.get("scheduling") or {}).get("revision")
        if prior and prior.get("revision", recorded_revision) != bundle["revision"]:
            raise Refusal("the verification revision changed since this result was recorded")
        if prior and facts.owner_reset_since(extra["timeline"], prior.get("after"), self.owner):
            raise Refusal("PA reset the verification after this result was recorded")
        key = prior["key"] if prior else sha256(("%s:%d" % (epoch, len(results))).encode()).hexdigest()[:20]
        failures = sum(item.get("result") == "fail" for item in results if item is not prior)
        current = built.facts
        if (last and last.get("settled") and not last.get("superseded")
                and last.get("revision", recorded_revision) == bundle["revision"]
                and (current.status == "In review" or current.request_reason == "repeated-failure")
                and last["result"] == result and last.get("evidence") == urls):
            return
        parent = self.require_parent(bundle.get("relationships"))
        if prior and prior.get("parent", parent) != parent:
            raise Refusal("the verification's parent changed since this result was recorded")
        if (last and last.get("settled") and current.status == "In progress" and last["result"] == result == "pass"
                and last["evidence"] == urls):
            raise Refusal("PA returned this verification to In progress; submit fresh evidence")
        # An interrupted failure may already have linked blockers. Only the recorded result
        # from this same, still-active claim can finish adding its fix steps.
        moved = False
        if current.status == "Todo":
            moved = bool(prior and result == "fail" and not prior.get("todo_confirmed")
                         and self.writer_moved(loaded, "Todo", prior.get("after", "")))
            if moved:
                prior["todo_confirmed"] = True  # the interrupted run's move to Todo is visible
            retry_confirmed = prior and result == "fail" and prior.get("todo_confirmed")
            if not retry_confirmed and (prior or current.pr == "none"):
                raise Refusal("a pending result has no confirmed move to Todo; ask PA to inspect the status history")
            if retry_confirmed:
                current = current.with_(blocked_by_open=False)
        if prior and prior["result"] == "pass" and not current.closed:
            if current.status == "In progress":
                self.retire_verification_pass(loaded, prior)
            if (current.status == "In review" and result == "pass"
                    and prior["evidence"] == urls and prior.get("redeploy") == redeploy):
                self.reserve_claim_transition(loaded)
                self.settle_verification_review(self.client_for(number), loaded, current, prior, parent)
                return
        outcome = require(rules.transition(current, rules.Event(
            "complete", result=result, evidence=True, failed_results=failures, needs_redeploy=redeploy)))
        if prior and (prior["result"] != result or prior["evidence"] != urls or prior.get("redeploy") != redeploy):
            raise Refusal("this claim already recorded a different result or evidence")
        for url in urls:
            artifacts.resolve(self.reader, self.repo, url)
        self.confirm_verification_parent(number, parent)
        if not prior:
            self.require_settled_claim(loaded)
        # A recorded result resumes only once its run has stopped, and through one adopter. A move confirmed
        # from the timeline must be that run's, so its reservation must exist (as for release).
        self.reserve_claim_transition(loaded, resume=moved)
        client = self.client_for(number)
        if not prior:
            marker = "<!-- harness-triage-result:%s -->" % key
            body = "%s\n\nVerification: %s\n\n%s" % (marker, result, "\n".join(urls))
            matches = [c for c in bundle["comments"] if (c.get("body") or "").startswith(marker)
                       and c["author"]["login"].casefold() == self.identity]
            comment = matches[0]["id"] if matches and matches[0]["body"] == body else None
            if matches and not comment:
                raise Refusal("this claim already posted a different result")
            if not comment:
                posted = client.comment(number, body)
                if posted.get("body") != body:
                    raise Refusal("GitHub did not confirm the verification result comment")
                comment = posted["id"]
            results.append({"key": key, "claim": epoch, "result": result, "evidence": urls, "identity": self.identity,
                            "client": self.client_name, "at": self.now(), "comment": comment, "redeploy": redeploy,
                            "revision": bundle["revision"], "parent": parent, "after": self.timeline_checkpoint(loaded)})
            if result == "pass":
                # Persist the attribution boundary before status or assignment writes.
                results[-1]["review_assignment"] = {"by": self.identity, "after": results[-1]["after"],
                                                    "status_attempted": False}
            record["results"] = results
            self.save(client, loaded, built.facts.with_(review_evidence=result == "pass"))
        def confirm_status_write():
            self.confirm_claim(loaded)
            self.confirm_verification_parent(number, parent)
            self.check_work_snapshot(bundle, (current.status,), "the verification's status changed")

        if result == "pass":
            def checkpoint_status_attempt():
                confirm_status_write()
                # Persist the intent after preflight, immediately before attempting the status write.
                results[-1]["review_assignment"]["status_attempted"] = True
                self.save(client, loaded, built.facts.with_(review_evidence=True), confirm_summary=True)
                confirm_status_write()

            require_write(self.set_status(client, number, issue, "In review", expected=current.status,
                                          verify_wait=True, pre_write=checkpoint_status_attempt))
            self.settle_verification_review(client, loaded, built.facts, results[-1], parent)
            return
        if outcome.request:
            confirm_status_write()
            results[-1]["settled"] = True
            self.advance_claim_transition(record)
            self.handoff(loaded, "repeated-failure")
            return
        specs = [{"title": "Fix verification #%d" % number, "deliverable": "implementation",
                  "scope": "Fix the failure recorded by verification #%d." % number,
                  "acceptance_criteria": ["The failure is fixed and covered by a regression test."],
                  "failure_evidence": urls}]
        if redeploy:
            specs.append({"title": "Redeploy after fixing verification #%d" % number, "deliverable": "operation",
                          "scope": "Deploy the fix before retrying verification #%d." % number,
                          "acceptance_criteria": ["The fix is deployed to the verification environment."]})
        if current.status != "Todo":
            require_write(self.set_status(client, number, issue, "Todo", expected=current.status,
                                          verify_wait=True, pre_write=confirm_status_write))
        else:
            confirm_status_write()
        if not results[-1].get("todo_confirmed"):
            results[-1]["todo_confirmed"] = True
            self.save(client, loaded, built.facts.with_(status="Todo", review_evidence=False), confirm_summary=True)

        def check_rework_scheduling():
            self.check_work_snapshot(bundle, ("Todo",), "the verification is no longer scheduled for rework")
            if self.require_parent(self.relationships(number)) != parent:
                raise Refusal("the verification's parent changed before rework")
            current_links = self.relationships(number)
            current_parent = (current_links or {}).get("parent")
            if (not current_links or bool(current_parent) != bool(parent)
                    or (current_parent and (not current_parent.get("readable") or current_parent.get("state") != "OPEN"
                                             or apply.ref_number(current_parent.get("ref"), self.repo) != parent))):
                raise Refusal("the verification's parent changed before rework")
            return current_links

        relations = bundle.get("relationships")
        linked = sorted({apply.ref_number(ref, self.repo) for kind in ("blocked_by", "relates_to")
                         for ref in links.refs(relations, kind)} - {None})
        self.create_steps(number, issue, parent, specs, ("fix-" + key, "redeploy-" + key), record["scheduling"],
                          record, linked=linked, verification=issue, check_scheduling=check_rework_scheduling)
        check_rework_scheduling()
        branch = facts.claim_of(record).get("branch")
        self.release_record(record, [branch] if branch else ())
        results[-1]["settled"] = True
        self.advance_claim_transition(record)
        self.save(client, loaded, built.facts.with_(status="Todo", blocked_by_open=True,
                                                    claim=False, review_evidence=False))
