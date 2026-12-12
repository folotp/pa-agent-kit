"""States, statuses, deliverables, categories, the priority rubric, Risk, autonomy, trust and the marker (ADR D2, D3, D8, D10, D15)."""

from collections import namedtuple

# --- Statuses (D3). Matched by id or category through one adapter, never by name; these are the names
# the guide and the summaries use.
OPEN_STATUSES = ("Backlog", "Todo", "In progress", "In review")
CLOSED_STATUSES = ("Done", "Not planned", "Duplicate")
STATUS_MEANING = {
    "Backlog": "not scheduled",
    "Todo": "scheduled",
    "In progress": "being worked on",
    "In review": "waiting for review or acceptance",
    "Done": "delivered or accepted",
    "Not planned": "refused",
    "Duplicate": "closed in favour of another issue",
}

# --- Derived states (D3). Exactly one applies: the first rule, in `precedence` order, that matches.
# `headline` is the English headline template (phrases.py holds the full table);
# `headline_start` and `who_acts` are the two columns the guide repeats (guide section 1).
State = namedtuple("State", "precedence name rule headline headline_start who_acts")

STATES = (
    State(1, "closed", "Closed", "CLOSED: <reason>", "CLOSED", "Nobody"),
    State(2, "unmanaged", "The type maps to `unmanaged`", "Not triaged here", "Not triaged here",
          "Your own process"),
    State(3, "waiting-pa", "The summary records an open request to PA, and PA is assigned",
          "YOUR MOVE: <reason in plain words>", "YOUR MOVE", "You"),
    State(4, "needs-triage", "Not triaged for the current revision, reopened since the last run, or inconsistent",
          "Triage is pending", "Triage is pending", "Triage"),
    State(5, "blocked", "An open blocker, or open sub-issues", "Waiting for: #a, #b (<n> of <m> done)",
          "Waiting for: #a, #b", "Whoever finishes those"),
    State(6, "ready-to-schedule", "Backlog", "YOUR MOVE: schedule it, or close it",
          "YOUR MOVE: schedule it, or close it", "You"),
    State(7, "ready-for-implementation", "Todo, no active claim", "Scheduled: nobody has started",
          "Scheduled: nobody has started", "Any implementer"),
    State(8, "in-progress", "Todo or In progress, with an active claim",
          "In progress: <claimant> since <date>", "In progress", "The implementer"),
    State(9, "in-review", "In review, with the review evidence for its deliverable",
          "By next actor (D17): YOUR REVIEW: <what> (#PR, design or result); or \"In review: fixing findings\"; "
          "or \"In review: automated review pending\"", "YOUR REVIEW", "You or a machine acceptor"),
)
STATE_NAMES = tuple(s.name for s in STATES)

# --- Deliverables (D3): every triaged issue has one.
Deliverable = namedtuple("Deliverable", "name ends_when review_evidence")

DELIVERABLES = (
    Deliverable("design", "Its PR merges, or the owner or a machine acceptor closes it after accepting the design comment",
                "An open, ready design PR, or the design comment recorded by `request-review --artifact`"),
    Deliverable("implementation", "Its PR merges", "An open, ready, linked PR"),
    Deliverable("operation", "A deployment or a tag push. In v1 the owner performs it and closes it as Done, and the closure is "
                "its record. A machine performer belongs to #268. A version-bump PR is an `implementation`",
                "Not reviewed: an owner-performed operation is PA's move (`owner-operation`) once it is "
                "scheduled and has no open blocker; while blocked it derives `blocked`"),
    Deliverable("verification", "`complete --result pass`, accepted by the owner or a machine acceptor",
                "The **latest** result recorded for it is `pass`"),
)
DELIVERABLE_NAMES = tuple(d.name for d in DELIVERABLES)

# --- Categories (D2): the core category each enabled native type maps to.
Category = namedtuple("Category", "name meaning readiness_evidence")

CATEGORIES = (
    Category("defect", "Behaviour violated, or a live system failed", "Reproduction or observed impact"),
    Category("change", "A new or changed capability", "The problem and the outcome wanted"),
    Category("work", "Chores, maintenance, migrations, investigations", "A scope"),
    Category("unmanaged", "Not triaged here", "None"),
)
CATEGORY_NAMES = tuple(c.name for c in CATEGORIES)

# --- Priority rubric (D2): the options of the owner's single-select Priority field, with GitHub's
# default names. Triage maps each configured option onto one of these four levels.
PriorityLevel = namedtuple("PriorityLevel", "name former decision")

PRIORITY_LEVELS = (
    PriorityLevel("Urgent", "P0", "Interrupt current work: immediate material harm, or an essential function "
                  "unavailable without a workable alternative"),
    PriorityLevel("High", "P1", "Ahead of ordinary work: substantial impact, a material blocker, or a deadline "
                  "with a concrete consequence"),
    PriorityLevel("Medium", "P2", "The normal course of work: value established"),
    PriorityLevel("Low", "P3", "When capacity permits: limited impact, flexible timing, or a good workaround"),
)
PRIORITY_LEVEL_NAMES = tuple(p.name for p in PRIORITY_LEVELS)

# --- Trust (D8): the owner and the machine identities of the configuration are trusted; everyone else
# is an outsider, whatever their repository permission.
TRUST_TIERS = ("trusted", "outsider")
# The provenance of each evidence item (D8): who wrote it. The first two are trusted.
OWNER, MACHINE, OUTSIDER = "owner", "machine", "outsider"
TRUSTED = (OWNER, MACHINE)
# `approve_untrusted` is reserved: nobody holds it in v1. A machine acceptor never holds `schedule`.
CAPABILITIES = ("schedule", "accept_design", "accept_verification", "approve_untrusted")

# --- Risk and autonomy (D2, D15). The Risk field has three options; the autonomy level is the highest
# Risk a machine identity may claim or accept on its own. `off` allows none.
RISK_LEVELS = ("Low", "Medium", "High")
AUTONOMY_LEVELS = ("off", "low", "medium", "high")

# --- In review (D17): who has the move.
NEXT_ACTORS = ("owner", "implementer", "automated-reviewer", "machine-approver", "none")
READINESS_VERDICTS = ("ready", "needs-implementer", "pending-automated", "unknown")

# --- Marker (D10): the first line of the one comment that triage reads, written only by a machine identity.
MARKERS = {
    "summary": "<!-- harness-triage:summary v1 rev=N -->",
}

# --- Task classes of the model steps (D16): core constants, not variables.
TaskClass = namedtuple("TaskClass", "name family effort max_turns")

TASK_CLASSES = (
    TaskClass("CLASSIFY", "haiku", "low", 1),
    TaskClass("JUDGE", "sonnet", "medium", 1),
)
