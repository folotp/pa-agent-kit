"""Facts from reads: the one place where GitHub's data and the summary become the rules layer's `Facts` (ADR D3-D6, D17).

`gather` makes the reads a derivation needs beyond the evidence bundle (the status, the development links,
the pull requests' reviews and the timeline) through one reader, so one read budget. `build` is pure: the
same reads give the same `Built`. Nothing here writes; the only network access is `reader.read`.

The summary's "Details for tools" JSON, written by the writer (R4) and the work protocol (R5), is read here
with a fixed, defensive meaning for each key; a key that is absent or malformed means "nothing recorded":

- `request`: `{"reason": code, "state": "open"|"answered"}`, PA's request (D3);
- `pa_assigned_by_writer`: true where the writer assigned PA (D3); it is also the record that a status change
  GitHub made because a machine identity assigned PA matches (`matches_record`, row 5);
- `scheduling`: `{"by": "owner", "revision": hash}`, the recorded scheduling act (D3, row 5);
- `claim`: `{"identity", "branch", "at"}` and `released`: the branches recorded as released (D6);
  the claim's last activity (D6, staleness) is derived by `claim_activity`, never taken from `at` alone;
- `results`: `[{"result": "pass"|"fail", "evidence": url, "at"}]`, a verification's results, latest last (D3);
- `design_artifact`: the design comment `request-review --artifact` recorded (D3);
- `deliverable`: the deliverable the triage recorded (D3), when the issue's own section does not say.

The writer (`apply.py`) also records, for its own next run: `revision` (the revision it triaged) and
`stale_revision`; `status_seen` (the status it left: the previous status of a revert, and row 6's reference,
since GitHub keeps no event for a native status change); `closed` (the closure it recorded); `request.after`
(the question comment, after which PA's comment answers); `writes` (status and field writes, `pending` then
`done` or `failed`); `proposed`, `history`, `since`; from a plan `scope`, `acceptance_criteria`, `questions`
and `split`; `duplicate` and `suppress_duplicate`; `edges`; `set_by_writer` (the fields it set itself);
`capped`: `{"since", "day"}`, the first and the latest UTC day on which the daily cap stopped the judgment this
issue still needs (#522); the daily retry reads it.
"""

from collections import namedtuple
from datetime import date, datetime, timedelta

from . import derive, evidence, readiness, statuses
from .derive import Facts
from .rules import SCHEDULED, WRITER
from github_http import Refusal, RequestFailed
from github_read import TIMELINE_PAGE

from .text import days_since, timestamp
from .vocabulary import DELIVERABLE_NAMES, OUTSIDER, OWNER

TIMELINE_PAGES = 6     # at most this many pages of 50 events, newest first; a read stopped here is cut (#277)
# The fields of a timeline event that `schedule_event` and `causing_assignment` read: what a claim checkpoint keeps.
CHECKPOINT_FIELDS = ("__typename", "actor", "assignee", "previousStatus", "status", "wasAutomated", "createdAt")
CAP_REACHED = "cap reached"  # the reason the judge job hands to the writer when the daily cap stops it (D16 §3)
REVIEW_PAGES = 4       # at most this many pages of 30 reviews; a longer list reads as "unknown" readiness
# GitHub moves a Backlog issue to Todo when a person is assigned, as an automated status change stamped within
# seconds of the AssignedEvent. An assignment this close to an automated change is the act that caused it (D3).
ASSIGNMENT_WINDOW = timedelta(seconds=60)
# `at`: the newest activity of a claim as a GitHub timestamp, or None when none was found; `unread`: what could
# not be read, so that the claim's idle time is unknown rather than long.
Activity = namedtuple("Activity", "at unread")
# `claim_checkpoint`: what `claim_checkpoint` proposes for the summary's claim, or None (#319).
Built = namedtuple("Built", "facts context status_error schedule_event incomplete claim_activity claim_checkpoint",
                   defaults=((), Activity(None, ()), None))


