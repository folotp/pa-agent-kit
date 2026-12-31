"""The fixed phrases of the summary and the stub, in English (ADR D10, D17).

They cost no model. A template names its fields in braces, for `str.format`. No phrase shows a state
name, a reason code, a V#, a D# or a W# (the reason's own plain text stands in for the code). There is no
notification phrase: PA's assignment is the notification (D10).
"""

# Headline per state (D3) and per next actor inside `in-review` (D17). `in-review.owner` serves the owner
# and a machine acceptor.
HEADLINES = {
    "closed": "CLOSED: {reason}",
    "unmanaged": "Not triaged here",
    "waiting-pa": "YOUR MOVE: {reason}",
    "needs-triage": "Triage is pending",
    "blocked": "Waiting for: {blockers} ({done} of {total} done)",
    "ready-to-schedule": "YOUR MOVE: schedule it, or close it",
    "ready-for-implementation": "Scheduled: nobody has started",
    "in-progress": "In progress: {claimant} since {date}",
    "in-review.owner": "YOUR REVIEW: {what} (#{pr})",
    "in-review.implementer": "In review: fixing findings (#{pr})",
    "in-review.automated-reviewer": "In review: automated review pending (#{pr})",
    "in-review.unknown": "YOUR REVIEW: readiness unknown (#{pr})",
}

# What the owner reviews, by deliverable (the `{what}` of the in-review headline).
REVIEW_WHAT = {"design": "design", "implementation": "pull request", "verification": "verification result"}

# The labels of the summary's first lines (D10).
SUMMARY_LABELS = {"why": "Why", "do_next": "Do next", "since": "Since", "proposed": "Proposed",
                  "history": "History", "details": "Details for tools"}

# "Do next" per state (D10), for the states whose move is not a reason's: one line, the one action and where.
# A `waiting-pa` summary takes its "Do next" from the reason (reasons.py), an in-review one from DO_NEXT_REVIEW.
DO_NEXT = {
    "closed": "Nothing: the issue is closed.",
    "unmanaged": "Nothing: triage does not manage this type of issue.",
    "needs-triage": "Nothing: triage runs again on the next event.",
    "blocked": "Finish the issues it waits for, or remove the link in the issue's sidebar.",
    "ready-to-schedule": "Move it to Todo in the issue's sidebar to schedule it, or close it.",
    "ready-for-implementation": "Nothing: an implementer claims it with the issue command.",
    "in-progress": "Nothing: the implementer will ask for a review.",
}
DO_NEXT_REVIEW = {
    "owner": "Review it, then close the issue as Done, or move it back to In progress for rework.",
    "implementer": "Nothing: the implementer is fixing the review's findings.",
    "automated-reviewer": "Nothing: wait for the automated review.",
    "machine-approver": "Nothing: a machine reviewer holds the review.",
}
# "Why" per state (D10), for the states that are not a reason's.
WHY = {
    "closed": "The issue is closed.",
    "unmanaged": "Its type is outside this repository's triage.",
    "needs-triage": "The issue changed or has not been read yet.",
    "blocked": "It waits for other issues.",
    "ready-to-schedule": "It is triaged and waits for you to schedule it.",
    "ready-for-implementation": "You scheduled it and nobody has started.",
    "in-progress": "Someone is working on it.",
    "in-review": "The work is done and waits for a review.",
}
# An issue whose judgment the daily cap stopped (#522): the lines of `needs-triage`, and the sentence that follows
# the "Why" of any other open state. `retry` is the day after the cap was reached. More issues can wait than one day
# retries, so the phrases never promise that day itself.
CAPPED_WHY = "The daily limit of {limit} AI calls was reached on {day}."
CAPPED_DO_NEXT = "Nothing: triage tries again by itself from {retry} (UTC), longest waiting first."
CAPPED_NOTE = "The daily limit of AI calls was reached: triage judges the latest change from {retry} (UTC)."
# The columns of the summary's one-row table (D10).
TABLE_COLUMNS = ("Type", "Priority", "Risk", "Area", "Delivers", "Steps", "Blocked by", "Duplicates")

# The stub of an outsider's issue (D8): no model, no untrusted text.
STUB_SUMMARY = ("Outsider's issue. Triage does not read it, and no agent will work on it. "
                "Close it, or file your own issue from it.")
