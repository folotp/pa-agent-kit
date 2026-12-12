"""Policy constants of issue triage: the core's fixed vocabulary, as data (ADR 0001, D1 and D13).

This package holds only constants and the functions that read, check or print them (`config` runs read-only
git commands on a local clone). It makes no network call and writes nothing. The operator guide
(`harness/issue-triage.md`) is normative for what a repository sees; `guide.compare` fails `./dev check` when the guide and these constants disagree.

Modules:
    vocabulary   states and precedence, statuses, deliverables, categories, rubric, Risk, autonomy, trust, the marker
    reasons      the reason codes of `waiting-pa`
    transitions  the D4 transition table
    phrases      the fixed headline and summary phrases, in English
    limits       thresholds, engineering limits and the `TRIAGE_AUTONOMY` variable
    config       loading and checking `.github/issue-triage.json` (reads git, never the network)
    variables    the effective autonomy level: the variable, the ceiling, fail closed
    tables       reading and writing Markdown tables
    guide        the comparison of the guide's tables with these constants
    explain      the text printed by `issue-triage explain`
"""
