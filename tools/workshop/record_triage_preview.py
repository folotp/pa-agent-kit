#!/usr/bin/env python3
"""Record the preview reads of an evidence fixture from live GitHub reads (ADR 0001, plan session R3).

Run by hand, never in CI, through the read-only bot token of the disposable test repository, after
record_triage_evidence.py has recorded the case:

    harness/gh-token.sh claude --read-only --repo folotp/test-repo -- \\
        tools/workshop/record_triage_preview.py CASE TODAY

It loads tests/fixtures/issue_triage/evidence/CASE.json, reads what `issue-triage preview` reads beyond the
evidence (the status, the development links, the timeline and any linked pull request), and adds a
`preview` key: `{today, reads, view}`. `view` is the preview built from the recorded evidence reads and
these reads, with TODAY (YYYY-MM-DD) as the date, so the replay is the same on any day.
tests/test_issue_triage_preview.py replays both sets of reads offline and requires the same view. The
reader has no write operation and the token is read-only: nothing is written on GitHub.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "harness" / "lib"))
sys.path.insert(0, str(ROOT / "tools" / "workshop"))
from datetime import date  # noqa: E402

from issue_triage import config, evidence, facts, preview  # noqa: E402
from record_triage_evidence import FIXTURES, Recorder  # noqa: E402


def main(args):
    if len(args) != 2 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args[0]) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args[1]):
        print(__doc__, file=sys.stderr)
        return 2
    target = FIXTURES / ("%s.json" % args[0])
    fixture = json.loads(target.read_text())
    try:
        reader, repo = evidence.run_reader()
    except evidence.NoToken:
        print("Run it through gh-token.sh <bot> --read-only --repo OWNER/NAME -- ...", file=sys.stderr)
        return 1
    loaded = config.parse((FIXTURES / fixture["config"]).read_text())
    bundle = fixture["bundle"]
    recorder = Recorder(reader)
    extra = facts.gather(recorder, repo, fixture["number"], bundle, loaded)
    view = preview.build(bundle, facts.build(bundle, extra, loaded), loaded, today=date.fromisoformat(args[1]))
    fixture["preview"] = {"today": args[1], "reads": recorder.reads, "view": view}
    target.write_text(json.dumps(fixture, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print("recorded the preview of %s: %d reads" % (target.relative_to(ROOT), len(recorder.reads)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
