"""Queues of open issues by who acts next (ADR D3, D10, D11). Read-only.

A queue shows the state each open issue's newest valid summary *records*, not a live derivation: it costs one
comment read per issue, where `preview` derives one issue from everything GitHub shows. `queue owner` is
GitHub's own `assignee:@me` list, the owner's open assigned issues, each with the reason its summary gives
(the assignee is "it's PA's move", D3). The other views group by the recorded state:

| View | Issues |
|---|---|
| `owner` | assigned to the owner |
| `review` | recorded `in-review` |
| `implement` | recorded `ready-for-implementation` |
| `triage` | recorded `needs-triage`, or with no valid summary |
| `stale` | recorded `in-progress` whose claim is older than the stale timer (D6) |

A view reads at most `QUEUE_ISSUES` issues, and says so when it stops there. `--json` prints the same rows.
"""

from collections import namedtuple
from datetime import date, datetime

from github_http import RequestFailed

from . import config, evidence, phrases
from . import facts as facts_module
from .text import days_since
from .limits import LIMITS

VIEWS = ("owner", "review", "implement", "triage", "stale")
QUEUE_ISSUES = 40            # issues whose summaries one queue run reads: one comment read each
LIST_PAGES = 4               # at most this many pages of 30 for the list of open issues
Row = namedtuple("Row", "number title state reason headline since next_actor")


def recorded(comments, trust):
    """`(summary comment, data)` of the newest valid summary among `comments`, or `(None, {})`."""
    newest = None
    for comment in comments:
        role, _ = evidence.classify_comment(comment, trust.of(comment.get("user")))
        if role == "summary" and (newest is None or comment["id"] > newest["id"]):
            newest = comment
    return (newest, evidence.summary_data(newest["body"]) or {}) if newest else (None, {})


def line_of(body, prefix):
    """The text after `prefix` on the first line of `body` that starts with it, else None."""
    for line in body.split("\n")[1:]:
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    return None


def row_of(issue, data, comment):
    """The row of one issue: what its newest valid summary records, or a pending triage if it has none."""
    if comment is None:
        return Row(issue["number"], issue.get("title") or "", None, None, phrases.HEADLINES["needs-triage"], None, None)
    body = comment["body"].replace("\r\n", "\n")
    headline = body.split("\n")[1].strip("*") if body.count("\n") else ""
    return Row(issue["number"], issue.get("title") or "", data.get("state"), (data.get("request") or {}).get("reason") if isinstance(data.get("request"), dict) else None, headline,
               line_of(body, "%s: " % phrases.SUMMARY_LABELS["since"]), data.get("next_actor"))


def select(view, pairs, issues, owner, idle=None):
    """The rows of `view` from `(row, data)` pairs, in the order of `issues` (GitHub's: newest first).

    `idle` maps an issue number to the days its claim has had no activity (`facts.idle_days`), for `stale`.
    """
    idle = idle or {}
    assigned = {issue["number"] for issue in issues if owner.casefold() in {
        (a.get("login") or "").casefold() for a in issue.get("assignees") or []}}
    stale_days = LIMITS["claim_stale_days"]
    keep = {
        "owner": lambda r, d: r.number in assigned,
        "review": lambda r, d: r.state == "in-review",
        "implement": lambda r, d: r.state == "ready-for-implementation",
        "triage": lambda r, d: r.state in (None, "needs-triage"),
        "stale": lambda r, d: r.state == "in-progress" and (idle.get(r.number) or 0) >= stale_days,
    }[view]
    return [row for row, data in pairs if keep(row, data)]


