"""GitHub Actions entry points for D11. The existing writer owns every mutation."""

import base64
import json
import os
import shlex
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_http import AGENT_ACCOUNT, GitHub, Refusal, RequestFailed, number as issue_bound
from github_read import has_next_page

from . import apply, client, config, evidence, facts, lint, plan, projection, queue, text, variables, vocabulary
from .limits import LIMITS, RETRY_LOOKBACK_DAYS

WORKFLOW = "issue-triage.yml"
# A file of its own: `sweep_warning` counts the scheduled runs of WORKFLOW, so a daily run there would hide a weekly
# sweep that stopped.
RETRY_WORKFLOW = "issue-triage-retry.yml"
MODEL_STEPS = {"Judge issue", "Repair plan"}
# The tool through which Claude Code takes the answer that `--json-schema` asks for. The prompt names it too.
ANSWER_TOOL = "StructuredOutput"
# Who started a run on request (ADR 0009). Every other run is automated.
OWNER, AGENT = "owner", "agent"
# What a run that PA starts may spend, whatever the day has used: its judgment and one repair.
OWNER_SLOTS = 2


def issue_number(value):
    """Reject booleans, fractions and out-of-range numbers before addressing an issue."""
    if type(value) is str and value.isascii() and value.isdecimal() and len(value) <= 16:
        value = int(value)
    return issue_bound(value)


def outputs(**values):
    """Actions outputs are single-line transport values, never source code for a shell step."""
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in values.items():
            if "\n" in str(value) or "\r" in str(value):
                raise Refusal("multiline Actions output")
            print(f"{key}={value}", file=stream)


def event():
    return json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))


def setup():
    payload = event()
    kind = os.environ["GITHUB_EVENT_NAME"]
    if kind == "schedule":
        number = ""
    elif kind == "workflow_dispatch":
        number = issue_number(payload["inputs"]["issue"])
    else:
        issue = payload["issue"]
        if issue.get("pull_request"):
            raise Refusal("issue triage does not run on pull requests")
        number = issue_number(issue["number"])
    pause, = variables.effective(os.environ)
    if pause.status == "refused":
        print("Invalid TRIAGE_AUTONOMY value. Using off.")
    workdir = Path(tempfile.mkdtemp(prefix="triage-", dir=os.environ["RUNNER_TEMP"]))
    config_dir = workdir.with_suffix(".config")
    config_dir.mkdir()
    outputs(issue=number, autonomy=pause.value, timeout=LIMITS["timeout_minutes"],
            workdir=workdir, config_dir=config_dir, output_tokens=LIMITS["output_tokens"],
            has_secret="true" if os.environ.get("HAS_CLAUDE_TOKEN") == "true" else "false")


def pages(api, path, key=None, *, history_limit=None, **filters):
    """Follow REST pagination. Callers stop as soon as their bound is reached."""
    for page in range(1, LIMITS["reads_per_run"] + 1):
        items, headers = api.request(path, parameters=dict(filters, per_page=100, page=page))
        if history_limit is not None and items.get("total_count", 0) >= history_limit:
            raise Refusal("Actions run history is capped; the daily model count is incomplete")
        yield from items if key is None else items[key]
        if not has_next_page(headers):
            return
    raise Refusal("Actions read budget exhausted")


def run_path(repo):
    return f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs"


def requester(kind, account, owner_id):
    """Who started a run on request: `OWNER`, `AGENT`, or None for an automated run (ADR 0009).

    Only a `workflow_dispatch` by one of these two accounts is a request. An issue event is automated even when a
    session's edit caused it, and so is the daily retry, which the workflow's own account dispatches. `account` is
    what GitHub recorded (the event's `sender`, a past run's `actor`), so nothing written in an issue reaches this.
    """
    if kind != "workflow_dispatch" or not account:
        return None
    if type(owner_id) is int and account.get("id") == owner_id:
        return OWNER
    return AGENT if str(account.get("login", "")).casefold() == AGENT_ACCOUNT.casefold() else None


