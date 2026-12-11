"""Markers that tie a test to the acceptance scenarios it proves (ADR 0001, D17).

`@covers("AT-SM-07")` names the scenario IDs of harness/docs/issue-triage-acceptance.md that the test
(or test class) proves. The decorators change nothing at run time: `tools/workshop/check_triage.py`
reads the calls from the source with `ast`, so a test must pass its IDs as string literals.

`pending(session, *ids)` lists, in tests/triage_pending.py, the scenarios whose test a later session
writes. It records nothing either; it exists so the file is valid Python and the call is checkable.
"""


def covers(*ids):
    """Decorator: this test proves the scenarios `ids`."""
    def mark(item):
        return item
    return mark


def pending(session, *ids):
    """Declare that session `session` writes the tests of the scenarios `ids`."""
    return None
