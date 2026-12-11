"""The effective value of each of the six `TRIAGE_*` repository variables (ADR 0001 D13, guide section 4.2).

Collaborators can write these variables, so the bounds are the protection: an integer out of bounds is
clamped to the nearest bound, an unset or empty one takes the default, and a model variable accepts only a
family name (`haiku`, `sonnet`) and takes the default for anything else, including `opus`, `fable` and any
versioned model ID. A value is never trusted, never raised on, and never used unchecked.

`effective` takes the raw values as strings (the caller read them from the environment of an Actions job,
or from the repository variables of the Actions API) and does no reading of its own, so it is pure and
tests need no network. The command `adopt-check` (a later session) prints its result.
"""

import re
from collections import namedtuple

from . import limits

# status: "default" (unset or empty), "set" (used as given), "clamped" (out of bounds, moved to a bound),
# "refused" (unusable, the default applies). `detail` says why, for the report.
Effective = namedtuple("Effective", "name value default status detail raw")

INTEGER = re.compile(r"^[+-]?[0-9]+$")  # ASCII digits only: int() would also accept other scripts' digits
MAX_RAW_CHARS = 64                       # a longer value is not echoed in full in a report
MAX_INTEGER_DIGITS = 18                  # more digits than any bound has: the sign alone decides the clamp


def _shown(raw):
    """The raw value as it appears in a report: bounded, with control characters made visible."""
    text = raw if len(raw) <= MAX_RAW_CHARS else raw[:MAX_RAW_CHARS] + "…"
    return "".join(c if c.isprintable() else "?" for c in text)


def _integer(variable, raw):
    if not INTEGER.match(raw):
        return Effective(variable.name, variable.default, variable.default, "refused",
                         "%r is not a whole number; the default applies" % _shown(raw), raw)
    digits = raw.lstrip("+-").lstrip("0") or "0"
    if len(digits) > MAX_INTEGER_DIGITS:  # far beyond any bound: clamp by sign, without converting a huge number
        number = -10 ** MAX_INTEGER_DIGITS if raw.startswith("-") else 10 ** MAX_INTEGER_DIGITS
    else:
        number = int(raw)
    if number < variable.low:
        return Effective(variable.name, variable.low, variable.default, "clamped",
                         "%d is below %d; clamped to %d" % (number, variable.low, variable.low), raw)
    if number > variable.high:
        return Effective(variable.name, variable.high, variable.default, "clamped",
                         "%d is above %d; clamped to %d" % (number, variable.high, variable.high), raw)
    return Effective(variable.name, number, variable.default, "set", "", raw)


def _family(variable, raw):
    family = raw.strip().lower()
    if family in variable.choices:
        return Effective(variable.name, family, variable.default, "set", "", raw)
    return Effective(variable.name, variable.default, variable.default, "refused",
                     "%r is not a model family (%s); the default applies"
                     % (_shown(raw), ", ".join(variable.choices)), raw)


def effective(values=None):
    """The six effective variables, in the guide's order, from `values` (name -> raw string or None).

    A name that is not one of the six is ignored. A missing, None or blank value is "default"; a value that is not text is "refused".
    """
    values = values or {}
    result = []
    for variable in limits.VARIABLES:
        raw = values.get(variable.name)
        if raw is not None and not isinstance(raw, str):
            result.append(Effective(variable.name, variable.default, variable.default, "refused",
                                    "expected text; the default applies", raw))
        elif raw is None or not raw.strip():
            result.append(Effective(variable.name, variable.default, variable.default, "default", "", raw))
        elif variable.choices is None:
            result.append(_integer(variable, raw.strip()))
        else:
            result.append(_family(variable, raw))
    return tuple(result)


def effective_map(values=None):
    """`effective` as a dict of name -> value, for a caller that needs only the values."""
    return {item.name: item.value for item in effective(values)}
