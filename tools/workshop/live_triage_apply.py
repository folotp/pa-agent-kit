#!/usr/bin/env python3
"""The live recipe of the issue triage writer on folotp/test-repo (ADR 0001, plan session R4). By hand, never in CI.

Every D4 row the writer runs is played once in `mode: propose` (scenarios P…) and once in `mode: apply`
(scenarios A…), each run twice so the second run shows that a repeated event changes nothing. The writer
itself only ever runs as one wrapped command per issue:

    harness/gh-token.sh claude --repo folotp/test-repo -- harness/issue-triage apply N [--plan FILE]

This script makes everything around those runs: the fixture issues, the acts of a machine identity (the bot)
and of the owner that the rows react to, the configuration, and the list of runs. The phases, in order:

    1. owner:  harness/gh-token.sh owner -- tools/workshop/live_triage_apply.py config propose
    2. bot:    harness/gh-token.sh claude --repo folotp/test-repo -- tools/workshop/live_triage_apply.py setup STATE
    3. runs:   tools/workshop/live_triage_apply.py runs STATE first      (prints the apply commands; run each)
    4. bot:    harness/gh-token.sh claude --repo folotp/test-repo -- tools/workshop/live_triage_apply.py bot STATE
    5. owner:  harness/gh-token.sh owner -- tools/workshop/live_triage_apply.py owner STATE acts
    6. runs:   tools/workshop/live_triage_apply.py runs STATE propose    (each command twice), and A14's once
    7. owner:  harness/gh-token.sh owner -- tools/workshop/live_triage_apply.py owner STATE backlog
    8. runs:   P14's command twice
    9. owner:  harness/gh-token.sh owner -- tools/workshop/live_triage_apply.py config apply
   10. runs:   tools/workshop/live_triage_apply.py runs STATE apply      (each command twice)

STATE is a JSON file outside the repository ($TMPDIR): scenario -> issue number, and the plans written for the
runs. The owner phases need PA's token, so PA approves each one (/dev-run-with-owner-token); the configuration
change is PA's commit to a disposable repository's default branch. Expected results per scenario are in
`SCENARIOS`; the PR of the session lists the issue numbers and what each run printed.
"""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "harness" / "lib"))
from github_http import GitHub, RequestFailed  # noqa: E402

REPO = "folotp/test-repo"
# A readable issue of another repository of PA's, for D7's cross-repository blocked_by (PA allowed it on
# 2026-12-13; the link shows on that issue as "blocking", and PA removes it by hand after the session).
CROSS_REPOSITORY_BLOCKER = "folotp/pa-agent-kit#237"
CONTRACT = ("## Scope\n{scope}\n\n## Acceptance criteria\n- [ ] {criterion}\n\n## Deliverable\n{deliverable}\n\n"
            "## Duplicate candidates\nnone: live fixture of the triage writer ({key})")
CONFIG = {
    "version": 1, "mode": "propose", "autonomy": "off",
    "machine_identities": ["folotp-claude[bot]", "folotp-codex[bot]"],
    "types": {"Bug": "defect", "Feature": "change", "Task": "work"},
    "priority": {"field": "Priority", "levels": {"Urgent": "Urgent", "High": "High", "Medium": "Medium", "Low": "Low"}},
    "areas": [{"label": "area: export", "description": "Exporting notes"},
              {"label": "area: storage", "description": "Where notes are stored"}],
}
# scenario: (what it proves, expected result). Each letter set (P, A) has the same rows; A15-A17b write.
SCENARIOS = {
    "1": ("row 2 without a model, PA's assignment and GitHub's Todo restored", "ready-to-schedule, PA assigned, Backlog"),
    "2": ("row 5: a machine identity sets Todo", "Backlog again, waiting-pa (unauthorized-schedule)"),
    "3": ("row 5: the owner sets Todo", "scheduling recorded, PA unassigned, ready-for-implementation"),
    "4": ("row 3 question, then row 4 by PA's comment", "one question comment, PA assigned; then answered, PA unassigned"),
    "5": ("row 4 by PA unassigning themself", "answered (unassigned), not assigned again in that state"),
    "6": ("row 12: the body is edited", "revision marked stale, then re-triaged"),
    "7": ("row 13: Done by a machine identity", "reopened with the previous status, waiting-pa (unauthorized-close)"),
    "8": ("row 13: Not planned by a machine identity", "stays closed, recorded, PA unassigned"),
    "9": ("row 13/1: a reopen", "closure record cleared, Backlog, re-triaged"),
    "10": ("row 14: every step Done", "propose: parent-complete asked; apply: the parent closes"),
    "11": ("row 14: a step Not planned", "step-not-planned asked on the parent"),
    "12": ("row 14: the parent closed with open steps", "parent-closed asked on each open step"),
    "13": ("row 14: the parent reopened after its steps", "parent-reopened asked"),
    "14": ("row 6: the owner unschedules a parent", "steps back to Backlog, the assigned step asked (parent-unscheduled)"),
    "15": ("D2: type, priority and area from a plan", "propose: three proposals; apply: written and read back"),
    "16": ("D7: blocked_by (decision, tracking issue, another repository), relates to, a reverse edge, an unreadable upstream",
           "propose: proposals; apply: three blockers and one relation written and read back at both ends, the rest proposed"),
    "17": ("D7: an exact duplicate", "propose: a proposal; apply: closed as Duplicate and post-checked"),
    "17b": ("D7: a pair a person reopened", "apply: never closed again, proposed"),
    "18": ("D8: an outsider's issue (#36)", "the stub and PA's assignment, nothing else"),
}


