"""`preview <n>`: why is issue #n here, and what would triage do? (ADR D9). Writes nothing, in any mode.

`preview` derives the state from live reads, runs the reconcile planner for the configuration's mode, checks
the scheduling attribution the timeline shows (row 5), runs the creation-contract lint, and renders the
summary the writer would post. Everything it prints is a plan: no call here can write, because the reader
has no write operation and the planner only returns descriptions.
"""

import dataclasses
from datetime import date

from . import derive, facts as facts_module, lint, reconcile, rules, summary
from .rules import SCHEDULED, Event


def schedule_attribution(built, configuration, *, status_event=None, in_actions=False):
    """The row 5 outcome for a scheduled issue with no recorded scheduling act, or None.

    The timeline names who set the status, and whether an assignment caused GitHub's move (`via_assignment`,
    `matches_record`; see `facts.schedule_event`). With no event to attribute, the act is "unattributed": a
    local run cannot tell, so above autonomy `off` it is not the owner's (D3). A cut timeline may hide the
    newest status change, so it attributes nothing: None, and the view's `incomplete` and `withheld` say
    why (D11, #277).
    """
    facts = built.facts
    if facts.closed or facts.status not in SCHEDULED or "timeline" in built.incomplete:
        return None
    # A current new transition by someone else cannot reuse an older approval for the same revision.
    superseded = (status_event and status_event["from"] in (None, "Backlog")
                  and status_event["to"] == facts.status and status_event["actor"] != "owner")
    if facts.scheduled_recorded and not superseded:
        return None
    seen = status_event or built.schedule_event
    above_off = configuration["autonomy"] != "off"
    if seen and seen["to"] in SCHEDULED and seen["from"] in (None, "Backlog"):
        event = Event("status_changed", actor=seen["actor"], status_from=seen["from"], status_to=seen["to"],
                      via_assignment=seen["via_assignment"], matches_record=seen["matches_record"],
                      local=not seen.get("actions"), autonomy_above_off=above_off)
    elif not seen and not in_actions:
        event = Event("status_changed", actor="unattributed", status_from="Backlog", status_to=facts.status,
                      local=True, autonomy_above_off=above_off)
    else:
        return None
    return {"event": seen, "outcome": rules.transition(facts, event)}


def build(bundle, built, configuration, today=None):
    """The preview of one issue as a dictionary."""
    today = today or date.today()
    facts = built.facts
    outsider = bundle["issue"]["author"]["provenance"] == "outsider"
    unread = built.claim_activity.unread
    idle = facts_module.idle_days(facts_module.summary_record(bundle), built.claim_activity, today)
    now = derive.derive(facts)
    plan = reconcile.plan(facts, configuration["mode"], idle_days=idle or 0, outsider=outsider,
                          complete=not (bundle["incomplete"] or built.incomplete or unread))
    after = derive.derive(plan.facts)
    reason = next((o.request for o in reversed(plan.steps) if o.request), None) or plan.facts.request_reason
    context = dict(built.context, reason=reason, closure=bundle["issue"].get("state_reason") or "done")
    since = str(today)
    return {
        "issue": bundle["issue"]["number"], "repo": bundle["repo"], "mode": configuration["mode"],
        "title": bundle["issue"]["title"], "author": bundle["issue"]["author"]["provenance"],
        "type": bundle["issue"]["type"], "facts": dataclasses.asdict(facts), "state": now.state, "precedence": now.precedence,
        "inconsistent": list(now.inconsistent), "next_actor": now.next_actor._asdict() if now.next_actor else None,
        "status_problem": built.status_error,
        "headline": summary.headline(now, dict(context, reason=facts.request_reason)),
        "state_after": after.state,
        "plan": [{"row": o.row, "request": o.request, "refused": o.refusal,
                  "writes": [w.as_dict() for w in o.writes]} for o in plan.steps],
        "made": [w.as_dict() for w in plan.made], "proposed": [w.as_dict() for w in plan.proposed],
        "withheld": plan.withheld,
        "scheduling": _described(schedule_attribution(built, configuration)),
        "lint": lint.lint(bundle, configuration)._asdict() if not outsider else None,
        "candidates": [{"number": c["number"], "score": c["score"], "band": c["band"]} for c in bundle["candidates"]],
        "incomplete": bundle["incomplete"] or (
            ["%s was cut at its page limit" % name for name in built.incomplete]
            + (["the claim's activity was not read, so it is not treated as idle: %s" % ", ".join(unread)] if unread else [])),
        "summary": bundle["stub_summary"] or summary.render(  # an outsider's issue gets the D8 stub, never a real summary
            after, context, rev=((bundle.get("summary") or {}).get("rev") or 0) + 1, since=since,
            details={"revision": bundle["revision"]}),
    }


def _described(found):
    if not found:
        return None
    outcome = found["outcome"]
    return {"event": found["event"], "row": outcome.row, "request": outcome.request, "refused": outcome.refusal,
            "writes": [w.as_dict() for w in outcome.writes]}


def _scheduling_note(scheduling):
    if scheduling["request"]:
        return " → " + scheduling["request"]
    if scheduling["refused"]:
        return " (left alone: " + scheduling["refused"] + ")"
    if (scheduling["event"] or {}).get("matches_record"):
        return " (the writer's own assignment: the status is restored)"
    return " (the owner's act)"


def render(view):
    """The preview as text: the state and why, then the planned writes. Nothing is written."""
    lines = ["#%d  %s" % (view["issue"], view["title"][:70]),
             "author: %s · type: %s · mode: %s" % (view["author"], view["type"] or "none", view["mode"]),
             "state: %s (rule %d of 9)%s" % (view["state"], view["precedence"],
                                             "  ← " + ", ".join(view["inconsistent"]) if view["inconsistent"] else ""),
             "headline: %s" % view["headline"]]
    if view["status_problem"]:
        lines.append("status: %s" % view["status_problem"])
    lines.append("after reconcile: %s" % view["state_after"])
    for step in view["plan"]:
        text = ", ".join(w["kind"] + ("=%s" % (w["value"],) if w["value"] is not None else "") for w in step["writes"])
        lines.append("  row %s: %s" % (step["row"] or "-", "refused: " + step["refused"] if step["refused"] else
                                      (text or "nothing")))
    lines.append("would write (%s): %s" % (view["mode"], ", ".join(w["kind"] for w in view["made"]) or "nothing"))
    if view["proposed"]:
        lines.append("would only propose: %s" % ", ".join(w["kind"] for w in view["proposed"]))
    if view["scheduling"]:
        lines.append("scheduling: row %s%s" % (view["scheduling"]["row"], _scheduling_note(view["scheduling"])))
    if view["lint"]:
        lines.append("contract: %s%s" % ("conforms" if view["lint"]["ok"] else "does not conform: " + "; ".join(
            f["code"] for f in view["lint"]["findings"]), "; model pass needed" if view["lint"]["model_needed"] else
            "; no model needed"))
    if view["candidates"]:
        lines.append("candidates: " + ", ".join("#%d %s %s" % (c["number"], c["score"], c["band"]) for c in view["candidates"]))
    lines += ["incomplete: " + note for note in view["incomplete"]]
    lines.append("nothing was written")
    return "\n".join(lines)