def claim_of(record):
    """The recorded claim as a dict; a malformed one (not an object) means nothing was recorded."""
    claim = record.get("claim")
    return claim if isinstance(claim, dict) else {}


def claim_activity(record, development, pulls, comments):
    """The `Activity` of the recorded claim: its newest commit, pull request update or comment by the claimant (D6).

    The newest commit is the tip of the claimed branch (`claim.branch`; without one, of each linked branch not
    recorded as released). The pull request update is that of an open pull request from such a branch, from
    `pulls` (the `pull` reads by number; None for one that could not be read). `comments` are the issue's
    `(login, created_at)` pairs, the triage's own summaries left out: only the claimant's count. A commit time, a pull request or a development
    list the reads did not give is listed in `unread`: the activity may be newer than `at`. Pure.
    """
    development = development or {}
    branches = claimed_branches(record, development)
    found, unread = [], []

    def note(stamp, what):
        """Keep a readable `stamp` as activity; a missing or malformed one leaves `what` unread."""
        if moment(stamp):
            found.append(stamp)
        else:
            unread.append(what)

    if development.get("truncated"):
        unread.append("the development links")
    for branch in development.get("linked_branches", []):
        if branch["name"] in branches:
            note(branch.get("committed_at"), "the newest commit of %s" % branch["name"])
    for pull in development.get("pull_requests", []):
        if pull.get("head") in branches and pull.get("state") == "OPEN" and pull.get("ref"):
            note((pulls.get(number_of(pull["ref"])) or {}).get("updated_at"), "pull request %s" % pull["ref"])
    identity = (claim_of(record).get("identity") or "").casefold()
    found += [at for login, at in comments if identity and (login or "").casefold() == identity and moment(at)]
    return Activity(max(found, default=None), tuple(unread))


def claimed_branches(record, development):
    """The names of the branches of the claim: the recorded one, else each linked branch not recorded released."""
    branch = claim_of(record).get("branch")
    return {branch} if branch else {
        b["name"] for b in development.get("linked_branches", []) if b["name"] not in (record.get("released") or [])}


def idle_days(record, activity, today):
    """Whole days the recorded claim has had no activity, or None when the reads left that unknown (D6).

    The claim's own time counts as activity, so a branch cut from an old commit is not idle since that commit.
    """
    if activity.unread:
        return None
    return days_since(max(filter(None, (claim_of(record).get("at"), activity.at)), default=None), today)


def number_of(ref):
    """The issue number of an `owner/repo#n` reference."""
    return int(ref.rsplit("#", 1)[1])


def read_all(reader, operation, repo, **options):
    """The shaped result of one non-paged read."""
    return reader.read(operation, repo, **options)["items"]


def gather(reader, repo, number, bundle, configuration, *, statuses_read=None, read_reviews=True):
    """The reads `build` needs, for the issue of `bundle`.

    An outsider's issue (D8), a closed one and one whose type is `unmanaged` need none beyond the evidence:
    D3's first rules decide them without the status, the links or the pull requests. The reviews of a pull
    request are read only for the one that decides readiness: the best trusted, open, ready one. A caller
checking scheduling alone can supply its status read and skip the review read.
    """
    extra = {"statuses": None, "development": None, "timeline": [], "pulls": {}, "reviews": {}}
    issue = bundle["issue"]
    if (issue["author"]["provenance"] == "outsider" or issue["state"] == "closed"
            or mapping_of(issue["type"], configuration) == "unmanaged"):
        return extra
    extra["statuses"] = statuses_read if statuses_read is not None else read_all(
        reader, "planning-statuses", repo, number=number)
    extra["development"] = read_all(reader, "issue-development", repo, number=number)
    status, status_error = canonical_status(extra["statuses"], configuration)
    attribute = status_error is not None or status in SCHEDULED  # an unknown status is attributed, to be safe
    record = summary_record(bundle)
    extra["timeline_attributed"] = attribute  # a read that reached the newest status change (`claim_checkpoint`)
    events, extra["timeline_cut"] = read_timeline(
        reader, repo, number, claim_since(bundle.get("summary"), record), attribute, checked_of(record))
    extra["timeline"] = with_checkpoint(events, record)
    extra["pulls"] = read_pulls(reader, repo, extra["development"])
    winner = trusted_linked_pull(extra, bundle, repo)
    if read_reviews and winner and not winner[1]:  # a draft is not reviewed yet: its reviews decide nothing
        try:
            reviews, complete = evidence.read_pages(reader, "pull-reviews", repo, limit=REVIEW_PAGES, number=winner[0])
            extra["reviews"][winner[0]] = reviews if complete else None  # a cut list may hide the newest review
        except (Refusal, RequestFailed):  # a failed read is "unknown" readiness (D17), never a guess
            extra["reviews"][winner[0]] = None
    return extra


