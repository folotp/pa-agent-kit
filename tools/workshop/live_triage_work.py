#!/usr/bin/env python3
"""Manual R5 live recipe. Run from the folotp/test-repo checkout through the App wrapper.

v27 creates a disposable issue and races two linked-branch mutations. prepare
creates a closed parent with a current, reviewed split summary using apply.
The operator then runs issue-triage take N exactly once and confirms its
interactive prompt. See live_triage_work.md for the read-back commands.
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
    print(f"Closed {repo}#{number}; ready for one attended take.", flush=True)


if __name__ == "__main__":
    import subprocess

    origin = subprocess.check_output(["git", "remote", "get-url", "origin"], text=True).strip()
    if origin not in (f"https://github.com/{repo}.git", f"git@github.com:{repo}.git"):
        sys.exit("Run only from a checkout of folotp/test-repo.")
    if os.environ.get("HARNESS_BOT_REPO") != repo or not os.environ.get("GH_TOKEN"):
        sys.exit("Use the repository-scoped App wrapper.")
    action = {"v27": probe, "prepare": prepare}.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if action is None:
        sys.exit("Usage: live_triage_work.py v27|prepare")
    action()
