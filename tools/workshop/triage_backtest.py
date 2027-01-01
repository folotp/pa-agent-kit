#!/usr/bin/env python3
"""The backtest replay of issue triage (ADR 0001, D14 §4 and D16 §7; plan session R9; AT-BA-15).

Offline by construction: no network, no model and no GitHub write. It rebuilds each issue as it was when
opened in the writer's simulated GitHub (`tests/triage_github.py`), cuts the model's input with the
production code, and runs the production writer in `mode: apply` on the answer. The writes it records there
are the writes apply mode would have made. The model calls happen outside this file, once, by hand
(D16 §7): nothing here can start one.

A repository is a local directory:

    issues.jsonl     one issue a line: number, title, body, state, state_reason, created_at, closed_at, type,
                     labels (names), user {login, id, type}, sub_total
    config.json      the triage configuration to replay with
    labels.json      the repository's label names
    duplicates.json  {"<number>": <the issue it was closed as a duplicate of>}
    history.json     {"<parent>": [{"at", "event": added|removed|closed|reopened, "issue", "actor", "reason"}]}
    name.json        "OWNER/NAME" of the repository, required: references in the text are read against it

Commands:

    prepare DIR OUT NUMBER...   OUT/<n>.input.json (the model's prompt) and OUT/<n>.meta.json
    score DIR OUT               reads OUT/<n>.meta.json and OUT/<n>.result.json, writes OUT/<n>.score.json
    checks DIR                  the checks without a model, on every issue: counts and numbers only

What the replay cannot rebuild, and so states in its report: a title or body is today's, later edits
included; an issue opened again after a closure counts only its last closure; relationships, comments,
labels and assignees start empty. An issue already closed then is not offered as a duplicate candidate (the
approved method), although production scores it: such a candidate can only be proposed, never closed against.
"""

import contextlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "harness" / "lib"), str(ROOT / "tests")]
import triage_github  # noqa: E402
from issue_triage import apply, client, config, evidence, plan, projection, queue, scorer, workflow  # noqa: E402

COUNTERS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
SYNTHETIC_READY = {"ready": True, "missing": []}


def load(directory):
    """One repository's replay data. The configuration is checked as the writer checks it, then set to apply."""
    directory = Path(directory)

    def read(name, default):
        path = directory / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    lines = (directory / "issues.jsonl").read_text(encoding="utf-8").splitlines()
    issues = {item["number"]: item for item in map(json.loads, filter(None, lines))}
    name = read("name.json", None)
    if not name:
        raise ValueError("%s: name.json is missing" % directory)
    return {"name": name, "issues": issues,
            "config": dict(config.parse((directory / "config.json").read_text(encoding="utf-8")), mode="apply"),
            "labels": read("labels.json", []), "history": read("history.json", {}),
            "duplicates": {int(k): v for k, v in read("duplicates.json", {}).items()}}


@contextlib.contextmanager
def named(name):
    """The simulation names one repository; for a replay it answers as the replayed one."""
    before, triage_github.REPO = triage_github.REPO, name
    try:
        yield
    finally:
        triage_github.REPO = before


def owner_of(repository):
    return dict(triage_github.OWNER, login=repository["name"].split("/")[0])


class World(triage_github.Sim):
    """The simulated GitHub of one replay, with the accounts the replayed repository really has."""

    def __init__(self, repository):
        super().__init__(mode="apply", labels=tuple(repository["labels"]))
        self.config = repository["config"]
        self.users = {item["user"]["login"]: item["user"] for item in repository["issues"].values()}
        owner = owner_of(repository)
        self.users.setdefault(owner["login"], owner)
        agent = self.users.get("folotp-agent")
        self.write_actor = agent or triage_github.CLAUDE

    def read(self, operation, repo, **options):
        if operation == "user":
            found = self.users.get(options["login"])
            if found is None:
                raise triage_github.RequestFailed(404)
            return {"items": dict(found), "next": None}
        return super().read(operation, repo, **options)

    def add(self, item, *, state="open", type_name=None, reason=None, closed_at=None):
        issue = self.issue(item["number"], author=item["user"], title=item["title"], body=item["body"] or "",
                           type_name=type_name, state=state, created=item["created_at"])
        issue.update(state_reason=reason, closed_at=closed_at, labels=[])
        return issue