def read_pulls(reader, repo, development, heads=None, tolerate=False):
    """The `pull` reads, by number, of the open pull requests of `development` that belong to `repo`.

    With `heads`, only those from one of these branches. A read that fails is an error, except with
    `tolerate`: the pull request is then None, "unknown" (D17).
    """
    pulls = {}
    for pull in development.get("pull_requests", []):
        if pull.get("state") != "OPEN" or pull["merged"] or pull.get("ref", "").rpartition("#")[0].casefold() != repo.casefold():
            continue
        if heads is not None and pull.get("head") not in heads:
            continue
        number = number_of(pull["ref"])
        try:
            pulls[number] = reader.read("pull", repo, number=number)["items"]
        except (Refusal, RequestFailed):
            if not tolerate:
                raise
            pulls[number] = None
    return pulls


def read_claim_activity(reader, repo, number, record, comments):
    """The `Activity` of issue `number`'s claim, from its own reads: for a caller that does not `gather` (`queue`).

    Reads the development links, then the open pull requests of the claimed branch; a read that fails leaves
    the activity unread (see `claim_activity`), never idle. `comments` are `(login, created_at)` pairs.
    """
    try:
        development = read_all(reader, "issue-development", repo, number=number)
    except (Refusal, RequestFailed):
        return Activity(None, ("the development links",))
    pulls = read_pulls(reader, repo, development, heads=claimed_branches(record, development), tolerate=True)
    return claim_activity(record, development, pulls, comments)


def read_timeline(reader, repo, number, since, attribute, checked=None):
    """`(events, cut)`: the issue's timeline, newest first, read back until it holds what `build` needs (#277).

    `build` derives two things from it: a reopen after `since`, the summary's last edit (D3), and, when
    `attribute` is true (the status is scheduled, or unknown), the newest status change together with the
    assignment that may have caused it, up to `ASSIGNMENT_WINDOW` earlier (D3, row 5). The reader returns the
    newest events first, so reading stops as soon as the oldest event read is older than both. It also stops
    when the timeline ends. It stops after `TIMELINE_PAGES` pages otherwise: then `cut` is true, `build`
    reports the timeline as incomplete evidence and no write that depends on it is planned (D11).

    `checked` is the summary's claim checkpoint (#319, `claim_checkpoint`): a read that reaches back to it
    needs no older status change, since the checkpoint records the newest one (`with_checkpoint`).
    """
    events, cursor = [], None
    for _ in range(TIMELINE_PAGES):
        options = {"number": number} if cursor is None else {"number": number, "cursor": cursor}
        result = reader.read("issue-timeline", repo, **options)
        if not isinstance(result.get("items"), list):
            raise evidence.EvidenceError("GitHub did not return a list for issue-timeline")
        events += result["items"]
        cursor = result.get("next")
        if not cursor or timeline_covers(events, since, attribute, checked):
            return events, False
    return events, True


