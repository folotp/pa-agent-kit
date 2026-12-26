# Plan sessions across AI clients

Use this guide to write a plan or launch prompts whose sessions may run in
different clients. The workshop's existing profiles use Claude Code as their
reference. Plan each session from the work it must do, then record any
approved alternatives for the clients it may run in.

## Choose the reference and resolve alternatives

1. Describe the task, its acceptance checks, and any client or session kind
   required by permissions, tools, or review policy. Keep those requirements
   when choosing the model. A model choice leaves the session's review tier
   and required evidence in force.
2. Pick the closest existing [profile](#profiles). Where the plan calls for
   a separate reference choice, use the applicable client guide to weigh
   the model family and effort against the task.
   [Claude Code](choose-a-model-for-claude-code.md) ·
   [Codex](choose-a-model-for-codex.md) ·
   [Antigravity](choose-a-model-for-antigravity.md)
3. For a different client, look up the exact reference model and effort.
   Apply the mapping in the stated direction and workload. Treat labels
   across clients, reversed mappings, and chained mappings as insufficient
   evidence for an approved alternative. If the required client has no
   approved and available mapping, ask PA to choose its configuration.
4. In the plan and its embedded prompts, name the same profile and the
   client constraints. Resolve exact model IDs and effort in the launch
   handoff using the current lookup. Before an AI launch, check which pair
   the target launcher supports. Record the actual client, session kind,
   model, effort, and reason for any deviation in the PR or handoff.

For example, a well-specified docs change with tests fits Profile C. Its
reference is Sonnet 5.5 High, and the approved Codex alternative is
`gpt-6.2-sol` at `high`. If the same plan requires an Antigravity run, leave
that pair pending PA's choice. The client-specific guide can inform the
options presented to PA.

## Profiles

The profile definitions are PA's judgment for harness work.

| Profile | Use | Claude Code model | Effort |
|---|---|---|---|
| **A** | A protection, a credential or the policy's single source changes and one wrong rule could lose a refusal | `claude-opus-5-5` | `high` |
| **B** | A gated path changes, with tests that pin it | `claude-opus-5-5` | `medium` |
| **C** | Well-specified code or docs with tests | `claude-sonnet-5-5` | `high` |
| **D** | Probes and evidence runs that follow a script and record what happens | `claude-sonnet-5-5` | `medium` |

In Claude Code, launch with `claude --model <full-model-id> --effort <level>`
or use the session controls. The family aliases can move when a model ships.
In Codex, resolve the profile with PA's table, then use `/model` or
`codex -m <model-id> -c model_reasoning_effort=<level>`. If the exact pair
is missing from the picker, use the lookup's fallback. [Client configuration references](../model-selection-evidence.md#references)

## Claude Code to Codex lookup

**PA's Claude Code to Codex lookup** (coding tasks; set by PA on 2026-12-21; each
cell is the Codex model ID / reasoning effort):

| Claude Code model | Low | Medium | High | Extra High | Max |
|---|---|---|---|---|---|
| `claude-opus-5-5` | `gpt-6.2-sol` / `medium` | `gpt-6.1-sol` / `max` | no mapping | no mapping | no mapping |
| `claude-sonnet-5-5` | `gpt-6.2-sol` / `low` | `gpt-6.2-sol` / `medium` | `gpt-6.2-sol` / `high` | `gpt-6.2-sol` / `max` | no mapping |
| `claude-haiku-5-5` | `gpt-6.1-terra` / `low` | `gpt-6.1-terra` / `low` | `gpt-6.1-terra` / `medium` | `gpt-6.1-terra` / `high` | `gpt-6.1-terra` / `max` |
| `claude-opus-5-6` | no mapping | no mapping | no mapping | no mapping | no mapping |
| `claude-sonnet-5-6` | no mapping | no mapping | no mapping | no mapping | no mapping |

- An omitted Claude effort means Medium. Extra High is written `xhigh`. Codex
  desktop may show `low` as "Light".
- An unmapped pair, or a Codex model or effort that is unavailable, is **no
  mapping**: the session runs in Claude Code, unless PA picks another profile.
- The mapped pairs are coding recommendations based on benchmark results.

Opus 5.6 and Sonnet 5.6 have no mapping at any effort, pending PA's decision.
Only PA can approve an addition or change to this lookup.

## Claude Code to Antigravity lookup

**No mapping yet.** PA chooses the Google model and thinking level. A session
that specifically needs Antigravity asks PA for its configuration before starting.
See [#376](https://github.com/folotp/pa-agent-kit/issues/376).

[Model catalogue, benchmark evidence, and sources](../model-selection-evidence.md)

## Change log

- 2026-12-22 · Moved PA's lookup and profiles into the core for #361, added
  dated catalogue and cost evidence, and recorded unmapped Claude releases
  and the Google decision in #376.
- 2026-12-21 · PA set the Claude Code to Codex lookup for coding tasks.
