"""Acceptance IDs whose test is not written yet, by the session that writes it.

Each call says: this session adds the tests for these scenarios of
harness/docs/issue-triage-acceptance.md. The session that adds a test removes its ID here and cites it
with `@covers(...)` (tests/triage_ids.py). `./dev check` fails on an ID that is both pending and covered,
and lists the pending IDs by session. Moving an ID to another session is an ordinary edit of this file.
The sessions are R1 to R10 of harness/docs/issue-triage-implementation-plan.md.
"""

from triage_ids import pending

pending(
    "R9",
    "AT-BA-15",
)
