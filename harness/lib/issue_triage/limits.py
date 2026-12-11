"""Thresholds, engineering limits and the six tunable variables (ADR D7, D13, D16)."""

from collections import namedtuple

from .vocabulary import MODEL_FAMILIES

# --- Thresholds.
# The duplicate scorer (D16): token-set similarity on the normalized title and the first 1 KB of the body.
DUPLICATE_DROP_BELOW = 0.35      # below: dropped
DUPLICATE_JUDGE_AT = 0.6         # from 0.35 up to here: "possibly related" without a model; at or above: JUDGE
SCORER_BODY_BYTES = 1024
JUDGE_CANDIDATE_BYTES = 2048     # a candidate's body is cut here; a cut candidate can only be proposed
SETTLE_DELAY_SECONDS = 10        # a claim winner waits this long, then re-reads (D6)
SUMMARY_VERSION = 1

# --- Engineering limits (D13): core constants, tuned by the pilot. `display` is the decision record's
# wording, which the tests compare with the ADR table.
Limit = namedtuple("Limit", "key label value display")

ENGINEERING_LIMITS = (
    Limit("reads_per_run", "Reads per run", 150, "150"),
    Limit("searches_per_run", "Searches per run", 10, "10"),
    Limit("model_turns", "Model turns", 1, "1, plus 1 repair"),
    Limit("timeout_minutes", "Timeout", 3, "3 minutes"),
    Limit("output_tokens", "Output tokens", 2000, "2 000"),
    Limit("projection_kb", "Projection", 16, "16 KB"),
    Limit("reporter_stale_days", "Reporter stale timer", 30, "30 days"),
    Limit("claim_stale_days", "Claim stale timer", 14, "14 days"),
)
LIMITS = {limit.key: limit.value for limit in ENGINEERING_LIMITS}
PROJECTION_MAX_BYTES = LIMITS["projection_kb"] * 1024  # the judgment projection (D16)

# --- The six Actions repository variables (D13). An out-of-bounds value is clamped to the nearest
# bound (S1.2 implements that); an unset one uses the default. Models are family names, never versions.
Variable = namedtuple("Variable", "name meaning default low high choices")


def _int_variable(name, meaning, default, low, high):
    return Variable(name, meaning, default, low, high, None)


def _family_variable(name, meaning, default):
    return Variable(name, meaning, default, None, None, MODEL_FAMILIES)


VARIABLES = (
    _int_variable("TRIAGE_MODEL_RUNS_PER_DAY", "Triage's own AI runs (never implementation work)", 20, 0, 200),
    _int_variable("TRIAGE_SWEEP_DISPATCHES_PER_DAY", "Runs the daily sweep starts", 20, 0, 200),
    _family_variable("TRIAGE_MODEL_CLASSIFY", "AI family for simple classification", "haiku"),
    _family_variable("TRIAGE_MODEL_JUDGE", "AI family for duplicates, splits and conflicts", "sonnet"),
    _int_variable("TRIAGE_STALE_PA_DAYS", "When an unanswered \"your move\" is flagged", 14, 1, 365),
    _int_variable("TRIAGE_MAX_VERIFY_FAILURES",
                  "Failed results of one verification before it comes to you instead of creating more Fix steps",
                  2, 1, 5),
)
VARIABLE_NAMES = tuple(v.name for v in VARIABLES)
# The columns of the guide's variable table (section 4.2), which `explain` prints under the same header.
VARIABLE_COLUMNS = ("Variable", "What it limits", "Default", "Bounds")


def default_text(variable):
    """The default as the guide writes it: a number, or a family in backticks."""
    return str(variable.default) if variable.choices is None else "`%s`" % variable.default


def bounds_text(variable):
    """The bounds as the guide writes them: `0–200`, or the families in backticks."""
    if variable.choices is None:
        return "%d–%d" % (variable.low, variable.high)
    return ", ".join("`%s`" % c for c in variable.choices)