def timeline_covers(events, since, attribute, checked=None):
    """Whether `events`, newest first, already reach back past everything `build` reads from them.

    With a claim checkpoint (`checked`), a read with no status change of its own that reaches back to the
    checkpoint is covered: the newest status change is then the one the checkpoint recorded.
    """
    horizons = [moment(since)] if since else []  # a reopen after the last summary (none: nothing to reach)
    oldest = moment(events[-1].get("createdAt")) if events else None
    change = newest_status_change(events)
    if attribute and change is None and checked:
        horizons.append(moment(checked["through"]))
    elif attribute:  # the newest status change, and the assignment that may have caused it
        changed_at = moment((change or {}).get("createdAt"))
        horizons.append(changed_at and changed_at - ASSIGNMENT_WINDOW)
    return oldest is not None and all(horizon is not None and oldest <= horizon for horizon in horizons)


def moment(stamp):
    """A GitHub timestamp (`2026-12-12T12:00:00Z`) as a datetime, or None when it is missing or malformed."""
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def summary_since(summary):
    """When the summary was last written: its edit time, else its creation time, else "" (no summary)."""
    summary = summary or {}
    return summary.get("updated_at") or summary.get("created_at") or ""


def pending_scope_status(reader, repo, number, bundle, configuration):
    """`(status, error)` for the judgment's `scope-pending` skip; `(None, None)` when no scope is pending."""
    if not summary_record(bundle).get("scope_pending"):
        return None, None
    definitions = read_all(reader, "planning-statuses", repo, number=number)
    status, error = canonical_status(definitions, configuration)
    if error or definitions["truncated"]:
        return None, error or "incomplete status definitions"
    return status, None


def canonical_status(statuses_read, configuration):
    """`(status, error)`: the issue's status as one of D3's names, from a `planning-statuses` read.

    No read gives `(None, None)`; a status the adapter cannot place gives `(None, message)`.
    """
    if statuses_read is None:
        return None, None
    try:
        adapter = statuses.Adapter(statuses_read["definitions"], in_review_id=configuration.get("in_review_status_id"))
        return adapter.canonical(statuses_read.get("status")), None
    except statuses.UnknownStatus as exc:
        return None, str(exc)


def summary_record(bundle):
    """The summary's JSON dictionary, or `{}`."""
    return ((bundle.get("summary") or {}).get("data")) or {}


def cap_of(record):
    """The recorded stop at the daily cap as dates, or None; a malformed one is none.

    `since` and `day` are the first and the latest day it happened, `retry` the first day on which triage tries again.
    """
    try:
        since, day = (date.fromisoformat(record["capped"][key]) for key in ("since", "day"))
        return {"since": since, "day": day, "retry": day + timedelta(days=1)}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def scheduled_for_revision(record, revision):
    """Whether the summary records a scheduling act for this revision."""
    return (record.get("scheduling") or {}).get("revision") == revision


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


def newest_status_change(timeline):
    """The newest `ProjectV2ItemStatusChangedEvent` of a timeline in any order, or None.

    The live reader never returns one (#289, #459), so a local run gets None and leaves the change unattributed.
    The attribution rules stay for the day GitHub records native status changes.
    """
    newest = None
    for event in timeline:
        if event.get("__typename") == "ProjectV2ItemStatusChangedEvent" and (
                newest is None or event.get("createdAt", "") >= newest.get("createdAt", "")):
            newest = event
    return newest


def login_of(account):
    return ((account or {}).get("login") or "").casefold()


def causing_assignment(timeline, change):
    """The AssignedEvent that made GitHub move the status in `change`, or None (D3).

    GitHub's move is automated (`wasAutomated`) and stamped within `ASSIGNMENT_WINDOW` of the assignment. When
    several assignments qualify, the closest in time wins.
    """
    changed_at = moment(change.get("createdAt"))
    if not change.get("wasAutomated") or changed_at is None:
        return None
    gaps = [(abs(moment(event.get("createdAt")) - changed_at), index, event) for index, event in enumerate(timeline)
            if event.get("__typename") == "AssignedEvent" and moment(event.get("createdAt")) is not None]
    gap, _, event = min(gaps, key=lambda found: found[:2], default=(None, None, None))
    return event if gap is not None and gap <= ASSIGNMENT_WINDOW else None


