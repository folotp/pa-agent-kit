"""`apply <n>`: the only writer of what triage manages (ADR 0001, D4, D5, D7, D9, D10).

One run reads issue #n, works out what happened since its summary was written, and makes D4's writes for it:

1. **Reads.** The evidence bundle, the facts (`facts.py`), the issue itself (its numeric and node IDs, who
   closed it, its pinned comment), and for a parent its steps.
2. **Events** (`detect`): a closure or a reopen (row 13, and row 1 for the reopen), an edited title or body
   (row 12), a scheduling act or an unauthorized one (row 5), the owner's unscheduling (row 6), a parent's
   steps (row 14), a merged PR after a reopen (row 13), PA's answer by comment (row 4). Each is a
   `rules.transition`, so a guard refuses what D4 does not allow.
3. **Reconcile** (`reconcile.plan`): PA's answers, the inconsistent combinations, the implied requests,
   row 2's triage and PA's assignment rule.
4. **The model's plan** (`--plan`, from the Actions judge job, D16), validated by `plan.validate`: the type,
   the priority, the areas, the relationships and the duplicate (D7). In `mode: propose` all of it is text in
   the summary; in `mode: apply` what passes D2's and D7's checks is written, the rest proposed.
5. **Writes.** Each write re-reads the live value first (an equal one is not written again, so a repeated
   event changes nothing), goes through `client.Client` (D9's scope, PA as the only assignee, no PUT), and
   is read back. Status, field and type writes are recorded in the summary as `pending` before they are
   made and `done` (or `failed`) after.
6. **The summary** is upserted: the newest valid summary is edited in place when this identity wrote it,
   else a new one is posted; it is pinned when no other comment is pinned (D10). A run whose summary would
   not change leaves it alone.

A parent's steps and a step's parent are written only through row 6 and row 14 (`raise_on`, `reconcile_parent`),
never otherwise (D9). The writer never creates issues (D5): the rows that create them belong to the agent
commands (R5) and are reported as withheld here.
"""

import json
import time
from datetime import date, timedelta

from github_http import Refusal, RequestFailed

from . import assignment, autonomy, derive, evidence, facts as facts_module, links, lint, plan as plan_module, preview, projection, queue, reconcile, rules
from . import statuses, summary as summary_module, text
from .client import WORKFLOW_LOGIN, OutOfScope, Scope, WriteRefused
from .rules import HUMAN, SCHEDULED, TRIAGE, Event, Outcome, Write
from .sanitize import sanitize, stub_summary
from .vocabulary import MACHINE, OUTSIDER, OWNER

HISTORY_LENGTH = 12              # the summary keeps this many dated events
# Seconds between reads while GitHub moves a status after PA's assignment (D3) or a duplicate closure, about 20
# in all. Live, the moves came within seconds; a later one is unexplained on the next run (#289).
UNREAD_STATUS = object()
STATUS_SETTLE = (2, 3, 5, 10)
DEFERRED = ("create_branch", "create_step", "create_steps", "steps_schedule")  # the agent commands' writes (R5)
CLOSURES = {"completed": "completed", "not_planned": "not_planned", "duplicate": "duplicate", None: "completed"}
MERGEABLE_TERMINAL = ("completed", "duplicate")
# GitHub stamps an assignment and the Todo move it causes in the same second (live, 2026-12-31); one more for a tick.
STATUS_DELIVERY_WINDOW = timedelta(seconds=1)
TRACKED = ("status", "restore_status", "set_type", "set_priority")  # recorded pending, then done (D9)


class Applied:
    """What one run did to one issue: the report `apply` prints."""

    def __init__(self, number, mode):
        self.number, self.mode = number, mode
        self.rows, self.writes, self.proposed, self.withheld, self.nested = [], [], [], [], []
        self.added_blockers = []  # verified writes on this report's own issue
        self.state_before = self.state_after = None
        self.summary = "unchanged"

    def as_dict(self):
        return {"issue": self.number, "mode": self.mode, "state_before": self.state_before,
                "state_after": self.state_after, "rows": self.rows, "writes": self.writes,
                "proposed": self.proposed, "withheld": self.withheld, "summary": self.summary,
                "nested": [n.as_dict() for n in self.nested]}

    @property
    def failed(self):
        """Every failed write of this run and its nested runs, a failed summary of a nested run included."""
        nested_summaries = [{"write": "summary", "target": n.number, "value": None, "result": n.summary}
                            for n in self.nested if n.summary.startswith("failed")]
        return [w for w in self.writes if w["result"].startswith("failed")] + nested_summaries + [
            w for n in self.nested for w in n.failed]


def actor_of(account, owner, machines):
    """D4's actor for a GitHub account: the owner, a configured machine identity, or another person."""
    login = ((account or {}).get("login") or "").casefold()
    if login == owner.casefold():
        return OWNER
    return MACHINE if login in machines else HUMAN


def event_trust(bundle):
    """D8's trust for an Actions event's sender, from the identities the bundle resolved."""
    return evidence.Trust(bundle["trust"]["owner_id"], bundle["trust"]["machine_identities"].values())


def actions_status(event, issue, current, record, bundle):
    """Use a status sender only when the delivered status still matches the live snapshot."""
    # An assignment payload alone cannot prove it caused a status transition.
    if not event or event.get("action") != "status_changed":
        return None
    sender, delivered = event.get("sender") or {}, event["issue"]
    login, sender_id = sender.get("login"), sender.get("id")
    if not isinstance(login, str) or type(sender_id) is not int:
        return None
    live, snapshot = issue.get("status") or {}, delivered.get("status") or {}
    if (delivered.get("number") != issue["number"] or not live.get("id")
            or live["id"] != snapshot.get("id") or not delivered.get("updated_at")
            or delivered["updated_at"] != issue.get("updated_at")):
        return None
    target = event.get("status") or {}
    change = (event.get("changes") or {}).get("status") or {}
    if target.get("id") != live["id"] or "from" not in change:
        return None
    before = change["from"]
    category = (before or {}).get("category")
    previous = statuses.BY_CATEGORY.get(category)
    if category == "started" and record.get("status_seen") in statuses.STARTED_ORDER:
        previous = record["status_seen"]
    if before and not previous:
        return None
    provenance = event_trust(bundle).of(sender)
    actor = HUMAN if provenance == OUTSIDER else provenance
    own_assignment = (actor == MACHINE and login.casefold() == WORKFLOW_LOGIN
                      and record.get("pa_assigned_by_writer") is True
                      and previous == "Backlog" and current == "Todo")
    if own_assignment:
        actor = "writer"
    return {"actor": actor, "login": login, "id": sender_id, "from": previous, "to": current,
            "at": delivered["updated_at"], "via_assignment": False, "matches_record": own_assignment,
            "actions": True}

def owner_edit(event, record, facts, bundle):
    """Whether this delivery is the owner's edit from the scheduled revision to the live one (decision 42).

    Both ends must match, so an edit by anyone else in between keeps the hold. A split parent is left out:
    nothing compares the proposed split yet, so only a new owner status change reschedules it (AT-SM-12).
    """
    scheduling = record.get("scheduling")
    if (not event or event.get("action") != "edited" or "comment" in event or not scheduling
            or record.get("split") or facts.status not in SCHEDULED or derive.has_claim(facts)
            or record.get("status_seen") not in SCHEDULED
            or event_trust(bundle).of(event.get("sender")) != OWNER):
        return False
    delivered, changes = event["issue"], event.get("changes") or {}
    before = {key: changes[key]["from"] if key in changes else delivered.get(key) for key in ("title", "body")}
    return (delivered.get("number") == bundle["issue"]["number"]
            and text.revision(delivered.get("title"), delivered.get("body")) == bundle["revision"]
            and text.revision(before["title"], before["body"]) == scheduling.get("revision"))

def awaits_status_delivery(event, issue, timeline, record):
    """Whether an unattributed Todo may come from an assignment whose `status_changed` delivery is still queued.

    An assignment that moves the status sends several deliveries in the same second, in any order: `assigned` and
    `status_changed`, and for an issue created with an assignee also `opened`, `typed` and a first
    `status_changed` to Backlog. Only the `status_changed` of the move to the live status names who made it, and
    only while the issue's `updated_at` has not changed (`actions_status`). The runs of the others must therefore
    write nothing, since a summary edit changes it (#510).

    True only while that delivery can still count: this one is another event of the issue, nothing has updated the
    issue since its newest assignment, and the summary had not already seen a scheduled status. An older
    unattributed Todo of an issue with no summary looks the same; the next other event or the sweep asks about it.
    """
    if not event or not event.get("action") or record.get("status_seen") in SCHEDULED:
        return False
    delivered, live = event.get("status") or {}, issue.get("status") or {}
    if event["action"] == "status_changed" and delivered.get("id") == live.get("id"):
        return False  # the delivery the others wait for: nothing later can settle the move
    assigned = [at for at in (facts_module.moment(entry.get("createdAt")) for entry in timeline or ()
                              if entry.get("__typename") == "AssignedEvent") if at]
    updated = facts_module.moment(issue.get("updated_at"))
    return bool(assigned and updated) and updated - max(assigned) <= STATUS_DELIVERY_WINDOW


def todo_needs_attribution(facts, status_event, *, owner_edited=False):
    """Whether Actions must leave Todo alone until a current scheduling act can be attributed."""
    seen = status_event or {}
    return (facts.status == "Todo" and not derive.has_claim(facts)
            and not (facts.scheduled_recorded or owner_edited)
            and (seen.get("to") != "Todo" or seen.get("from") not in (None, "Backlog")))


