#!/usr/bin/env python3
"""Manual R5 live recipe. Run from the folotp/test-repo checkout through the App wrapper.

v27 creates a disposable issue and races two linked-branch mutations. prepare
creates a closed parent with a current, reviewed split summary using apply.
R6 runs issue-triage take after the client asks for approval. recover replays
#317's reservation recovery on an existing managed issue (default #104).
See live_triage_work.md for the read-back commands.
"""
import concurrent.futures
import os
import sys
from pathlib import Path
import threading
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness" / "lib"))
from github_http import GitHub

repo = "folotp/test-repo"

def call(path, data=None, expected=200, method=None):
    return GitHub().request(path, token=os.environ["GH_TOKEN"], data=data, expected=expected, method=method)[0]

def graphql(query, **variables):
    return call("/graphql", {"query": query, "variables": variables})

def probe():
    repository = graphql("""{ repository(owner:"folotp",name:"test-repo") {
      id defaultBranchRef { target { oid } } } }""")["data"]["repository"]
    issue = call(f"/repos/{repo}/issues", {
        "title": "triage-r5 V27: concurrent linked branch probe",
        "body": "Disposable issue for two concurrent claims of the same linked branch."
    }, 201)
    number = issue["number"]
    branch = f"issue-{number}"
    print(f"Issue {repo}#{number}, branch {branch}", flush=True)

    def linked():
        data = graphql("""query($number:Int!) {
          repository(owner:"folotp",name:"test-repo") { issue(number:$number) {
            linkedBranches(first:50) { nodes { ref { name } } pageInfo { hasNextPage } }
          } }
        }""", number=number)["data"]["repository"]["issue"]["linkedBranches"]
        assert not data["pageInfo"]["hasNextPage"]
        return [node["ref"]["name"] for node in data["nodes"]]

    assert not linked()
    gate = threading.Barrier(2)
    def attempt(_):
        gate.wait(timeout=5)
        return graphql("""mutation($issue:ID!,$repo:ID!,$oid:GitObjectID!,$name:String!) {
          createLinkedBranch(input:{issueId:$issue, repositoryId:$repo, oid:$oid, name:$name}) {
            linkedBranch { ref { name } }
          }
        }""", issue=issue["node_id"], repo=repository["id"],
          oid=repository["defaultBranchRef"]["target"]["oid"], name=branch)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    for result in results:
        print(result)
    branches = linked()
    print("Linked branches:", branches)
    wins = sum(bool(((result.get("data") or {}).get("createLinkedBranch") or {}).get("linkedBranch")) for result in results)
    assert wins == 1 and branches == [branch], "V27 failed"


def prepare():
    import json
    import subprocess
    import tempfile

    issue = call(f"/repos/{repo}/issues", {
        "title": "triage-r5 take: closed parent with a recorded split",
        "body": "## Scope\nExercise the owner's directive.\n\n## Acceptance criteria\n"
                "- [ ] Claim the first step.\n\n## Deliverable\nimplementation\n\n"
                "## Duplicate candidates\nnone: disposable fixture for the R5 take command",
        "type": "Task",
    }, 201)
    number = issue["number"]
    print(f"Created {repo}#{number}", flush=True)
    plan = {
        "schema": 1, "issue": number, "task": "CLASSIFY", "deliverable": "implementation",
        "readiness": {"ready": True, "missing": []},
        "split": [
            {"title": f"R5 fixture #{number}: implement the change", "deliverable": "implementation",
             "scope": "Prepare the parent outcome.", "acceptance_criteria": ["The change is available."]},
            {"title": f"R5 fixture #{number}: verify the change", "deliverable": "verification",
             "scope": "Verify the parent outcome.", "acceptance_criteria": ["The result is recorded."]},
        ],
    }
    command = Path(__file__).resolve().parents[2] / "harness" / "issue-triage"
    with tempfile.NamedTemporaryFile(mode="w") as handle:
        json.dump(plan, handle)
        handle.flush()
        subprocess.run([str(command), "apply", str(number), "--plan", handle.name], check=True)
    closed = call(f"/repos/{repo}/issues/{number}", {"state": "closed", "state_reason": "not_planned"}, method="PATCH")
    assert closed["state"] == "closed"
    print(f"Closed {repo}#{number}; ready for the R6 client-approved take.", flush=True)