def api():
    token = os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("run it through harness/gh-token.sh (GH_TOKEN is not set)")
    github = GitHub()

    def call(path, data=None, method=None, expected=200):
        return github.request(path, token=token, data=data, method=method, expected=expected)[0]

    return call


def create(call, key, title, body=None, type_name="Task", deliverable="implementation"):
    body = body or CONTRACT.format(scope="Live fixture %s of the triage writer: %s." % (key, title),
                                   criterion="The writer's run on it matches the recipe.", deliverable=deliverable,
                                   key=key)
    data = {"title": "triage-r4 %s: %s" % (key, title), "body": body}
    if type_name:
        data["type"] = type_name
    item = call("/repos/%s/issues" % REPO, data, expected=201)
    return item["number"]


def setup(state_path):
    """Create both sets' issues and links, and the closures that come before the first runs."""
    call, state = api(), {"issues": {}, "plans": {}}
    issues = state["issues"]
    for area in CONFIG["areas"]:  # D2: the writer never creates a label, so the areas exist beforehand
        try:
            call("/repos/%s/labels" % REPO, {"name": area["label"], "color": "c5def5"}, expected=201)
        except RequestFailed as exc:
            if exc.status != 422:  # already there
                raise
    for mode in ("P", "A"):
        for key in ("1", "2", "3", "4", "5", "6", "7", "8", "9"):
            issues[mode + key] = create(call, mode + key, SCENARIOS[key][0])
        for key in ("10", "11", "12", "13", "14"):
            parent = issues[mode + key] = create(call, mode + key, SCENARIOS[key][0] + " (parent)")
            for step in ("a", "b"):
                number = issues[mode + key + step] = create(call, mode + key + step, "step %s of %s" % (step, mode + key))
                call("/repos/%s/issues/%d/sub_issues" % (REPO, parent), {"sub_issue_id": issue_id(call, number)},
                     expected=201)
        issues[mode + "15"] = create(call, mode + "15", "an export failure with no type yet",
                                     body="Exporting a note to PDF fails with an error.", type_name=None)
        issues[mode + "16"] = create(call, mode + "16", "work that waits for a decision and a vendor fix")
        issues[mode + "16-adr"] = create(call, mode + "16-adr", "decide the storage layout (the ADR is the deliverable)",
                                         deliverable="design")
        issues[mode + "16-track"] = create(call, mode + "16-track", "track the vendor's fix outside GitHub")
        issues[mode + "16-rel"] = create(call, mode + "16-rel", "a related clean-up")
        issues[mode + "16-rev"] = create(call, mode + "16-rev", "already blocked by the subject")
        issues[mode + "16x"] = create(call, mode + "16x", "work that waits for an issue of another repository")
        call("/repos/%s/issues/%d/dependencies/blocked_by" % (REPO, issues[mode + "16-rev"]),
             {"issue_id": issue_id(call, issues[mode + "16"])}, expected=201)
    title = "Importing a vault drops the attachments of every note"
    scope = "Importing a vault drops the attachments of every note it holds."
    for key in ("17b", "17b-of"):
        issues["A" + key] = create(call, "A" + key, title, body=CONTRACT.format(
            scope=scope, criterion="Attachments survive an import.", deliverable="implementation", key="A17b"))
    call("/repos/%s/issues/%d" % (REPO, issues["A17b"]), {"state": "closed", "state_reason": "duplicate",
                                                       "duplicate_issue_id": issue_id(call, issues["A17b-of"])},
         method="PATCH")  # a machine closure, which PA reopens in the owner phase
    issues["P17"], issues["P17-of"], issues["A17"], issues["A17-of"] = 34, 33, 34, 33  # the R2 near-duplicate pair
    issues["P18"] = issues["A18"] = 36  # the R2 outsider's issue
    for mode in ("P", "A"):  # closures recorded by the first run
        close(call, issues[mode + "9"], "not_planned")
        for step in ("a", "b"):
            close(call, issues[mode + "13" + step], "completed")
        close(call, issues[mode + "13"], "not_planned")
        assignees(call, issues[mode + "14a"], None)
    write_plans(state)
    Path(state_path).write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    print(json.dumps(issues, sort_keys=True))