project = reconcile.project
UNREADABLE = (403, 404, 410)  # the reader cannot see the issue: an end D7 does not link


def ref_number(ref, repo):
    """The issue number of `owner/repo#n` when it is in `repo`, else None."""
    found = plan_module.parse_ref(ref or "", repo)
    return found[1] if found and found[0].casefold() == repo.casefold() else None


def steps_of(bundle, repo):
    """The issue numbers of the steps (sub-issues) of `bundle`'s issue that are in `repo`."""
    links_read = bundle.get("relationships") or {}
    return [n for n in (ref_number(s.get("ref"), repo) for s in links_read.get("sub_issues", [])) if n]


def request_of(record):
    """PA's request the summary records (`{reason, state, ...}`), or `{}`."""
    return record.get("request") if isinstance(record.get("request"), dict) else {}


def add_to(record, key, item):
    """Add `item` to the sorted list `record[key]`."""
    record[key] = sorted(set(record.get(key) or ()) | {item})


class Writer:
    """One `apply` run: one reader (one read budget), one client per issue written, one mode."""

    def __init__(self, reader, make_client, repo, configuration, today=None, sleep=time.sleep, *, in_actions=False,
                 identities=None, listing=None):
        """`identities` (from `resolve_identities`) and `listing` (from `candidate_listing`) spare a run of many
        issues the repository-wide reads that each of them would repeat (#487)."""
        self.identities, self.listing = identities, listing
        self.reader, self.make_client, self.repo = reader, make_client, repo
        self.in_actions = in_actions
        self.configuration, self.mode = configuration, configuration["mode"]
        self.owner = repo.split("/")[0]
        self.today = today or date.today()
        self.sleep = sleep
        self._adapter = None
        self.scope = None
        self.triaged_now = {}  # issue number -> True when this run triaged it (row 2): its proposals are new
        self.note = None  # what GitHub answered to the current write, when it was an error (`send`)
        self.posted_questions = {}  # question id -> the comment this run posted
        self.summaries = {}  # issue number -> the summary this run wrote: {comment_id, rev, body, node}

    # -- reads ---------------------------------------------------------------------------------------------

    def read(self, operation, number=None, repo=None, **options):
        if number is not None:
            options["number"] = number
        return self.reader.read(operation, repo or self.repo, **options)["items"]

    def visible(self, operation, number, repo=None):
        """One read, or None when the reader cannot see its target (`UNREADABLE`)."""
        try:
            return self.read(operation, number, repo)
        except RequestFailed as exc:
            if exc.status in UNREADABLE:
                return None
            raise

    @property
    def trust(self):
        """Whose words and acts count as PA's, as a machine's or as an outsider's (D8)."""
        return evidence.Trust(self.owner_id, self.machine_ids)

    def raw_issue(self, number, repo=None):
        """The REST issue, or None when the reader cannot see it."""
        item = self.visible("issue", number, repo)
        return item if isinstance(item, dict) and not item.get("pull_request") else None

    def live_issue(self, number):
        """The issue as it is now; Refusal when it can no longer be read, so the write that needed it fails
        instead of the whole run (a transfer or a deletion mid-run)."""
        item = self.raw_issue(number)
        if item is None:
            raise Refusal("#%d can no longer be read" % number)
        return item

    def adapter(self, statuses_read=None):
        if self._adapter is None:
            statuses_read = statuses_read or self.read("planning-statuses")
            self._adapter = statuses.Adapter(statuses_read["definitions"],
                                             in_review_id=self.configuration.get("in_review_status_id"))
        return self._adapter

    def live_status(self, number):
        read = self.read("planning-statuses", number)
        return self.adapter(read).canonical(read.get("status"))

    def relationships(self, number, repo=None):
        return self.visible("issue-relationships", number, repo)

    def reads_back(self, seen):
        """Whether `seen()` is true, now or after a wait: GitHub may show a write a moment after it accepted it."""
        for pause in STATUS_SETTLE:
            if seen():
                return True
            self.sleep(pause)
        return bool(seen())

    def load(self, number, *, scan_duplicates=True, include_reference_states=False):
        """`(bundle, issue, extra, built, record)` of one issue: the reads every run of it starts with."""
        bundle = evidence.gather(self.reader, self.repo, number, self.configuration,
                                 scan_duplicates=scan_duplicates, identities=self.identities,
                                 listing=self.listing, include_reference_states=include_reference_states)
        issue = self.raw_issue(number)
        if issue is None:
            raise evidence.EvidenceError("issue #%d cannot be read" % number)
        extra = facts_module.gather(self.reader, self.repo, number, bundle, self.configuration)
        if bundle["issue"]["state"] == "closed" and bundle["issue"]["author"]["provenance"] != OUTSIDER:
            extra["development"] = self.read("issue-development", number)  # who closed it, and was a PR merged
            extra["timeline"] = self.read("issue-timeline", number) or []
        built = facts_module.build(bundle, extra, self.configuration)
        return bundle, issue, extra, built, dict(facts_module.summary_record(bundle))

    def finish(self, client, number, bundle, built, record, final, report, outcomes, issue, live=False):
        """Make `outcomes`' writes on one issue, then upsert its summary for the state they leave. Status and field
        writes are recorded `pending` first, as on the run's own issue (D9)."""
        derivation = derive.derive(final)
        if self.track(outcomes, record):
            self.upsert(client, number, bundle, self.render(bundle, built, record, derivation, final, report), report)
        self.execute(client, number, issue, outcomes, record, report)
        for entry in record.get("writes") or ():
            if entry["state"] == "pending":
                entry["state"] = "failed"
        report.state_after = derivation.state
        if not final.closed:
            record["status_seen"] = final.status
        self.upsert(client, number, bundle, self.render(bundle, built, record, derivation, final, report, live), report)

    # -- one run -------------------------------------------------------------------------------------------

    def apply(self, number, plan_raw=None, *, model_input=None, actions_event=None):
        """Run triage's writer on issue `number`; `plan_raw` is the model's plan text, if one ran (D16)."""
        report = Applied(number, self.mode)
        bundle, issue, extra, built, record = self.load(number, include_reference_states=model_input is not None)
        outsider = bundle["issue"]["author"]["provenance"] == OUTSIDER
        closed = bundle["issue"]["state"] == "closed"
        steps = steps_of(bundle, self.repo)
        parent = ref_number(((bundle.get("relationships") or {}).get("parent") or {}).get("ref"), self.repo)
        self.scope = Scope(self.repo, number, steps, parent)
        self.duplicate_settled = False
        client = self.make_client(self.scope)
        report.state_before = derive.derive(built.facts).state

        self.revision, self.owner_id = bundle["revision"], bundle["trust"]["owner_id"]
        self.machine_ids = tuple(bundle["trust"]["machine_identities"].values())
        self.linked_branches = [b["name"] for b in (extra.get("development") or {}).get("linked_branches", [])]
        if outsider:
            # D8: the stub and the hold; nothing is read from the issue's text, and only closing ends the hold.
            planned = reconcile.plan(built.facts, self.mode, outsider=True)
            report.rows += [described("outsider", o) for o in planned.steps]
            self.execute(client, number, issue, [o for o in planned.steps if not o.refused], record, report)
            created = (issue.get("created_at") or "")[:10]
            self.upsert(client, number, bundle, stub_summary(bundle["revision"], created, self.rev(bundle)), report)
            report.state_after = "waiting-pa"
            return report

        machines = {login.casefold() for login in bundle["trust"]["machine_identities"]}
        self.machine_logins = machines
        if built.facts.pa_assigned_by_writer:
            record["pa_assigned_by_writer"] = True
        elif built.facts.pa_assigned:
            record.pop("pa_assigned_by_writer", None)
        if self.in_actions and owner_edit(actions_event, record, built.facts, bundle):
            record["scheduling"] = dict(record["scheduling"], revision=bundle["revision"])
            self.history(record, "%s: still scheduled after the owner's edit" % self.today.isoformat())
            built = built._replace(facts=built.facts.with_(scheduled_recorded=True))
        status_event = actions_status(actions_event, issue, built.facts.status, record, bundle)
        if status_event:
            record["status_event_sender"] = {key: status_event[key] for key in ("login", "id", "from", "to")}
        if self.in_actions and todo_needs_attribution(built.facts, status_event or built.schedule_event):
            if awaits_status_delivery(actions_event, issue, extra.get("timeline"), record):
                report.withheld.append("scheduling: an assignment may have moved the issue to Todo. "
                                       "The run of the status change decides.")
                report.state_after = report.state_before
                return report
            report.withheld.append("scheduling: the live Todo has no attributable owner act. "
                                   "A current owner status change is required.")
            if bundle["incomplete"] or built.incomplete:
                report.state_after = report.state_before
                return report
            # Keep the last verified scheduling record and the comments still owed a judgment.
            record["plan_retry_comment_after"] = projection.comment_after(bundle)
            record.pop("capped", None)  # it waits for PA's move now, not for the daily retry
            unscheduled = built.facts.with_(status="Backlog")
            derivation = derive.derive(unscheduled)
            report.state_after = derivation.state
            self.upsert(client, number, bundle,
                        self.render(bundle, built, record, derivation, unscheduled, report, live=True,
                                    status_move_required=True), report)
            return report
        if model_input is not None and plan_raw is not None:
            current_input = projection.for_model(bundle, self.configuration["areas"], status=built.facts.status,
                                                 types=self.configuration["types"])
            if (bundle["incomplete"] or built.incomplete or current_input["skip"]
                    or current_input["input_hash"] != model_input["hashes"]):
                report.withheld.append("plan: the judged input is no longer current")
                plan_raw = None
        detected, resolution = self.detect(number, bundle, built, extra, issue, record, steps, machines,
                                           status_event=status_event)
        current = built.facts
        for label, outcome in detected:
            report.rows.append(described(label, outcome))
            if not outcome.refused:
                current = project(current, outcome)

        validated, readiness_evidence, needs_model = None, True, False
        if plan_raw is not None:
            validated = plan_module.validate(
                plan_raw, number, steps, self.repo, types=tuple(self.configuration["types"]),
                areas=tuple(a["label"] for a in self.configuration["areas"] if "label" in a))
            if validated.ok and model_input is not None and validated.plan["task"] != model_input["task"]:
                validated = validated._replace(ok=False, errors=("plan task differs from the judged task",))
            if not validated.ok:
                needs_model = True
                outcome = rules.raise_request(current, "schema-rejected")
                detected.append(("plan rejected", outcome))
                report.rows.append(described("plan rejected", outcome))
                report.withheld += ["plan: %s" % error for error in validated.errors]
                current = project(current, outcome)
                validated = None
            else:
                readiness = validated.plan["readiness"]
                readiness_evidence = readiness["ready"]
                report.withheld += [describe_withheld(w) for w in validated.withheld]
                questions = validated.plan.get("questions") or (
                    [] if readiness["ready"] else ["What is missing: %s?" % m for m in readiness["missing"]])
                if questions:
                    record["questions"] = questions
                closing = self.decide_duplicate(number, bundle, issue, validated, current, record, report,
                                                links.reopened_after_machine_duplicate(extra.get("timeline") or [], machines))
                if closing is not None:
                    detected.append(("exact duplicate", closing))
                    report.rows.append(described("exact duplicate", closing))
                    current = project(current, closing)
        else:
            needs_model = bool(record.get("plan_retry")) or lint.lint(bundle, self.configuration).model_needed
        unread = built.claim_activity.unread
        idle = facts_module.idle_days(record, built.claim_activity, self.today)
        complete = not (bundle["incomplete"] or built.incomplete or unread)
        planned = reconcile.plan(current, self.mode, idle_days=idle or 0, resolution=resolution, complete=complete,
                                 readiness_evidence=readiness_evidence, triage=not needs_model)
        if planned.withheld:
            report.withheld.append(planned.withheld)
        if needs_model and derive.derive(planned.facts).state == "needs-triage":
            report.withheld.append("triage: the judgment needs the model pass, which runs only in the Actions "
                                   "judge job (D16); the issue stays pending")
            if current.status is None:
                planned = planned._replace(steps=planned.steps + (Outcome(1, (Write("status", "Backlog"),)),))
        for outcome in planned.steps:
            report.rows.append(described("reconcile", outcome))

        flat = [o for _, o in detected if not o.refused] + [o for o in planned.steps if not o.refused]
        final = current
        for outcome in planned.steps:
            if not outcome.refused:
                final = project(final, outcome)
        triaged_before = record.get("revision")
        self.triage_record(record, bundle, validated, flat)
        judged_not_ready = (not readiness_evidence and final.request == "open"
                            and final.request_reason == "question")
        judged = (model_input is not None and validated is not None and complete
                  and (self.triaged_now.get(number) or judged_not_ready))
        if model_input is not None and complete:
            if model_input.get("reason"):
                record["model_skip"] = model_input["reason"]
            if model_input.get("costs") and model_input["run_id"] != record.get("model_run_id"):
                record["model_run_id"] = model_input["run_id"]
                totals = record.setdefault("model_usage", {})
                for usage in model_input["costs"]:
                    queue.add_usage(totals, {usage["model"]: dict(usage, runs=1)})
        self.record_cap(record, bundle, model_input, needs_model, built.facts.status, complete)
        outcomes = flat + self.expand_plan(number, bundle, issue, validated, flat, record, report)
        derivation = derive.derive(final)
        tracked = self.track(outcomes, record)  # D9: record prospective writes before sending them
        if judged:
            record["plan_retry"] = validated.plan["task"]
            record["plan_retry_comment_after"] = projection.comment_after(bundle)
            checkpoint = dict(record, revision=triaged_before)
            self.upsert(client, number, bundle, self.render(bundle, built, checkpoint, derivation, final, report),
                        report)
            if report.summary.startswith("failed"):
                report.state_after = report.state_before
                return report
        elif tracked:
            self.upsert(client, number, bundle, self.render(bundle, built, record, derivation, final, report), report)
        self.execute(client, number, issue, outcomes, record, report)
        if any(w["write"] == "add_blocked_by" and w["target"] == number and w["result"].startswith("done")
               for w in report.writes):
            final = final.with_(blocked_by_open=True)  # the new blocker changes whose move it is (D3)
            derivation = derive.derive(final)
            moves = assignment.plan(final, derivation)
            if moves:
                report.rows.append(described("blocked", Outcome(None, moves)))
                self.execute(client, number, issue, [Outcome(None, moves)], record, report)
                final = project(final, Outcome(None, moves))
        for entry in record.get("writes") or ():
            if entry["state"] == "pending":  # withheld or never reached: not made
                entry["state"] = "failed"
        plan_kinds = ("set_type", "set_priority", "add_label", "add_blocked_by", "add_relates_to", "close")
        if self.triaged_now.get(number) and any(
                w["write"] in plan_kinds and w["result"].startswith("failed") for w in report.writes):
            record["revision"] = triaged_before  # a failed classification write: the revision stays to triage
            self.triaged_now[number] = False
            report.withheld.append("triage: a write of the plan failed, so the revision stays to triage")
        if judged and not report.failed and (
                not judged_not_ready or (record.get("request") or {}).get("after")):
            record["input_hash"] = self.settled_hashes(bundle, number, record, report)
            record.pop("model_skip", None)
            record.pop("plan_retry", None)
            record.pop("plan_retry_comment_after", None)
        if record.get("scope_pending") and self.triaged_now.get(number) and not report.failed:
            resolved_scope = (validated.plan.get("scope") if validated else None) or (
                              bundle["issue"]["sections"].get("Scope"))
            if resolved_scope:
                record["scope"] = resolved_scope
                record.pop("scope_pending")
        report.state_after = derivation.state
        record["status_seen"] = final.status if not final.closed else record.get("status_seen")
        body = self.render(bundle, built, record, derivation, final, report, live=True)
        self.upsert(client, number, bundle, body, report)
        # The steps and the parent come after the run's own summary, so a failure there leaves this issue's
        # record true; the failure is reported (exit 1) and the next run of that step or parent picks it up.
        self.nested(report, self.cascade, flat)
        if parent and (closed or self.closed_now(number, report)):
            self.nested(report, lambda: [self.reconcile_parent(parent)])
        return report

    def record_cap(self, record, bundle, model_input, needs_model, status, complete):
        """Keep `capped` true to its one meaning: the daily cap stopped the judgment this issue still needs (#522).

        The daily retry starts triage on the issues that carry it, so an issue that waits for anything else must
        not. A run that learned nothing from the judge (the weekly sweep, a local run, a judge job that failed)
        or could not read all the evidence leaves the mark as it was.
        """
        capped = model_input is not None and model_input.get("reason") == facts_module.CAP_REACHED
        if not capped and "capped" not in record:
            return
        pending = not complete or (needs_model and not projection.for_model(
            bundle, self.configuration["areas"], status=status, types=self.configuration["types"])["skip"])
        if capped and pending:
            earlier, day = facts_module.cap_of(record), model_input["day"]
            record["capped"] = {"since": str(earlier["since"]) if earlier else day, "day": day}
            # A new summary would otherwise hide the comments before it from the judgment that is still owed.
            record["plan_retry_comment_after"] = projection.comment_after(bundle)
        elif complete and (model_input is not None or not pending):
            record.pop("capped", None)

    def closed_now(self, number, report):
        """Whether this run closed the issue (a duplicate closure, row 13), as its read-back shows."""
        return any(w["write"] == "close" and w["target"] == number and w["result"] == "done" for w in report.writes)

    def nested(self, report, run, *args):
        """Run the nested runs `run(*args)` returns; a failure is reported as a failed write, not raised."""
        try:
            report.nested += run(*args)
        except (Refusal, evidence.EvidenceError) as exc:
            report.writes.append({"write": "nested run", "target": report.number, "value": None,
                                  "result": "failed: %s" % exc})

    def decide_duplicate(self, number, bundle, issue, validated, current, record, report, reopened=False):
        """Row 13 for an exact duplicate, decided before triage: the closing outcome, or None (D7).

        In `mode: apply` an eligible duplicate is closed before anything else, so the run does not triage and
        assign an issue it then closes. Anything else is a proposal, made with the rest of the plan.
        """
        chosen = validated.plan.get("duplicate")
        self.duplicate_settled = False
        if self.mode != "apply" or not chosen or chosen["verdict"] != "exact" or current.closed:
            return None
        closing = [o for o in validated.operations if o["op"] == "close_duplicate"]
        target = self.end(self.repo, chosen["of"])
        run = self.run_end(number, issue, bundle)
        action, why = links.duplicate(run, target, "exact", bundle["candidates"], closing,
                                      bool(record.get("suppress_duplicate")) or reopened)
        self.duplicate_settled = True
        if action != links.WRITE:
            report.proposed.append("Close as a duplicate of #%d (%s). To apply: Close issue › Close as duplicate"
                                   % (chosen["of"], why))
            return None
        outcome = rules.transition(current, Event("closed", actor=TRIAGE, closure="duplicate", duplicate_of=chosen["of"]))
        return Outcome(outcome.row, tuple(
            Write("close", dict(w.value, duplicate_id=target["issue"]["id"]), judgment=True) if w.kind == "close" else w
            for w in outcome.writes), outcome.refusal, outcome.request)

    def track(self, outcomes, record):
        """Record the status, field and type writes this mode makes as `pending` (D9). True when there are any."""
        made = [w for o in outcomes for w in rules.for_mode(o, self.mode)[0]]
        tracked = [w for w in made if w.kind in TRACKED]
        if tracked:
            record["writes"] = [{"kind": w.kind, "value": shown(w.value), "state": "pending"} for w in tracked]
        return bool(tracked)

    # -- events ----------------------------------------------------------------------------------------------

    def settled_hashes(self, bundle, number, record, report):
        """The judged input's hashes as the next event reads it, after this run's own writes.

        Account for this run's type, blockers, summary cutoff and question. Hash no new human input until judged.
        """
        issue, summary = dict(bundle["issue"]), bundle["summary"]
        if any(w["write"] == "set_type" and w["target"] == number and w["result"] == "done" for w in report.writes):
            issue["type"] = record["set_by_writer"]["type"]
        # The next event's cutoff is the summary this run wrote, which may replace one it could not edit.
        cutoff = {"comment_id": self.summaries[number]["comment_id"], "data": {}}
        comments = list(bundle["comments"]) if summary else []
        question = self.posted_questions.get((record.get("request") or {}).get("after"))
        if question is not None:
            comments.append(question)
        relationships = bundle["relationships"]
        if report.added_blockers:
            blockers = list((relationships or {}).get("blocked_by", ()))
            for repo, target in report.added_blockers:
                # Preserve the state already judged for a textual reference. Otherwise the writer
                # checked that the target was open before adding and verifying the edge.
                state = bundle.get("reference_states", {}).get(target) if repo.casefold() == self.repo.casefold() else None
                blockers.append({"ref": "%s#%d" % (repo, target), "state": (state or "open").upper(), "readable": True})
            relationships = dict(relationships or {}, blocked_by=blockers)
        view = dict(bundle, issue=issue, summary=cutoff, comments=comments, relationships=relationships)
        return projection.for_model(view, self.configuration["areas"], types=self.configuration["types"])["input_hash"]

    def detect(self, number, bundle, built, extra, issue, record, steps, machines, *, status_event=None):
        """`(outcomes, resolution)`: D4's rows for what happened since the summary was written."""
        facts, found = built.facts, []
        step_issues = {n: self.raw_issue(n) for n in steps}
        closure = CLOSURES.get(issue.get("state_reason"), "completed")
        recorded = (record.get("closed") or {}).get("reason")
        if facts.closed:
            if recorded != closure:
                if self.linked_branches:
                    found.append(("closure ended the claim", Outcome(13, (Write("summary", {"release": True}),))))
                actor = actor_of(issue.get("closed_by"), self.owner, machines)
                merged = self.qualifying_merge(issue, facts, extra, bundle)
                # ADR D15 leaves acceptance with PA until #268 provides the dedicated acceptor.
                # A qualifying merge still follows row 11.
                # the status to reopen with is the one the writer last left; none recorded keeps GitHub's (Backlog)
                event = Event("closed", actor=actor, closure=closure, merged=merged,
                              status_from=record.get("status_seen"))
                found.append(("closed by %s (%s)" % (actor, closure), rules.transition(facts, event)))
                open_steps = [n for n, s in step_issues.items() if s and s.get("state") == "open"]
                if open_steps:  # row 14: a parent closed with open steps makes each step PA's move
                    found.append(("parent closed with open steps", Outcome(14, (Write(
                        "raise_on_steps", {"reason": "parent-closed", "steps": open_steps}),))))
            return found, None

        all_steps_closed = self.steps_complete(bundle, step_issues) and all(
            s.get("state") == "closed" for s in step_issues.values())
        reopened_claim = self.linked_branches and facts_module.claim_reopened(extra["timeline"], bundle.get("summary"), record)
        if recorded or reopened_claim:
            if all_steps_closed and not self.already(record, "parent-reopened"):
                found.append(("parent reopened", rules.transition(facts, Event("steps_changed", reopened_parent=True))))
            else:
                found.append(("reopened", rules.transition(facts, Event("reopened", status_to=facts.status))))
            found.append(("reopen recorded", Outcome(13, (Write("summary", {"reopened": True, "release": True, "void_claim": True}),))))
            if links.reopened_after_machine_duplicate(extra.get("timeline") or [], machines):
                found.append(("duplicate reopened by a person", Outcome(13, (Write("summary", {"suppress_duplicate": True}),))))
        elif all_steps_closed and not self.already(record, "parent-complete", "step-not-planned", "parent-reopened"):
            found.append(("steps closed", self.steps_closed(facts, step_issues)))

        revision = record.get("revision")
        if revision and revision != bundle["revision"] and record.get("stale_revision") != bundle["revision"]:
            found.append(("edited", rules.transition(facts, Event("edited"))))

        attributed = preview.schedule_attribution(built, self.configuration, status_event=status_event,
                                                   in_actions=self.in_actions)
        if attributed:
            event = attributed["event"] or {}
            outcome = attributed["outcome"]
            if event.get("actions") and event["actor"] != OWNER and not outcome.refused:
                record.pop("scheduling", None)
            writes = tuple(Write(w.kind, dict(w.value, scheduling_event=event)) if w.kind == "summary"
                           and (w.value or {}).get("scheduled_by") else w for w in outcome.writes)
            found.append(("status set to %s by %s" % (facts.status, event.get("actor", "someone")),
                          Outcome(outcome.row, writes, outcome.refusal, outcome.request)))
        if facts_module.owner_reset(extra.get("timeline") or [], record, self.owner):
            found.append(("owner reset the claim", Outcome(6, (Write("summary", {"release": True,
                                                                                "void_claim": True}),))))
        found += self.unscheduled(facts, extra, record, step_issues, status_event)
        found += self.merged_after_reopen(number, facts, extra, record)
        return found, self.answer(bundle, record, facts)

    def qualifying_merge(self, issue, facts, extra, bundle):
        """Verification needs a separate owner acceptance. Design and implementation can close through a linked merge."""
        if facts.deliverable not in ("design", "implementation") or not issue.get("closed_at"):
            return False
        for linked in (extra.get("development") or {}).get("pull_requests", []):
            number = ref_number(linked.get("ref"), self.repo)
            if not number or not linked.get("merged"):
                continue
            pull = self.visible("pull", number)
            base = (pull or {}).get("base") or {}
            default = (base.get("repo") or {}).get("default_branch")
            if (pull and pull.get("merged_at") == issue["closed_at"] and default
                    and base.get("ref") == default and facts_module.trusted_pull(pull, bundle["trust"])):
                return True
        return False

    def already(self, record, *reasons):
        """Whether the summary already holds a request (open or answered) for one of `reasons`."""
        request = request_of(record)
        return request.get("reason") in reasons and request.get("state") in ("open", "answered")

    def unscheduled(self, facts, extra, record, step_issues, status_event=None):
        """Row 6: an issue whose scheduling the summary records is back in Backlog.

        The summary's `status_seen` is the status the writer left; a scheduled one that is now Backlog was moved
        back by someone since. Who did it: the timeline's newest status change where GitHub records one (the
        Actions event carries its sender). GitHub keeps no timeline event for a native status change (live,
        2026-12-13; see the finding on #237), so locally the move is unexplained, and like an unexplained Todo
        (D3) it counts as the owner's only while the effective autonomy level is `off`.
        """
        if facts.status != "Backlog" or not record.get("scheduling") or record.get("status_seen") not in SCHEDULED:
            return []
        change = facts_module.newest_status_change(extra.get("timeline") or [])
        if status_event and status_event["to"] == "Backlog":
            actor = status_event["actor"]
        elif change and change.get("status") == "Backlog":
            actor = OWNER if facts_module.login_of(change.get("actor")) == self.owner.casefold() else HUMAN
        else:
            actor = OWNER if not self.in_actions and self.configuration["autonomy"] == "off" else "unattributed"
        open_steps = [n for n, s in step_issues.items() if s and s.get("state") == "open"]
        outcome = rules.transition(facts, Event("status_changed", actor=actor, status_from=record["status_seen"],
                                                status_to="Backlog", has_steps=bool(open_steps),
                                                steps_with_work=bool(open_steps)))
        if not outcome.refused:
            outcome = Outcome(6, outcome.writes + (Write("summary", {"release": True, "void_claim": True}),))
        if not outcome.refused and open_steps:
            outcome = Outcome(6, tuple(
                Write(w.kind, {"steps": open_steps}) if w.kind in ("steps_status", "raise_on_steps")
                else w for w in outcome.writes))
        return [("unscheduled by %s" % actor, outcome)]

    def merged_after_reopen(self, number, facts, extra, record):
        """Row 13: a linked PR merged after the issue was reopened, and the issue is still open."""
        reopens = [e["createdAt"] for e in extra.get("timeline") or []
                   if e.get("__typename") == "ReopenedEvent" and e.get("createdAt")]
        merged = [p for p in (extra.get("development") or {}).get("pull_requests", []) if p.get("merged")]
        if not reopens or not merged or self.already(record, "pr-merged-after-reopen"):
            return []
        for pull in merged:
            item = self.visible("pull", facts_module.number_of(pull["ref"]), pull["ref"].rsplit("#", 1)[0])
            if (item or {}).get("merged_at") and item["merged_at"] > max(reopens):
                return [("PR merged after a reopen", rules.transition(facts, Event("pr_merged", reason="pr-merged-after-reopen")))]
        return []

    def answer(self, bundle, record, facts):
        """Row 4's `comment` answer: PA commented after the question was asked."""
        request = request_of(record)
        if facts.request != "open" or request.get("reason") != "question":
            return None
        after = request.get("after") or 0
        for comment in bundle["comments"]:
            if comment["role"] == "comment" and comment["author"]["provenance"] == OWNER and comment["id"] > after:
                return "comment"
        return None

    # -- the triage record and the model's plan -----------------------------------------------------------------

    def triage_record(self, record, bundle, validated, flat):
        """Record what row 2 triaged: the revision, the deliverable, and from a plan its scope and split."""
        if not any(w.kind == "summary" and (w.value or {}).get("state") == "triaged" for o in flat for w in o.writes):
            return
        record["revision"] = bundle["revision"]
        record.pop("stale_revision", None)
        self.triaged_now[bundle["issue"]["number"]] = True
        section = bundle["issue"]["sections"].get("Deliverable", "").strip().casefold()
        if validated is not None:
            chosen = validated.plan
            record["deliverable"] = chosen["deliverable"]
            for key in ("scope", "acceptance_criteria", "questions", "split"):
                if chosen.get(key):
                    record[key] = chosen[key]
        elif section:
            record["deliverable"] = section

    def expand_plan(self, number, bundle, issue, validated, flat, record, report):
        """Row 2's `plan` write: the model's type, priority, areas, relationships and duplicate (D2, D7, D9)."""
        if not any(w.kind == "plan" for o in flat for w in o.writes):
            return []
        chosen = dict(validated.plan) if validated is not None else {}
        # The outsider path returns before this point. A dropdown is a deterministic choice
        # from repository configuration, subject to the same mode and write rules as the plan.
        sections = bundle["issue"]["sections"]
        priority_choice = plan_module.configured_value(
            sections.get("Priority", ""), self.configuration["priority"]["levels"])
        area_choice = plan_module.configured_value(
            sections.get("Area", ""), [area["label"] for area in self.configuration["areas"] if "label" in area])
        if priority_choice:
            chosen["priority"] = dict(value=priority_choice, confidence="HIGH", rationale="trusted form answer")
        if area_choice and area_choice not in chosen.get("areas", ()):
            chosen["areas"] = [*chosen.get("areas", ()), area_choice]
        validated = (validated._replace(plan=chosen) if validated is not None
                     else plan_module.Validated(True, (), chosen, (), (), None))
        writes = []
        made = self.mode == "apply"
        priority = self.priority_value(number)
        current = {"type": (bundle["issue"]["type"], self.setter("type", record, bundle["issue"]["type"])),
                   "priority": (priority, self.setter("priority", record, priority))}
        direct, proposals = plan_module.direct_writes(validated, current, self.mode)
        writes += direct
        report.proposed += proposals
        labels = {label.casefold() for label in bundle["issue"]["labels"]}
        existing = {l["name"].casefold(): l["name"] for l in evidence.read_pages(self.reader, "labels", self.repo)[0]} \
            if chosen.get("areas") else {}
        for area in chosen.get("areas", ()):
            if area.casefold() in labels:
                continue
            if area.casefold() not in existing:
                report.withheld.append("area %s: no such label (D2: the writer never creates one)" % area)
            elif made:
                writes.append(Write("add_label", existing[area.casefold()], judgment=True))
            else:
                report.proposed.append("Area %s. To apply: issue sidebar › Labels" % area)
        for operation in validated.operations:
            if operation["op"] == "close_duplicate":
                continue
            writes += self.plan_edge(number, operation, made, report)
        duplicate = chosen.get("duplicate")
        closing = [o for o in validated.operations if o["op"] == "close_duplicate"]
        if duplicate and duplicate["verdict"] != "none" and not self.duplicate_settled:
            writes += self.plan_duplicate(number, bundle, issue, duplicate, closing, made, record, report)
        return [Outcome(2, tuple(writes))] if writes else []

    def setter(self, field, record, value):
        """Who set the current type or priority: `machine` only while the live value is still the one this writer
        wrote (D10). Once a person changes it, it is theirs, and triage only proposes."""
        written = record.get("set_by_writer")
        return "machine" if isinstance(written, dict) and value is not None and written.get(field) == value else None

    def written_fields(self, record):
        found = record.get("set_by_writer")
        return found if isinstance(found, dict) else {}

    def priority_value(self, number):
        return self.priority_from(self.read("issue-fields", number))

    def priority_from(self, fields):
        name = self.configuration["priority"]["field"]
        values = fields.get("values") or []
        for value in values:
            if value.get("field") == name:
                return value.get("value")
        return None

    def end(self, repo, number):
        """One end of an edge, read by the writer itself: never an ID from a plan (D7)."""
        issue = self.raw_issue(number, repo)
        provenance = None
        if issue is not None and repo == self.repo:
            provenance = self.trust.of(issue.get("user"))
        return {"repo": repo, "number": number, "issue": issue,
                "relationships": self.relationships(number, repo) if issue is not None else None,
                "provenance": provenance}

    def canonical(self, found):
        """`(repo, number)` with this repository spelled as the run spells it (GitHub ignores the case)."""
        return (self.repo if found[0].casefold() == self.repo.casefold() else found[0], found[1])

    def run_end(self, number, issue, bundle):
        """The run's issue as an end of an edge or a duplicate pair (`links`), from the reads already made."""
        return {"repo": self.repo, "number": number, "issue": issue, "relationships": bundle.get("relationships"),
                "provenance": bundle["issue"]["author"]["provenance"]}

    def chain(self, other):
        """The `issue-relationships` reads of the open issues `other` is transitively blocked by (cycle check).

        A closed blocker blocks nothing, so the walk does not follow it (#237's six closed blockers made the live
        cross-repository edge a proposal before this)."""
        if links.hidden(other["relationships"], "blocked_by"):
            return [None]  # a blocker the reader cannot see may close the cycle: the edge is only proposed (D7)
        reads, frontier, seen = [], sorted(links.open_refs(other["relationships"], "blocked_by")), set()
        while frontier:
            ref = frontier.pop(0)
            if ref in seen:
                continue
            seen.add(ref)
            if len(reads) >= links.CYCLE_DEPTH:
                return reads + [None]
            repo, number = ref.rsplit("#", 1)
            read = self.relationships(int(number), repo)
            reads.append(read)
            if read is None or links.hidden(read, "blocked_by"):
                return reads + [None]
            frontier += sorted(links.open_refs(read, "blocked_by"))
        return reads

    def plan_edge(self, number, operation, made, report):
        subject, other = (self.canonical(plan_module.parse_ref(operation[end], self.repo)) for end in ("subject", "other"))
        verb = "Blocked by" if operation["op"] == "add_blocked_by" else "Relates to"
        text = "%s#%d: %s %s#%d. To apply: issue sidebar › Relationships" % (subject + (verb,) + other)
        if not made or subject[0].casefold() != self.repo.casefold():  # a run writes only in its own (D9)
            report.proposed.append(text)
            return []
        ends = [self.end(*subject), self.end(*other)]
        chain = self.chain(ends[1]) if operation["op"] == "add_blocked_by" and ends[1]["relationships"] else ()
        action, why = links.edge(operation["op"], ends[0], ends[1], chain)
        if action == links.SKIP:
            report.writes.append({"write": operation["op"], "target": operation["subject"], "value": operation["other"],
                                  "result": "skipped: %s" % why})
            return []
        if action == links.PROPOSE:
            report.proposed.append("%s (%s)" % (text, why))
            return []
        return [Write(operation["op"], {"subject": subject, "other": other + (ends[1]["issue"]["id"],)}, judgment=True)]

    def plan_duplicate(self, number, bundle, issue, duplicate, closing, made, record, report):
        target = self.end(self.repo, duplicate["of"])
        run = self.run_end(number, issue, bundle)
        suppressed = bool(record.get("suppress_duplicate"))
        action, why = links.duplicate(run, target, duplicate["verdict"], bundle["candidates"], closing, suppressed)
        if action == links.WRITE and made:
            return [Write("close", {"reason": "duplicate", "duplicate_of": duplicate["of"],
                                    "duplicate_id": target["issue"]["id"]}, judgment=True)]
        if duplicate["verdict"] == "related":
            report.proposed.append("#%d relates to #%d. To apply: issue sidebar › Relationships" % (number, duplicate["of"]))
        else:
            report.proposed.append("Close as a duplicate of #%d%s. To apply: Close issue › Close as duplicate"
                                   % (duplicate["of"], "" if action == links.WRITE else " (%s)" % why))
        return []

    # -- writes ----------------------------------------------------------------------------------------------

    def execute(self, client, number, issue, outcomes, record, report):
        """Make the writes of `outcomes` that the mode makes, each re-read first and read back after (D9)."""
        made, proposed = [], []
        for outcome in outcomes:
            step_made, step_proposed = rules.for_mode(outcome, self.mode)
            made += step_made
            proposed += step_proposed
        for write in proposed:
            if write.kind == "close":
                report.proposed.append("Close #%d as %s. To apply: Close issue" % (number, write.value["reason"]))
            elif write.kind != "plan":
                report.proposed.append("%s %s" % (write.kind, write.value))
        for write in made:
            if write.kind == "summary":
                self.merge(record, write.value or {}, report)
                continue
            if write.kind in DEFERRED:
                report.withheld.append("%s: an agent command writes it (R5)" % write.kind)
                continue
            if write.kind in ("steps_status", "void_claims", "raise_on_steps", "plan"):
                continue  # `cascade` and `expand_plan` handle these
            result = self.write(client, number, issue, write, record)
            target = subject_of(write, number, self.repo)
            report.writes.append({"write": write.kind, "target": target, "value": shown(write.value), "result": result})
            if write.kind == "add_blocked_by" and target == report.number and result.startswith("done"):
                report.added_blockers.append(write.value["other"][:2])
            for entry in record.get("writes") or ():
                if entry["kind"] == write.kind and entry["value"] == shown(write.value) and entry["state"] == "pending":
                    entry["state"] = "done" if result.startswith(("done", "skipped: already")) else "failed"

    def write(self, client, number, issue, write, record):
        """One write: re-read, write when the live value differs, read back. Returns the result text."""
        self.note = None
        try:
            result = self._write(client, number, issue, write, record)
        except (OutOfScope, WriteRefused) as exc:
            return "withheld: %s" % exc
        except Refusal as exc:
            return "failed: %s" % exc
        if self.note:
            result += " (%s; the read-back decided)" % self.note
        return result

    def send(self, call, *args, **kwargs):
        """Send one write. An error answer is not the result: the read-back that follows is (D9). GitHub has
        answered HTTP 500 to an assignment it made (live, 2026-12-13), so the answer only goes in the note."""
        try:
            return call(*args, **kwargs)
        except RequestFailed as exc:
            self.note = "GitHub answered HTTP %s" % (exc.status or "nothing")
            return None

    def _write(self, client, number, issue, write, record):
        kind, value = write.kind, write.value
        if kind == "assign_pa":
            if self.owner_assigned(number):
                return "skipped: already"
            self.send(client.assign, number, self.owner)
            if not self.owner_assigned(number):
                return "failed: read-back shows PA unassigned"
            record["pa_assigned_by_writer"] = True  # D3: the writer undoes only the assignments it made
            return "done"
        if kind == "unassign_pa":
            if not self.owner_assigned(number):
                return "skipped: already"
            results = record.get("results") or []
            last = results[-1] if results else {}
            pending = last.get("review_assignment") if not last.get("settled") else None
            if pending and record.get("pa_assigned_by_writer"):
                def assignment_event(event):
                    return (event.get("__typename") in ("AssignedEvent", "UnassignedEvent")
                            and facts_module.login_of(event.get("assignee")) == self.owner.casefold())

                events, complete = evidence.read_pages(
                    self.reader, "issue-timeline", self.repo, number=number, by_cursor=True,
                    limit=facts_module.TIMELINE_PAGES, enough=lambda items: any(map(assignment_event, items)))
                latest = next((event for event in events if assignment_event(event)), {})
                if not complete:
                    return "failed: assignment history is incomplete"
                if (latest.get("__typename") != "AssignedEvent"
                        or facts_module.login_of(latest.get("actor")) not in self.machine_logins):
                    record.pop("pa_assigned_by_writer", None)
                    return "withheld: current review assignment is not attributable to the writer"
            self.send(client.unassign_owner, number)
            if self.owner_assigned(number):
                return "failed: read-back shows PA assigned"
            record["pa_assigned_by_writer"] = False
            return "done"
        if kind in ("status", "restore_status"):
            return self.set_status(client, number, issue, value or "Backlog", settle=kind == "restore_status")
        if kind == "comment":
            return self.ask(client, number, record)
        if kind == "reopen":
            if self.live_issue(number).get("state") == "open":
                return "skipped: already"
            self.send(client.reopen, number)
            return "done" if self.live_issue(number).get("state") == "open" else "failed: still closed"
        if kind == "close":
            return self.close(client, number, issue, value, record)
        if kind == "set_type":
            if (self.live_issue(number).get("type") or {}).get("name") == value["value"]:
                return "skipped: already"
            self.send(client.set_type, number, value["value"])
            if (self.live_issue(number).get("type") or {}).get("name") != value["value"]:
                return "failed: read-back shows another type"
            record["set_by_writer"] = dict(self.written_fields(record), type=value["value"])
            return "done"
        if kind == "set_priority":
            return self.set_priority(client, number, issue, value["value"], record)
        if kind == "add_label":
            if value.casefold() in {l["name"].casefold() for l in self.live_issue(number).get("labels", [])}:
                return "skipped: already"
            self.send(client.add_label, number, value)
            return "done" if value in {l["name"] for l in self.live_issue(number).get("labels", [])} else "failed: no label"
        if kind in ("add_blocked_by", "add_relates_to"):
            return self.link(client, kind, value, record)
        return "withheld: no writer for %s" % kind

    def owner_assigned(self, number):
        return self.owner.casefold() in {a.get("login", "").casefold()
                                         for a in self.live_issue(number).get("assignees") or []}

    def set_status(self, client, number, issue, name, settle=False, verify_wait=False, expected=None,
                   observed=UNREAD_STATUS, pre_write=None):
        if settle:  # GitHub moves Backlog to Todo after PA's assignment; wait for it before restoring (D3)
            for pause in STATUS_SETTLE:
                if self.live_status(number) != name:
                    break
                self.sleep(pause)
        before = self.live_status(number) if observed is UNREAD_STATUS else observed
        if expected is not None and before != expected:
            return "failed: expected %s, read %s before writing %s" % (expected, before, name)
        status_id = self.adapter().status_id(name)
        if pre_write:
            pre_write()
        if before == name:
            return "skipped: already"
        self.send(client.set_status, number, issue["node_id"], status_id)
        found = self.live_status(number)
        for pause in STATUS_SETTLE if verify_wait else ():
            if found == name:
                break
            self.sleep(pause)
            found = self.live_status(number)
        return "done" if found == name else "failed: read-back shows %s" % found

    def set_priority(self, client, number, issue, level, record):
        option_name = self.configuration["priority"]["levels"].get(level)
        if option_name is None:
            return "withheld: %s is not mapped in the configuration" % level
        if self.priority_value(number) == option_name:
            return "skipped: already"
        field_id, option_id = self.field_option(self.configuration["priority"]["field"], option_name)
        if field_id is None:
            return "withheld: the field or its option does not exist"
        self.send(client.set_field, number, issue["node_id"], field_id, option_id)
        if self.priority_value(number) != option_name:
            return "failed: read-back shows another priority"
        record["set_by_writer"] = dict(self.written_fields(record), priority=option_name)
        return "done"

    def field_option(self, field, option):
        """The node IDs of a single-select field and one of its options, resolved by the writer (D2)."""
        owner, name = self.repo.split("/")
        query = ("query($owner:String!,$name:String!){ repository(owner:$owner,name:$name){ issueFields(first:100){ "
                 "nodes { __typename ... on IssueFieldSingleSelect { id name options { id name } } } } } }")
        data = self.reader.graphql(query, {"owner": owner, "name": name}, self.repo)
        for node in ((data.get("repository") or {}).get("issueFields") or {}).get("nodes") or []:
            if node.get("name") == field:
                found = [o["id"] for o in node.get("options") or [] if o.get("name") == option]
                return (node["id"], found[0]) if found else (None, None)
        return None, None

    def ask(self, client, number, record, marker=None):
        """Row 3's question: one comment per request, holding the questions, then the assignment notifies PA."""
        request = record.get("request") or {}
        if request.get("after"):
            return "skipped: already"
        questions = record.get("questions") or ["The issue is not ready to schedule: what is missing is "
                                                  "listed in the summary."]
        body = sanitize("A question about this issue:\n\n" + "\n".join("- %s" % q for q in questions)
                        + "\n\nAnswer with a comment here.")
        if marker:
            body = marker + "\n\n" + body
        posted = client.comment(number, body)
        request["after"] = posted["id"]
        self.posted_questions[posted["id"]] = {
            "id": posted["id"], "role": "comment", "created_at": posted.get("created_at"),
            "body": posted.get("body"), "author": {"provenance": MACHINE}}
        record["request"] = request
        return "done" if posted.get("body") == body else "failed: the comment differs"

    def close(self, client, number, issue, value, record):
        if value["reason"] != "duplicate":
            if self.live_issue(number).get("state") == "closed":
                return "skipped: already"
            self.send(client.close, number, value["reason"])
            if self.live_issue(number).get("state") != "closed":
                return "failed: still open"
            record["closed"] = {"reason": value["reason"], "by": "triage"}  # only what the read-back shows
            return "done"
        target = self.raw_issue(value["duplicate_of"])
        live = self.live_issue(number)
        if live.get("state") != "open" or (target or {}).get("state") != "open":
            return "withheld: an end changed before the write (D7 re-read)"
        self.send(client.close, number, "duplicate", duplicate_id=value["duplicate_id"])
        return self.duplicate_check(client, number, value, record)

    def duplicate_check(self, client, number, value, record):
        """D7's post-check: state, reason, status and `duplicateOf`; a target closed meanwhile reopens (row 13)."""
        status = self.live_status(number)
        for pause in STATUS_SETTLE:  # GitHub may set the Duplicate status a moment after the closure
            if status == "Duplicate":
                break
            self.sleep(pause)
            status = self.live_status(number)
        live, target = self.live_issue(number), self.raw_issue(value["duplicate_of"])
        owner, name = self.repo.split("/")
        data = self.reader.graphql("query($owner:String!,$name:String!,$n:Int!){ repository(owner:$owner,name:$name)"
                                   "{ issue(number:$n){ duplicateOf { number } } } }",
                                   {"owner": owner, "name": name, "n": number}, self.repo)
        of = (((data.get("repository") or {}).get("issue") or {}).get("duplicateOf") or {}).get("number")
        ok = (live.get("state") == "closed" and live.get("state_reason") == "duplicate" and status == "Duplicate"
              and of == value["duplicate_of"])
        if ok and (target or {}).get("state") == "open":
            record["closed"] = {"reason": "duplicate", "by": "triage"}
            record["duplicate"] = {"of": value["duplicate_of"], "state": "closed"}
            return "done"
        why = "the canonical issue closed meanwhile" if ok else (
            "read-back shows state %s, reason %s, status %s, duplicate of %s"
            % (live.get("state"), live.get("state_reason"), status, of))
        self.send(client.reopen, number)
        if self.live_issue(number).get("state") != "open":
            record["closed"] = {"reason": "duplicate", "by": "triage"}
            record["duplicate"] = {"of": value["duplicate_of"], "state": "closed", "why": why}
            return "failed: %s; the reopen failed too" % why
        record["duplicate"] = {"of": value["duplicate_of"], "state": "reopened", "why": why}
        record.pop("closed", None)
        return "failed: %s; reopened (row 13)" % why

    def link(self, client, kind, value, record):
        subject, other = value["subject"], value["other"]
        name = "blocked_by" if kind == "add_blocked_by" else "relates_to"
        before = self.relationships(subject[1], subject[0])
        target = ("%s#%d" % other[:2]).casefold()  # `links.refs` are casefolded: GitHub's spelling may differ
        if target in links.refs(before, name):
            return "skipped: already"
        ends = [self.end(*subject), self.end(*other[:2])]  # D7 again on the graph as it is now: an earlier write
        chain = self.chain(ends[1]) if kind == "add_blocked_by" and ends[1]["relationships"] else ()  # may conflict
        action, why = links.edge(kind, ends[0], ends[1], chain)
        if action != links.WRITE:
            return "withheld: %s" % why
        self.send(client.add_blocked_by if kind == "add_blocked_by" else client.add_relates_to, subject, other)
        mine = ("%s#%d" % subject).casefold()
        reverse = "blocking" if kind == "add_blocked_by" else "relates_to"
        here = self.reads_back(lambda: target in links.refs(self.relationships(subject[1], subject[0]), name))
        there = self.reads_back(lambda: mine in links.refs(self.relationships(other[1], other[0]), reverse))
        if here and there:
            add_to(record, "edges", "%s %s %s" % (mine, name, target))
            return "done"
        return "failed: read-back shows %s at %s and %s at %s" % (here, mine, there, target)

    # -- steps and parent (rows 6 and 14) -------------------------------------------------------------------------

    def cascade(self, flat):
        """Row 6 and row 14's writes on the steps: Backlog and a void claim, and a request to PA where it applies.

        One nested run per step, whatever it gets, so each step is read once."""
        changes = {}
        for outcome in flat:
            for write in outcome.writes:
                if write.kind == "steps_status":
                    for step in write.value["steps"]:
                        changes.setdefault(step, {}).update(status="Backlog", void=True)
                elif write.kind == "raise_on_steps":
                    for step in write.value.get("with_work", write.value["steps"]):
                        changes.setdefault(step, {}).update(reason=write.value.get("reason", "parent-unscheduled"),
                                                            row=outcome.row)
        return [self.raise_on(step, **change) for step, change in sorted(changes.items())]

    def raise_on(self, number, reason=None, status=None, void=False, row=6):
        """A step: set `status`, void its claim (D6), record `reason` as PA's request and assign PA (rows 6, 14).
        Nothing else of the step is written."""
        report = Applied(number, self.mode)
        bundle, issue, extra, built, record = self.load(number)
        if bundle["issue"]["author"]["provenance"] == OUTSIDER:  # D8: an outsider's step keeps its stub and hold
            report.withheld.append("#%d is an outsider's issue: triage writes only its stub" % number)
            return report
        if void:  # the claim stops counting: its branches are released (D6)
            if not (bundle["issue"]["assignees"] or built.facts.claim or built.facts.pr != "none"
                    or (extra.get("development") or {}).get("linked_branches")):
                reason = None  # row 6 asks PA only when the step had work
            record.pop("claim", None)
            for branch in (extra.get("development") or {}).get("linked_branches", []):
                add_to(record, "released", branch["name"])
        outcomes = [Outcome(6, (Write("status", status),))] if status else []
        if reason and not self.already(record, reason):
            outcomes.append(rules.raise_request(built.facts.with_(status=status or built.facts.status), reason, row))
        final = built.facts.with_(claim=False) if void else built.facts
        for outcome in outcomes:
            report.rows.append(described("cascade", outcome))
            final = project(final, outcome)
        self.finish(self.make_client(self.scope), number, bundle, built, record, final, report, outcomes, issue)
        return report

    def steps_complete(self, bundle, step_issues):
        """Whether the writer sees every step: none hidden, in another repository or past the page limit."""
        read = bundle.get("relationships") or {}
        listed = read.get("sub_issues", [])
        return (bool(listed) and "sub_issues" not in (read.get("truncated") or ())
                and len(listed) == len(step_issues) and all(step_issues.values()))

    def accepted(self, step):
        """A step's closure as row 14 counts it: Done from the owner (or a merge the owner made) or from triage's
        own row-14 closure of a step that is itself a parent; a duplicate as it is. A machine's or another
        person's Done is not done yet (row 13 reverts it)."""
        reason = CLOSURES.get(step.get("state_reason"))
        if reason != "completed" or ((step.get("closed_by") or {}).get("login") or "").casefold() == self.owner.casefold():
            return reason
        bundle = evidence.gather(self.reader, self.repo, step["number"], self.configuration,
                                 identities=self.identities, listing=self.listing)
        record = facts_module.summary_record(bundle)
        closed = record.get("closed") or {}
        accepted = record.get("acceptance") or {}
        actor = (step.get("closed_by") or {}).get("login") or ""
        if (bundle["triaged"] and accepted.get("by") == actor and step.get("closed_at")
                and step["closed_at"] == accepted.get("at") and closed.get("reason") == "completed"):
            return reason
        return reason if closed.get("by") == "triage" and closed.get("reason") == "completed" else "unaccepted"

    def steps_closed(self, facts, step_issues):
        """Row 14 for a parent whose steps are all closed: complete, or a step Not planned (D5)."""
        reasons = [self.accepted(s) for s in step_issues.values()]
        return rules.transition(facts, Event("steps_changed", mode=self.mode, step_not_planned="not_planned" in reasons,
                                             steps_done=all(r in MERGEABLE_TERMINAL for r in reasons)))

    def reconcile_parent(self, parent):
        """A step closed: the same run reconciles its parent's row 14 (D5), and nothing else of the parent."""
        report = Applied(parent, self.mode)
        bundle, issue, _, built, record = self.load(parent)
        if bundle["issue"]["author"]["provenance"] == OUTSIDER:  # D8
            report.withheld.append("#%d is an outsider's issue: triage writes only its stub" % parent)
            return report
        step_issues = {n: self.raw_issue(n) for n in steps_of(bundle, self.repo)}
        if (built.facts.closed or not self.steps_complete(bundle, step_issues)
                or self.already(record, "parent-complete", "step-not-planned")
                or not all(s.get("state") == "closed" for s in step_issues.values())):
            return report
        outcome = self.steps_closed(built.facts, step_issues)
        report.rows.append(described("steps closed", outcome))
        outcomes = [] if outcome.refused else [outcome]
        final = project(built.facts, outcome) if outcomes else built.facts
        self.finish(self.make_client(self.scope), parent, bundle, built, record, final, report, outcomes, issue)
        return report

    # -- the summary ----------------------------------------------------------------------------------------------

    def merge(self, record, value, report):
        """Fold one `summary` write of a D4 row into the summary's JSON record (the keys `facts.py` reads)."""
        today = str(self.today)
        if "request" in value:
            record["request"] = {"reason": value["request"], "state": "open"}
            self.history(record, "%s: asked PA (%s)" % (today, value["request"]))
        if "answer" in value:
            request = dict(record.get("request") or {})
            if value["answer"] == "condition-gone":
                record.pop("request", None)
            else:
                request["state"] = "answered"
                request["answer"] = value["answer"]
                record["request"] = request
            self.history(record, "%s: PA's request resolved (%s)" % (today, value["answer"]))
        if "pa_assigned_by_writer" in value:
            record["pa_assigned_by_writer"] = value["pa_assigned_by_writer"]
        if value.get("scheduled_by"):
            event = value.get("scheduling_event") or {}
            record["scheduling"] = {"by": value["scheduled_by"], "revision": self.revision,
                                    "attributed": bool(event), "at": event.get("at"), "login": event.get("login")}
            self.history(record, "%s: scheduled by the owner" % today)
        if value.get("revision") == "stale" and record.get("revision") != self.revision:
            record["stale_revision"] = self.revision
        if value.get("unscheduled"):
            record.pop("scheduling", None)
            self.history(record, "%s: unscheduled by the owner" % today)
        if "restored" in value:
            self.history(record, "%s: status restored to %s" % (today, value["restored"] or "Backlog"))
        if "acceptance" in value:
            record["acceptance"] = value["acceptance"]
        if "closed" in value:
            record["closed"] = {"reason": value["closed"]}
            self.history(record, "%s: closed (%s)" % (today, value["closed"]))
        if value.get("reopened"):
            record.pop("acceptance", None)
            record.pop("closed", None)
            self.history(record, "%s: reopened" % today)
        if value.get("suppress_duplicate"):
            record["suppress_duplicate"] = True
        if value.get("release"):
            record["released"] = sorted(set(record.get("released") or ()) | set(self.linked_branches))
        if value.get("void_claim"):
            record.pop("claim", None)

    def history(self, record, line):
        record["history"] = (list(record.get("history") or []) + [line])[-HISTORY_LENGTH:]

    def sidebar(self, number, closed=False):
        fields = self.read("issue-fields", number)
        offers_risk = not closed and any(field.get("name") == "Risk" for field in fields["definitions"])
        risk = autonomy.risk(self.reader, self.repo, number, self.owner, fields=fields) if offers_risk else None
        return self.priority_from(fields), risk, offers_risk

    def render(self, bundle, built, record, derivation, final, report, live=False, sidebar=None,
               *, status_move_required=False):
        """The summary text. With `live`, the table and the headline use the issue as it is after the writes
        (one issue, one field and one relationships read), so a second run renders the same text (D10)."""
        number = bundle["issue"]["number"]
        current = self.raw_issue(number) if live else None
        context = dict(built.context, reason=(record.get("request") or {}).get("reason"),
                       status_move_required=status_move_required, capped=facts_module.cap_of(record))
        if live:
            links_now = self.relationships(number) or {}
            context["blockers"] = sorted(facts_module.number_of(ref) for ref in links.open_refs(links_now, "blocked_by")) \
                or context["blockers"]
        reason = (current or bundle["issue"]).get("state_reason")
        context["closure"] = CLOSURES.get(reason) if final.closed else None
        if record.get("state") != derivation.state or not record.get("since"):
            record["since"] = str(self.today)
        facts_module.keep_claim_checkpoint(record, built)  # #319: the next read of the claim can stop there
        if report.proposed or record.get("revision") == bundle["revision"] and self.triaged_now.get(bundle["issue"]["number"]):
            record["proposed"] = sorted(set(report.proposed))  # a new triage replaces the proposals; else they stay
        proposed = list(record.get("proposed") or [])
        priority, risk, offers_risk = sidebar or (self.sidebar(number, final.closed) if live else (None, None, False))
        if offers_risk and risk is None:
            proposed.append("Risk High until PA confirms the risk in the issue sidebar.")
        sections = []
        if record.get("scope"):
            sections.append(("Scope", record["scope"]))
        if record.get("acceptance_criteria"):
            sections.append(("Acceptance criteria", "\n".join("- %s" % c for c in record["acceptance_criteria"])))
        if record.get("questions"):
            sections.append(("Questions", "\n".join("- %s" % q for q in record["questions"])))
        type_name = ((current or {}).get("type") or {}).get("name") if live else bundle["issue"]["type"]
        labels = [l["name"] for l in (current or {}).get("labels") or []] if live else bundle["issue"]["labels"]
        areas = {a["label"].casefold() for a in self.configuration["areas"] if "label" in a}
        values = {"Type": (type_name or "—", None),
                  "Priority": (priority or "—", None),
                  "Risk": (risk.title() if risk else "—", None),
                  "Area": (", ".join(l for l in labels if l.casefold() in areas) or "—", None),
                  "Delivers": (record.get("deliverable") or "—", None),
                  "Steps": ("%d of %d done" % (built.context["done"], built.context["total"]), None)
                  if built.context["total"] else ("—", None),
                  "Blocked by": (", ".join("#%d" % n for n in context["blockers"]) or "—", None)
                  if final.blocked_by_open else ("—", None),
                  "Duplicates": ("#%d" % record["duplicate"]["of"], record["duplicate"]["state"])
                  if record.get("duplicate") else ("—", None)}
        details = {k: v for k, v in record.items() if k not in ("schema", "rev")}
        return summary_module.render(derivation, context, rev=self.rev(bundle), since=record["since"],
                                     proposed=proposed, values=values, sections=sections,
                                     history=record.get("history") or (), details=details)

    def rev(self, bundle):
        """The summary's rev: the one this run posted, else the newest valid summary's, else 1 (D10)."""
        known = self.summaries.get(bundle["issue"]["number"])
        return (known or {}).get("rev") or (bundle.get("summary") or {}).get("rev") or 1

    def upsert(self, client, number, bundle, body, report):
        """Edit the newest valid summary in place, or post one; pin it when no other comment is pinned (D10).

        A summary another identity wrote cannot be edited (GitHub refuses it): the next one is posted, with the
        next rev, and as the newest it wins. The summary this run posted or edited is remembered, so a second
        upsert in the same run (pending, then done) edits it.
        """
        known = self.summaries.get(number)
        if known is None and bundle.get("summary"):
            current = bundle["summary"]
            existing = next((c for c in bundle["comments"] if c["id"] == current["comment_id"]), {})
            known = {"comment_id": current["comment_id"], "rev": current["rev"], "body": existing.get("body"),
                     "node": None}
        try:
            if known is None:
                posted = client.comment(number, body)
                known = {"comment_id": posted["id"], "rev": 1, "body": posted.get("body"), "node": posted.get("node_id")}
                report.summary = "posted" if posted.get("body") == body else "failed: the posted summary differs"
            elif known["body"] == body:
                pass  # the text is already there: nothing to write
            else:
                try:
                    edited = client.edit_comment(number, known["comment_id"], body)
                    known["body"] = edited.get("body")
                    report.summary = "edited" if edited.get("body") == body else "failed: the edited summary differs"
                except RequestFailed as exc:
                    if exc.status not in (403, 404):
                        raise
                    rev = known["rev"] + 1  # the marker and the JSON both carry the new rev
                    body = body.replace("rev=%d -->" % known["rev"], "rev=%d -->" % rev, 1)
                    body = body.replace('"rev": %d' % known["rev"], '"rev": %d' % rev, 1)
                    posted = client.comment(number, body)
                    known = {"comment_id": posted["id"], "rev": known["rev"] + 1, "body": posted.get("body"),
                             "node": posted.get("node_id")}
                    report.summary = "posted"
            self.summaries[number] = known
            self.pin(client, number, known, report)
        except (OutOfScope, WriteRefused, Refusal) as exc:
            report.summary = "failed: %s" % exc

    def pin(self, client, number, known, report):
        """Pin the summary when no comment is pinned (D10). Checked once per issue and run."""
        if known.get("pin_checked"):
            return
        known["pin_checked"] = True
        if (self.raw_issue(number) or {}).get("pinned_comment"):
            return  # another comment, or ours already, is pinned
        comment_id, node = known["comment_id"], known["node"]
        try:
            if node is None:
                comments, _ = evidence.read_pages(self.reader, "issue-comments", self.repo, number=number,
                                                  enough=lambda items: any(c.get("id") == comment_id for c in items))
                node = next((c.get("node_id") for c in comments if c.get("id") == comment_id), None)
            if node is None:
                return
            client.pin_comment(number, node)
        except Refusal as exc:  # the summary stands; a pin GitHub refuses does not fail the run (D10)
            report.withheld.append("pin: %s" % exc)
            return
        found = ((self.raw_issue(number) or {}).get("pinned_comment") or {}).get("id")
        for pause in STATUS_SETTLE:
            if found is not None:
                break
            # The pin mutation may be visible in GraphQL before the issue REST response.
            self.sleep(pause)
            found = ((self.raw_issue(number) or {}).get("pinned_comment") or {}).get("id")
        report.writes.append({"write": "pin_summary", "target": number, "value": comment_id,
                              "result": "done" if found == comment_id else "failed: read-back shows %s" % found})


