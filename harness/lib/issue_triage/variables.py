"""The effective value of the `TRIAGE_AUTONOMY` repository variable (ADR 0001 D13 and D15, guide section 4.2).

Collaborators can write the variable, so it is never trusted to raise anything: it can only lower the
configuration's `autonomy` ceiling (`effective_level`). A value is matched ignoring case and surrounding
space against the four levels. Anything else, including a value that is not text, is refused and the level
becomes `off`: the pause fails closed, unlike the default for an unset variable, which lowers nothing.

`effective` takes the raw values as strings (the caller read them from the environment of an Actions job,
or from the repository variables of the Actions API) and does no reading of its own, so it is pure and
tests need no network. A caller that cannot read the variable at all (a local run without access) passes
`unreadable=True` to `effective_level` and gets `off`.
"""

from collections import namedtuple

from . import limits
from .vocabulary import AUTONOMY_LEVELS

# status: "default" (unset or empty), "set" (used as given), "refused" (unusable, the level is `off`).
# `detail` says why, for the report.
Effective = namedtuple("Effective", "name value default status detail raw")

MAX_RAW_CHARS = 64  # a longer value is not echoed in full in a report


def _shown(raw):
    """The raw value as it appears in a report: bounded, with control characters made visible."""
    text = raw if len(raw) <= MAX_RAW_CHARS else raw[:MAX_RAW_CHARS] + "…"
    return "".join(c if c.isprintable() else "?" for c in text)


def effective(values=None):
    """The effective variables (one), from `values` (name -> raw string or None).

    A name that is not a triage variable is ignored. A missing, None or empty value is "default" (an unset
    Actions variable reads as an empty string). A value that is blank but not empty, is not one of the
    levels, or is not text, is "refused" and its value is `off`.
    """
    values = values or {}
    result = []
    for variable in limits.VARIABLES:
        raw = values.get(variable.name)
        if raw is not None and not isinstance(raw, str):
            result.append(Effective(variable.name, "off", variable.default, "refused",
                                    "expected text; the level is off", raw))
        elif raw is None or raw == "":  # GitHub expands an unset variable to ""; blank text is not unset
            result.append(Effective(variable.name, variable.default, variable.default, "default", "", raw))
        elif raw.strip().lower() in variable.choices:
            result.append(Effective(variable.name, raw.strip().lower(), variable.default, "set", "", raw))
        else:
            result.append(Effective(variable.name, "off", variable.default, "refused",
                                    "%r is not a level (%s); the level is off"
                                    % (_shown(raw), ", ".join(variable.choices)), raw))
    return tuple(result)


def effective_map(values=None):
    """`effective` as a dict of name -> value, for a caller that needs only the values."""
    return {item.name: item.value for item in effective(values)}


def effective_level(ceiling, values=None, unreadable=False):
    """The autonomy level in force: the lower of the configuration's `ceiling` and the variable (D15).

    `ceiling` is the `autonomy` key (`off` when absent). `unreadable` is True for a caller that cannot read
    the variable, which fails closed to `off`.
    """
    if unreadable or ceiling not in AUTONOMY_LEVELS:
        return "off"
    level = effective_map(values)["TRIAGE_AUTONOMY"]
    return min(ceiling, level, key=AUTONOMY_LEVELS.index)
