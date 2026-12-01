"""Render GitHub's read-only Dependabot PR queue in review order."""

import json
import re
import sys

SHA = re.compile(r"[0-9a-f]{40}")


def blocked(pr):
    if pr["isDraft"]:
        return "draft"
    if not SHA.fullmatch(pr.get("headRefOid") or ""):
        return "head SHA unavailable"
    review = pr["reviewDecision"]
    if review in {"CHANGES_REQUESTED", "REVIEW_REQUIRED"}:
        return review.lower().replace("_", " ")
    mergeable = pr["mergeable"]
    state = pr["mergeStateStatus"]
    if mergeable != "MERGEABLE":
        return "mergeability " + mergeable.lower()
    if state != "CLEAN":
        return "merge state " + state.lower()
    return ""


def main():
    try:
        queue = json.load(sys.stdin)
        if not isinstance(queue, list) or len(queue) >= 100:
            raise ValueError("GitHub returned an unexpected or incomplete queue")
        ordered = sorted(queue, key=lambda pr: (pr["createdAt"], pr["number"]))
        ready, waiting = [], []
        for pr in ordered:
            title = " ".join(pr["title"].split())
            reason = blocked(pr)
            status = reason or f"head {pr['headRefOid']}"
            (waiting if reason else ready).append(f"  #{pr['number']} {title} — {status} — {pr['url']}")
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        print(f"dependabot: cannot verify the queue: {error}", file=sys.stderr)
        return 1

    for heading, rows in (("Review in this order", ready), ("Waiting", waiting)):
        print(heading)
        print("\n".join(rows) if rows else "  none")
    if ready:
        return 0
    return 4 if waiting else 5


if __name__ == "__main__":
    raise SystemExit(main())
