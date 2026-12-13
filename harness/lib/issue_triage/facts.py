"""Facts from reads: the one place where GitHub's data and the summary become the rules layer's `Facts` (ADR D3-D6, D17).

`gather` makes the reads a derivation needs beyond the evidence bundle (the status, the development links,
the pull requests' reviews and the timeline) through one reader, so one read budget. `build` is pure: the
same reads give the same `Built`. Nothing here writes; the only network access is `reader.read`.

The summary's "Details for tools" JSON, written by the writer (R4) and the work protocol (R5), is read here
with a fixed, defensive meaning for each key; a key that is absent or malformed means "nothing recorded":

- `request`: `{"reason": code, "state": "open"|"answered"}`, PA's request (D3);
- `pa_assigned_by_writer`: true where the writer assigned PA (D3);
- `scheduling`: `{"by": "owner", "revision": hash}`, the recorded scheduling act (D3, row 5);
- `claim`: `{"identity", "branch", "at"}` and `released`: the branches recorded as released (D6);
- `results`: `[{"result": "pass"|"fail", "evidence": url, "at"}]`, a verification's results, latest last (D3);
- `design_artifact`: the design comment `request-review --artifact` recorded (D3);
- `deliverable`: the deliverable the triage recorded (D3), when the issue's own section does not say.
"""

from collections import namedtuple

from . import derive, evidence, readiness, statuses
from .derive import Facts
from github_http import Refusal, RequestFailed

from .vocabulary import DELIVERABLE_NAMES, OUTSIDER, OWNER

TIMELINE_PAGES = 2     # at most this many pages of 50 events (oldest first); a longer timeline is a finding
REVIEW_PAGES = 4       # at most this many pages of 30 reviews; a longer list reads as "unknown" readiness
Built = namedtuple("Built", "facts context status_error schedule_event incomplete", defaults=((),))


def claim_of(record):
    """The recorded claim as a dict; a malformed one (not an object) means nothing was recorded."""
    claim = record.get("claim")
    return claim if isinstance(claim, dict) else {}


def number_of(ref):
    """The issue number of an `owner/repo#n` reference."""
    return int(ref.rsplit("#", 1)[1])


def read_all(reader, operation, repo, **options):
    """The shaped result of one non-paged read."""
    return reader.read(operation, repo, **options)["items"]


def gather(reader, repo, number, bundle, configuration):
    """The reads `build` needs, for the issue of `bundle`.

    An outsider's issue (D8), a closed one and one whose type is `unmanaged` need none beyond the evidence:
    D3's first rules decide them without the status, the links or the pull requests. The reviews of a pull
    request are read only for the one that decides readiness: the best trusted, open, ready one.
    """
    extra = {"statuses": None, "development": None, "timeline": [], "pulls": {}, "reviews": {}}
    issue = bundle["issue"]
    if (issue["author"]["provenance"] == "outsider" or issue["state"] == "closed"
            or mapping_of(issue["type"], configuration) == "unmanaged"):
        return extra
    extra["statuses"] = read_all(reader, "planning-statuses", repo, number=number)
    extra["development"] = read_all(reader, "issue-development", repo, number=number)
    page_cursor = None
    for _ in range(TIMELINE_PAGES):
        options = {"number": number} if page_cursor is None else {"number": number, "cursor": page_cursor}
        result = reader.read("issue-timeline", repo, **options)
        extra["timeline"] += result["items"]
        page_cursor = result.get("next")
        if not page_cursor:
            break
    else:
        extra["timeline_cut"] = bool(page_cursor)  # newer events were not read (finding #277)
    for pull in extra["development"].get("pull_requests", []):
        if pull.get("state") != "OPEN" or pull["merged"] or not pull.get("ref", "").startswith(repo + "#"):
            continue
        pr_number = number_of(pull["ref"])
        extra["pulls"][pr_number] = reader.read("pull", repo, number=pr_number)["items"]
    winner = trusted_linked_pull(extra, bundle, repo)
    if winner and not winner[1]:  # a draft is not reviewed yet: its reviews decide nothing
        try:
            reviews, complete = evidence.read_pages(reader, "pull-reviews", repo, limit=REVIEW_PAGES, number=winner[0])
            extra["reviews"][winner[0]] = reviews if complete else None  # a cut list may hide the newest review
        except (Refusal, RequestFailed):  # a failed read is "unknown" readiness (D17), never a guess
            extra["reviews"][winner[0]] = None
    return extra


def summary_record(bundle):
    """The summary's JSON dictionary, or `{}`."""
    return ((bundle.get("summary") or {}).get("data")) or {}


def trusted_pull(pull, trust):
    """Whether a pull request's author is the owner or a machine identity (D5: an outsider's PR is listed only)."""
    known = evidence.Trust(trust["owner_id"], trust["machine_identities"].values())
    return known.of(pull.get("user")) != OUTSIDER


def mapping_of(issue_type, configuration):
    if issue_type is None:
        return "managed"  # no type yet: triage fills it (CLASSIFY); the issue is not triaged either way
    category = configuration["types"].get(issue_type)
    return "unmapped" if category is None else ("unmanaged" if category == "unmanaged" else "managed")


