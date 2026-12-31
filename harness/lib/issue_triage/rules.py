"""D4's fourteen rows as guarded transitions (ADR 0001, D4). Pure: an event and facts in, planned writes out.

`transition(facts, event)` answers with an `Outcome`: the D4 row that applies, the writes it plans, and,
when the guard fails or no row allows the event, a `refusal` and no writes. Nothing is performed: the writes
are descriptions (`Write`), which the writer (R4) and the work protocol (R5) will run. Anything D4 does not
list is refused, whatever its source ("The writer refuses any other transition").

A repository may make a row stricter and never add one: `Stricter` holds extra guards per row number. A
guard can only refuse, and an unknown row number is an error, so no repository can create a transition.

`for_mode` applies D9's table: in `propose` a write that needs judgment is not made, and the planner shows it as
a proposal in the summary; the mechanical writes (PA's assignment, the initial Backlog, the undoing of an
unauthorized act, the status corrections of `reconcile.fix_inconsistency`, and the explicit commands) happen in
either mode.
"""

from dataclasses import dataclass

from . import derive as derivation
from . import reasons as reason_table
from .transitions import TRANSITIONS
from .limits import LIMITS
from .vocabulary import MACHINE, OWNER

STALE_CLAIM_DAYS = LIMITS["claim_stale_days"]  # row 3: `stale-claim` after 14 days without activity
FAILURE_CAP = LIMITS["failed_verifications"]  # row 3, row 10: `repeated-failure` at 2 failed results
REASON_CODES = reason_table.REASON_CODES
SCHEDULED = ("Todo", "In progress", "In review")  # "Todo or later": the statuses that mean scheduled
HUMAN, GITHUB, TRIAGE, WRITER = "human", "github", "triage", "writer"

EVENT_KINDS = ("opened", "reopened", "triage", "raise", "resolve", "status_changed", "claim", "take", "release",
               "request_review", "complete", "pr_ready", "pr_closed_unmerged", "pr_merged", "closed", "edited",
               "steps_changed", "split")


@dataclass(frozen=True)
class Write:
    """One planned write. `judgment` marks the writes that `mode: propose` shows as proposals (D9)."""

    kind: str
    value: object = None
    judgment: bool = False

    def as_dict(self):
        return {"kind": self.kind, "value": self.value, "judgment": self.judgment}


@dataclass(frozen=True)
class Event:
    """What happened or what an implementer asked for. Only the fields a row reads need be set.

    `readiness_evidence` (row 2) and `evidence_changed` (row 3) are guards the writer sets from the summary's
    record of PA's answers and of the issue's evidence (R4); the planner leaves them at their defaults.
    """

    kind: str
    actor: str = ""
    status_from: object = None
    status_to: object = None
    reason: object = None            # a reason code, for `raise`
    resolution: object = None        # row 4: "act", "comment", "unassigned", "condition-gone" or "edit"
    closure: object = None           # row 13: "completed", "not_planned" or "duplicate"
    duplicate_of: object = None
    merged: bool = False             # the closure came with a merged linked PR
    acceptor: bool = False           # the actor holds the capability the closure needs (D8)
    produced_evidence: bool = False  # the actor claimed the step or produced its evidence (D8)
    result: object = None            # row 10: "pass" or "fail"
    evidence: bool = False
    failed_results: int = 0          # failed results already recorded for this verification
    idle_days: int = 0
    evidence_changed: bool = False
    matches_record: bool = False     # a write by the writer's own identity that the summary recorded
    via_assignment: bool = False     # GitHub moved the status because a person (the owner) was assigned
    from_non_owner_pr: bool = False
    local: bool = False              # a local run, where an unexplained status change cannot be attributed
    autonomy_above_off: bool = False
    split_uncreated: bool = False
    split_changed: bool = False
    has_steps: bool = False
    steps_done: bool = False
    step_not_planned: bool = False
    parent_closed: bool = False
    reopened_parent: bool = False
    author_trusted: bool = True
    autonomy_ok: bool = True
    prompted: bool = False
    outsider: bool = False
    readiness_evidence: bool = True
    needs_redeploy: bool = False
    steps_with_work: bool = False
    mode: str = "propose"


@dataclass(frozen=True)
class Outcome:
    row: object
    writes: tuple = ()
    refusal: object = None
    request: object = None   # the reason code the move to PA records, when the row raises one

    @property
    def refused(self):
        return self.refusal is not None


class Stricter:
    """A repository's extra guards: `{row number: [guard(facts, event) -> refusal text or None]}`."""

    def __init__(self, guards=None):
        guards = guards or {}
        numbers = {t.number for t in TRANSITIONS}
        unknown = set(guards) - numbers
        if unknown:
            raise ValueError("a repository cannot add a transition: no row %s" % sorted(unknown))
        self.guards = guards

    def check(self, row, facts, event):
        for guard in self.guards.get(row, ()):
            reason = guard(facts, event)
            if reason:
                return reason
        return None


