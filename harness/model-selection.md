# Model selection

Use this guide for a harness session in any repository. Start with the profile
in the session plan, resolve it for the client you will use, and verify the
model and effort in that session's picker before starting.

- [Default lookup](#claude-code-to-codex-lookup)
- [Profiles](#profiles)
- [Selection guidance](#selection-guidance)
- [Model catalogue, benchmarks, and references](model-selection-evidence.md)
- [Change log](#change-log)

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
is missing from the picker, use the lookup's fallback. [Client configuration references](model-selection-evidence.md#references)

## Selection guidance

1. Start with the plan's profile and fixed client requirements. Resolve the
   exact model and effort. Ask PA about a required client whose mapping is
   missing or whose model is unavailable. Keep the session's review tier and
   required evidence when changing the configuration.
2. Weigh the [benchmark evidence](model-selection-evidence.md#cost-and-benchmark-evidence)
   for the work.
3. For a protection or policy change, account for the cost of a missed refusal.
   PA's judgment favors deeper reasoning and a second vendor for independent
   review when the review policy and available models allow it. For a
   mechanical sweep with tight acceptance checks, PA's judgment allows a
   lighter model. For a long refactor, compare codebase Q&A, repository work,
   usable context and the remaining subscription window.
4. State the original profile, actual client and session kind, model and
   effort, and reason for any deviation in the PR or handoff. A documented
   choice for one session does not add a pair to PA's lookup.

## Change log

- 2026-12-22 · Moved PA's lookup and profiles into the core for #361, added
  dated catalogue and cost evidence, and recorded unmapped Claude releases
  and the Google decision in #376.
- 2026-12-21 · PA set the Claude Code to Codex lookup for coding tasks.
