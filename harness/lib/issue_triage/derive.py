"""Derivation of D3's nine states from an issue's facts, with precedence, inconsistencies and the next actor.

`Facts` is the flat, primitive input of the whole rules layer: everything D3 reads, already resolved from
GitHub's data and the summary (`facts.py` builds it; the enumeration test builds every
combination of it). `derive` is pure and total: it returns the first rule, in D3's order, that matches,
and `RULES` is the ordered table the enumeration test checks against the function.

Nothing here reads or writes GitHub.
"""

from collections import namedtuple
from dataclasses import dataclass, replace

from .vocabulary import CLOSED_STATUSES, STATE_NAMES

REQUESTS = ("none", "open", "answered")      # PA's request in the summary (D3): none, raised, or answered
PULLS = ("none", "draft", "ready")           # the trusted linked PR that is open (D5, D6)
MAPPINGS = ("managed", "unmanaged", "unmapped")  # the type's category; `unmapped` has no entry (D2)
OWNER_ACTOR, IMPLEMENTER, AUTOMATED_REVIEWER, MACHINE_APPROVER = (
    "owner", "implementer", "automated-reviewer", "machine-approver")


@dataclass(frozen=True)
class Facts:
    """What D3 derives a state from. `status` is a D3 status name (through `statuses.Adapter`), or None."""

    status: object = None
    closed: bool = False
    mapping: str = "managed"
    request: str = "none"
    request_reason: object = None
    pa_assigned: bool = False
    pa_assigned_by_writer: bool = False
    blocked_by_open: bool = False
    sub_issues_open: bool = False
    claim: bool = False            # a recorded claim: the issue's linked branch that is not released (D6)
    pr: str = "none"               # a trusted, open, linked PR (D5): none, draft or ready
    deliverable: object = None
    review_evidence: bool = False  # per deliverable; see `review_evidence`
    triaged: bool = False          # a valid summary for the current revision, not a stub (D3)
    reopened: bool = False         # reopened since the last run
    readiness: str = "ready"       # D17's verdict for the linked PR
    machine_acceptor: bool = False  # a machine identity may accept this review within D15's level
    unknown_status: bool = False   # the adapter could not place the status: inconsistent (D3)
    scheduled_recorded: bool = False  # the summary records the owner's scheduling act (D3, row 5)

    def with_(self, **changes):
        return replace(self, **changes)


def has_claim(facts):
    """An active claim (D6): a recorded one, or a trusted open linked PR, which records itself as the claim."""
    return facts.claim or facts.pr != "none"


def review_evidence(deliverable, pr="none", design_comment=False, latest_result=None):
    """D3's review evidence for a deliverable.

    `design`: an open, ready design PR, or the design comment `request-review --artifact` recorded.
    `implementation`: an open, ready, linked PR. `verification`: the latest recorded result is `pass`.
    `operation`: never reviewed (the owner performs it). Not known yet (None: no `## Deliverable` section, and no
    triage has recorded one): an open, ready, linked PR, because that is what made GitHub set In review (#519).
    """
    if deliverable is None:
        return pr == "ready"
    if deliverable == "design":
        return pr == "ready" or design_comment
    if deliverable == "implementation":
        return pr == "ready"
    if deliverable == "verification":
        return latest_result == "pass"
    return False


def inconsistencies(facts):
    """The inconsistent combinations of D3 that `facts` holds, by code. The writer never creates them."""
    found = []
    if facts.unknown_status:
        found.append("unknown-status")
    if facts.status == "In progress" and facts.blocked_by_open:
        found.append("in-progress-with-blocker")
    if facts.status == "In progress" and not has_claim(facts):
        found.append("in-progress-without-claim")
    if facts.status == "In review" and not facts.review_evidence:
        found.append("in-review-without-evidence")
    if facts.closed and facts.pa_assigned_by_writer:
        found.append("closed-and-assigned")
    return found


# D3's rules in precedence order: the first that matches is the state. Each is `(state, predicate)`.
# `closed-and-assigned` is named but does not matter here: a closed issue is `closed` first.
RULES = (
    ("closed", lambda f: f.closed or f.status in CLOSED_STATUSES),
    ("unmanaged", lambda f: f.mapping == "unmanaged"),
    ("waiting-pa", lambda f: f.request == "open" and f.pa_assigned),
    ("needs-triage", lambda f: (not f.triaged or f.reopened or f.mapping == "unmapped"
                                or any(code != "closed-and-assigned" for code in inconsistencies(f)))),
    ("blocked", lambda f: f.blocked_by_open or f.sub_issues_open),
    ("ready-to-schedule", lambda f: f.status in (None, "Backlog")),
    ("ready-for-implementation", lambda f: f.status == "Todo" and not has_claim(f)),
    ("in-progress", lambda f: f.status in ("Todo", "In progress") and has_claim(f)),
    ("in-review", lambda f: f.status == "In review" and f.review_evidence),
)
assert tuple(name for name, _ in RULES) == STATE_NAMES, "RULES must follow the ADR's state order"

NextActor = namedtuple("NextActor", "actor unknown")


def next_actor(facts):
    """Who has the move inside `in-review` (D17). Readiness only decides it where a ready PR is reviewed.

    A design comment and a verification name the owner, or a machine approver where D15 allows. `unknown`
    readiness names the owner with the flag set: it errs toward the owner's attention, never toward autonomy.
    """
    owner = MACHINE_APPROVER if facts.machine_acceptor else OWNER_ACTOR
    if facts.pr != "ready":
        return NextActor(owner, False)
    verdict = facts.readiness
    if verdict == "needs-implementer":
        return NextActor(IMPLEMENTER, False)
    if verdict == "pending-automated":
        return NextActor(AUTOMATED_REVIEWER, False)
    if verdict == "unknown":
        return NextActor(OWNER_ACTOR, True)
    return NextActor(owner, False)


Derivation = namedtuple("Derivation", "state precedence inconsistent next_actor")


def derive(facts):
    """The one state `facts` derive: the first matching rule of `RULES` (D3)."""
    for precedence, (name, matches) in enumerate(RULES, 1):
        if matches(facts):
            actor = next_actor(facts) if name == "in-review" else None
            return Derivation(name, precedence, tuple(inconsistencies(facts)), actor)
    raise AssertionError("no rule of D3 matches %r" % (facts,))  # the enumeration test proves it unreachable


def is_pa_move(derivation):
    """True when the move needs PA's direct action, so PA is assigned (D3): `waiting-pa`, or `in-review` with the
    owner next. `ready-to-schedule` is not: PA pulls from the Backlog when PA chooses (PA, 2026-12-13, #237)."""
    if derivation.state == "waiting-pa":
        return True
    return derivation.state == "in-review" and derivation.next_actor.actor == OWNER_ACTOR