def refuse(why, row=None):
    return Outcome(row, (), why)


def raise_request(facts, reason, row=3, *extra):
    """Row 3: record the reason code in the summary and assign PA (a question is also a comment).

    Assigning a person moves a Backlog issue to Todo (D3), so the writer restores the status it saw in
    the same run, unless the row already sets one.
    """
    writes = [Write("summary", {"request": reason}), Write("assign_pa")]
    if reason == "question":
        writes.append(Write("comment", "question"))
    writes += extra
    if not facts.pa_assigned and facts.status in (None, "Backlog") and not any(w.kind == "status" for w in extra):
        writes.append(Write("restore_status", "Backlog"))
    return Outcome(row, tuple(writes), None, reason)


def state_of(facts):
    return derivation.derive(facts).state


def row1(facts, event):
    if event.status_to in SCHEDULED and facts.scheduled_recorded:
        return Outcome(1, (Write("summary", {"state": "needs-triage"}),))  # the recorded scheduling keeps the status
    return Outcome(1, (Write("status", "Backlog"), Write("summary", {"state": "needs-triage"})))


def row2(facts, event):
    if state_of(facts) != "needs-triage":
        return refuse("triage applies to an issue that needs triage")
    if event.outsider:
        stub = Write("summary", {"stub": True})
        return raise_request(facts, "untrusted-unreviewed", 2, stub)
    if not event.readiness_evidence:
        return raise_request(facts, "question", 2)
    writes = [Write("summary", {"state": "triaged"})]
    if facts.status is None:
        writes.append(Write("status", "Backlog"))
    writes.append(Write("plan", "apply", judgment=True))
    return Outcome(2, tuple(writes))


def row3(facts, event):
    if event.reason not in REASON_CODES:
        return refuse("no reason of the table applies: %r" % (event.reason,), 3)
    if facts.closed:
        return refuse("a closed issue is not PA's move", 3)
    if facts.request == "answered" and not event.evidence_changed and event.reason != "inconsistent":
        return refuse("PA answered this condition and nothing changed", 3)
    if event.reason == "stale-claim" and event.idle_days < STALE_CLAIM_DAYS:
        return refuse("a claim is stale after %d days without activity" % STALE_CLAIM_DAYS, 3)
    if event.reason == "repeated-failure" and event.failed_results < FAILURE_CAP:
        return refuse("repeated failure needs %d failed results" % FAILURE_CAP, 3)
    return raise_request(facts, event.reason)


RESOLUTIONS = ("act", "comment", "unassigned", "condition-gone")


def row4(facts, event):
    if facts.request != "open":
        return refuse("PA has no open request here")
    if event.resolution not in RESOLUTIONS:
        return refuse("an edit alone is not an answer")
    if event.resolution == "comment" and facts.request_reason != "question":
        return refuse("a comment answers only a question")
    writes = [Write("summary", {"answer": event.resolution})]
    if facts.pa_assigned_by_writer and facts.pa_assigned:
        writes.append(Write("unassign_pa"))
    return Outcome(4, tuple(writes))


def unauthorized_reason(event):
    if event.from_non_owner_pr or (event.actor == GITHUB and event.status_to in ("In progress", "In review")
                                   and not event.via_assignment):
        return "started-before-scheduling"
    return "unauthorized-schedule"


def row5(facts, event):
    if event.actor == WRITER and event.matches_record:  # PA's assignment moved a Backlog issue (AT-SM-80)
        return Outcome(5, (Write("status", event.status_from), Write("summary", {"restored": event.status_from})))
    if event.local and event.autonomy_above_off and event.actor == "unattributed":
        # GitHub keeps no event for a native status change (#289): a local run cannot say who moved it, so above
        # `off` it neither reverts the move nor counts it as the owner's scheduling act.
        return refuse("a local run cannot attribute this status change; it is left alone", 5)
    owner_act = (event.actor == OWNER or (event.actor == GITHUB and event.via_assignment
                                          and not event.from_non_owner_pr)
                 or (event.actor == "unattributed" and event.local and not event.autonomy_above_off))
    if owner_act:
        writes = [Write("summary", {"scheduled_by": OWNER}), Write("summary", {"revision": "current"})]
        if facts.pa_assigned_by_writer and facts.pa_assigned:
            writes.append(Write("unassign_pa"))
        return Outcome(5, tuple(writes))
    reason = unauthorized_reason(event)
    revert = Write("status", event.status_from)
    return raise_request(facts, reason, 5, revert)