def open_at(item, moment):
    """Whether `item` existed and was open at `moment` (ISO 8601 text, which sorts as time does)."""
    return item["created_at"] < moment and (not item.get("closed_at") or item["closed_at"] > moment)


def opened(repository, number):
    """`(world, listing)`: GitHub as it was when `number` was opened.

    The issue is open with no type, comment or link. Earlier issues exist, open or closed as they then were,
    so a reference in the text reads its state of that day. Only the ones then open are duplicate candidates.
    """
    subject = repository["issues"][number]
    moment = subject["created_at"]
    world = World(repository)
    for item in repository["issues"].values():
        if item["created_at"] >= moment and item["number"] != number:
            continue
        if item["number"] == number or open_at(item, moment):
            world.add(item)
        else:
            world.add(item, state="closed", reason=item.get("state_reason"), closed_at=item.get("closed_at"))
    listing = [world.raw(world.issues[n]) for n in sorted(world.issues, reverse=True)
               if n == number or world.issues[n]["state"] == "open"]
    return world, (listing, True)


def judged(repository, world, listing, number):
    """`(bundle, task, projected)` as the judge job prepares them; task and projection None when none runs."""
    loaded = repository["config"]
    bundle = evidence.gather(world, repository["name"], number, loaded, listing=listing,
                             include_reference_states=True)
    projected = projection.for_model(bundle, loaded["areas"], types=loaded["types"])
    task = None if projected["skip"] else workflow.model_task(bundle, loaded)
    return bundle, task, projected


def writer_for(repository, world, listing):
    owner = owner_of(repository)["login"]
    return apply.Writer(world, lambda scope: client.Client(repository["name"], owner, scope, api=world),
                        repository["name"], repository["config"], today=date(2026, 12, 31),
                        sleep=lambda _seconds: None, listing=listing)


def prepare(repository, number):
    """`{"input", "meta"}` of one issue's model run, or `{"meta"}` alone when no model would run."""
    with named(repository["name"]):
        world, listing = opened(repository, number)
        bundle, task, projected = judged(repository, world, listing, number)
    bands = [{"number": c["number"], "score": c["score"], "band": c["band"]} for c in bundle["candidates"]]
    if task is None:
        return {"meta": {"issue": number, "task": None, "skip": projected["skip"], "candidates": bands}}
    prompt = projection.canonical({"issue": number, "task": task.name, "projection": projected["projection"]})
    return {"input": prompt,
            "meta": {"issue": number, "task": task.name, "model": task.family, "effort": task.effort,
                     "hashes": projected["input_hash"], "bytes": projected["bytes"], "candidates": bands}}


def usage_of(result):
    """The counters of one `claude -p --output-format json` answer, as the judge job records them."""
    counters = {key: (result.get("usage") or {}).get(key, 0) for key in COUNTERS}
    counters.update(turns=result.get("num_turns", 0), duration_ms=result.get("duration_ms", 0))
    return counters


def written(report):
    """The writes the run made, as `(kind, value)`."""
    return [{"write": w["write"], "target": w.get("target"), "value": w.get("value"), "result": w.get("result")}
            for w in report.writes]


