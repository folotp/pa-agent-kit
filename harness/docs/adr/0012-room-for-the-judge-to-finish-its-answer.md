# 0012 — The judge gets room to finish its answer

- **Status:** Accepted (takes effect when PA merges the pull request that adds it)
- **Date:** 2027-01-01
- **Deciders:** PA
- **Consulted:** Claude, author of this record and of the change for
  [#539](https://github.com/folotp/pa-agent-kit/issues/539)
- **Amends:** harness [ADR 0001](0001-issue-triage-and-state-machine.md), D13
  (two engineering limits) and D16 §7 and §10 (how the answer is asked for, and
  what a run logs)

## Context and problem statement

On 2027-01-02, 4 of the 21 triage runs that PA asked for ended without a
judgment: the run was red, and the issue stayed at "Triage is pending". The logs
show two different failures.

**The answer was thrown away (#60, #324, #380, and two earlier runs in
`folotp/test-repo`).** The model answers through a tool of Claude Code,
`StructuredOutput`. A direct answer counts as two turns. In these runs the first
request gave no valid plan, so Claude Code asked a second time, got a plan, and
reported success after three turns. The pinned action then failed the step,
because the limit was two. The second request was already paid for.

Why the first request gave no plan is inferred, not proven, because the action
hides the messages. Triage's instructions told the model to "answer with one JSON
document" and "write nothing else", and never named the tool. A model that
follows them can write the plan as text, which Claude Code does not accept. In
three of the five runs, all the output together is too small for two complete
plans of the usual size, so a complete plan rejected for a detail does not
explain them.

**The answer was cut (#76).** The run used exactly 8 000 output tokens: four
requests, each cut at the limit of 2 000. Reasoning counts in that limit. The
issue is long and describes several steps, so its plan is long too. The plan
schema allows plans that do not fit in 2 000 tokens. Claude Code
reported "success" without a plan, so triage did not recognize a budget stop.

## Decision drivers

- A judgment that was paid for is used.
- The number of model requests per issue stays bounded.
- Fix the cause first. A higher limit is for what remains.
- A failed run says why, without printing text of the issue or of the model.

## Considered options

1. Name the tool in the instructions, and raise both limits.
2. Name the tool, and keep both limits.
3. Keep the limits, and read the answer from the action's log file after the
   action has failed the step.
4. Start the whole judgment again after such a failure.

## Decision outcome

**Chosen option: 1.** Option 2 relies on a cause that is not proven, and leaves a
long plan with no way through. Option 3 works around a check of the action, and
the run stays red although it worked. Option 4 pays for a third request to replace
an answer that exists.

1. **The instructions name the tool.** The model is told that its only action is
   one call of `StructuredOutput` with the whole plan, that text is not read, and
   that the plan stays under 6 000 characters. The longest plan accepted on
   2027-01-02 had 3 160. This is prompt version 4.
2. **Two limits change**, as in the table below. The turn limit accepts the
   second request that Claude Code already makes. The output limit applies to
   each request.
3. **A cut answer is "budget reached"**, as ADR 0001 says for a `max_tokens`
   stop, also when Claude Code reports it only in its messages.
4. **The log shows how the model answered**, in fixed words: for example
   `Judge steps: text, answer`, or the schema field for which an answer was
   rejected. No text of the issue or of the model is printed, so the next failure
   can be explained from its log.

| Changed limit | Value |
|---|---|
| Model turns | 3, plus 1 repair |
| Output tokens | 4 000 |

The models, the effort, the 3-minute timeout, the daily limits and the single
repair do not change.

### What it costs

The amounts are Claude Code's own estimates in the run logs of 2027-01-02. The
runs use PA's Claude plan, so they show use, not an invoice.

| Case | Before | After |
|---|---|---|
| A direct answer | About $0.01 to $0.04 | The same: a limit costs nothing until it is used |
| An answer at the second request | $0.02 to $0.03, thrown away | The same, and used |
| A long plan, such as #76 | $0.19, for nothing | About $0.07 if one answer of up to 4 000 tokens is enough |
| The worst case seen, four cut requests | $0.19 | About $0.27 |

### Positive consequences

- The three discarded judgments of 2027-01-02 would have been used.
- A long issue costs less, because its answer is not cut and asked for again.

### Negative consequences and accepted trade-offs

- A higher turn limit also lets Claude Code make a third request when the second
  one gives no valid plan, at about $0.01 to $0.04.
- The new prompt version changes the `input_hash`. An open issue judged before
  gets one new judgment at its next event, within the daily limits. No job judges
  them in bulk.
- The prompt names a tool of Claude Code. If a later version renames it, the
  instructions must follow; `Judge steps` would show it.
- A plan of over 4 000 tokens, with its reasoning, still fails.

## Links

- [#539](https://github.com/folotp/pa-agent-kit/issues/539), the finding
- ADR 0001, V21 and Appendix A row 97: why the limit was 2
