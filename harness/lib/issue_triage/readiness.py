"""The readiness stub of D17: a linked PR's verdict, until #218's readiness function replaces it.

Triage runs this in its own process, from the synced core. Its verdict is bound to the PR's `head_sha`
and recomputed on every run: a stored result for another head is stale (`current`), and a check run, a
status or a comment that says "ready" is never an input, because a PR's own workflow could fake one.
The stub decides from GitHub's reviews alone: an outstanding changes-requested review gives
`needs-implementer`, a failed read gives `unknown`, anything else `ready`. #218 adds `pending-automated`
and the other reasons; the result's shape is the contract and does not change.
"""

from .vocabulary import READINESS_VERDICTS

# Review states that settle a reviewer's standing opinion. A COMMENTED review changes nothing.
SETTLING = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")


def outstanding_changes_requested(reviews):
    """True when some reviewer's latest settling review requests changes (GitHub's own review decision)."""
    standing = {}
    for review in sorted(reviews, key=lambda item: item.get("id", 0)):
        user = (review.get("user") or {}).get("id")
        if review.get("state") in SETTLING and user is not None:
            standing[user] = review["state"]
    return "CHANGES_REQUESTED" in standing.values()


def stub(pr, head_sha, reviews):
    """`{pr, head_sha, verdict, reasons[]}` for one linked PR. `reviews` is None when the read failed."""
    if reviews is None:
        verdict, reasons = "unknown", ["the pull request's reviews could not be read"]
    elif outstanding_changes_requested(reviews):
        verdict, reasons = "needs-implementer", ["a review requests changes"]
    else:
        verdict, reasons = "ready", []
    assert verdict in READINESS_VERDICTS
    return {"pr": pr, "head_sha": head_sha, "verdict": verdict, "reasons": reasons}


def current(result, head_sha):
    """A readiness result counts only for the head it was computed for; any other is recomputed (D17)."""
    return isinstance(result, dict) and result.get("head_sha") == head_sha