def described(label, outcome):
    return {"event": label, "row": outcome.row, "request": outcome.request, "refused": outcome.refusal,
            "writes": [w.kind for w in outcome.writes]}


def describe_withheld(entry):
    if "field" in entry:
        return "%s %s: %s" % (entry["field"], entry["value"], entry["reason"])
    return "%s %s %s: %s" % (entry["op"], entry["subject"], entry["other"], entry["reason"])


def subject_of(write, number, repo):
    """The issue a write lands on: an edge's subject (`#n` here, `owner/repo#n` elsewhere), else the run's."""
    subject = (write.value or {}).get("subject") if isinstance(write.value, dict) else None
    if not subject:
        return number
    return subject[1] if subject[0].casefold() == repo.casefold() else "%s#%d" % tuple(subject)


def shown(value):
    return value if isinstance(value, (str, int, type(None))) else json.dumps(value, sort_keys=True, default=str)


def render_report(report, indent=""):
    """The run as text: the rows, each write with its read-back result, the proposals and what was withheld."""
    lines = ["%s#%d (%s): %s -> %s; summary %s" % (indent, report.number, report.mode, report.state_before,
                                                    report.state_after, report.summary)]
    for row in report.rows:
        lines.append("%s  row %s %s: %s" % (indent, row["row"] or "-", row["event"],
                                             "refused: " + row["refused"] if row["refused"] else
                                             ", ".join(row["writes"]) or "nothing"))
    for write in report.writes:
        lines.append("%s  %s #%s %s: %s" % (indent, write["write"], write["target"],
                                             write["value"] if write["value"] is not None else "", write["result"]))
    lines += ["%s  proposed: %s" % (indent, text) for text in report.proposed]
    lines += ["%s  withheld: %s" % (indent, text) for text in report.withheld]
    for nested in report.nested:
        lines.append(render_report(nested, indent + "  "))
    return "\n".join(lines)
