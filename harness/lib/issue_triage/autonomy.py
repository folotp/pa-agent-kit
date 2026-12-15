"""D15's fail-closed autonomy gate. Risk is read from GitHub, never from a plan."""

from github_http import Refusal

from .limits import AUTONOMY_LEVELS
from .variables import effective_level

PAUSE = "TRIAGE_AUTONOMY"
RISK_LEVELS = AUTONOMY_LEVELS[1:]


def level(reader, repo, configuration):
    """Read the current pause. A proven absent variable is different from a failed read."""
    item = reader.read("repo-variable", repo, name=PAUSE)["items"]
    if (not isinstance(item, dict) or item.get("name") != PAUSE or "value" not in item
            or (item["value"] is None and item.get("set") is not False)):
        raise Refusal("GitHub did not return a readable TRIAGE_AUTONOMY value")
    return effective_level(configuration.get("autonomy", "off"), {PAUSE: item["value"]})


def risk_event(event):
    return (event.get("issueField") or {}).get("name") == "Risk" and event.get("__typename") in (
        "IssueFieldAddedEvent", "IssueFieldChangedEvent", "IssueFieldRemovedEvent")


def attributed_risk(fields, timeline, owner):
    """Count only the latest Risk event, from the owner and matching the current native value."""
    found = [field.get("value") for field in fields if field.get("field") == "Risk"
             and field.get("type") == "IssueFieldSingleSelectValue"]
    if len(found) != 1 or not isinstance(found[0], str) or found[0].lower() not in RISK_LEVELS:
        return None
    event = next((e for e in timeline if risk_event(e)), {})
    if (event.get("actor") or {}).get("login", "").casefold() != owner.casefold():
        return None
    kind = event["__typename"]
    if kind == "IssueFieldRemovedEvent":
        return None
    options = event.get("newOptions" if kind == "IssueFieldChangedEvent" else "options")
    return found[0].lower() if options == [{"name": found[0]}] else None


def risk(reader, repo, number, owner, fields=None):
    # Read the field before the timeline. A mismatch, including a newer removal, counts as unset.
    fields = fields if fields is not None else reader.read("issue-fields", repo, number=number)["items"]
    if fields["truncated"] or not any(item.get("field") == "Risk" for item in fields.get("values") or []):
        return None
    cursor = None
    while True:
        page = reader.read("issue-timeline", repo, number=number, **({"cursor": cursor} if cursor else {}))
        if any(risk_event(event) for event in page["items"]) or not page["next"]:
            return attributed_risk(fields["values"], page["items"], owner)
        cursor = page["next"]


def allows(effective, issue_risk):
    return issue_risk in RISK_LEVELS and AUTONOMY_LEVELS.index(issue_risk) <= AUTONOMY_LEVELS.index(effective)


def can_accept(identity, deliverable, effective, issue_risk, participants):
    """The caller has already resolved identity against the configured machine IDs."""
    identity = identity.casefold()
    return (identity != "github-actions[bot]" and deliverable in ("design", "verification")
            and identity not in {login.casefold() for login in participants if login}
            and allows(effective, issue_risk))