def collect(reader, repo, view, today=None, loaded=None, *, costs=None):
    """`(rows, truncated)` for `view` of `repo`'s open issues. One reader, so one read budget (D11).

    `loaded` is the checked configuration; without it, the repository's own on its default branch is read.
    """
    today = today or date.today()
    owner = repo.split("/")[0]
    repository = reader.read("repository", repo)["items"]
    if view == "owner":
        found = reader.read("search-issues", repo, text="is:issue is:open assignee:%s" % owner)["items"]
        hits = (found.get("items") if isinstance(found, dict) else found) or []
        issues = [i for i in hits if not i.get("pull_request")]
        complete = not isinstance(found, dict) or found.get("total_count", len(hits)) <= len(hits)  # one search page
    else:
        listed, complete = evidence.read_pages(reader, "issues", repo, limit=LIST_PAGES)
        issues = [i for i in listed if evidence.is_issue(i) and i.get("state") == "open"]
    truncated = len(issues) > QUEUE_ISSUES or not complete
    issues = issues[:QUEUE_ISSUES]
    identities = {}
    if issues:
        loaded = loaded or config.load_remote(reader, repo) or {}
        identities, _ = evidence.resolve_identities(reader, repo, loaded.get("machine_identities", []))
    trust = evidence.Trust(evidence.owner_of(repository), identities.values())
    pairs, held = [], {}
    for issue in issues:
        try:
            comments, _ = evidence.read_pages(reader, "issue-comments", repo, number=issue["number"])
        except RequestFailed as exc:  # not "no summary": the recorded state is unknown, so no row can be trusted
            raise evidence.EvidenceError("could not read the comments of #%d: %s" % (issue["number"], exc))
        comment, data = recorded(comments, trust)
        pairs.append((row_of(issue, data, comment), data))
        held[issue["number"]] = comments
    idle = idle_of_claims(reader, repo, pairs, held, trust, today) if view == "stale" else {}
    rows = select(view, pairs, issues, owner, idle)
    if costs is not None:
        selected = {row.number for row in rows}
        for row, data in pairs:
            if row.number in selected:
                add_usage(costs, data.get("model_usage"))
    return rows, truncated or None in idle.values()


def add_usage(totals, usage):
    """Roll up the counters of the valid summaries in the requested queue."""
    if not isinstance(usage, dict):
        return
    for model, counters in usage.items():
        if not isinstance(counters, dict):
            continue
        summed = totals.setdefault(model, {})
        for key, value in counters.items():
            if type(value) is int and value >= 0:
                summed[key] = summed.get(key, 0) + value


def claimant_comments(comments, trust):
    """`(login, created_at)` of the comments that are not the triage's own summaries (the claimant's activity)."""
    return [((c.get("user") or {}).get("login"), c.get("created_at")) for c in comments
            if evidence.classify_comment(c, trust.of(c.get("user")))[0] == "comment"]


def idle_of_claims(reader, repo, pairs, held, trust, today):
    """The days of no activity (`facts.idle_days`) of each in-progress claim, None where it could not be read.

    A claim whose own time is younger than the stale timer cannot be idle for it, so its evidence is not read:
    only the older ones cost reads, which keeps `queue stale` within the run's budget (D11). An unread claim is
    None, never idle: `select` leaves it out and `collect` reports the view incomplete.
    """
    idle = {}
    for row, data in pairs:
        if row.state != "in-progress" or days_since(facts_module.claim_of(data).get("at"), today) < LIMITS["claim_stale_days"]:
            continue
        activity = facts_module.read_claim_activity(
            reader, repo, row.number, data, claimant_comments(held[row.number], trust))
        idle[row.number] = facts_module.idle_days(data, activity, today)
    return idle


def render(view, rows, truncated):
    """The queue as text: one line per issue."""
    lines = ["%s: %d issue%s" % (view, len(rows), "" if len(rows) == 1 else "s")]
    lines += ["  #%d  %s  [%s]" % (r.number, r.headline, r.title[:60]) for r in rows]
    if truncated:
        lines.append("  (incomplete: stopped at %d issues or the listing was cut; the rest were not read)" % QUEUE_ISSUES)
    return "\n".join(lines)


def as_json(rows):
    return [r._asdict() for r in rows]