def row6(facts, event):
    if event.actor != OWNER:
        return refuse("only the owner moves a scheduled issue back to Backlog", 6)
    writes = [Write("summary", {"unscheduled": True})]
    if event.has_steps:
        writes += [Write("steps_status", "Backlog"), Write("void_claims", "steps")]
        if event.steps_with_work:
            writes.append(Write("raise_on_steps", "parent-unscheduled"))
    return Outcome(6, tuple(writes))


def row7_claim(facts, event):
    state = state_of(facts)
    if state != "ready-for-implementation":
        return refuse("claim needs a ready-for-implementation issue, not %s" % state, 7)
    if facts.blocked_by_open or facts.sub_issues_open:
        return refuse("an open blocker or step", 7)
    if event.split_uncreated or event.has_steps:
        return refuse("the work is in the steps: use split or take", 7)
    if not event.author_trusted:
        return refuse("the issue's author is not the owner or a machine identity", 7)
    if event.actor == MACHINE and not event.autonomy_ok:
        return refuse("the autonomy level does not allow this Risk", 7)
    return Outcome(7, (Write("create_branch"), Write("summary", {"claim": event.actor}), Write("status", "In progress")))


def row7_take(facts, event):
    if not event.author_trusted:
        return refuse("take refuses an outsider's issue", 7)
    if not event.prompted:
        return refuse("take needs the owner's permission", 7)
    writes = [Write("reopen")] if facts.closed else []
    writes += [Write("summary", {"directive": "take"}), Write("status", "Todo")]
    if event.has_steps or event.split_uncreated:
        writes.append(Write("steps_schedule"))
    writes += [Write("create_branch"), Write("summary", {"claim": OWNER}), Write("status", "In progress")]
    return Outcome(7, tuple(writes))


def row8(facts, event):
    if state_of(facts) != "in-progress":
        return refuse("release needs an in-progress issue", 8)
    return Outcome(8, (Write("summary", {"release": True}), Write("status", "Todo")))


def row9(facts, event):
    if state_of(facts) != "in-progress" or not derivation.has_claim(facts):
        return refuse("request-review needs an active claim", 9)
    if not (facts.review_evidence or event.evidence):
        return refuse("no review evidence for a %s deliverable" % facts.deliverable, 9)
    return Outcome(9, (Write("status", "In review"), Write("summary", {"review_evidence": True})))


def row10(facts, event):
    if facts.deliverable != "verification" or state_of(facts) != "in-progress" or not derivation.has_claim(facts):
        return refuse("complete needs a claimed verification step", 10)
    if event.result not in ("pass", "fail") or not event.evidence:
        return refuse("a result needs evidence, for pass and for fail", 10)
    record = Write("summary", {"result": event.result})
    if event.result == "pass":
        return Outcome(10, (record, Write("status", "In review")))
    if event.failed_results + 1 >= FAILURE_CAP:
        return raise_request(facts, "repeated-failure", 10, record)
    steps = [Write("create_step", "Fix")] + ([Write("create_step", "Redeploy")] if event.needs_redeploy else [])
    return Outcome(10, (record, Write("status", "Todo"), Write("summary", {"release": True})) + tuple(steps))


def row11(facts, event):
    if state_of(facts) != "in-review":
        return refuse("row 11 applies to an issue in review", 11)
    if event.kind == "pr_closed_unmerged":
        if derivation.has_claim(facts.with_(pr="none")):
            return Outcome(11, (Write("status", "In progress"),))
        return raise_request(facts, "pr-closed-unmerged", 11)
    if event.kind == "status_changed" and event.status_to == "In progress":
        if event.actor != OWNER:
            return refuse("only the owner sends work back", 11)
        if not derivation.has_claim(facts):
            return raise_request(facts, "pr-closed-unmerged", 11)
        return Outcome(11, (Write("status", "In progress"),))
    accepted = event.merged or event.actor == OWNER or (event.acceptor and event.actor == MACHINE)
    if event.actor == MACHINE and event.produced_evidence:
        accepted = False  # nobody accepts a step they claimed or whose evidence they produced (D8)
    if facts.deliverable == "implementation" and not event.merged:
        accepted = False
    if facts.deliverable == "design" and not (event.merged or event.actor == OWNER or event.acceptor):
        accepted = False
    if not accepted:
        return refuse("the deliverable is not accepted by someone allowed to accept it", 11)
    writes = [Write("summary", {"accepted": "merged" if event.merged else event.actor})]
    if facts.pa_assigned:
        writes.append(Write("unassign_pa"))
    return Outcome(11, tuple(writes))


def row12(facts, event):
    if facts.closed:
        return refuse("a closed issue is not re-triaged", 12)
    if derivation.has_claim(facts):
        return raise_request(facts, "edited-while-claimed", 12)
    if event.split_changed and facts.status in SCHEDULED:
        return raise_request(facts, "split-changed", 12)
    return Outcome(12, (Write("summary", {"revision": "stale"}),))


