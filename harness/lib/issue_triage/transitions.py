"""The D4 transition table of ADR 0001, as data.

Each row is one transition the writer may make. The writer refuses any other (ADR D4). The cell text is
the decision record's, word for word, so `issue-triage explain` prints what the ADR says and the tests
compare the two. A change to a row is an in-place update of the ADR and of this file, in one PR.

The `from_state` and `to_state` cells name derived states in backticks, or a description of the event.
The writer (R4) and the work protocol (R5) key their guards on `number`; the prose is the specification until they do.
"""

from collections import namedtuple

Transition = namedtuple("Transition", "number from_state to_state actor writes guard")

COLUMNS = ("#", "From", "To", "Actor", "Writes", "Guard")

# Actors (ADR D4): T triage, I an implementer, O the owner or a machine acceptor where the row allows it,
# H another human, G GitHub.
ACTORS = {
    "T": "triage (reconcile or a plan)",
    "I": "an implementer (claim, release, request-review, complete, take)",
    "O": "the owner, or a machine acceptor where the row allows it",
    "H": "another human",
    "G": "GitHub",
}

TRANSITIONS = (
    Transition(1, 'new or reopened', '`needs-triage`', 'G', 'Backlog, or the chosen status', 'None'),
    Transition(2, '`needs-triage`', '`ready-to-schedule`, or its derived state', 'T', "Full summary, including the split proposal; Backlog where no status; PA assigned where the move is PA's. An outsider's issue gets the stub summary and row 3 (`untrusted-unreviewed`)", 'Readiness evidence. A human-written issue gets the model pass (D16); an agent-created one gets deterministic validation and the duplicate check (D7)'),
    Transition(3, 'any open', '`waiting-pa`', 'T or I', 'Record the reason code in the summary; assign PA; a question is also a comment', 'A reason in the table applies, and the summary records no answer to the same condition with unchanged evidence (`inconsistent` is exempt). `stale-claim` after 14 days without activity; `repeated-failure` at 2 failed results of one verification'),
    Transition(4, '`waiting-pa`', 'its derived state', 'T', 'Record the answer; unassign PA where the writer assigned them', 'The reason is resolved: the act its reason code names, a comment by PA on a question, or PA unassigning themself ("seen, leave it"); or its condition no longer holds. An edit alone is not an answer'),
    Transition(5, 'status none or Backlog', 'status Todo or later', "O, or G by O's assignment; else H, G by someone else, or G from a non-owner's PR", "The owner's act: record the scheduler and the revision, unassign PA. Any other: revert to the previous status and row 3 (`unauthorized-schedule` or `started-before-scheduling`). A local run above autonomy `off` leaves an unattributable move alone", 'The revision equals the analyzed one. A machine identity never schedules'),
    Transition(6, 'status Todo or later', 'Backlog', 'O', 'Record it. Every open step of a parent returns to Backlog and its claim becomes void (D6). A step with an assignee, a linked branch or an open linked PR also gets row 3 (`parent-unscheduled`)', 'Unscheduling'),
    Transition(7, '`ready-for-implementation`, or any open for `take`', '`in-progress`', 'I `claim`, or I `take`', "`claim`: create the issue's linked branch (D6), record the claimant in the summary, In progress. `take`: the directive, Todo, the steps (row 14), then the same claim", "`claim`: no active claim, no open blocker or step, and a machine identity stays within the autonomy level and the issue's Risk (D15). `take`: the owner's directive after a permission prompt"),
    Transition(8, '`in-progress`', '`ready-for-implementation`', 'I `release`', 'Record the release in the summary: the branch stays and stops counting as a claim; Todo', 'None'),
    Transition(9, '`in-progress`', '`in-review`', 'I `request-review [--artifact <url>]`, or G (a PR or design PR marked ready), then T', 'In review; the summary links the evidence', 'An active claim and the review evidence. A linked PR by a machine identity or the owner records itself as the claim'),
    Transition(10, '`in-progress` (verification)', '`in-review`, or Todo', 'I `complete --result pass|fail --evidence <url>`', '`pass`: the result, In review. `fail`: the result, Todo, the claim released; the implementer creates the "Fix" Bug step through the command, and a "Redeploy" `operation` step where the repository needs one, under the parent, both Todo', 'An active claim; evidence for both results. At 2 failed results of one verification, no step is created and row 3 applies (`repeated-failure`)'),
    Transition(11, '`in-review`', '`closed` (Done), or `in-progress`', 'O (closes, or sets In progress for rework), or G (merge, or PR back to draft or closed unmerged), then T', 'Done: record the PR or acceptance, unassign PA. Rework: In progress. A changes-requested review changes only the next actor (D17)', 'Design: merged, or accepted by O. Implementation: merged. Verification: closed by O, never by the identity that claimed it or produced its evidence. Rework needs an active claim; else row 3 (`pr-closed-unmerged`)'),
    Transition(12, 'any open', '`needs-triage`', 'T', 'Mark the revision stale', 'The revision changed. Claimed: status kept and row 3 (`edited-while-claimed`). A scheduled parent whose proposed split changed: row 3 (`split-changed`)'),
    Transition(13, 'any', '`closed`, or `needs-triage`', 'O, H, G, T', 'A closure: unassign PA. An exact duplicate (D7): Duplicate with `duplicate_issue_id`. A Done closure by H: reopen with the previous status and row 3 (`unauthorized-close`). A duplicate closure whose post-write check fails: reopen and explain. A linked PR merged after a reopen, with the issue still open: row 3 (`pr-merged-after-reopen`); a claimed branch merged with no PR link: row 3 (`pr-merged-unlinked`)', 'Not planned and Duplicate closures by H stay. A Done closure counts only from the owner, a merge (row 11) or a machine acceptor'),
    Transition(14, 'parent and its steps', '`closed` (Done), `blocked`, or `waiting-pa`', 'T, or I `split`', "`split`: create each step from the parent's recorded split (the implementer's command): summary, Todo, sub-issue link, `blocked_by` order; open steps in Backlog return to Todo instead. The parent closes when every step is Done or Duplicate (in `mode: propose`: a proposal and row 3, `parent-complete`)", 'Scheduled by O or a directive; revision unchanged; no active claim on the parent. A step Not planned: row 3 (`step-not-planned`). A parent reopened after its last step closed: row 3 (`parent-reopened`). A parent closed with open steps: row 3 (`parent-closed`) on each'),
)


def rows():
    """The table as rows of strings, in the ADR's column order."""
    return [[str(t.number)] + list(t[1:]) for t in TRANSITIONS]
