"""The fixed phrases of the summary and the stub, in English (ADR D10, D17).

They cost no model. A template names its fields in braces; `render` fills them. No phrase shows a state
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

# The stub of an outsider's issue (D8): no model, no untrusted text.
STUB_SUMMARY = ("Outsider's issue. Triage does not read it, and no agent will work on it. "
                "Close it, or file your own issue from it.")


def render(templates, key, **fields):
    """Fill the phrase `key` of `templates` (one of the tables above) with `fields`."""
    return templates[key].format(**fields)