def row13(facts, event):
    if event.kind == "pr_merged":
        if facts.closed:
            return refuse("the issue is already closed", 13)
        if event.reason == "pr-merged-unlinked":
            return raise_request(facts, "pr-merged-unlinked", 13)
        return raise_request(facts, "pr-merged-after-reopen", 13)
    if event.closure == "duplicate" and event.actor == TRIAGE:
        return Outcome(13, (Write("close", {"reason": "duplicate", "duplicate_of": event.duplicate_of}, judgment=True),
                            Write("unassign_pa")))
    if event.closure == "completed" and event.actor in (HUMAN, MACHINE) and not (event.acceptor or event.merged):
        return raise_request(facts, "unauthorized-close", 13, Write("reopen"), Write("status", event.status_from))
    if event.closure in ("completed", "not_planned", "duplicate"):
        writes = [Write("summary", {"closed": event.closure})]
        if facts.pa_assigned:
            writes.append(Write("unassign_pa"))
        return Outcome(13, tuple(writes))
    return refuse("no closure named", 13)


def row14(facts, event):
    if event.kind == "split":
        if not (facts.status in SCHEDULED and facts.triaged) or derivation.has_claim(facts):
            return refuse("split needs a scheduled, triaged parent with no claim", 14)
        return Outcome(14, (Write("create_steps", "from-split"), Write("steps_schedule")))
    if event.step_not_planned:
        return raise_request(facts, "step-not-planned", 14)
    if event.reopened_parent:
        return raise_request(facts, "parent-reopened", 14)
    if event.parent_closed:
        return raise_request(facts, "parent-closed", 14)
    if event.steps_done:
        if event.mode == "propose":
            return raise_request(facts, "parent-complete", 14)
        return Outcome(14, (Write("close", {"reason": "completed"}, judgment=True), Write("unassign_pa")))
    return refuse("the steps leave the parent as it is", 14)


def dispatch(facts, event):
    """The row an event belongs to, or None. The only place that maps events to rows."""
    kind = event.kind
    if kind in ("opened", "reopened"):
        return 1, row1
    if kind == "triage":
        return 2, row2
    if kind == "raise":
        return 3, row3
    if kind == "resolve":
        return 4, row4
    if kind == "status_changed":
        if event.status_to in SCHEDULED and event.status_from in (None, "Backlog"):
            return 5, row5
        if event.status_to == "Backlog" and event.status_from in SCHEDULED:
            return 6, row6
        if event.status_from == "In review" and event.status_to == "In progress":
            return 11, row11
        return None
    if kind == "claim":
        return 7, row7_claim
    if kind == "take":
        return 7, row7_take
    if kind == "release":
        return 8, row8
    if kind == "request_review":
        return 9, row9
    if kind == "pr_ready":
        return 9, row9_ready
    if kind == "complete":
        return 10, row10
    if kind == "pr_closed_unmerged":
        return 11, row11
    if kind == "edited":
        return 12, row12
    if kind in ("closed", "pr_merged"):
        if kind == "closed" and state_of(facts) == "in-review" and event.closure == "completed":
            return 11, row11
        return 13, row13
    if kind in ("steps_changed", "split"):
        return 14, row14
    return None


def row9_ready(facts, event):
    """G: a PR (or a design PR) marked ready. It moves the issue to In review, then triage re-derives (row 9)."""
    if event.actor != GITHUB:
        return refuse("only GitHub marks a pull request ready", 9)
    if state_of(facts) != "in-progress" or not derivation.has_claim(facts):
        return refuse("a ready PR moves only an in-progress issue with a claim to review", 9)
    return Outcome(9, (Write("status", "In review"), Write("summary", {"review_evidence": True})))


def transition(facts, event, stricter=None):
    """The outcome of `event` on `facts`: the row, its planned writes, or a refusal. Never writes anything."""
    if event.kind not in EVENT_KINDS:
        return refuse("no row of D4 allows %r" % (event.kind,))
    found = dispatch(facts, event)
    if found is None:
        return refuse("no row of D4 allows this event: %s" % describe(event))
    row, guard = found
    if stricter is not None:
        why = stricter.check(row, facts, event)
        if why:
            return refuse(why, row)
    return guard(facts, event)


def describe(event):
    detail = ", ".join("%s=%s" % (k, v) for k, v in (("from", event.status_from), ("to", event.status_to))
                       if v is not None)
    return "%s%s" % (event.kind, " (%s)" % detail if detail else "")


def for_mode(outcome, mode):
    """The writes `mode` makes, and the ones it only proposes (D9): `(made, proposed)`."""
    made = tuple(w for w in outcome.writes if not (w.judgment and mode == "propose"))
    proposed = tuple(w for w in outcome.writes if w.judgment and mode == "propose")
    return made, proposed
