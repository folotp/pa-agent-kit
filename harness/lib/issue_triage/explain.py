"""The text of `issue-triage explain`: the core's tables, printed from the constants.

`explain` reads nothing and writes nothing. With no topic it prints the D4 transition table, the one
that governs what the writer may do; the other topics print the rest of the vocabulary.
"""

from . import limits, phrases, reasons, tables, transitions, vocabulary

DEFAULT_TOPIC = "transitions"


def _transitions():
    legend = "\n".join("- **%s:** %s" % (key, value) for key, value in transitions.ACTORS.items())
    return "Actors:\n\n%s\n\n%s" % (legend, tables.render(transitions.COLUMNS, transitions.rows()))


def _states():
    rows = [[s.precedence, s.name, s.rule, s.headline] for s in vocabulary.STATES]
    return tables.render(["#", "State", "Rule", "Headline"], rows)


def _reasons():
    rows = [[r.code, r.why, r.do_next] for r in reasons.REASONS]
    return tables.render(["Reason code", "Why", "Do next"], rows)


def _phrases():
    keys = list(phrases.HEADLINES["en"])
    rows = [[key, phrases.HEADLINES["en"][key], phrases.HEADLINES["fr"][key]] for key in keys]
    return tables.render(["Key", "English", "French"], rows)


def _limits():
    return tables.render(["Limit", "Value"], [[l.label, l.display] for l in limits.ENGINEERING_LIMITS])


def _variables():
    rows = [[v.name, v.meaning, limits.default_text(v), limits.bounds_text(v)] for v in limits.VARIABLES]
    return tables.render(limits.VARIABLE_COLUMNS, rows)


TOPICS = {
    "transitions": _transitions,
    "states": _states,
    "reasons": _reasons,
    "phrases": _phrases,
    "limits": _limits,
    "variables": _variables,
}


def text(topic=None):
    """Return the table(s) of `topic` (default: the transition table); ValueError for an unknown topic."""
    topic = topic or DEFAULT_TOPIC
    if topic not in TOPICS:
        raise ValueError("unknown topic %r (expected one of: %s)" % (topic, ", ".join(TOPICS)))
    return TOPICS[topic]()