def schedule_event(timeline, bundle):
    """The newest status change in the timeline, with who made it, or None (D3, row 5).

    `{from, to, actor, login, at, via_assignment, matches_record}`. The actor is classed by login: the owner, a
    machine identity of the configuration, or another person; an automated change is GitHub's. Two automated
    changes are told apart by the assignment that caused them (#278):

    - the owner assigned someone: GitHub's move is the owner's scheduling act (`via_assignment`);
    - a configured machine identity assigned PA and the summary records that the writer assigned PA
      (`pa_assigned_by_writer`): the move is the writer's own, and it `matches_record` (AT-SM-80), so row 5
      restores the previous status instead of raising a request.

    Any other automated change stays GitHub's, unexplained: row 5 reverts it.
    """
    owner = bundle["repo"].split("/")[0].casefold()
    machines = {login.casefold() for login in bundle["trust"]["machine_identities"]}
    newest = newest_status_change(timeline)
    if newest is None:
        return None
    login = login_of(newest.get("actor"))
    actor = "github" if newest.get("wasAutomated") else OWNER if login == owner else (
        "machine" if login in machines or login.endswith("[bot]") else "human")
    via_assignment = matches_record = False
    assigned = causing_assignment(timeline, newest)
    if assigned is not None:
        assigner, assignee = login_of(assigned.get("actor")), login_of(assigned.get("assignee"))
        if assigner == owner:
            via_assignment = True
        elif (assignee == owner and assigner in machines  # a configured identity only: the writer is one (D8)
              and summary_record(bundle).get("pa_assigned_by_writer") is True):
            actor, login, matches_record = WRITER, assigner, True
    return {"from": newest.get("previousStatus"), "to": newest.get("status"), "actor": actor,
            "login": login, "at": newest.get("createdAt"), "via_assignment": via_assignment,
            "matches_record": matches_record}


def reopened_since(timeline, summary):
    """True when the issue was reopened after the newest summary was last written (D3: reopened since the last run).

    The writer edits its summary in place, so the edit time (not the creation time) marks the last run.
    """
    return reopened_after(timeline, summary_since(summary))


def checked_of(record):
    """The claim's checkpoint `{"through", "events"}` (#319), or None when the summary records none."""
    checked = claim_of(record).get("checked")
    if (isinstance(checked, dict) and isinstance(checked.get("through"), str) and moment(checked["through"])
            and isinstance(checked.get("events"), list) and all(isinstance(e, dict) for e in checked["events"])):
        return checked
    return None


def claim_horizon(record):
    """Where the claim's reset and reopen evidence starts: its checkpoint when it has one, else its start.

    A checkpoint is written only after a complete read found no reset and no reopen between the claim's start
    and `through` (`claim_checkpoint`), so nothing before it can end the claim. None: no recorded claim.
    """
    claimed = claim_of(record).get("at")
    if not claimed:
        return None
    checked = checked_of(record)
    return max(claimed, checked["through"]) if checked else claimed


def claim_since(summary, record):
    """Keep reset and reopen evidence visible even after a later summary edit."""
    observed = summary_since(summary)
    horizon = claim_horizon(record)
    return min(observed, horizon) if horizon else observed


def claim_reopened(timeline, summary, record):
    return reopened_after(timeline, claim_since(summary, record))


def reopened_after(timeline, since):
    return any(event.get("__typename") == "ReopenedEvent" and event.get("createdAt", "") > since
               for event in timeline)


def owner_reset(timeline, record, owner):
    """An attributed reset after a claim, even if PA has already scheduled it again."""
    return owner_reset_since(timeline, claim_horizon(record), owner)


def with_checkpoint(events, record):
    """`events` (newest first) followed by the checkpoint's recorded events that are older than any read.

    A read that stopped at the checkpoint holds no older status change; the checkpoint recorded the newest one
    and the assignment that caused it, as GitHub returned them. An event the read already holds is not repeated.
    """
    checked = checked_of(record)
    if not checked or not events:
        return events
    oldest = events[-1].get("createdAt") or ""
    return events + [event for event in checked["events"] if (event.get("createdAt") or "") < oldest]