def assignees(call, number, method):
    """Add (method None) or remove PA. GitHub answers HTTP 500 to both and still makes the change (2026-12-13)."""
    try:
        call("/repos/%s/issues/%d/assignees" % (REPO, number), {"assignees": ["folotp"]}, method=method,
             expected=200 if method else 201)
    except RequestFailed as exc:
        if exc.status != 500:
            raise


def issue_id(call, number):
    return call("/repos/%s/issues/%d" % (REPO, number))["id"]


def close(call, number, reason):
    call("/repos/%s/issues/%d" % (REPO, number), {"state": "closed", "state_reason": reason}, method="PATCH")


def reopen(call, number):
    call("/repos/%s/issues/%d" % (REPO, number), {"state": "open"}, method="PATCH")


def plan(number, **extra):
    base = {"schema": 1, "issue": number, "task": "CLASSIFY", "deliverable": "implementation",
            "readiness": {"ready": True, "missing": []}}
    base.update(extra)
    return base


def write_plans(state):
    issues, plans = state["issues"], state["plans"]
    for mode in ("P", "A"):
        plans[mode + "4"] = plan(issues[mode + "4"], readiness={"ready": False, "missing": ["the version"]},
                                 questions=["Which version shows the problem?"])
        plans[mode + "5"] = plan(issues[mode + "5"], readiness={"ready": False, "missing": ["the version"]})
        plans[mode + "15"] = plan(issues[mode + "15"], type={"value": "Bug", "rationale": "an export fails",
                                                            "confidence": "HIGH"},
                                  priority={"value": "Medium", "rationale": "a workaround exists", "confidence": "HIGH"},
                                  areas=["area: export"])
        subject = "#%d" % issues[mode + "16"]
        plans[mode + "16"] = plan(issues[mode + "16"], operations=[
            {"op": "add_blocked_by", "subject": subject, "other": "#%d" % issues[mode + "16-adr"]},
            {"op": "add_blocked_by", "subject": subject, "other": "#%d" % issues[mode + "16-track"]},
            {"op": "add_relates_to", "subject": subject, "other": "#%d" % issues[mode + "16-rel"]},
            {"op": "add_blocked_by", "subject": subject, "other": "#%d" % issues[mode + "16-rev"]},
            {"op": "add_blocked_by", "subject": subject, "other": "folotp/no-such-repository#1"}])
        plans[mode + "16x"] = plan(issues[mode + "16x"], operations=[
            {"op": "add_blocked_by", "subject": "#%d" % issues[mode + "16x"], "other": CROSS_REPOSITORY_BLOCKER}])
        plans[mode + "17"] = plan(34, duplicate={"of": 33, "verdict": "exact"},
                                  operations=[{"op": "close_duplicate", "subject": "#34", "other": "#33"}])
    plans["A17b"] = plan(issues["A17b"], duplicate={"of": issues["A17b-of"], "verdict": "exact"},
                         operations=[{"op": "close_duplicate", "subject": "#%d" % issues["A17b"],
                                      "other": "#%d" % issues["A17b-of"]}])


def bot(state_path):
    """The machine identity's acts between the first and the second runs."""
    call, issues = api(), json.loads(Path(state_path).read_text())["issues"]
    status = statuses(call)
    for mode in ("P", "A"):
        set_status(call, issues[mode + "2"], status["Todo"])
        edit = call("/repos/%s/issues/%d" % (REPO, issues[mode + "6"]))["body"] + "\n\nEdited: one more detail."
        call("/repos/%s/issues/%d" % (REPO, issues[mode + "6"]), {"body": edit}, method="PATCH")
        close(call, issues[mode + "7"], "completed")
        close(call, issues[mode + "8"], "not_planned")
        reopen(call, issues[mode + "9"])
        if mode == "P":  # a machine's Done is unauthorized (row 13): P10b shows it; A10's steps are PA's
            for step in ("a", "b"):
                close(call, issues[mode + "10" + step], "completed")
        close(call, issues[mode + "11a"], "completed")
        close(call, issues[mode + "11b"], "not_planned")
        close(call, issues[mode + "12"], "not_planned")
        reopen(call, issues[mode + "13"])
    print("bot acts done")


def statuses(call):
    data = call("/graphql", {"query": "query($o:String!,$n:String!){repository(owner:$o,name:$n){planningStatuses(first:20)"
                                      "{nodes{id name}}}}", "variables": {"o": "folotp", "n": "test-repo"}})
    return {node["name"]: node["id"] for node in data["data"]["repository"]["planningStatuses"]["nodes"]}


