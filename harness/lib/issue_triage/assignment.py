"""PA's assignment rule (ADR D3, D10): the assignee means "it's PA's move".

The writer assigns PA when the move becomes PA's and unassigns PA when it passes on, but only where it made
the assignment: the summary records that it did. An assignment a person made is never undone, and the same
condition on the next run changes nothing (no flip-flop). PA is the only assignee the writer ever writes.

GitHub moves a Backlog issue (or one with no status) to Todo when a person is assigned. The plan therefore
restores the status it saw in the same run, as a `restore_status` write that the writer records, so the
event from the writer's identity is not mistaken for a scheduling act (D3, row 5). Pure: it plans, never writes.
"""

from . import derive
from .rules import Write


def plan(facts, derivation, declined=None):
    """The assignment writes for one derived state: assign PA, unassign PA, or nothing.

    `declined` is the state in which PA unassigned themself ("seen, leave it", D3 row 4): while the issue
    stays in it, the writer does not assign PA again. A new request (row 3) assigns PA whatever it says.
    """
    pa_move = derive.is_pa_move(derivation) and derivation.state != declined
    if pa_move and not facts.pa_assigned:
        writes = [Write("assign_pa"), Write("summary", {"pa_assigned_by_writer": True})]
        if facts.status in (None, "Backlog"):
            writes.append(Write("restore_status", "Backlog"))
        return tuple(writes)
    if not pa_move and facts.pa_assigned and facts.pa_assigned_by_writer:
        return unassign_writes()
    return ()


def unassign_writes():
    """Unassign PA and clear the writer's record of having assigned them."""
    return Write("unassign_pa"), Write("summary", {"pa_assigned_by_writer": False})