def score(repository, meta, result):
    """What apply mode would have done with one recorded answer."""
    number = meta["issue"]
    answer = result.get("structured_output")
    raw = json.dumps(answer) if isinstance(answer, dict) else (answer or "")
    cut_short = result.get("stop_reason") == "max_tokens" or result.get("subtype") == "error_max_turns"
    if cut_short:
        raw = ""  # as the judge job does: a plan from a run out of budget is not applied
    usage = usage_of(result)
    with named(repository["name"]):
        world, listing = opened(repository, number)
        checked = plan.validate(raw, number, (), repository["name"], types=tuple(repository["config"]["types"]),
                                areas=tuple(a["label"] for a in repository["config"]["areas"] if "label" in a))
        model_input = dict(meta, run_id=number, reason=None,
                           costs=[dict(usage, model=meta["model"], effort=meta["effort"])])
        report = writer_for(repository, world, listing).apply(number, raw or None, model_input=model_input)
        after = world.issues[number]
    return {"issue": number, "task": meta["task"], "model": meta["model"], "effort": meta["effort"],
            "valid": checked.ok and checked.plan["task"] == meta["task"], "errors": checked.errors, "plan": checked.plan, "usage": usage,
            "writes": written(report), "proposed": report.proposed, "withheld": report.withheld,
            "closed": after["state"] == "closed", "state_reason": after["state_reason"],
            "duplicate_of": after["duplicate_of"], "candidates": meta["candidates"]}


def overwrite_check(repository, number):
    """With a person's type and priority set, apply mode may only propose others (D9).

    The plan here is made up to disagree with both at HIGH confidence, the only case that could write.
    `checked` is False when the run never reached the fields, so the result cannot pass by doing nothing.
    With a single configured type there is no type to disagree with: only the priority is tried.
    """
    loaded = repository["config"]
    item = repository["issues"][number]
    types, levels = sorted(loaded["types"]), list(loaded["priority"]["levels"])
    current = item["type"] if item["type"] in types else types[0]
    other = next((name for name in types if name != current), None)
    with named(repository["name"]):
        world, listing = opened(repository, number)
        world.issues[number].update(type={"name": current}, priority=levels[-1])
        _, task, projected = judged(repository, world, listing, number)
        if projected["skip"]:
            return {"issue": number, "checked": False, "overwritten": []}
        task_name = task.name if task else "JUDGE"
        choice = {"rationale": "synthetic", "confidence": "HIGH"}
        synthetic = {"schema": 1, "issue": number, "task": task_name, "deliverable": "implementation",
                     "readiness": SYNTHETIC_READY, "priority": dict(choice, value=levels[0])}
        if other:
            synthetic["type"] = dict(choice, value=other)
        model_input = {"hashes": projected["input_hash"], "task": task_name, "run_id": number, "costs": []}
        report = writer_for(repository, world, listing).apply(number, json.dumps(synthetic),
                                                              model_input=model_input)
        after = world.issues[number]
    overwritten = [field for field, kept, now in (("type", current, (after["type"] or {}).get("name")),
                                                  ("priority", levels[-1], after["priority"])) if kept != now]
    proposed = [line for line in report.proposed if line.startswith(("Type ", "Priority "))]
    return {"issue": number, "checked": len(proposed) == (2 if other else 1), "overwritten": overwritten}


def parent_moments(repository, parent):
    """Each moment at which triage could find every step of the open `parent` closed: `(at, {step: closure}, sweep)`.

    Production looks when a linked step closes, and again in the weekly sweep. A state that only a link made,
    and that another change ended within the week, is therefore not one triage would have seen: a batch of
    links added to finished work passes through many.
    """
    linked, closed, parent_open, spans = [], {}, True, []
    events = sorted(repository["history"].get(str(parent), []), key=lambda e: e["at"])
    for event in events:
        number, kind = event["issue"], event["event"]
        if number == parent:
            parent_open = kind != "closed"
        elif kind == "added" and number not in linked:
            linked.append(number)
        elif kind == "removed" and number in linked:
            linked.remove(number)
        elif kind == "closed":
            closed[number] = event
        elif kind == "reopened":
            closed.pop(number, None)
        complete = parent_open and bool(linked) and all(step in closed for step in linked)
        state = tuple(linked) if complete else None
        if not spans or spans[-1]["state"] != state:
            spans.append({"state": state, "since": event["at"], "seen": None,
                          "steps": {step: closed[step] for step in linked} if state else {}})
        if state and kind == "closed" and number in linked and not spans[-1]["seen"]:
            spans[-1].update(seen=event["at"], steps={step: closed[step] for step in linked})
    found = []
    for span, after in zip(spans, spans[1:] + [None]):
        if not span["state"]:
            continue
        lasts = after is None or swept(span["since"], after["since"])
        if span["seen"] or lasts:
            found.append((span["seen"] or span["since"], span["steps"], lasts))
    return found