def claim_checkpoint(record, timeline, cut, owner, observed):
    """`(claim at, {"through", "events"})` to record in the summary's claim, or None (#319).

    A checkpoint says: from the claim's start to `through`, a complete read found no reopen and no attributed
    owner reset. `events` keeps the newest status change, the assignment that caused it and PA's newest
    assignment, newest first, so a later read that stops at the checkpoint still attributes them. The caller
    proposes one only from a read that reached the newest status change (`gather`'s `attribute`). It is proposed only after a complete read
    (`cut` false) that ended nothing and held more than one page of events past the current horizon: a short
    read gains nothing from a checkpoint, and leaving it alone keeps a repeated run's summary text unchanged
    (D10). `through` is one second before the newest event read, so a later read covers that second again.
    `observed` is the summary's last edit (`summary_since`). Pure.
    """
    claimed = claim_of(record).get("at")
    horizon = claim_horizon(record)
    if not claimed or cut:
        return None
    # The same ends as `claim_reopened` and `owner_reset` read.
    if reopened_after(timeline, min(observed, horizon)) or owner_reset_since(timeline, horizon, owner):
        return None
    newer = [stamp for stamp in (event.get("createdAt") or "" for event in timeline) if stamp > horizon]
    if len(newer) <= TIMELINE_PAGE:
        return None
    through = timestamp(moment(max(newer)) - timedelta(seconds=1))
    change = newest_status_change(timeline)
    assigned = next((event for event in timeline if event.get("__typename") == "AssignedEvent"
                     and login_of(event.get("assignee")) == owner.casefold()), None)  # `build`'s PA assignment
    kept = [change, change and causing_assignment(timeline, change), assigned]
    unique = [event for index, event in enumerate(kept) if event and event not in kept[:index]]
    events = [{key: event[key] for key in CHECKPOINT_FIELDS if key in event}
              for event in sorted(unique, key=lambda event: event.get("createdAt") or "", reverse=True)]
    return claimed, {"through": through, "events": events}


def keep_claim_checkpoint(record, built):
    """Store `built`'s proposed checkpoint in `record`, if the record still holds the claim it was read for."""
    proposal = built.claim_checkpoint
    claim = record.get("claim")
    if proposal and isinstance(claim, dict) and claim.get("at") == proposal[0]:
        record["claim"] = dict(claim, checked=proposal[1])


def owner_reset_since(timeline, since, owner):
    """A reset after a branch claim or a verification result checkpoint."""
    return bool(since and any(
        event.get("createdAt", "") > since
        and login_of(event.get("actor")) == owner.casefold()
        and ((event.get("status") == "Todo" and event.get("previousStatus") in ("In progress", "In review"))
             or (event.get("status") == "Backlog" and event.get("previousStatus") in SCHEDULED))
        for event in timeline if event.get("__typename") == "ProjectV2ItemStatusChangedEvent"
    ))


def checkpoint_assignment(event, pending):
    """Whether an assignment was made by the writer after a durable handoff checkpoint."""
    return bool(pending and login_of(event.get("actor")) == pending.get("by")
                and (event.get("createdAt") or "") > pending.get("after", ""))


