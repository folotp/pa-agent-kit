"""Acceptance IDs whose test is not written yet, by the session that writes it.

Each call says: this session adds the tests for these scenarios of
harness/docs/issue-triage-acceptance.md. The session that adds a test removes its ID here and cites it
with `@covers(...)` (tests/triage_ids.py). `./dev check` fails on an ID that is both pending and covered,
and lists the pending IDs by session. Moving an ID to another session is an ordinary edit of this file.
"""

from triage_ids import pending

pending(
    "S1.2",
    "AT-CC-05", "AT-CC-06", "AT-CC-07", "AT-CC-08",
)

pending(
    "S2.2",
    "AT-CO-01", "AT-CO-03", "AT-DR-04", "AT-DR-05", "AT-TR-01", "AT-TR-02", "AT-TR-03", "AT-TR-04",
    "AT-TR-05", "AT-TR-06", "AT-TR-07", "AT-TR-08", "AT-TR-09", "AT-TR-10", "AT-TR-11", "AT-TR-12",
    "AT-TR-13", "AT-TR-14", "AT-TR-15", "AT-TR-16", "AT-TR-17", "AT-TR-18", "AT-TR-19",
)

pending(
    "S3.1",
    "AT-CC-02", "AT-CC-04", "AT-SM-02", "AT-SM-03", "AT-SM-04", "AT-SM-06", "AT-SM-36", "AT-SM-37",
    "AT-SM-38", "AT-SM-39", "AT-SM-40", "AT-SM-44", "AT-SM-45", "AT-SM-47", "AT-SN-01", "AT-SN-02",
)

pending(
    "S3.2",
    "AT-CL-09", "AT-CL-10", "AT-PA-01", "AT-PA-02", "AT-PA-03", "AT-PA-04", "AT-PA-05", "AT-PA-06",
    "AT-SM-01", "AT-SM-05", "AT-SM-07", "AT-SM-08", "AT-SM-09", "AT-SM-10", "AT-SM-11", "AT-SM-12",
    "AT-SM-13", "AT-SM-14", "AT-SM-15", "AT-SM-16", "AT-SM-17", "AT-SM-18", "AT-SM-19", "AT-SM-20",
    "AT-SM-21", "AT-SM-22", "AT-SM-23", "AT-SM-24", "AT-SM-25", "AT-SM-26", "AT-SM-27", "AT-SM-33",
    "AT-SM-42", "AT-SM-43", "AT-SM-46", "AT-SM-49", "AT-SM-50", "AT-SM-53", "AT-SM-54", "AT-SM-60",
    "AT-SM-61", "AT-SM-72", "AT-SM-75", "AT-SM-76", "AT-SM-77", "AT-SM-79",
)

pending(
    "S4.1",
    "AT-CL-01", "AT-CL-02", "AT-CL-04", "AT-CL-05", "AT-CL-06", "AT-SN-03", "AT-SN-04", "AT-SN-05",
    "AT-SN-06",
)

pending(
    "S4.2",
    "AT-DR-01", "AT-DR-02", "AT-DR-03", "AT-DR-06", "AT-DR-07", "AT-DR-08", "AT-DR-09", "AT-SM-30",
    "AT-SM-32", "AT-SM-52", "AT-SM-62", "AT-SM-64", "AT-SM-65", "AT-SM-66", "AT-SM-67", "AT-SM-68",
    "AT-SM-69",
)

pending(
    "S5.1",
    "AT-CD-01", "AT-CD-02", "AT-CD-03", "AT-CD-04", "AT-CD-05", "AT-CD-06", "AT-CD-07", "AT-CD-08",
    "AT-CD-09", "AT-CD-10", "AT-CD-11", "AT-CD-12", "AT-CD-13", "AT-SM-28", "AT-SM-29", "AT-SM-31",
    "AT-SM-34", "AT-SM-35", "AT-SM-48", "AT-SM-55", "AT-SM-56", "AT-SM-57", "AT-SM-58", "AT-SM-59",
    "AT-SM-63", "AT-SM-71", "AT-SM-73",
)

pending(
    "S5.2",
    "AT-CC-01", "AT-CC-03", "AT-CC-10", "AT-CO-02", "AT-CO-04", "AT-CO-05", "AT-CO-06", "AT-CO-07",
    "AT-CO-08", "AT-CO-09", "AT-CO-10", "AT-CO-11",
)

pending(
    "S6.1",
    "AT-BA-01", "AT-BA-02", "AT-BA-03", "AT-BA-04", "AT-BA-05", "AT-BA-06", "AT-BA-07", "AT-BA-08",
    "AT-BA-09", "AT-BA-10", "AT-BA-11", "AT-BA-12", "AT-CC-09", "AT-CL-03", "AT-CL-07", "AT-CL-08",
    "AT-SM-74", "AT-SM-78",
)

pending(
    "S7.1",
    "AT-AC-01", "AT-AC-02", "AT-AC-03", "AT-AC-04", "AT-AC-05", "AT-AC-06", "AT-AC-07", "AT-AC-08",
    "AT-AC-09", "AT-AC-10", "AT-AC-11", "AT-AC-12", "AT-AC-13", "AT-AC-14", "AT-SM-41", "AT-SM-51",
    "AT-SM-70",
)