def trusted_linked_pull(extra, bundle, repo):
    """`(number, draft, head_sha)` of the best open trusted linked pull request, or None. Ready beats draft."""
    best = None
    for number, pull in sorted(extra["pulls"].items()):
        if not isinstance(pull, dict) or not trusted_pull(pull, bundle["trust"]):
            continue
        base = pull.get("base") or {}
        default = (base.get("repo") or {}).get("default_branch")
        if default is not None and base.get("ref") != default:  # D5: linked means it targets the default branch
            continue
        candidate = (number, bool(pull.get("draft")), (pull.get("head") or {}).get("sha"))
        if best is None or (best[1] and not candidate[1]):
            best = candidate
    return best


def schedule_event(timeline, bundle):
    """The newest status change in the timeline, with who made it: `{from, to, actor, automated}` or None.

    The actor is classed by login: the owner, a machine identity of the configuration, or another person.
    """
    owner = bundle["repo"].split("/")[0].casefold()
    machines = {login.casefold() for login in bundle["trust"]["machine_identities"]}
    newest = None
    for event in timeline:
        if event.get("__typename") == "ProjectV2ItemStatusChangedEvent" and (
                newest is None or event.get("createdAt", "") >= newest.get("createdAt", "")):
            newest = event
    if newest is None:
        return None
    login = ((newest.get("actor") or {}).get("login") or "").casefold()
    actor = "github" if newest.get("wasAutomated") else OWNER if login == owner else (
        "machine" if login in machines or login.endswith("[bot]") else "human")
    return {"from": newest.get("previousStatus"), "to": newest.get("status"), "actor": actor,
            "login": login, "at": newest.get("createdAt")}


def reopened_since(timeline, summary):
    """True when the issue was reopened after the newest summary was last written (D3: reopened since the last run).

    The writer edits its summary in place, so the edit time (not the creation time) marks the last run.
    """
    since = (summary or {}).get("updated_at") or (summary or {}).get("created_at") or ""
    return any(event.get("__typename") == "ReopenedEvent" and event.get("createdAt", "") > since for event in timeline)


def build(bundle, extra, configuration):
    """`Built(facts, context, status_error, schedule_event)` for one issue. Pure."""
    issue, relations = bundle["issue"], bundle.get("relationships") or {}
    repo, owner_login = bundle["repo"], bundle["repo"].split("/")[0]
    record = summary_record(bundle)
    status_error, status = None, None
    if extra["statuses"] is not None:
        try:
            adapter = statuses.Adapter(extra["statuses"]["definitions"],
                                       in_review_id=configuration.get("in_review_status_id"))
            status = adapter.canonical(extra["statuses"].get("status"))
        except statuses.UnknownStatus as exc:
            status_error = str(exc)
    development = extra.get("development") or {}
    released = set(record.get("released") or [])
    claim = any(branch["name"] not in released for branch in development.get("linked_branches", []))
    linked = trusted_linked_pull(extra, bundle, repo)
    pr = "none" if linked is None else ("draft" if linked[1] else "ready")
    results = [r for r in record.get("results") or [] if isinstance(r, dict)]
    raw_deliverable = issue["sections"].get("Deliverable", "").strip().casefold()
    deliverable = raw_deliverable if raw_deliverable in DELIVERABLE_NAMES else record.get("deliverable")
    verdict = "ready"
    if pr == "ready":
        verdict = readiness.stub(linked[0], linked[2], extra["reviews"].get(linked[0]))["verdict"]
    request = record.get("request") if isinstance(record.get("request"), dict) else {}
    pa_assigned = owner_login.casefold() in {login.casefold() for login in issue["assignees"]}
    blockers = [link for link in relations.get("blocked_by", []) if link.get("state") == "OPEN" or not link.get("readable", True)]
    steps = relations.get("sub_issues", [])
    open_steps = [s for s in steps if s.get("state") == "OPEN" or not s.get("readable", True)]  # hidden counts as open
    facts = Facts(
        status=status, closed=issue["state"] == "closed", mapping=mapping_of(issue["type"], configuration),
        request=request.get("state") if request.get("state") in derive.REQUESTS else "none",
        request_reason=request.get("reason"), pa_assigned=pa_assigned,
        pa_assigned_by_writer=bool(record.get("pa_assigned_by_writer")) and pa_assigned,
        blocked_by_open=bool(blockers), sub_issues_open=bool(open_steps),
        claim=claim, pr=pr, deliverable=deliverable,
        review_evidence=derive.review_evidence(deliverable, pr, bool(record.get("design_artifact")),
                                               results[-1].get("result") if results else None),
        triaged=bool(bundle["triaged"]), reopened=reopened_since(extra["timeline"], bundle.get("summary")),
        readiness=verdict, unknown_status=status_error is not None,
        scheduled_recorded=(record.get("scheduling") or {}).get("revision") == bundle["revision"])
    context = {"blockers": [int(b["ref"].rsplit("#", 1)[1]) for b in blockers if b.get("ref")] or
               [int(s["ref"].rsplit("#", 1)[1]) for s in open_steps if s.get("ref")],
               "done": len(steps) - len(open_steps), "total": len(steps), "reason": request.get("reason"),
               "claimant": claim_of(record).get("identity"), "date": (claim_of(record).get("at") or "")[:10],
               "pr": linked[0] if linked else None, "deliverable": deliverable}
    cut = [name for name in ("blocked_by", "sub_issues") if name in (relations.get("truncated") or ())]
    if (extra.get("development") or {}).get("truncated"):
        cut.append("development")
    if extra.get("timeline_cut"):
        cut.append("timeline")
    return Built(facts, context, status_error, schedule_event(extra["timeline"], bundle), tuple(cut))