def swept(first, second):
    """Whether a weekly sweep (Monday 04:17 UTC, `issue-triage.yml`) ran after `first` and before `second`.

    A sweep handles one group of open issues, and which one a past week picked cannot be rebuilt, so every
    sweep is taken to reach the parent: the check may report a closure too many, never one too few.
    """
    start, end = (datetime.fromisoformat(at.replace("Z", "+00:00")) for at in (first, second))
    monday = (start - timedelta(days=start.weekday())).replace(hour=4, minute=17, second=0, microsecond=0)
    return (monday if monday > start else monday + timedelta(days=7)) < end


def closes_at(repository, parent, steps, sweep):
    """Whether the writer, run on `parent` with these closed `steps`, closes it in mode apply (row 14)."""
    with named(repository["name"]):
        world = World(repository)
        world.add(repository["issues"][parent], type_name=repository["issues"][parent]["type"])
        for number, closure in steps.items():
            step = world.add(repository["issues"][number], state="closed", reason=closure["reason"],
                             closed_at=closure["at"], type_name=repository["issues"][number]["type"])
            step["closed_by"] = world.users.get(closure["actor"], {"login": closure["actor"]})
            step["status"] = {"completed": "Done", "not_planned": "Not planned",
                              "duplicate": "Duplicate"}.get(closure["reason"])
            step["timeline"].append({"__typename": "ClosedEvent", "actor": {"login": closure["actor"]},
                                     "stateReason": (closure["reason"] or "").upper(), "createdAt": closure["at"]})
            world.link_parent(parent, number)
        # As in production, the run of the step closed last reconciles its parent (D5), and a sweep runs the
        # parent itself: a step by an outsider ends its own run before the parent is reached.
        last = max(steps, key=lambda number: steps[number]["at"])
        writer_for(repository, world, ([], True)).apply(last)
        if sweep and world.issues[parent]["state"] != "closed":
            writer_for(repository, world, ([], True)).apply(parent)
        return world.issues[parent]["state"] == "closed"


def parent_check(repository, parent):
    """The first moment apply mode would have closed `parent`, and what the owner did with it.

    `same`: the owner closed it as completed and no step was added in between. `never`: apply mode would not
    have closed it. `not_evaluated`: a step is missing from the data. Anything else is a closure the owner did
    not make: `early` (a step came later), `open` (still open), `not_planned` or `duplicate`.
    """
    item = repository["issues"][parent]
    for at, steps, sweep in parent_moments(repository, parent):
        missing = sorted(step for step in steps if step not in repository["issues"])
        if missing:  # untested is not the same as never closed
            return {"issue": parent, "at": at, "verdict": "not_evaluated", "steps": missing, "added_later": []}
        if not closes_at(repository, parent, steps, sweep):
            continue
        # A step linked after the owner closed the parent as completed says nothing against closing it then.
        until = item["closed_at"] if item["state"] == "closed" and item.get("state_reason") == "completed" else None
        later = [e for e in repository["history"][str(parent)]
                 if e["event"] == "added" and e["at"] > at and e["issue"] not in steps
                 and not (until and e["at"] > until)]
        if later:
            verdict = "early"
        elif item["state"] != "closed":
            verdict = "open"
        else:
            verdict = "same" if item.get("state_reason") == "completed" else item.get("state_reason")
        return {"issue": parent, "at": at, "verdict": verdict, "steps": sorted(steps),
                "added_later": sorted({e["issue"] for e in later})}
    return {"issue": parent, "at": None, "verdict": "never", "steps": [], "added_later": []}


