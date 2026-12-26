# Choose a model and thinking level for Antigravity

Use this guide when choosing the settings for an Antigravity session or
subagent you launch. Consider how much repository context the work needs,
how much exploration it requires, and whether tests can quickly catch a
wrong result. Check the model and thinking level in the target launcher.
Plan entitlement and the App, CLI, or Remote session kind can affect choices.

## Model families and trade-offs

| Family | Where it fits | Trade-offs to weigh |
|---|---|---|
| **Neon** (`gemini-4-neon`) | A candidate for multi-file changes and investigations that mix terminal work, editing, and codebase reasoning. | In the recorded CLI comparison, Extra improved Q&A more than it improved repository or terminal scores over High. Both task time and cost rose. |
| **Carbon** (`gemini-4-carbon`) | Consider it for challenging engineering where reading and understanding the repository dominate. | High outscored Neon High on Q&A, tied it on terminal work, and scored lower on repository work. It took longer and cost more per task in the comparison. High is the only measured level in the snapshot. |
| **Helium** (`gemini-helium`) | Consider it for focused execution, repeatable checks, and tasks with tight acceptance criteria. | The recorded CLI run improved substantially from Medium to High, particularly on terminal tasks. Extra gained on repository work and Q&A, with no terminal score gain over High in that run. |
| **Hydrogen** (`gemini-4-hydrogen`) | Consider it for everyday coding where a balance of repository work, terminal use, and codebase understanding matters. | High outscored Helium High on repository work and Q&A in the recorded runs, with a slightly lower terminal score. Extra took longer and cost more for incremental gains in that comparison. |

## Thinking level

- **Low** is a candidate for a simple repeatable task with an immediate
  check. The recorded Helium Low scores leave reason to move up when the
  agent must interpret output or decide what to do next.
- **Medium** can fit a scoped task with some investigation and clear tests.
  Helium has a measured Medium run. Evidence at this level for the other
  listed models is limited in the snapshot.
- **High** is worth considering when the task spans several files, combines
  commands and edits, or has a costly failure mode.
- **Extra**, spelled `xhigh` in the recorded CLI configuration, can be useful
  when deeper codebase reasoning dominates. Compare the measured gain to cost
  and latency and confirm the model exposes that level.

## Worked decisions

- **Run a series of checks and investigate one failure.** Helium Medium can
  fit a prescribed checklist. Helium High or Hydrogen High becomes more
  attractive when the failure could have several causes and the agent has to
  interpret logs or change the verification path.
- **Investigate unexpected behavior across files before proposing a patch.**
  Neon High fits a mix of repository and terminal work. Carbon High or Neon
  Extra may be worth considering if synthesizing codebase evidence dominates
  and the extra time is acceptable. Use the Q&A comparison as one input
  alongside the actual work and cost of being wrong.

These examples interpret the repository's 2026-12-22 evidence snapshot.
Independent scores here come from Antigravity CLI runs. Check the target
client for availability and treat behavior in another session kind as
unverified by those runs.
[Model catalogue and sources](../model-selection-evidence.md#model-catalogue) ·
[Antigravity CLI benchmark evidence](../model-selection-evidence.md#cost-and-benchmark-evidence)
