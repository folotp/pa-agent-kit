#!/usr/bin/env python3
"""Record the evidence fixtures of issue triage from live GitHub reads (ADR 0001, plan session R2).

Run by hand, never in CI, through the read-only bot token of the disposable test repository:

    harness/gh-token.sh claude --read-only --repo folotp/test-repo -- \\
        tools/workshop/record_triage_evidence.py CASE NUMBER [CONFIG]

It reads issue NUMBER exactly as `issue-triage evidence` does, with one reader and one budget, and writes
tests/fixtures/issue_triage/evidence/CASE.json: the configuration, every read in order with GitHub's
answer, and the bundle and the `--for-model` output built from them. An answer is kept as the reader
returned it, except that GitHub's issue, comment, repository and user objects are cut down to the keys
in `KEEP`, the ones triage reads (URLs, node IDs, reactions and the like go), so the fixtures stay small.
No credential is ever part of an answer. tests/test_issue_triage_evidence.py replays the reads offline and
requires the same bundle and output. CONFIG defaults to the fixtures' config.json. It writes nothing on
GitHub: the reader has no write operation, and the token is read-only.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "harness" / "lib"))
from github_http import RequestFailed  # noqa: E402
from issue_triage import config, evidence, projection  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "issue_triage" / "evidence"


USER = ("login", "id", "type")
ISSUE = ("number", "title", "body", "user", "state", "state_reason", "created_at", "updated_at", "labels",
         "assignees", "type", "pull_request", "author_association")
# The keys kept of each operation's answer (an object, or each object of a list), and of nested objects.
KEEP = {"repository": ("full_name", "owner"), "issue": ISSUE, "issues": ISSUE, "user": USER,
        "issue-comments": ("id", "user", "body", "created_at", "updated_at", "author_association")}
NESTED = {"owner": USER, "user": USER, "labels": ("name",), "assignees": USER, "type": ("name",),
          "pull_request": ("url",)}


def trim(value, keys):
    """`value` (an object or a list of objects) with only `keys`; nested users, labels and type cut too."""
    if isinstance(value, list):
        return [trim(item, keys) for item in value]
    if not isinstance(value, dict):
        return value
    return {key: trim(value[key], NESTED[key]) if key in NESTED else value[key] for key in keys if key in value}


class Recorder:
    """A reader that passes each read through and keeps the request and GitHub's answer, or its HTTP error."""

    def __init__(self, reader):
        self.reader, self.reads = reader, []

    def read(self, operation, repo, **options):
        entry = {"operation": operation, "repo": repo, "options": options}
        self.reads.append(entry)
        try:
            result = self.reader.read(operation, repo, **options)
            entry["result"] = dict(result, items=trim(result["items"], KEEP[operation])) if operation in KEEP else result
        except RequestFailed as exc:
            entry["error"] = exc.status
            raise
        return entry["result"]


def main(args):
    # CASE names a file in FIXTURES and nothing else: no separator, no "..", no absolute path.
    if len(args) not in (2, 3) or not args[1].isdigit() or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args[0]):
        print(__doc__, file=sys.stderr)
        return 2
    case, number = args[0], int(args[1])
    config_path = Path(args[2]) if len(args) == 3 else FIXTURES / "config.json"
    try:
        reader, repo = evidence.run_reader()  # the same reader as `issue-triage evidence`
    except evidence.NoToken:
        print("Run it through gh-token.sh <bot> --read-only --repo OWNER/NAME -- ...", file=sys.stderr)
        return 1
    loaded = config.parse(config_path.read_text())
    recorder = Recorder(reader)
    bundle = evidence.gather(recorder, repo, number, loaded)
    fixture = {
        "repo": repo, "number": number, "config": config_path.name, "reads": recorder.reads,
        "bundle": bundle, "for_model": projection.for_model(bundle, loaded["areas"]),
    }
    target = FIXTURES / ("%s.json" % case)
    target.write_text(json.dumps(fixture, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print("recorded %s: %d reads, %d bytes" % (target.relative_to(ROOT), len(recorder.reads), target.stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
