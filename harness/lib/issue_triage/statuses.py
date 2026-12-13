"""The status adapter: the one place where a repository's native statuses become D3's seven (ADR D3).

Statuses are matched by `id` or `category`, never by name. GitHub's planning statuses carry a category
(`backlog`, `planned`, `started`, `completed`, `not_planned`, `duplicate`) and a repository-specific id:

- `backlog`, `planned`, `completed`, `not_planned` and `duplicate` name one status each: Backlog, Todo,
  Done, Not planned and Duplicate;
- `started` holds two, In progress and In review, which differ only by id. The adapter takes them in the
  order the repository defines them (GitHub returns In progress first), and refuses a repository whose
  `started` category does not hold exactly two, so a changed layout stops triage instead of misreading it.

An id outside the definitions, or a category the table does not know, is `UnknownStatus`: the caller
treats the issue as inconsistent (D3), never as a status it guessed. Nothing here reads or writes GitHub.
"""

from .vocabulary import CLOSED_STATUSES, OPEN_STATUSES

BY_CATEGORY = {"backlog": "Backlog", "planned": "Todo", "completed": "Done", "not_planned": "Not planned",
               "duplicate": "Duplicate"}
STARTED = "started"
STARTED_ORDER = ("In progress", "In review")
KNOWN_STATUSES = OPEN_STATUSES + CLOSED_STATUSES


class UnknownStatus(Exception):
    """A status the adapter cannot place. Triage fails closed on it."""


def _category(definition):
    category = definition.get("category") if isinstance(definition, dict) else None
    key = category.get("key") if isinstance(category, dict) else None
    if not isinstance(definition, dict) or not isinstance(definition.get("id"), str) or not isinstance(key, str):
        raise UnknownStatus("a status definition without an id or a category")
    return key


class Adapter:
    """Maps the status ids of one repository to D3's names. Built once per run from `planning-statuses`."""

    def __init__(self, definitions, in_review_id=None):
        """`in_review_id` names the In review status explicitly; without it the definition order decides.

        The order is a guess GitHub's current layout satisfies, not a guarantee. Two guards keep a changed
        layout from being misread: the `started` category must hold exactly two statuses, and a pair whose
        names read In review first and In progress second (a reorder) is refused. Names are never used to
        match, only to catch that one case. An explicit id removes the guess.
        """
        self.names, started, labels = {}, [], {}
        for definition in definitions:
            key = _category(definition)
            if key == STARTED:
                started.append(definition["id"])
                labels[definition["id"]] = definition.get("name")
            elif key in BY_CATEGORY:
                self.names[definition["id"]] = BY_CATEGORY[key]
            else:
                raise UnknownStatus("the status category %r is not one triage knows" % key)
        if len(started) != len(STARTED_ORDER):
            raise UnknownStatus("the `started` category holds %d statuses, not %d" % (len(started), len(STARTED_ORDER)))
        if in_review_id is not None:
            if in_review_id not in started:
                raise UnknownStatus("the In review id %r is not a `started` status" % (in_review_id,))
            progress = next(status_id for status_id in started if status_id != in_review_id)
            self.names.update({progress: STARTED_ORDER[0], in_review_id: STARTED_ORDER[1]})
        else:
            if tuple(labels[status_id] for status_id in started) == tuple(reversed(STARTED_ORDER)):
                raise UnknownStatus("the `started` statuses are listed In review first: name the In review id")
            self.names.update(zip(started, STARTED_ORDER))
        missing = [name for name in KNOWN_STATUSES if name not in self.names.values()]
        if missing:
            raise UnknownStatus("the repository defines no status for: %s" % ", ".join(missing))
        self.ids = {name: status_id for status_id, name in self.names.items()}

    def canonical(self, status):
        """D3's name for an issue's status object (`{id, ...}`), or None for an issue with no status."""
        if status is None:
            return None
        status_id = status.get("id") if isinstance(status, dict) else None
        if status_id not in self.names:
            raise UnknownStatus("the status id %r is not in the repository's definitions" % (status_id,))
        return self.names[status_id]

    def status_id(self, name):
        """The id to write for a D3 name (used by the writer, R4)."""
        return self.ids[name]
