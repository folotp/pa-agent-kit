"""Acceptance IDs whose test is not written yet, by the session that writes it.

Each call says: this session adds the tests for these scenarios of
harness/docs/issue-triage-acceptance.md. The session that adds a test removes its ID here and cites it
with `@covers(...)` (tests/triage_ids.py). `./dev check` fails on an ID that is both pending and covered,
and lists the pending IDs by session. Moving an ID to another session is an ordinary edit of this file.
The sessions are R1 to R10 of harness/docs/issue-triage-implementation-plan.md.
"""

from triage_ids import pending

pending(
    "R5",
    "AT-AU-01", "AT-AU-02", "AT-AU-03", "AT-AU-04", "AT-AU-05", "AT-AU-06", "AT-AU-07", "AT-AU-09",
    "AT-CD-01", "AT-CD-04", "AT-CD-05", "AT-CD-13", "AT-CD-14",
    "AT-CL-08", "AT-SM-28", "AT-SM-30", "AT-SM-31", "AT-SM-34", "AT-SM-55", "AT-SM-56", "AT-SM-73",
    "AT-SM-82",
)

pending(
    "R6",
    "AT-AU-08", "AT-CC-01", "AT-CC-03", "AT-CC-12", "AT-CC-13", "AT-CD-08", "AT-CD-11", "AT-CD-12",
    "AT-CD-15", "AT-CD-16", "AT-SK-01", "AT-SK-02", "AT-SK-03", "AT-SK-04",
)

pending(
    "R7",
    "AT-SM-74", "AT-BA-08", "AT-BA-09", "AT-BA-10", "AT-BA-13", "AT-BA-14", "AT-CC-09", "AT-CL-03", "AT-CL-06",
    "AT-CL-07",
)

pending(
    "R8",
    "AT-AC-01", "AT-AC-03", "AT-AC-04", "AT-AC-06", "AT-AC-07", "AT-AC-15", "AT-AC-16", "AT-AC-17", "AT-AC-18",
    "AT-AC-19", "AT-BA-01",
    "AT-CO-04", "AT-CO-05", "AT-CO-06", "AT-CO-10", "AT-CO-12",
)

pending(
    "R9",
    "AT-BA-15",
)
