# Choose a model and effort for Claude Code

Use this guide when choosing the settings for a Claude Code session or subagent
you launch. Consider the ambiguity of the task, how far a mistake can spread,
and whether reliable tests will expose it. Check the exact model ID and effort
in the target launcher and session kind. Family aliases can change as new
models ship.

## Model families and trade-offs

| Family | Where it fits | Trade-offs to weigh |
|---|---|---|
| **Opus** (`claude-opus-5-5`, `claude-opus-5-6`) | Consider it for high-consequence changes, difficult diagnosis, and long refactors with interacting invariants. | The recorded Opus 5.5 Medium runs led Sonnet 5.5 Medium on repository work and Q&A, with higher task cost. Opus 5.6 gained terminal points from Medium through Max, while its repository and Q&A gains varied by effort. |
| **Sonnet** (`claude-sonnet-5-5`, `claude-sonnet-5-6`) | A candidate for implementation with clear acceptance checks, tests, documentation, and scripted probes. Sonnet 5.6 merits consideration for more involved engineering work where its measured configuration fits. | In the recorded 5.6 comparison, High was competitive on repository work. Higher levels favored terminal performance, with increasing cost and time. Compare the exact version and effort. |
| **Haiku** (`claude-haiku-5-5`) | Consider it for routine, tightly specified work such as inventorying files or doing a mechanical sweep with an objective check. | Anthropic lists it as the fastest of the cited families. The measured Haiku Max run scored below Sonnet 5.5 Medium on codebase Q&A. Low and Medium benchmark results are absent in the snapshot. |

## Effort

- **Low** can suit a simple execution path with a concrete definition of done,
  particularly when independent checks catch omissions.
- **Medium** can be enough to trace nearby behavior, implement a scoped
  change, or run a probe that may need modest adaptation.
- **High or Extra High** is worth considering when the agent must reason
  across components, reconcile conflicting evidence, or catch a subtle change
  in a protection. A faster family at higher effort is another candidate when
  its tested strengths fit the work.
- **Max** can be justified when extended exploration has high value. In the
  Opus 5.6 snapshot, Max gained two terminal points over Extra High, with a
  longer run and higher task cost. The Q&A score stayed the same.

Use the exact setting the launcher supports. The evidence file links to the
Claude Code configuration documentation for effort and model selection.

## Worked decisions

- **Document behavior that already has executable examples.** Sonnet Medium
  has room to read and explain the examples. Haiku may fit a narrower inventory
  with a prescribed format. If examples disagree with the implementation,
  prioritize a family and effort that can trace both paths before writing.
- **Review a change to a permission rule used by several clients.** Opus High
  is a candidate when the challenge is finding an interaction that ordinary
  tests might miss. Sonnet High can be a reasonable choice for a narrower
  review that checks a fixed list of rules and has targeted regression tests.
  Weight the consequences of a missed protection alongside run cost.

These examples interpret the repository's 2026-12-22 evidence snapshot.
Artificial Analysis labels the cited Claude Code configuration Default
Fallback. Use its results in the context of the tested version and effort.
[Model catalogue and sources](../model-selection-evidence.md#model-catalogue) ·
[Benchmark comparisons](../model-selection-evidence.md#cost-and-benchmark-evidence)
