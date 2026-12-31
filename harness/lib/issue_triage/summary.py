"""The summary comment in D10's fixed layout, in English, from the core's phrase table (ADR D10, D17).

`render` builds the whole comment from a derivation and a few resolved values. The marker is the code's own
first line; every other line passes through `sanitize`, so no quoted or model-written text can carry a
marker, a live mention or a working closing keyword. The headline, "Why" and "Do next" come from fixed
phrases and reason codes: they cost no model and never show a state name, a reason code or a probe number.
The JSON in "Details for tools" is derived output; nothing outside triage depends on its layout (D17).

`render` is pure and writes nothing. The writer (R4) posts what it returns.
"""

import json

from . import phrases, reasons
from .limits import LIMITS, SUMMARY_VERSION
from .sanitize import sanitize
from .vocabulary import MARKERS

REASON_BY_CODE = {r.code: r for r in reasons.REASONS}
# What a `waiting-pa` summary says when the summary holds no reason this version knows (never a raw code).
UNKNOWN_REASON = reasons.Reason("unknown", "something needs your attention.", "open the issue and decide.")


def reason_of(context):
    return REASON_BY_CODE.get(context.get("reason"), UNKNOWN_REASON)


def sentence(text):
    """`text` with its first letter capitalised, for a line that starts with a reason's lowercase clause."""
    return text[:1].upper() + text[1:]


def headline(derivation, context):
    """The headline of a derived state. `context` holds what the phrase names: reason, blockers, claimant..."""
    state = derivation.state
    if state == "closed":
        return phrases.HEADLINES["closed"].format(reason=context.get("closure", "done"))
    if state == "waiting-pa":
        return phrases.HEADLINES["waiting-pa"].format(reason=reason_of(context).why.rstrip("."))
    if state == "blocked":
        return phrases.HEADLINES["blocked"].format(
            blockers=", ".join("#%s" % n for n in context.get("blockers", ())) or "its steps",
            done=context.get("done", 0), total=context.get("total", 0))
    if state == "in-progress":
        line = phrases.HEADLINES["in-progress"].format(claimant=context.get("claimant") or "an implementer",
                                                       date=context.get("date") or "")
        return line.rstrip() if context.get("date") else line.replace(" since ", "").rstrip()
    if state == "in-review":
        actor = derivation.next_actor
        key = "in-review.unknown" if actor.unknown else "in-review.%s" % (
            "owner" if actor.actor == "machine-approver" else actor.actor)
        what = phrases.REVIEW_WHAT.get(context.get("deliverable"), "work")
        line = phrases.HEADLINES[key].format(what=what, pr=context.get("pr") or "")
        return line if context.get("pr") else line.replace(" (#)", "")  # a design has no pull request
    return phrases.HEADLINES[state]


def capped(phrase, context):
    """`phrase` with the dates of the daily cap that stopped this issue's judgment (`facts.cap_of`)."""
    return phrase.format(limit=LIMITS["model_runs_per_day"], **context["capped"])


def do_next(derivation, context):
    if context.get("status_move_required"):
        return "Move the issue to Backlog, then to Todo again."
    if derivation.state == "waiting-pa":
        return sentence(reason_of(context).do_next)
    if derivation.state == "in-review":
        return phrases.DO_NEXT_REVIEW[derivation.next_actor.actor]
    if derivation.state == "needs-triage" and context.get("capped"):
        return capped(phrases.CAPPED_DO_NEXT, context)
    return phrases.DO_NEXT[derivation.state]


def why(derivation, context):
    """The plain reason: a reason's own text for PA's moves, else one fixed line per state."""
    if context.get("status_move_required"):
        return "Triage could not verify who moved the issue to Todo."
    if derivation.state == "needs-triage" and context.get("capped"):
        return capped(phrases.CAPPED_WHY, context)
    text = sentence(reason_of(context).why) if derivation.state == "waiting-pa" else phrases.WHY.get(derivation.state, "")
    if context.get("capped") and derivation.state != "closed":
        text += " " + capped(phrases.CAPPED_NOTE, context)
    return text


def table(values):
    """The one-row table: `values` maps each column to `(text, who set it)`; a missing value is a dash."""
    cells = []
    columns = [column for column in phrases.TABLE_COLUMNS if column != "Risk" or column in values]
    for column in columns:
        text, setter = values.get(column, ("—", None))
        cells.append("%s (%s)" % (text, setter) if setter else text)
    header = "| " + " | ".join(columns) + " |"
    return [header, "|" + "---|" * len(columns), "| " + " | ".join(cells) + " |"]


def render(derivation, context, rev=1, since="", proposed=(), values=None, sections=(), history=(), details=None):
    """The summary comment of one issue. `rev` is the summary's own count from 1 (D10).

    `sections` are `(heading, text)` pairs (Scope, Acceptance criteria, Questions); `history` is a list of
    "date: event" strings; `details` is the JSON dictionary for tools, to which the schema version, the state
    and the rev are added. Everything below the marker is sanitized.
    """
    labels = phrases.SUMMARY_LABELS
    lines = ["**%s**" % headline(derivation, context),
             "%s: %s" % (labels["why"], why(derivation, context)),
             "%s: %s" % (labels["do_next"], do_next(derivation, context)),
             "%s: %s" % (labels["since"], since)]
    lines += ["%s: %s" % (labels["proposed"], item) for item in proposed]
    lines += [""] + table(values or {}) + [""]
    for heading, text in sections:
        lines += ["**%s**" % heading, text, ""]
    if history:
        lines.append("%s: %s" % (labels["history"], "; ".join(history)))
        lines.append("")
    data = dict(details or {}, schema=SUMMARY_VERSION, state=derivation.state, rev=rev)
    lines += ["<details><summary>%s</summary>" % labels["details"], "", "```json",
              json.dumps(data, sort_keys=True), "```", "</details>"]
    marker = MARKERS["summary"].replace("rev=N", "rev=%d" % rev)
    return marker + "\n" + sanitize("\n".join(lines))