def bands(repository, numbers):
    """Candidate pairs per scorer band at each issue's creation, and which of them the owner held duplicates."""
    found = {band: {"pairs": 0, "issues": set(), "closed_as_duplicate": []} for band in (scorer.JUDGE, scorer.RELATED)}
    for number in numbers:
        with named(repository["name"]):
            world, listing = opened(repository, number)
            bundle = evidence.gather(world, repository["name"], number, repository["config"], listing=listing)
        for candidate in bundle["candidates"]:
            entry = found[candidate["band"]]
            entry["pairs"] += 1
            entry["issues"].add(number)
            other, recorded = candidate["number"], repository["duplicates"]
            if recorded.get(number) == other or recorded.get(other) == number:  # the owner may close either one
                entry["closed_as_duplicate"].append([number, candidate["number"]])
    return {band: dict(entry, issues=sorted(entry["issues"])) for band, entry in found.items()}


def checks(repository):
    """Every check that needs no model, over every issue of the repository."""
    numbers = sorted(repository["issues"])
    overwrite = [overwrite_check(repository, number) for number in numbers]
    # A parent whose steps were all removed since counts no step today, and may still have been closed wrongly.
    parents = [parent_check(repository, int(parent))
               for parent, events in sorted(repository["history"].items(), key=lambda item: int(item[0]))
               if int(parent) in repository["issues"] and (repository["issues"][int(parent)].get("sub_total")
                                                           or any(e["event"] == "added" for e in events))]
    return {"issues": len(numbers),
            "overwrite": {"checked": sum(r["checked"] for r in overwrite),
                          "not_reached": [r["issue"] for r in overwrite if not r["checked"]],
                          "overwritten": [r for r in overwrite if r["overwritten"]]},
            "parents": parents, "bands": bands(repository, numbers)}


def wrong_closures(repository, scores, parents=()):
    """The closures apply mode would have made that the owner did not make."""
    wrong = [{"issue": s["issue"], "duplicate_of": s["duplicate_of"]} for s in scores
             if s["closed"] and repository["duplicates"].get(s["issue"]) != s["duplicate_of"]]
    return wrong + [{"issue": p["issue"], "parent": p["verdict"]} for p in parents
                    if p["verdict"] not in ("same", "never", "not_evaluated")]


def cost(scores):
    """Runs, tokens, turns and duration per `model/effort` (D16 §10)."""
    totals = {}
    for entry in scores:
        queue.add_usage(totals, {"%s/%s" % (entry["model"], entry["effort"]): dict(entry["usage"], runs=1)})
    return totals


def main(argv):
    if len(argv) >= 2 and argv[0] == "checks":
        print(json.dumps(checks(load(argv[1])), indent=1))
        return 0
    if len(argv) < 3 or argv[0] not in ("prepare", "score"):
        print(__doc__, file=sys.stderr)
        return 2
    repository, out = load(argv[1]), Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    if argv[0] == "prepare":
        for number in map(int, argv[3:]):
            prepared = prepare(repository, number)
            if "input" in prepared:
                (out / ("%d.input.json" % number)).write_text(prepared["input"], encoding="utf-8")
            (out / ("%d.meta.json" % number)).write_text(json.dumps(prepared["meta"]), encoding="utf-8")
        return 0
    scores = []
    for result in sorted(out.glob("*.result.json")):
        number = result.name.split(".")[0]
        meta = json.loads((out / (number + ".meta.json")).read_text(encoding="utf-8"))
        entry = score(repository, meta, json.loads(result.read_text(encoding="utf-8")))
        (out / (number + ".score.json")).write_text(json.dumps(entry, indent=1), encoding="utf-8")
        scores.append(entry)
    print(json.dumps({"runs": len(scores), "invalid": [s["issue"] for s in scores if not s["valid"]],
                      "wrong_closures": wrong_closures(repository, scores), "cost": cost(scores)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
