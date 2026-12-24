"""Print the open Dependabot pull requests of a repository in review order. Reads only, and REST only."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from github_http import GitHub, Refusal, repo_name  # noqa: E402

SHA = re.compile(r"[0-9a-f]{40}")
AUTHOR = "dependabot[bot]"
LIMIT = 100  # one page of open pull requests, and of a pull request's reviews
# What GitHub's `mergeable_state` means for PA; any other state is printed as it is.
STATES = {"blocked": "blocked: a required review or check is missing",
          "unstable": "unstable: a check failed or is still running",
          "behind": "behind main", "dirty": "in conflict with main"}


def open_prs(api, repo):
    """Every open Dependabot pull request on main, each with `reviews`, one state per reviewer.

    The list says neither whether a pull request can merge nor how it was reviewed, so each one that is not a
    draft is read too, and its reviews when GitHub would let it merge.
    """
    listed, _ = api.request(f"/repos/{repo}/pulls", parameters={"state": "open", "base": "main", "per_page": LIMIT})
    if not isinstance(listed, list) or len(listed) >= LIMIT:
        raise ValueError("GitHub returned an unexpected or incomplete queue")
    queue = []
    for item in listed:
        if item["user"]["login"] != AUTHOR:
            continue
        if item["draft"]:
            queue.append(item)
            continue
        path = f"/repos/{repo}/pulls/{item['number']}"
        pr, _ = api.request(path)
        pr["reviews"] = {}
        queue.append(pr)
        if pr["mergeable_state"] != "clean":
            continue
        reviews, _ = api.request(path + "/reviews", parameters={"per_page": LIMIT})
        if len(reviews) >= LIMIT:
            raise ValueError(f"PR #{item['number']} has too many reviews to read")
        # Oldest first; a later comment does not take back an approval or a request for changes.
        pr["reviews"] = {review["user"]["login"]: review["state"] for review in reviews
                         if review["user"] and review["state"] != "COMMENTED"}
    return queue


def blocked(pr):
    """Why this pull request cannot be reviewed for merging now, or an empty string."""
    if pr["draft"]:
        return "draft"
    if not SHA.fullmatch(pr["head"]["sha"] or ""):
        return "head SHA unavailable"
    if "CHANGES_REQUESTED" in pr["reviews"].values():
        return "changes requested"
    if pr["mergeable"] is None:
        return "mergeability unknown: GitHub is still computing it"
    state = pr["mergeable_state"]
    if not pr["mergeable"] or state != "clean":
        return "merge state " + STATES.get(state, state)
    return ""


def main(args):
    try:
        queue = open_prs(GitHub(), repo_name(args[0] if args else None))
        ordered = sorted(queue, key=lambda pr: (pr["created_at"], pr["number"]))
        ready, waiting = [], []
        for pr in ordered:
            title = " ".join(pr["title"].split())
            reason = blocked(pr)
            status = reason or f"head {pr['head']['sha']}"
            (waiting if reason else ready).append(f"  #{pr['number']} {title} — {status} — {pr['html_url']}")
    except (Refusal, KeyError, TypeError, ValueError, AttributeError) as error:
        print(f"dependabot: cannot verify the queue: {error}", file=sys.stderr)
        return 1

    for heading, rows in (("Review in this order", ready), ("Waiting", waiting)):
        print(heading)
        print("\n".join(rows) if rows else "  none")
    if ready:
        return 0
    return 4 if waiting else 5


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
