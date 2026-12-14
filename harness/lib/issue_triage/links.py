"""D7's checks before the writer links two issues or closes a duplicate (ADR 0001, D7). Pure: reads in, verdict out.

The writer inspects both ends of every edge: an end it cannot read, an outsider's issue, a closed target, an
edge that already exists, the reverse edge, a parent and sub-issue pair, or a cycle make the edge a proposal
(text in the summary) or, for an edge already there, nothing at all. Only what passes every check is written,
and it is then read back at both ends (`apply`).

A duplicate is closed only when the match is exact and eligible: one older, open issue in the same repository,
both authors trusted, a candidate of the deterministic scorer above its "possibly related" band whose text the
model saw whole, and no human reopened the pair after a machine closure. Anything else is a proposal; a
"possibly related" match becomes a "relates to" proposal (AT-DR-02).

A verdict is `(action, why)` with `action` one of `write`, `skip` (already there: a replay adds nothing) or
`propose`. `why` is plain English for the summary.
"""

from . import projection
from .vocabulary import OUTSIDER

CYCLE_DEPTH = 4  # the blocked_by chain the writer follows from the blocker before it calls the check incomplete

WRITE, SKIP, PROPOSE = "write", "skip", "propose"


def refs(relationships, name):
    """The `owner/repo#n` references of one relationship list of an `issue-relationships` read, casefolded:
    GitHub's spelling of a repository and a plan's may differ in case."""
    return {link["ref"].casefold() for link in (relationships or {}).get(name, []) if link.get("ref")}


def hidden(relationships, name):
    """Whether a relationship list holds an issue the reader cannot see, or was cut at its page limit."""
    read = relationships or {}
    return name in (read.get("truncated") or ()) or any(not link.get("readable", True) for link in read.get(name, []))


def open_refs(relationships, name):
    """The casefolded references of one relationship list whose issue is open. An issue the reader cannot see
    has no reference: `hidden` reports it."""
    return {link["ref"].casefold() for link in (relationships or {}).get(name, [])
            if link.get("ref") and link.get("state") == "OPEN"}


def ref(end):
    return ("%s#%d" % (end["repo"], end["number"])).casefold()


def edge(op, subject, other, chain=()):
    """The verdict for `op` (`add_blocked_by`, `add_relates_to`) between two read ends.

    Each end is `{repo, number, issue, relationships, provenance}` where `issue` is the REST issue, or None when
    the reader could not see it, and `provenance` is the author's (D8; None outside the run's repository).
    `chain` is the list of `issue-relationships` reads of the issues `other` is (transitively) blocked by, as
    far as the writer followed it; `None` in it marks a read it could not make, or a chain longer than
    `CYCLE_DEPTH`, so the check is incomplete and the edge only proposed.
    """
    for end in (subject, other):
        if end["issue"] is None or end["relationships"] is None:
            return PROPOSE, "the reader cannot see %s, so the link is only proposed" % ref(end)
        if end["provenance"] == OUTSIDER:
            return PROPOSE, "%s is an outsider's issue: a link to it is only proposed" % ref(end)
    if other["issue"].get("state") != "open":
        return PROPOSE, "%s is closed" % ref(other)
    mine, theirs = ref(subject), ref(other)
    if op == "add_relates_to":
        if theirs in refs(subject["relationships"], "relates_to") or mine in refs(other["relationships"], "relates_to"):
            return SKIP, "already related"
        return WRITE, ""
    if theirs in refs(subject["relationships"], "blocked_by"):
        return SKIP, "already blocked by %s" % theirs
    if mine in refs(other["relationships"], "blocked_by"):
        return PROPOSE, "%s is already blocked by %s: the direction conflicts" % (theirs, mine)
    family = refs(subject["relationships"], "sub_issues") | {
        ((subject["relationships"].get("parent") or {}).get("ref") or "").casefold()}
    if theirs in family:
        return PROPOSE, "%s is the parent or a step of %s: a blocked-by link between them conflicts" % (theirs, mine)
    for read in chain:
        if read is None:
            return PROPOSE, "the cycle check could not read the whole blocked-by chain of %s" % theirs
        if mine in refs(read, "blocked_by"):
            return PROPOSE, "linking would make a cycle through %s" % theirs
    return WRITE, ""


def duplicate(run, target, verdict, candidates, operations, suppressed):
    """The verdict for closing `run` as a duplicate of `target` (D7).

    `run` and `target` are ends as for `edge`, in the run's repository. `verdict` is the plan's
    (`exact`, `related`, `none`); `candidates` the bundle's scored candidates; `operations` the plan's
    `close_duplicate` operations (more than one is several targets); `suppressed` is true when a human
    reopened this issue after a machine closed it as a duplicate.
    """
    if verdict != "exact":
        return PROPOSE, "possibly related to %s: not the same fix, so they stay open (a \"relates to\" link is proposed)" % ref(target)
    if len(operations) > 1:
        return PROPOSE, "several duplicate targets"
    if suppressed:
        return PROPOSE, "a person reopened this issue after it was closed as a duplicate: it is not closed again"
    for end in (run, target):
        if end["issue"] is None:
            return PROPOSE, "the reader cannot see %s" % ref(end)
        if end["provenance"] == OUTSIDER:
            return PROPOSE, "%s is an outsider's issue: the duplicate is only proposed" % ref(end)
    if target["issue"].get("state") != "open":
        return PROPOSE, "%s is closed: a closed precedent is only proposed" % ref(target)
    if (target["issue"].get("created_at") or "") >= (run["issue"].get("created_at") or ""):
        return PROPOSE, "%s is not older than this issue" % ref(target)
    candidate = next((c for c in candidates if c.get("number") == target["number"]), None)
    if candidate is None or candidate.get("band") != "judge":
        return PROPOSE, "%s is not a close enough match by the scorer: a score alone never closes" % ref(target)
    if projection.candidate_text(candidate)[1]:
        return PROPOSE, "the model saw only part of %s" % ref(target)
    return WRITE, ""


def reopened_after_machine_duplicate(timeline, machines):
    """Whether a person reopened the issue after a machine identity closed it as a duplicate (D7)."""
    closed_by_machine = False
    # The reader restores the `[bot]` suffix GraphQL drops (#290); the bare spelling stays accepted for old recordings
    machines = set(machines) | {login[:-len("[bot]")] for login in machines if login.endswith("[bot]")}
    for event in sorted(timeline, key=lambda e: e.get("createdAt") or ""):
        login = ((event.get("actor") or {}).get("login") or "").casefold()
        if event.get("__typename") == "ClosedEvent":
            closed_by_machine = event.get("stateReason") == "DUPLICATE" and login in machines
        elif event.get("__typename") == "ReopenedEvent" and closed_by_machine and login not in machines:
            return True
    return False