def model_slots(api, repo, run_id, today, owner_id=None, by=None):
    """The model calls left today for a run that `by` started (see `requester`).

    Each kind of run has its own count: automated runs share `model_runs_per_day`, the agent account's requests
    share `agent_requests_per_day`, and PA's have no limit. A past run whose actor is unknown counts as automated.

    Count jobs that reached the model step, including failed attempts. A rerun cannot spend a second slot. Look back one day for jobs crossing UTC midnight.
    An older queued run waits for a fresh event before it can call the model.
    """
    if by == OWNER:
        return OWNER_SLOTS
    seen_current = False
    remaining = LIMITS["agent_requests_per_day" if by == AGENT else "model_runs_per_day"]
    yesterday = today - timedelta(days=1)
    for run in pages(api, run_path(repo), "workflow_runs", history_limit=1000, created=f">={yesterday}"):
        if run["id"] == run_id:
            seen_current = True
            continue
        # Spare the read budget: these runs cannot hold a model step that started today.
        if (run.get("event") == "schedule" or run.get("conclusion") == "skipped"
                or (run.get("status") == "completed" and run.get("updated_at", "9")[:10] < today.isoformat())):
            continue
        if requester(run.get("event"), run.get("actor"), owner_id) != by:
            continue
        path = f"/repos/{repo}/actions/runs/{run['id']}/attempts/1/jobs"
        for job in pages(api, path, "jobs"):
            if job["name"] == "judge":
                remaining -= sum(
                    step["name"] in MODEL_STEPS and (step.get("started_at") or "")[:10] == today.isoformat()
                    and step["conclusion"] != "skipped" for step in job["steps"]
                )
        if remaining <= 0:
            return 0
    if not seen_current:
        raise Refusal("current run is outside the daily budget window")
    return remaining


def model_task(bundle, loaded):
    """Only trusted issues whose lint requires judgment go to the model."""
    if bundle["incomplete"]:
        raise Refusal("judge evidence incomplete")
    tasks = {task.name: task for task in vocabulary.TASK_CLASSES}
    retry = facts.summary_record(bundle).get("plan_retry")
    if retry:
        return tasks.get(retry)
    classification = lint.lint(bundle, loaded)
    if not classification.model_needed:
        return None
    issue = bundle["issue"]
    classification_only = (issue["author"]["provenance"] == vocabulary.MACHINE
                           and all(item["code"] in ("no-type", "unmapped-type")
                                   for item in classification.findings)
                           and not any(candidate["band"] == "judge" for candidate in bundle["candidates"]))
    return tasks["CLASSIFY" if classification_only else "JUDGE"]


def waiting_for_todo_move(reader, repo, number, bundle, loaded):
    """Check the reconcile hold before spending a model slot, using only read evidence."""
    if facts.mapping_of(bundle["issue"]["type"], loaded) == "unmanaged":
        return False
    statuses_read = facts.read_all(reader, "planning-statuses", repo, number=number)
    status, _ = facts.canonical_status(statuses_read, loaded)
    if status != "Todo":
        return False
    record = facts.summary_record(bundle)
    issue = reader.read("issue", repo, number=number)["items"]
    payload = event()
    status_event = apply.actions_status(payload, issue, status, record, bundle)
    # A recorded schedule or current transition already settles the hold. Otherwise read
    # development and timeline evidence for a claim, recorded assignment or owner edit.
    scheduled = facts.scheduled_for_revision(record, bundle["revision"])
    if not apply.todo_needs_attribution(facts.Facts(status=status, scheduled_recorded=scheduled), status_event):
        return False
    extra = facts.gather(reader, repo, number, bundle, loaded, statuses_read=statuses_read, read_reviews=False)
    built = facts.build(bundle, extra, loaded)
    edited = apply.owner_edit(payload, record, built.facts, bundle)
    return apply.todo_needs_attribution(built.facts, status_event or built.schedule_event, owner_edited=edited)