def build(bundle, extra, configuration):
    """`Built(facts, context, status_error, schedule_event)` for one issue. Pure."""
    issue, relations = bundle["issue"], bundle.get("relationships") or {}
    repo, owner_login = bundle["repo"], bundle["repo"].split("/")[0]
    record = summary_record(bundle)
    status, status_error = canonical_status(extra["statuses"], configuration)
    development = extra.get("development") or {}
    released = set(record.get("released") or [])
    claim = any(branch["name"] not in released for branch in development.get("linked_branches", []))
    if claim_reopened(extra["timeline"], bundle.get("summary"), record) or owner_reset(
        extra["timeline"], record, owner_login
    ):
        claim = False
    linked = trusted_linked_pull(extra, bundle, repo)
    pr = "none" if linked is None else ("draft" if linked[1] else "ready")
    results = [r for r in record.get("results") or [] if isinstance(r, dict)]
    latest_result = results[-1] if results else {}
    # Row 12 handles edits while claimed without rewriting the existing status.
    verified = None if latest_result.get("superseded") else latest_result.get("result")
    raw_deliverable = issue["sections"].get("Deliverable", "").strip().casefold()
    deliverable = raw_deliverable if raw_deliverable in DELIVERABLE_NAMES else record.get("deliverable")
    verdict = "ready"
    if pr == "ready":
        verdict = readiness.stub(linked[0], linked[2], extra["reviews"].get(linked[0]))["verdict"]
    request = record.get("request") if isinstance(record.get("request"), dict) else {}
    pa_assigned = owner_login.casefold() in {login.casefold() for login in issue["assignees"]}
    assignment = next((event for event in extra["timeline"] if event.get("__typename") == "AssignedEvent"
                       and login_of(event.get("assignee")) == owner_login.casefold()), {})
    assigning_actor = login_of(assignment.get("actor"))
    machines = {login.casefold() for login in bundle["trust"]["machine_identities"]}
    pending_assignment = latest_result.get("review_assignment") if not latest_result.get("settled") else None
    writer_assignment = pa_assigned and (bool(record.get("pa_assigned_by_writer"))
                                         or checkpoint_assignment(assignment, pending_assignment))
    if assigning_actor and assigning_actor not in machines:
        writer_assignment = False
    blockers = [link for link in relations.get("blocked_by", []) if link.get("state") == "OPEN" or not link.get("readable", True)]
    steps = relations.get("sub_issues", [])
    open_steps = [s for s in steps if s.get("state") == "OPEN" or not s.get("readable", True)]  # hidden counts as open
    facts = Facts(
        status=status, closed=issue["state"] == "closed", mapping=mapping_of(issue["type"], configuration),
        request=request.get("state") if request.get("state") in derive.REQUESTS else "none",
        request_reason=request.get("reason"), pa_assigned=pa_assigned,
        pa_assigned_by_writer=writer_assignment,
        blocked_by_open=bool(blockers), sub_issues_open=bool(open_steps),
        claim=claim, pr=pr, deliverable=deliverable,
        review_evidence=derive.review_evidence(deliverable, pr, bool(record.get("design_artifact")),
                                               verified),
        triaged=bool(bundle["triaged"]) and not (record.get("scope_pending") and status in SCHEDULED),
        reopened=reopened_since(extra["timeline"], bundle.get("summary")),
        readiness=verdict, unknown_status=status_error is not None,
        scheduled_recorded=scheduled_for_revision(record, bundle["revision"]))
    context = {"blockers": [int(b["ref"].rsplit("#", 1)[1]) for b in blockers if b.get("ref")] or
               [int(s["ref"].rsplit("#", 1)[1]) for s in open_steps if s.get("ref")],
               "done": len(steps) - len(open_steps), "total": len(steps), "reason": request.get("reason"),
               "claimant": claim_of(record).get("identity"), "date": (claim_of(record).get("at") or "")[:10],
               "pr": linked[0] if linked else None, "deliverable": deliverable}
    activity = claim_activity(record, development, extra.get("pulls") or {}, [
        (c["author"]["login"], c["created_at"]) for c in bundle["comments"] if c.get("role") == "comment"])
    cut = [name for name in ("blocked_by", "sub_issues") if name in (relations.get("truncated") or ())]
    if (extra.get("development") or {}).get("truncated"):
        cut.append("development")
    if extra.get("timeline_cut"):  # the read stopped before what D3 needs from it (#277): see `read_timeline`
        cut.append("timeline")
    checkpoint = claim_checkpoint(record, extra["timeline"], extra.get("timeline_cut"), owner_login,
                                  summary_since(bundle.get("summary"))) if extra.get("timeline_attributed") else None
    return Built(facts, context, status_error, schedule_event(extra["timeline"], bundle), tuple(cut), activity,
                 checkpoint)