def recover(record=None):
    """#317: a transition reservation, its lease, a clean stop and one-winner adoption, live.

    Every run is a fresh Work with its own reader and read budget, as separate commands would be. The issue
    needs no claim: an unclaimed issue's transitions reserve the same way. The winner's fence saves the summary.
    """
    import json
    from datetime import datetime, timezone
    from github_http import Refusal
    from issue_triage import client, config, evidence, facts, work

    number = int(os.environ.get("TRIAGE_RECOVER_ISSUE", "104"))
    owner = repo.split("/")[0]

    def run():
        reader, _ = evidence.run_reader(repo)
        return work.Work(reader, lambda scope: client.WorkClient(os.environ["GH_TOKEN"], repo, owner, scope),
                         repo, config.load_remote(reader, repo), os.environ["HARNESS_BOT_LOGIN"], os.environ["HARNESS_BOT"])

    holder = run()
    holder.reserve_claim_transition(holder.open_work(number))
    ref = holder.held[0]["ref"]
    chain = holder.reservation_chain(ref)
    stamped = facts.moment(chain[ref]["committedDate"]).replace(tzinfo=timezone.utc)
    print(f"won {ref}; GitHub stamped {chain[ref]['committedDate']}, local clock "
          f"{(datetime.now(timezone.utc) - stamped).total_seconds():+.0f} s", flush=True)
    rival = run()
    try:
        rival.reserve_claim_transition(rival.open_work(number))
        raise AssertionError("a rival won a live reservation")
    except Refusal as exc:
        assert "active transition" in str(exc), exc
        print("rival refused:", exc, flush=True)
    assert holder.stop_reservations() == [ref], "no stop marker"
    print("stop marker written", flush=True)
    adopters = [run(), run()]
    loads = [adopter.open_work(number) for adopter in adopters]
    gate = threading.Barrier(2)
    outcomes = [None, None]

    def adopt(index):
        gate.wait(timeout=10)
        try:
            adopters[index].reserve_claim_transition(loads[index])
            outcomes[index] = "adopted " + adopters[index].held[-1]["ref"]
        except Refusal as exc:
            outcomes[index] = "refused: %s" % exc

    threads = [threading.Thread(target=adopt, args=(index,)) for index in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for outcome in outcomes:
        print(outcome, flush=True)
    assert sum(outcome.startswith("adopted") for outcome in outcomes) == 1, "not exactly one adopter"
    raw = holder.reader.graphql(work.RESERVATION_CHAIN, {"owner": owner, "name": "test-repo", "query": ref}, repo)
    names = sorted(node["name"] for node in raw["repository"]["refs"]["nodes"])
    print("chain:", names, flush=True)
    assert names == sorted([ref, ref + "-stopped", ref + "-recovery-1"]), "unexpected chain"
    if record:
        Path(record).write_text(json.dumps(raw, indent=2, sort_keys=True) + "\n")
        print("recorded", record, flush=True)


if __name__ == "__main__":
    import subprocess

    origin = subprocess.check_output(["git", "remote", "get-url", "origin"], text=True).strip()
    if origin not in (f"https://github.com/{repo}.git", f"git@github.com:{repo}.git"):
        sys.exit("Run only from a checkout of folotp/test-repo.")
    if os.environ.get("HARNESS_BOT_REPO") != repo or not os.environ.get("GH_TOKEN"):
        sys.exit("Use the repository-scoped App wrapper.")
    action = {"v27": probe, "prepare": prepare, "recover": recover}.get(sys.argv[1] if len(sys.argv) in (2, 3) else "")
    if action is None or (len(sys.argv) == 3 and action is not recover):
        sys.exit("Usage: live_triage_work.py v27|prepare|recover [fixture.json]")
    action(*sys.argv[2:])