def prepare():
    if os.environ["GITHUB_RUN_ATTEMPT"] != "1":
        print("Judge skipped: rerun")
        return
    reader, repo = evidence.run_reader()
    number = issue_number(os.environ["ISSUE"])
    loaded = config.load_remote(reader, repo)
    if loaded is None:
        print("Judge skipped: triage inactive")
        return
    bundle = evidence.gather(reader, repo, number, loaded, include_reference_states=True)
    status, error = facts.pending_scope_status(reader, repo, number, bundle, loaded)
    if error:
        raise Refusal(error)
    projected = projection.for_model(bundle, loaded["areas"], status=status, types=loaded["types"])
    if projected["skip"]:
        print("Judge skipped: " + projected["skip"])
        return
    task = model_task(bundle, loaded)
    if task is None:
        print("Judge skipped: deterministic validation")
        return
    if waiting_for_todo_move(reader, repo, number, bundle, loaded):
        print("Judge skipped: Todo needs an attributable status change")
        return
    today = datetime.now(timezone.utc).date()
    payload = event()
    owner_id = payload["repository"]["owner"]["id"]
    by = requester(os.environ["GITHUB_EVENT_NAME"], payload.get("sender"), owner_id)
    slots = model_slots(reader.api, repo, int(os.environ["GITHUB_RUN_ID"]), today, owner_id, by)
    if slots <= 0:
        print("Judge skipped: " + facts.CAP_REACHED)
        # The writer says so in the summary and marks the issue for the daily retry (#522).
        outputs(plan=envelope({"issue": number, "plan": None, "reason": facts.CAP_REACHED, "day": str(today)}))
        return
    workdir = Path(os.environ["TRIAGE_WORKDIR"])
    # The CLI starts in an empty directory. Its input and metadata live beside it.
    prompt = workdir.with_suffix(".input.json")
    prompt.write_text(projection.canonical({"issue": number, "task": task.name,
                                           "projection": projected["projection"]}), encoding="utf-8")
    workdir.with_suffix(".metadata.json").write_text(
        json.dumps({"hashes": projected["input_hash"], "task": task.name, "issue": number,
                    "model": task.family, "effort": task.effort, "slots": slots}), encoding="utf-8")
    args = shlex.join([
        # The pinned action's argument parser drops separate empty strings.
        "--setting-sources=", "--strict-mcp-config", "--tools=",
        "--system-prompt-file", str(plan.PROMPT_FILE), "--json-schema", projection.canonical(plan.schema()),
        "--model", task.family, "--effort", task.effort, "--max-turns", str(LIMITS["model_turns"]),
        # The SDK requires stream-json on the wire and exports the structured result as JSON.
        "--no-session-persistence",
    ])
    outputs(model=task.family, prompt=prompt, args=args)


def execution_log(execution_file):
    """Claude's messages, or none when the model step left no file. They can contain issue text: never print them."""
    return json.loads(Path(execution_file).read_text(encoding="utf-8")) if execution_file else []


def model_usage(messages):
    """Read only the usage counters and the outcome from Claude's messages."""
    if not messages:
        return {}, None, None
    result = next((message for message in reversed(messages) if message.get("type") == "result"), {})
    keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    counters = {key: result.get("usage", {}).get(key, 0) for key in keys}
    counters.update(turns=result.get("num_turns", 0), duration_ms=result.get("duration_ms", 0))
    return (
        {key: value for key, value in counters.items() if type(value) is int and value >= 0},
        result.get("subtype"), result.get("stop_reason"),
    )


def blocks_of(message):
    """The content blocks of one message of the execution log; a plain text content has none."""
    content = (message.get("message") or {}).get("content")
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def answer_steps(messages):
    """How the model reached its answer, in words that are safe to print (#539).

    The action hides the messages, so without this a failed run does not show why. Only fixed words and the schema's
    own field names come out: no text of the issue or of the model, not even a field name that the model made up.
    """
    steps, calls = [], {}
    for message in messages:
        for block in blocks_of(message):
            kind = block.get("type")
            if message.get("type") == "assistant":
                if kind == "tool_use" and block.get("name") == ANSWER_TOOL:
                    calls[block.get("id")] = block.get("input")
                    steps.append("answer")
                elif kind in ("text", "thinking", "tool_use"):
                    steps.append({"text": "text", "thinking": "reasoning", "tool_use": "other tool"}[kind])
            elif kind == "tool_result" and block.get("is_error") and block.get("tool_use_id") in calls:
                errors = []
                plan.check(calls[block["tool_use_id"]], plan.schema(), "plan", errors)
                named = ["unknown field" if error.endswith(": not allowed") else error for error in errors[:5]]
                steps.append("rejected (%s)" % ("; ".join(named) or "no schema problem found"))
        if cut_off(message):
            steps.append("cut at the output limit")
    return steps


def cut_off(message):
    """Whether Claude Code reports that this answer passed the output limit."""
    return message.get("type") == "assistant" and message.get("error") == "max_output_tokens"


