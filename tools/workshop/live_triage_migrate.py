#!/usr/bin/env python3
"""Manual R7 recipe. Seed and read back one migration batch in folotp/test-repo."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness" / "lib"))
from github_http import GitHub, Refusal
from github_read import Reader
from issue_triage import client, config, evidence, migrate

REPO = "folotp/test-repo"
BODY = "Disposable R7 migration fixture. Migrate its Bug type and Low priority with no model."


def main():
    origin = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    if origin.returncode or origin.stdout.strip() not in (f"https://github.com/{REPO}.git", f"git@github.com:{REPO}.git"):
        raise Refusal(f"run only from a checkout of {REPO}")
    token, actor = os.environ.get("GH_TOKEN"), os.environ.get("HARNESS_BOT_LOGIN")
    if not token or not actor or os.environ.get("HARNESS_BOT_REPO") != REPO:
        raise Refusal("use the App wrapper scoped to the disposable repository")
    if sys.argv[1:] != ["run"]:
        raise Refusal("usage: live_triage_migrate.py run")

    api = GitHub()
    reader = Reader(api=api, credential=lambda _: token, token_first=True)
    mapping = migrate.read_mapping(Path(__file__).with_name("triage_legacy_mapping.json"))
    loaded = config.load_remote(reader, REPO) or config.parse(
        (ROOT / "harness" / "templates" / "issue-triage.json").read_text())
    labels, _ = evidence.read_pages(reader, "labels", REPO)
    existing = {item["name"] for item in labels}
    fixture_labels = ("bug", "priority:P3")
    for label in fixture_labels:
        if label not in existing:
            api.request(f"/repos/{REPO}/labels", token=token, data={"name": label, "color": "ededed"}, expected=201)
    issue, _ = api.request(f"/repos/{REPO}/issues", token=token, expected=201,
                           data={"title": "R7 migration: disposable fixture", "body": BODY,
                                 "labels": fixture_labels})
    number = issue["number"]
    print(f"Created fixture {REPO}#{number}", flush=True)
    writer = lambda n: migrate.MigrationClient(token, REPO, REPO.split("/")[0], client.Scope(REPO, n), api=api)
    batch = migrate.Batch(reader, writer, REPO, loaded, mapping, actor)
    report, = batch.apply([number])
    print(json.dumps(report, indent=2))
    if report["conflicts"]:
        raise Refusal("fixture reported a migration conflict")
    current = batch.issue(number)
    readback = {"type": (current.get("type") or {}).get("name"),
                "priority": batch.field_value(batch.field(number)), "status": batch.live_status(number)[1],
                "labels": [item["name"] for item in current["labels"]]}
    print(f"Read-back {REPO}#{number}: {json.dumps(readback, sort_keys=True)}")
    if (readback["type"], readback["priority"], readback["status"], set(readback["labels"]) & set(fixture_labels)) != (
            "Bug", loaded["priority"]["levels"]["Low"], "Backlog", set()):
        raise Refusal("fixture read-back did not match the approved conversion")


if __name__ == "__main__":
    try:
        main()
    except (Refusal, evidence.EvidenceError) as exc:
        sys.exit(f"live_triage_migrate: {exc}")
