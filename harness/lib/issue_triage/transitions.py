"""The D4 transition table of ADR 0001, as data.

Each row is one transition the writer may make. The writer refuses any other (ADR D4). The cell text is
the decision record's, word for word, so `issue-triage explain` prints what the ADR says and the tests
compare the two. A change to a row is an in-place update of the ADR and of this file, in one PR.

The `from_state` and `to_state` cells name derived states in backticks, or a description of the event.
Later sessions key their guards on `number`; the prose is the specification until they do.
"""

from collections import namedtuple

Transition = namedtuple("Transition", "number from_state to_state actor writes guard")

COLUMNS = ("#", "From", "To", "Actor", "Writes", "Guard")

# Actors (ADR D4): T triage, I an implementer, O the owner or an approver holding the capability the
# row needs, H another human, G GitHub.
ACTORS = {
    "T": "triage (reconcile or a plan)",
    "I": "an implementer (claim, release, request-review, complete, take)",
    "O": "the owner or an approver holding the capability the row needs",
    "H": "another human",
    "G": "GitHub",
}

TRANSITIONS = (
    Transition(1, 'new or reopened', '`needs-triage`', 'G', 'Backlog, or the chosen status', 'None'),
    Transition(2, 'any open', '`waiting-pa`', 'T or I', "Add `waiting:pa`, with a reason code; remove `waiting:reporter` if present, so one hold remains (the summary keeps the reporter's open question); nothing else", 'A reason in the table applies, and the summary records no owner answer to the same condition with unchanged evidence (`inconsistent` is exempt)'),
    Transition(3, '`needs-triage`, status none or Backlog', '`ready-to-schedule`', 'T', 'Backlog; full summary, including the split proposal', 'Readiness evidence; repository guards. Migrated issues: "scope pending"'),
    Transition(4, '`needs-triage`, status Todo or later', 'its derived state', 'T', 'Summary only, status kept; re-bind the analyzed revision', "The scheduling was recorded (D3); a trusted author, or an approver's approval bound to this revision (D8). `waiting:pa` (`split-changed`) when the proposed split changed"),
    Transition(5, '`needs-triage` or `ready-to-schedule`', '`ready-for-implementation`', 'T', 'Todo (`mode: propose`: a proposal)', "`schedule: auto`; trusted author, and a human at the issue's provenance root (an agent-created issue never schedules itself); no proposed split (the owner schedules a parent, then row 13 runs); no hold; triaged"),
    Transition(6, '`needs-triage`', '`blocked`', 'T or I', 'A `blocked_by` link (`mode: propose`, T: a proposal)', 'The blocker is an issue'),
    Transition(7, '`needs-triage`', '`closed` (Duplicate)', 'T', 'Duplicate with `duplicate_issue_id` (`mode: propose`: a close suggestion where approvals are on, V17, else a proposal)', 'D7'),
    Transition(8, '`waiting-reporter`', '`needs-triage`', 'T', 'Remove the label', 'The reporter replied or edited after the question'),
    Transition(9, '`waiting-pa`', 'its derived state', 'T', 'Remove the label if still present; record the answer', 'The reason is resolved: the act its reason code names (for example scheduling with `approve_untrusted` for `untrusted-unreviewed`, a type mapping for `unmapped-type`) or its condition no longer holds; or the owner removed the label, an explicit "seen, leave it". A comment or an edit alone is not an answer'),
    Transition(10, '`blocked`', 'its derived state', 'T', 'None', 'Every blocker closed as Done (Not planned: row 2, `blocker-not-planned`; Duplicate: a proposal to move the edge)'),
    Transition(11, 'status none or Backlog', 'status Todo or later', "O, or G by O's assignment", 'Record the scheduler and the revision; on a parent with a split, row 13 follows', 'The revision equals the analyzed one'),
    Transition(12, 'status none or Backlog', 'status Todo or later', "H, G by someone without `schedule`, or G from a non-owner's PR", 'Revert to the previous status; row 2 (`unauthorized-schedule` or `started-before-scheduling`)', '—'),
    Transition(13, 'a scheduled parent with a recorded split', '`blocked`', 'T, or I `take`', "Create each step from the parent's summary: marker, summary, status Todo, sub-issue link, `blocked_by` order. Existing open writer-created steps in Backlog return to Todo instead, and lose a `parent-unscheduled` hold; closed steps are left alone. Deterministic, no model", 'Scheduled by O or a directive; revision unchanged; no active claim on the parent'),
    Transition(14, 'status Todo or later', 'Backlog', 'O', 'Record it. The writer returns every open writer-created step (Todo, In progress or In review) to Backlog, and their claims become void (D6). A step with a human assignee or an open linked PR also gets row 2 (`parent-unscheduled`), so the owner decides what happens to that work', 'Unscheduling'),
    Transition(15, 'any open, not closed', '`in-progress`', 'I `take`', 'Directive record, Todo, row 13 if needed, a claim, In progress', "The owner's directive after a permission prompt (D6)"),
    Transition(16, '`ready-for-implementation`', '`in-progress`', 'I `claim`', 'Claim record; In progress; a linked branch where possible', 'D6'),
    Transition(17, '`ready-for-implementation`', '`in-progress` or `in-review`', 'G (a linked PR by a trusted author or machine identity), then T', 'T records the PR as an active claim', 'Scheduled'),
    Transition(18, '`in-progress`', '`ready-for-implementation`', 'I `release`', "Release record, naming the claim's linked branch, which then stops counting as a claim (D6); Todo", 'None'),
    Transition(19, '`in-progress`', '`in-review`', 'I `request-review [--artifact <url>]`, or G (a PR or design PR marked ready), then T', 'In review; the summary links the evidence', 'An active claim and the review evidence'),
    Transition(20, '`in-progress` (verification)', '`in-review`, or `closed` (Done)', 'I `complete --result pass --evidence <url>`', 'Result in the summary; In review. Under `schedule: auto`, still In review: a verification is always accepted by an approver', 'An active claim'),
    Transition(21, '`in-progress` (verification)', '`blocked`', 'I `complete --result fail --evidence <url>`', 'Result in the summary; status Todo; claim released. The writer creates a "Fix" Bug step and, when the repository needs one, a "Redeploy" `operation` step under the parent, both Todo. A verification without a parent gets them as top-level issues, Todo, linked as related. The redeploy step is `blocked_by` the fix; the verification is `blocked_by` both', "An active claim; evidenced failure (PA, 2026-12-07). The summary counts this verification's failed results: at `TRIAGE_MAX_VERIFY_FAILURES` (default 2), no step is created and row 2 applies (`repeated-failure`)"),
    Transition(22, '`in-review`', '`closed` (Done)', 'O (closes), or G (merge), then T', 'Remove holds; record the PR or acceptance', 'Design: merged, or accepted by O. Implementation: merged. Verification: closed by O'),
    Transition(23, '`in-review`', '`in-progress`', 'O (In progress: rework), or G (PR back to draft or closed unmerged), then T. A changes-requested review is not this row: it changes only the next actor (D17)', 'In progress', 'An active claim; else row 2 (`pr-closed-unmerged`)'),
    Transition(24, 'any open', '`needs-triage`', 'T', 'Remove holds; mark the revision stale', 'The revision changed. Untrusted author, scheduled: approval revoked, back to Backlog, and its writer-created steps follow row 14 (Backlog, claims void, `parent-unscheduled` where work exists) and lose the inherited approval. Claimed: approval revoked if untrusted, status kept, row 2 (`edited-while-claimed`)'),
    Transition(25, 'parent, every step closed', '`closed` (Done)', 'T', 'Close the parent. In `mode: propose`: a proposal, and row 2 (`parent-complete`) so the owner accepts or reopens work', 'Every step is Done or Duplicate; the parent has no deliverable of its own; not reopened since its last step closed (else row 2, `parent-reopened`)'),
    Transition(26, 'parent, a step Not planned', '`waiting-pa`', 'T', 'Row 2 (`step-not-planned`)', 'Every step closed'),
    Transition(27, 'parent closed with open steps', '(steps) `waiting-pa`', 'T', 'Row 2 (`parent-closed`) on each open step', '—'),
    Transition(28, 'any open', '`waiting-pa`', 'T', 'Row 2 (`pr-merged-after-reopen`)', 'A linked PR merged after the last reopen'),
    Transition(29, '`closed` (Duplicate by triage)', '`needs-triage`', 'T', 'Reopen; explain', "D7's post-write check failed"),
    Transition(30, 'any', '`closed`', 'O, H, G, D7', 'Remove holds', 'Any closure, except a Done closure by H: that is row 32'),
    Transition(31, '`waiting-pa` (`owner-operation`)', '`blocked`', 'T', 'Remove `waiting:pa`', 'An open blocker appeared on the operation step; row 2 raises the hold again once it is unblocked'),
    Transition(32, '`closed` (Done) by H', '`needs-triage`', 'T', 'Reopen with the previous status; row 2 (`unauthorized-close`)', "A Done closure by someone without the deliverable's capability (D8), not by a merge (row 22). Not planned and Duplicate closures by H stay (row 30)"),
    Transition(33, '`needs-triage`', '`waiting-reporter`', 'T', 'Add `waiting:reporter`; the summary asks the reporter one question', 'A required fact (form or readiness) is missing and only the reporter can supply it; status Backlog; no `waiting:pa`. The sweep finds the reply (no reporter-reply trigger in v1, decision 9)'),
)


def rows():
    """The table as rows of strings, in the ADR's column order."""
    return [[str(t.number)] + list(t[1:]) for t in TRANSITIONS]