def collect():
    """Bind a plan to its judged input, or prepare at most one budgeted schema repair."""
    workdir = Path(os.environ["TRIAGE_WORKDIR"])
    metadata_file = workdir.with_suffix(".metadata.json")
    metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    raw = os.environ["STRUCTURED_PLAN"]
    messages = execution_log(os.environ.get("EXECUTION_FILE"))
    usage, subtype, stop_reason = model_usage(messages)
    costs = metadata.setdefault("costs", [])
    if usage:
        costs.append(dict(usage, model=metadata["model"], effort=metadata["effort"]))
        print("Judge usage: " + json.dumps(costs[-1], sort_keys=True))
        print("Judge steps: " + (", ".join(answer_steps(messages)) or "none recorded"))
    run_id = int(os.environ["GITHUB_RUN_ID"])
    # After its last attempt at a cut answer, Claude Code reports "success" and no `max_tokens` stop.
    if (stop_reason == "max_tokens" or subtype == "error_max_turns"
            or (not raw and any(cut_off(message) for message in messages))):
        return handoff(metadata, run_id, None, "budget reached")
    if not raw and subtype != "error_max_structured_output_retries":
        return handoff(metadata, run_id, None, "model returned no plan")
    if len(raw.encode("utf-8")) > plan.MAX_PLAN_BYTES:
        raw = ""
    checked = plan.validate(raw, metadata["issue"])
    bad_plan = not checked.ok or checked.plan["task"] != metadata["task"]
    # `slots` is what `prepare` counted: the judge group is serialized, so only this job has spent one since.
    if bad_plan and os.environ.get("REPAIR") != "true" and metadata["slots"] >= 2:
        # The model's response and schema errors never become a repair prompt.
        original = workdir.with_suffix(".input.json").read_text(encoding="utf-8")
        repair_prompt = workdir.with_suffix(".repair.json")
        repair_prompt.write_text("Return exactly one plan matching the requested schema.\n" + original,
                                 encoding="utf-8")
        metadata_file.write_text(json.dumps(metadata), encoding="utf-8")
        outputs(repair_prompt=repair_prompt)
        return 0
    return handoff(metadata, run_id, raw)


def envelope(value):
    """What the judge job hands to the reconcile job: one line that no shell step reads as code."""
    return base64.b64encode(json.dumps(value).encode("utf-8")).decode("ascii")


def handoff(metadata, run_id, raw, reason=None):
    """Transfer bounded usage even when a failed call leaves no judgment to apply."""
    metadata.update(plan=raw, run_id=run_id, reason=reason)
    outputs(plan=envelope(metadata))
    if reason:
        print("Judge withheld: " + reason)
        return 1
    return 0


class RateWatch:
    """A transport that remembers whether GitHub answered that a rate limit was reached.

    The writer records a refused write and goes on, so the sweep cannot learn this from what is raised. GraphQL
    also answers a limit as HTTP 200, with an error of type `RATE_LIMITED` or, for a secondary limit, only a
    message that names it.
    """

    def __init__(self, api):
        self.api, self.limited = api, False

    def request(self, path, **kwargs):
        try:
            answer = self.api.request(path, **kwargs)
        except RequestFailed as exc:
            self.limited = self.limited or exc.rate_limited
            raise
        if path == "/graphql" and isinstance(answer[0], dict):
            self.limited = self.limited or any(
                str(error.get("type", "")).startswith("RATE_LIMIT")
                or "secondary rate limit" in str(error.get("message", ""))
                for error in answer[0].get("errors") or ())
        return answer


def sweep_numbers(api, repo, today=None):
    """The group of open issues this week's sweep handles (D11). REST also returns pull requests.

    The open issues, in number order, are cut into groups of at most `sweep_issues`, and the week picks one, so
    every issue is reached without storing a position, even when the sweep changes nothing. Weeks start on
    Monday and are counted from a fixed day, not by ISO week number, which restarts each January and would
    skip groups. A group can move when an issue is closed or opened: the guarantee of one visit per cycle
    holds while the set of open issues does not change.
    """
    today = today or datetime.now(timezone.utc).date()
    path = f"/repos/{repo}/issues"
    numbers = sorted({issue_number(item["number"])
                      for item in pages(api, path, state="open", sort="created", direction="asc")
                      if "pull_request" not in item})
    size = LIMITS["sweep_issues"]
    groups = [numbers[start:start + size] for start in range(0, len(numbers), size)]
    week = (today.toordinal() - 1) // 7  # day 1, 0001-01-01, was a Monday
    return groups[week % len(groups)] if groups else []


