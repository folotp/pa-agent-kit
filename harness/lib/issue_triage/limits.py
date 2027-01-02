"""Thresholds, engineering limits and the one tunable variable (ADR D7, D13, D15, D16)."""

from collections import namedtuple

from .vocabulary import AUTONOMY_LEVELS

# --- Thresholds.
# The duplicate scorer (D16): token-set similarity on the normalized title and the first 1 KB of the body.
DUPLICATE_DROP_BELOW = 0.35      # below: dropped
DUPLICATE_JUDGE_AT = 0.6         # from 0.35 up to here: "possibly related" without a model; at or above: JUDGE
SCORER_BODY_BYTES = 1024
JUDGE_CANDIDATE_BYTES = 2048     # a candidate's body is cut here; a cut candidate can only be proposed
CANDIDATE_ISSUES = 300           # the scorer reads the newest 300 issues, open or closed, pull requests not counted
CANDIDATE_PAGES = 20             # at most this many pages of 30 for them, so a run of pull requests cannot spend the budget
SUMMARY_VERSION = 1
# The judgment projection (D16 §4) and the versions its `input_hash` covers (D16 §3). R3 binds the prompt
# and rubric versions to the prompt files; any change to the projection's layout bumps its version.
PROJECTION_VERSION = 3
# The workflow supplies repository type choices and the current native type.
WORKFLOW_PROJECTION_VERSION = 4
PROMPT_VERSION = 4
REFERENCE_ISSUES = 12            # maximum distinct textual references inspected per judgment
REFERENCE_READS = 8              # optional issue reads for references missing from the duplicate listing
PROJECTED_BLOCKERS = 20          # cap the native blocker context independently of textual references
RUBRIC_VERSION = 1

# --- Engineering limits (D13): core constants, tuned by the backtest. `display` is the decision record's
# wording, which the tests compare with the ADR table.
Limit = namedtuple("Limit", "key label value display")

ENGINEERING_LIMITS = (
    Limit("reads_per_run", "Reads per run", 250, "250"),
    Limit("searches_per_run", "Searches per run", 10, "10"),
    # The answer's tool result counts as a turn, so a direct answer takes two. Claude Code makes a second request on
    # its own when the first one returns no valid plan; at two turns the pinned action then threw that answer away
    # (#539, ADR 0012).
    Limit("model_turns", "Model turns", 3, "3, plus 1 repair"),
    Limit("timeout_minutes", "Timeout", 3, "3 minutes"),
    # Per request, reasoning included. A cut answer is lost and Claude Code asks again, up to four requests in all,
    # so a limit that is too low costs more than the longer answer (#539, ADR 0012).
    Limit("output_tokens", "Output tokens", 4000, "4 000"),
    Limit("projection_kb", "Projection", 16, "16 KB"),
    Limit("claim_stale_days", "Claim stale timer", 14, "14 days"),
    Limit("sweep_issues", "Issues per weekly sweep", 50, "50"),
    # Automated runs only: a run started on request is not counted here (ADR 0009).
    Limit("model_runs_per_day", "Model runs per day", 20, "20"),
    # Half of the cap, so that a backlog of capped issues leaves the other half to the day's own events.
    Limit("cap_retries_per_day", "Capped issues retried per day", 10, "10"),
    Limit("failed_verifications", "Failed verifications before PA decides", 2, "2"),
    # What PA starts on GitHub has no limit. What a session starts has this one: GitHub shows which account asked,
    # not whether PA told the session to, so text that talks a session into starting runs must meet a bound.
    Limit("agent_requests_per_day", "Model runs per day that the agent account starts on request", 50, "50"),
)
LIMITS = {limit.key: limit.value for limit in ENGINEERING_LIMITS}
# The daily retry finds the capped issues in the comments edited in this window: at 10 a day, 600 waiting issues.
RETRY_LOOKBACK_DAYS = 60
PROJECTION_MAX_BYTES = LIMITS["projection_kb"] * 1024  # the judgment projection (D16)

# --- The one Actions repository variable (D13, D15): the pause. Collaborators can write it, so it can only
# lower the configuration's `autonomy` ceiling, never raise it. A value outside the levels is refused
# and the level becomes `off` (fail closed); an unset one uses the default, which lowers nothing.
Variable = namedtuple("Variable", "name meaning default choices")

VARIABLES = (
    Variable("TRIAGE_AUTONOMY", "The highest Risk a machine identity may claim or accept on its own, at most the "
             "configuration's `autonomy`", "high", AUTONOMY_LEVELS),
)
VARIABLE_NAMES = tuple(v.name for v in VARIABLES)
# The columns of the guide's variable table (section 4.2) and of the ADR's D13 table, minus the guide's
# "What it limits" column, which `explain` prints under the same header.
VARIABLE_COLUMNS = ("Variable", "What it limits", "Default", "Bounds")


def default_text(variable):
    """The default as the guide writes it: a level in backticks."""
    return "`%s`" % variable.default


def bounds_text(variable):
    """The bounds as the guide writes them: the levels in backticks."""
    return ", ".join("`%s`" % c for c in variable.choices)