def set_status(call, number, status_id):
    node = call("/repos/%s/issues/%d" % (REPO, number))["node_id"]
    result = call("/graphql", {"query": "mutation($i:ID!,$s:ID!){setIssueStatus(input:{issueId:$i,statusId:$s})"
                                        "{issue{number}}}", "variables": {"i": node, "s": status_id}})
    if result.get("errors"):
        sys.exit("setIssueStatus refused: %s" % result["errors"])


def owner(state_path, wave):
    """PA's acts. `acts`: schedule, answer by comment, unassign, schedule a parent, reopen a machine's duplicate.
    `backlog`: unschedule the parents, after a run recorded their scheduling (GitHub keeps no event for a native
    status change, so the writer sees the move only against the status its summary recorded)."""
    call, issues = api(), json.loads(Path(state_path).read_text())["issues"]
    status = statuses(call)
    for mode in ("P", "A"):
        if wave == "backlog":
            set_status(call, issues[mode + "14"], status["Backlog"])
            if mode == "A":  # the owner's Done on every step: row 14 closes the parent in mode apply
                for step in ("a", "b"):
                    close(call, issues[mode + "10" + step], "completed")
            continue
        set_status(call, issues[mode + "3"], status["Todo"])
        call("/repos/%s/issues/%d/comments" % (REPO, issues[mode + "4"]), {"body": "Version 3.2, on macOS."},
             expected=201)
        assignees(call, issues[mode + "5"], "DELETE")
        set_status(call, issues[mode + "14"], status["Todo"])
    if wave == "acts":
        reopen(call, issues["A17b"])
    print("owner %s done" % wave)


def config(mode):
    """PA's commit of the configuration to test-repo's default branch, through `gh api` as the owner.

    The contents API needs PUT, which the harness's own client never sends (D2, D9), so this owner-only step
    uses `gh`, under PA's token, with PA's approval.
    """
    path = "repos/%s/contents/.github/issue-triage.json" % REPO
    found = subprocess.run(["gh", "api", path, "--jq", ".sha"], capture_output=True, text=True)
    text = json.dumps(dict(CONFIG, mode=mode), indent=2) + "\n"
    command = ["gh", "api", "-X", "PUT", path, "-f", "message=chore: issue triage configuration, mode %s "
               "(triage R4 live recipe)" % mode, "-f", "content=" + base64.b64encode(text.encode()).decode()]
    if found.returncode == 0 and found.stdout.strip():
        command += ["-f", "sha=" + found.stdout.strip()]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    print("configuration: mode %s" % mode)


def runs(state_path, phase):
    """The apply commands of a phase, one per line: `first` (both sets), `propose` (P), `apply` (A)."""
    state = json.loads(Path(state_path).read_text())
    issues, plans = state["issues"], state["plans"]
    plan_dir = Path(state_path).with_suffix(".plans")
    plan_dir.mkdir(exist_ok=True)
    later = {"A1", "A15", "A16", "A16x", "A17", "A17b"}  # their first run is in mode apply
    # a step's run reconciles its parent (D5): 10b runs before its parent 10
    keys = sorted((k for k in issues if "-" not in k), key=lambda k: (k[:-1] if k.endswith("10b") else k, k[-1:] != "b"))
    if phase == "first":
        chosen = [k for k in keys if k not in later and not k[-1:] in "ab"]
    else:
        chosen = [k for k in keys if k.startswith("P" if phase == "propose" else "A")
                  and (k[-1:] not in "ab" or k.endswith("10b") or k.endswith("17b"))]
    for key in chosen:
        number = issues[key]
        extra = ""
        chosen_plan = plans.get(key) if phase == "first" or key[1:] not in ("4", "5") else None  # a question's
        if chosen_plan is None and (phase == "first" or key in later):  # plan is its first run's only
            chosen_plan = plan(number)  # what the judge job gives a ready issue (D16): the fixtures all look alike
        if chosen_plan is not None:
            target = plan_dir / ("%s.json" % key)
            target.write_text(json.dumps(chosen_plan))
            extra = " --plan %s" % target
        print("harness/gh-token.sh claude --repo %s -- harness/issue-triage apply %d%s   # %s" % (REPO, number, extra, key))


def main(args):
    if args[:1] == ["config"] and len(args) == 2 and args[1] in ("propose", "apply"):
        return config(args[1])
    if len(args) == 2 and args[0] in ("setup", "bot"):
        return {"setup": setup, "bot": bot}[args[0]](args[1])
    if len(args) == 3 and args[0] == "owner" and args[2] in ("acts", "backlog"):
        return owner(args[1], args[2])
    if len(args) == 3 and args[0] == "runs" and args[2] in ("first", "propose", "apply"):
        return runs(args[1], args[2])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
