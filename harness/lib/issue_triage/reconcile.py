"""The reconcile planner (ADR D4, D9): for a derived state and a mode, the writes it would make. None is made.

Reconcile is the part of triage that needs no judgment: it closes the gap between what GitHub shows and what
the summary records. In order, it
  1. unassigns PA from a closed issue the writer assigned;
  2. records PA's answer to an open request (row 4), and re-derives the state from that;
  3. fixes or raises each inconsistent combination (D3);
  4. raises a request the facts already imply: an unmapped type, an operation only the owner performs, a
     claim silent for 14 days (row 3);
  5. plans the triage of an issue that needs it (row 2), whose model-written part is a proposal in `propose`;
  6. applies PA's assignment rule for the state it ends in.

`plan` is pure. Each step is an `rules.Outcome`, so a step carries its D4 row; `for_mode` splits the writes
into those `mode` makes and those it only proposes (D9). When the evidence is incomplete, the dependent
writes are withheld (D11) and the plan says so.
"""

from collections import namedtuple

from . import assignment, derive
from .rules import STALE_CLAIM_DAYS, Event, Outcome, Write, for_mode, raise_request, transition

Reconciled = namedtuple("Reconciled", "state steps made proposed withheld facts")


def project(facts, outcome):
    """`facts` as they will be after `outcome`'s PA, request and status writes (what the next step sees)."""
    changes = {}
    kinds = [w.kind for w in outcome.writes]
    if outcome.request:
        changes.update(request="open", request_reason=outcome.request, pa_assigned=True,
                       pa_assigned_by_writer=facts.pa_assigned_by_writer or not facts.pa_assigned)
    for write in outcome.writes:
        if write.kind == "summary" and "answer" in (write.value or {}):
            gone = write.value["answer"] == "condition-gone"  # nobody answered: the condition went away, so it may return
            changes.update(request="none", request_reason=None) if gone else changes.update(request="answered")
        if write.kind == "summary" and (write.value or {}).get("state") == "triaged":
            changes.update(triaged=True, reopened=False)  # the summary for the current revision (a stub never counts, D3)
        if write.kind == "summary" and (write.value or {}).get("release"):
            changes["claim"] = False
        if write.kind in ("status", "restore_status"):
            changes["status"] = write.value
    if "unassign_pa" in kinds:
        changes.update(pa_assigned=False, pa_assigned_by_writer=False)
    elif "assign_pa" in kinds and not facts.pa_assigned and "pa_assigned" not in changes:
        changes.update(pa_assigned=True, pa_assigned_by_writer=True)
    if "reopen" in kinds:   # row 13's revert of an unauthorized closure
        changes["closed"] = False
    elif "close" in kinds:  # row 13's duplicate, row 14's parent
        changes["closed"] = True
    return facts.with_(**changes) if changes else facts


def expected_request(facts, idle_days):
    """The reason code the facts already imply, or None (row 3)."""
    if facts.mapping == "unmapped":
        return "unmapped-type"
    if (facts.deliverable == "operation" and facts.status in ("Todo", "In progress")
            and not (facts.blocked_by_open or facts.sub_issues_open)):
        return "owner-operation"
    if derive.has_claim(facts) and facts.status in ("Todo", "In progress") and idle_days >= STALE_CLAIM_DAYS:
        return "stale-claim"
    return None


def condition_gone(facts, derivation, idle_days):
    """`"condition-gone"` when the open request was raised for a condition the facts no longer show (D4 row 4).

    Only conditions the planner derives itself can disappear on their own; a question or a failure stays open
    until PA answers it.
    """
    reason = facts.request_reason
    if reason == "inconsistent":
        return "condition-gone" if not derivation.inconsistent else None
    if reason in ("unmapped-type", "owner-operation", "stale-claim"):
        return "condition-gone" if expected_request(facts, idle_days) != reason else None
    return None


def fix_inconsistency(facts, code):
    """The write that fixes an inconsistent combination without judgment, or None for PA's move (D3)."""
    if code == "in-progress-without-claim":
        return Outcome(8, (Write("summary", {"release": True}), Write("status", "Todo")))
    if code == "in-review-without-evidence" and derive.has_claim(facts):
        return Outcome(11, (Write("status", "In progress"),))
    if code == "closed-and-assigned":
        return Outcome(13, assignment.unassign_writes())
    return None


def plan(facts, mode, idle_days=0, resolution=None, outsider=False, complete=True, readiness_evidence=True,
         triage=True):
    """The reconcile plan for `facts` in `mode` (`propose` or `apply`): `Reconciled`. Nothing is performed.

    `readiness_evidence` is row 2's guard: False when the triage found the issue not ready, so row 2 asks PA.
    `triage` False leaves an issue that needs triage pending: its judgment needs a model, and none ran (D16).
    """
    before = derive.derive(facts)
    if not complete:
        return Reconciled(before.state, (), (), (), "evidence incomplete: dependent writes are withheld", facts)
    steps, current = [], facts

    def add(outcome):
        nonlocal current
        steps.append(outcome)
        if not outcome.refused:
            current = project(current, outcome)

    if before.state == "closed":
        if "closed-and-assigned" in before.inconsistent:
            add(fix_inconsistency(facts, "closed-and-assigned"))
        return finish(before, steps, mode, current)

    if facts.request == "open":
        found = resolution or ("unassigned" if not facts.pa_assigned else None) or condition_gone(facts, before, idle_days)
        if found:
            add(transition(facts, Event("resolve", actor="triage", resolution=found)))

    for code in before.inconsistent:
        fixed = fix_inconsistency(current, code)
        if fixed:
            add(fixed)
        elif current.request != "open":
            add(raise_request(current, "inconsistent"))

    implied = expected_request(current, idle_days)
    new_reason = current.request == "none" or (current.request == "answered" and current.request_reason != implied)
    if implied and new_reason and not any(o.request for o in steps if not o.refused):
        add(transition(current, Event("raise", actor="triage", reason=implied, idle_days=idle_days,
                                      evidence_changed=current.request_reason != implied)))  # a new condition, not PA's answered one

    after = derive.derive(current)
    if triage and after.state == "needs-triage" and not after.inconsistent and current.mapping != "unmapped":
        add(transition(current, Event("triage", actor="triage", outsider=outsider,
                                      readiness_evidence=readiness_evidence)))
        after = derive.derive(current)

    moves = assignment.plan(current, after)
    if moves:
        add(Outcome(None, moves))
    return finish(derive.derive(current), steps, mode, current)


def finish(final, steps, mode, facts):
    made, proposed = [], []
    for outcome in steps:
        if outcome.refused:
            continue
        step_made, step_proposed = for_mode(outcome, mode)
        made += step_made
        proposed += step_proposed
    return Reconciled(final.state, tuple(steps), tuple(made), tuple(proposed), None, facts)