def reconcile():
    # Every issue has its own normal writer budget; selecting the sweep batch happens
    # before writing so updates cannot move results between pages during selection.
    sweep = os.environ["GITHUB_EVENT_NAME"] == "schedule"
    transport = RateWatch(GitHub()) if sweep else None
    reader, repo = evidence.run_reader(api=transport)
    if sweep:
        numbers = sweep_numbers(transport, repo)
        model = None
    else:
        numbers = [issue_number(os.environ["ISSUE"])]
        raw = os.environ.get("TRIAGE_PLAN")
        model = json.loads(base64.b64decode(raw, validate=True)) if raw else None
    client.writing_account(repo)
    loaded = config.load_remote(reader, repo)
    if loaded is None:
        print("Triage inactive")
        return 0
    loaded["autonomy"] = variables.effective_level(loaded["autonomy"], os.environ)
    owner = repo.split("/")[0]
    # A sweep makes the repository-wide reads once: repeated for each issue, they pass the workflow token's
    # hourly request limit (#487).
    shared = {"identities": evidence.resolve_identities(reader, repo, loaded["machine_identities"]),
              "listing": evidence.candidate_listing(reader, repo)} if sweep else {}
    failed = False
    for position, number in enumerate(numbers):
        reader, _ = evidence.run_reader(api=transport)  # a read budget per issue
        writer = apply.Writer(reader, lambda scope: client.Client(repo, owner, scope, api=transport), repo, loaded,
                              in_actions=True, **shared)
        try:
            report = writer.apply(number, model["plan"] if model else None,
                                  model_input=model, actions_event=event() if not sweep else None)
        except (Refusal, evidence.EvidenceError) as exc:
            if not sweep:
                raise
            print(f"Sweep issue #{number} failed: {exc}")
            failed = True
        else:
            print(apply.render_report(report))
            failed |= bool(report.failed or report.summary.startswith("failed"))
        if transport and transport.limited:
            left = ", ".join(f"#{n}" for n in numbers[position + 1:]) or "none"
            print(f"Sweep stopped: GitHub's rate limit was reached. #{number} may be incomplete. Not started: {left}")
            return 1
    return int(failed)


def capped_issues(reader, repo, repository, loaded, today):
    """The issues that the cap of an earlier day stopped, longest waiting first (#522).

    Only the newest summary of an issue counts, and only from a machine identity. One listing of the repository's
    recently edited comments finds them all, where reading each open issue would cost a request per issue. An
    issue stopped today is left out: today's calls are spent. A mark that is out of date costs no model call,
    because the run it starts decides from the issue itself.
    """
    identities, _ = evidence.resolve_identities(reader, repo, loaded["machine_identities"])
    trust = evidence.Trust(evidence.owner_of(repository), identities.values())
    since = today - timedelta(days=RETRY_LOOKBACK_DAYS)
    comments = {}
    # Newest edit first: a comment edited while this reads moves to the front, so none is missed.
    for comment in pages(reader.api, f"/repos/{repo}/issues/comments", sort="updated", direction="desc",
                         since=f"{since}T00:00:00Z"):
        comments.setdefault(issue_number(comment["issue_url"].rsplit("/", 1)[1]), []).append(comment)
    caps = {number: facts.cap_of(queue.recorded(found, trust)[1]) for number, found in comments.items()}
    waiting = [(cap["since"], number) for number, cap in caps.items() if cap and cap["retry"] <= today]
    return [number for _, number in sorted(waiting)]


def start(api, repo, branch, number):
    """Start the triage workflow on one issue, as the account that `api` acts as."""
    api.request(f"/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches", expected=204,
                data={"ref": branch, "inputs": {"issue": str(number)}})


def retry():
    """Start triage again on capped issues, at most `cap_retries_per_day` of them (D11, #522).

    It calls no model and writes to no issue. Each run it starts is an automated triage run: `model_slots` counts
    it in its own day, and an issue that the cap stops again keeps its place in the queue.
    """
    reader, repo = evidence.run_reader()
    loaded = config.load_remote(reader, repo)
    if loaded is None:
        print("Triage inactive")
        return 0
    repository = reader.read("repository", repo)["items"]
    waiting = capped_issues(reader, repo, repository, loaded, datetime.now(timezone.utc).date())
    limit = LIMITS["cap_retries_per_day"]
    api, failed = GitHub(), False
    for number in waiting[:limit]:
        try:
            start(api, repo, repository["default_branch"], number)
            print(f"Retry started: #{number}")
        except RequestFailed as exc:
            print(f"Retry of #{number} not started: {exc}")
            failed = True
    print("Left for the next day: " + (", ".join(f"#{number}" for number in waiting[limit:]) or "none"))
    return int(failed)


def sweep_warning(api, repo, now=None):
    """Report a missing successful weekly run past the eight-day grace period."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=8)
    try:
        runs = pages(api, run_path(repo), "workflow_runs", event="schedule", status="success",
                     created=f">={cutoff.date()}")
        if any(run["created_at"] >= text.timestamp(cutoff) for run in runs):
            return None
    except Refusal as exc:
        return "Weekly sweep status unavailable (%s)" % exc
    return ("No successful weekly sweep in the last 8 days. GitHub disables schedules in public "
            "repositories after 60 days without repository activity.")


def command(args):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise Refusal("the Actions entry point requires an Actions runner")
    handlers = {"setup": setup, "prepare": prepare, "collect": collect, "reconcile": reconcile,
                "retry": retry}
    if len(args) != 1 or args[0] not in handlers:
        raise Refusal("expected actions setup, prepare, collect, reconcile or retry")
    return handlers[args[0]]() or 0
