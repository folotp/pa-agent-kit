# Model selection

Use this guide for a harness session in any repository. Start with the profile
in the session plan, resolve it for the client you will use, and verify the
model and effort in that session's picker before starting.

- [Default lookup](#claude-code-to-codex-lookup)
- [Profiles](#profiles)
- [Model catalogue](#model-catalogue)
- [Cost and benchmark evidence](#cost-and-benchmark-evidence)
- [Selection guidance](#selection-guidance)
- [References](#references)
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
is missing from the picker, use the lookup's fallback. [Claude Code model
configuration][claude-code] · [Codex configuration][codex-config]

## Model catalogue

The catalogue covers the Claude and Codex models in PA's lookup, the Claude
releases awaiting PA's decision, Luna for mechanical work, and Google's current
consumer Gemini coding options in Antigravity. PA's access excludes Fable and
Astra, as recorded in the [original plan][original-plan]. Availability below is from vendor documentation. Confirm actual
entitlement and the exact effort in the account, workspace and session kind.
A local model listing alone leaves cloud selection unverified.

| Model ID | Vendor | Client and session availability | Efforts | Context (tokens) | Speed | Workshop fit and limits | Last verified / sources |
|---|---|---|---|---|---|---|---|
| `claude-opus-5-5` | Anthropic | Claude Code local by ID. Cloud picker dependent. Also documented in the paid Antigravity App, with Thinking | Claude set | 1M in Claude Code | Moderate | PA's judgment for protections and long refactors. The AA Max run took longer than Medium | 2026-12-22 [Anthropic][claude-models], [Claude Code][claude-code], [Google][antigravity], [AA-CC][aa-cc] |
| `claude-sonnet-5-5` | Anthropic | Claude Code local by ID. Cloud picker dependent. Also documented in the paid Antigravity App, with Thinking | Claude set | 1M in Claude Code | Fast | PA's judgment for tests, docs and scripted probes. AA shows weaker Medium results on repository tasks than Opus Medium | 2026-12-22 [Anthropic][claude-models], [Claude Code][claude-code], [Google][antigravity], [AA-CC][aa-cc] |
| `claude-haiku-5-5` | Anthropic | Claude Code local. Cloud picker dependent | Claude set | 1M in Claude Code | Fastest in Anthropic's comparison | PA's judgment for optional mechanical sweeps. Its AA Max run scored below Sonnet Medium on codebase Q&A | 2026-12-22 [Anthropic][claude-models], [Claude Code][claude-code], [AA-CC][aa-cc] |
| `claude-opus-5-6` | Anthropic | Claude Code local. Cloud picker dependent | Claude set | 1M in Claude Code | Moderate | Anthropic positions it for long agent runs. AA tested its full effort range. PA's cross-client decision is pending | 2026-12-22 [Anthropic][claude-models], [Claude Code][claude-code], [AA-CC][aa-cc] |
| `claude-sonnet-5-6` | Anthropic | Claude Code local. Cloud picker dependent | Claude set | 1M in Claude Code | Fast | Anthropic positions it for speed and capability. AA tested its full effort range. PA's cross-client decision is pending | 2026-12-22 [Anthropic][claude-models], [Claude Code][claude-code], [AA-CC][aa-cc] |
| `gpt-6.1-sol` | OpenAI | Codex local App, CLI and IDE. Verify cloud picker | Codex set | 500K Codex default, 1.05M API | AA wall time below | Max matched the Opus Medium terminal and Q&A scores in AA. Its AA run took longer than either cited 6.2 Sol high-effort run | 2026-12-22 [Codex][codex-models], [API][sol61], [AA-CC][aa-cc] |
| `gpt-6.2-sol` | OpenAI | Codex local App and CLI. Verify cloud picker | Codex set | 500K Codex default, 1.05M API | AA wall time below | PA's judgment for scoped code, docs and probes. AA Xhigh improved terminal results over 6.1 Sol Max, with a lower Q&A score | 2026-12-22 [Codex][codex-models], [API][sol62], [AA-CC][aa-cc] |
| `gpt-6.1-terra` | OpenAI | Codex local App and CLI. Verify cloud picker | Codex set. API also offers `none` | 1.05M API | Fast (OpenAI) | PA's judgment for mechanical work. In AA, Max used more tokens per task than either Sol model at Max. Other effort data is blank | 2026-12-22 [Codex][codex-models], [API][terra61], [AA-CC][aa-cc] |
| `gpt-6-luna` | OpenAI | Codex local App, CLI and IDE. Verify cloud picker | Codex set. API also offers `none` | 1.05M API | AA wall time below | OpenAI positions it for focused, repeatable tasks. AA Max scored below Sol Low on repository, terminal and Q&A tasks | 2026-12-22 [Codex][codex-models], [API][luna], [AA-CC][aa-cc] |
| `gemini-4-neon` | Google | Antigravity local App and CLI on eligible paid plans. Check Remote picker separately | Low, Medium, High, Extra | Up to 512K Antigravity, 1M API | Fast (Google) | Google positions it for complex multi-file work. In AA, Extra improved Q&A over High with higher task cost | 2026-12-22 [Antigravity][antigravity], [API][gemini-models], [AA-AG][aa-ag] |
| `gemini-4-carbon` | Google | Antigravity local App and CLI on eligible paid plans. Check Remote picker separately | Low, Medium, High | 1M API | AA wall time below | Google positions it for challenging engineering. AA High had higher task cost than Neon High, with a stronger Q&A result | 2026-12-22 [Antigravity][antigravity], [API][gemini-models], [AA-AG][aa-ag] |
| `gemini-helium` | Google | Antigravity local App and CLI across plans. Check Remote picker separately | Low, Medium, High, Extra | Up to 512K Antigravity, 1M API | Fast (Google) | Google positions it for focused execution. In AA, High improved terminal performance over Medium at higher cost and time | 2026-12-22 [Antigravity][antigravity], [API][gemini-models], [AA-AG][aa-ag] |
| `gemini-4-hydrogen` | Google | Antigravity local App and CLI across plans. Check Remote picker separately | Low, Medium, High, Extra | 1M API | AA wall time below | Google positions it for everyday coding. In AA the Extra run used more time and tokens than High | 2026-12-22 [Antigravity][antigravity], [API][gemini-models], [AA-AG][aa-ag] |

The **Claude set** is `low`, `medium`, `high`, `xhigh`, `max` in
Claude Code. The **Codex set** uses the same labels where the exact model and
client expose them. Antigravity CLI spells Extra `xhigh`. Profiles describe
configuration, and a review tier describes what evidence the change requires.
[Claude Code][claude-code] · [Codex][codex-config] · [Antigravity][antigravity]

## Cost and benchmark evidence

Prices are standard, uncached text API list rates in USD per million tokens,
applied to each listed effort. Each benchmark row gives cost in USD, elapsed
time and total tokens per task as reported by Artificial Analysis for that
client and configuration. Blank measurements are unavailable in the cited
benchmarks. AA-CC labels the Claude Code entries Default Fallback.

The scores are from Coding Agent Index v2.1, FrontierCode-AA 2.0 (repository
changes), Terminal-Bench 4.1 (terminal tasks), and SWE-Atlas-QnA-AA (codebase Q&A).
Use the components for workload fit. A score and cost apply to the tested
agent, tools and task suite. The source keys at the end of each row give the
price and measurement sources, each read on 2026-12-22.

| Model | Effort | Input USD / M | Output USD / M | Task USD | Task time | Task tokens | Index | FrontierCode | Terminal | Q&A | Sources |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| `claude-opus-5-5` | low | 4.00 | 20.00 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-opus-5-5` | medium | 4.00 | 20.00 | 1.88 | 17.4 min | 2.8M | 47 | 26 | 54 | 60 | [AP][ap], [AA-CC][aa-cc] |
| `claude-opus-5-5` | high | 4.00 | 20.00 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-opus-5-5` | xhigh | 4.00 | 20.00 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-opus-5-5` | max | 4.00 | 20.00 | 12.61 | 1.1 h | 15.9M | 58 | 44 | 65 | 66 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-5` | low | 2.00 | 10.00 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-sonnet-5-5` | medium | 2.00 | 10.00 | 0.63 | 11.1 min | 1.75M | 29 | 12 | 34 | 42 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-5` | high | 2.00 | 10.00 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-sonnet-5-5` | xhigh | 2.00 | 10.00 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-sonnet-5-5` | max | 2.00 | 10.00 | 11.40 | 1.4 h | 26.4M | 56 | 39 | 66 | 64 | [AP][ap], [AA-CC][aa-cc] |
| `claude-haiku-5-5` | low | 0.10 | 0.50 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-haiku-5-5` | medium | 0.10 | 0.50 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-haiku-5-5` | high | 0.10 | 0.50 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-haiku-5-5` | xhigh | 0.10 | 0.50 |  |  |  |  |  |  |  | [AP][ap] |
| `claude-haiku-5-5` | max | 0.10 | 0.50 | 2.25 | 1.3 h | 12.4M | 30 | 23 | 32 | 34 | [AP][ap], [AA-CC][aa-cc] |
| `claude-opus-5-6` | low | 4.00 | 20.00 | 1.56 | 13.4 min | 1.67M | 57 | 54 | 59 | 60 | [AP][ap], [AA-CC][aa-cc] |
| `claude-opus-5-6` | medium | 4.00 | 20.00 | 1.64 | 14.9 min | 1.74M | 58 | 53 | 63 | 57 | [AP][ap], [AA-CC][aa-cc] |
| `claude-opus-5-6` | high | 4.00 | 20.00 | 2.06 | 18.2 min | 2.56M | 59 | 54 | 65 | 58 | [AP][ap], [AA-CC][aa-cc] |
| `claude-opus-5-6` | xhigh | 4.00 | 20.00 | 3.11 | 24.3 min | 4.51M | 60 | 55 | 67 | 58 | [AP][ap], [AA-CC][aa-cc] |
| `claude-opus-5-6` | max | 4.00 | 20.00 | 10.92 | 1.1 h | 21.9M | 60 | 53 | 69 | 58 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-6` | low | 2.00 | 10.00 | 0.51 | 12.9 min | 980K | 48 | 43 | 54 | 48 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-6` | medium | 2.00 | 10.00 | 0.66 | 15.4 min | 1.4M | 50 | 43 | 57 | 51 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-6` | high | 2.00 | 10.00 | 1.00 | 17.6 min | 2.44M | 54 | 51 | 58 | 52 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-6` | xhigh | 2.00 | 10.00 | 1.68 | 24.1 min | 4.85M | 57 | 51 | 65 | 56 | [AP][ap], [AA-CC][aa-cc] |
| `claude-sonnet-5-6` | max | 2.00 | 10.00 | 3.93 | 42.1 min | 14.9M | 57 | 50 | 68 | 54 | [AP][ap], [AA-CC][aa-cc] |
| `gpt-6.1-sol` | low | 2.00 | 10.00 |  |  |  |  |  |  |  | [Sol 6.1][sol61] |
| `gpt-6.1-sol` | medium | 2.00 | 10.00 |  |  |  |  |  |  |  | [Sol 6.1][sol61] |
| `gpt-6.1-sol` | high | 2.00 | 10.00 |  |  |  |  |  |  |  | [Sol 6.1][sol61] |
| `gpt-6.1-sol` | xhigh | 2.00 | 10.00 |  |  |  |  |  |  |  | [Sol 6.1][sol61] |
| `gpt-6.1-sol` | max | 2.00 | 10.00 | 1.51 | 21.9 min | 4.33M | 52 | 42 | 54 | 60 | [Sol 6.1][sol61], [AA-CC][aa-cc] |
| `gpt-6.2-sol` | low | 2.00 | 10.00 | 0.33 | 7.2 min | 1.31M | 37 | 28 | 41 | 42 | [Sol 6.2][sol62], [AA-CC][aa-cc] |
| `gpt-6.2-sol` | medium | 2.00 | 10.00 | 0.57 | 8.4 min | 2.28M | 45 | 36 | 49 | 50 | [Sol 6.2][sol62], [AA-CC][aa-cc] |
| `gpt-6.2-sol` | high | 2.00 | 10.00 | 0.76 | 10.6 min | 2.96M | 47 | 38 | 54 | 51 | [Sol 6.2][sol62], [AA-CC][aa-cc] |
| `gpt-6.2-sol` | xhigh | 2.00 | 10.00 | 0.90 | 12.6 min | 3.26M | 50 | 40 | 58 | 51 | [Sol 6.2][sol62], [AA-CC][aa-cc] |
| `gpt-6.2-sol` | max | 2.00 | 10.00 | 1.22 | 17.5 min | 4.25M | 49 | 42 | 58 | 46 | [Sol 6.2][sol62], [AA-CC][aa-cc] |
| `gpt-6.1-terra` | none | 1.00 | 5.00 |  |  |  |  |  |  |  | [Terra 6.1][terra61] |
| `gpt-6.1-terra` | low | 1.00 | 5.00 |  |  |  |  |  |  |  | [Terra 6.1][terra61] |
| `gpt-6.1-terra` | medium | 1.00 | 5.00 |  |  |  |  |  |  |  | [Terra 6.1][terra61] |
| `gpt-6.1-terra` | high | 1.00 | 5.00 |  |  |  |  |  |  |  | [Terra 6.1][terra61] |
| `gpt-6.1-terra` | xhigh | 1.00 | 5.00 |  |  |  |  |  |  |  | [Terra 6.1][terra61] |
| `gpt-6.1-terra` | max | 1.00 | 5.00 | 1.53 | 28.1 min | 14.4M | 49 | 41 | 51 | 54 | [Terra 6.1][terra61], [AA-CC][aa-cc] |
| `gpt-6-luna` | none | 0.10 | 0.50 |  |  |  |  |  |  |  | [Luna][luna] |
| `gpt-6-luna` | low | 0.10 | 0.50 |  |  |  |  |  |  |  | [Luna][luna] |
| `gpt-6-luna` | medium | 0.10 | 0.50 |  |  |  |  |  |  |  | [Luna][luna] |
| `gpt-6-luna` | high | 0.10 | 0.50 |  |  |  |  |  |  |  | [Luna][luna] |
| `gpt-6-luna` | xhigh | 0.10 | 0.50 |  |  |  |  |  |  |  | [Luna][luna] |
| `gpt-6-luna` | max | 0.10 | 0.50 | 0.19 | 23.5 min | 10.1M | 26 | 24 | 15 | 38 | [Luna][luna], [AA-CC][aa-cc] |
| `gemini-4-neon` | low | 3.00 | 15.00 |  |  |  |  |  |  |  | [GP][gp] |
| `gemini-4-neon` | medium | 3.00 | 15.00 |  |  |  |  |  |  |  | [GP][gp] |
| `gemini-4-neon` | high | 3.00 | 15.00 | 4.10 | 23.3 min | 7.87M | 55 | 41 | 65 | 60 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-4-neon` | xhigh | 3.00 | 15.00 | 6.86 | 30.5 min | 13.9M | 59 | 43 | 66 | 68 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-4-carbon` | low | 4.00 | 20.00 |  |  |  |  |  |  |  | [GP][gp] |
| `gemini-4-carbon` | medium | 4.00 | 20.00 |  |  |  |  |  |  |  | [GP][gp] |
| `gemini-4-carbon` | high | 4.00 | 20.00 | 9.75 | 33.6 min | 15.4M | 55 | 38 | 65 | 64 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-helium` | low | 1.50 | 7.50 | 0.22 | 3.9 min | 654K | 14 | 9 | 14 | 19 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-helium` | medium | 1.50 | 7.50 | 0.63 | 8.3 min | 2.28M | 34 | 24 | 47 | 31 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-helium` | high | 1.50 | 7.50 | 1.27 | 13.8 min | 4.83M | 47 | 35 | 60 | 46 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-helium` | xhigh | 1.50 | 7.50 | 1.72 | 15.7 min | 6.3M | 50 | 40 | 60 | 51 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-4-hydrogen` | low | 1.50 | 7.50 |  |  |  |  |  |  |  | [GP][gp] |
| `gemini-4-hydrogen` | medium | 1.50 | 7.50 |  |  |  |  |  |  |  | [GP][gp] |
| `gemini-4-hydrogen` | high | 1.50 | 7.50 | 2.25 | 19.0 min | 9.33M | 50 | 38 | 59 | 55 | [GP][gp], [AA-AG][aa-ag] |
| `gemini-4-hydrogen` | xhigh | 1.50 | 7.50 | 4.42 | 32.0 min | 18.5M | 52 | 37 | 60 | 60 | [GP][gp], [AA-AG][aa-ag] |

Haiku's table rate applies through 100,000 input tokens per request. Standard
rates above that threshold are $0.50 input and $2.50 output per million tokens.
For the OpenAI models, when a prompt exceeds 272K input tokens the full
request uses twice the listed input rate and 1.5 times the output rate. See
vendor pages for caching, batch, speed and tool charges. [Anthropic][ap] ·
[Sol 6.1][sol61] · [Sol 6.2][sol62] · [Terra 6.1][terra61] · [Luna][luna]

PA uses Claude and ChatGPT subscriptions for these sessions. Claude Code shares
Claude's subscription usage limits, including the five-hour session window and
weekly limits on Pro. Codex draws on ChatGPT's included usage, affected by the
model, service and workload. Check the client's live usage before a long run.
API prices and benchmark cost cannot tell how much of either plan's window
a session will consume. API-key billing and optional usage credits have their
own terms. [Claude usage][claude-usage] · [Codex pricing][codex-pricing]

## Selection guidance

1. Start with the plan's profile and fixed client requirements. Resolve the
   exact model and effort. Ask PA about a required client whose mapping is
   missing or whose model is unavailable. Keep the session's review tier and
   required evidence when changing the configuration.
2. Weigh the evidence for the work. PA chose Opus 5.5 Medium → GPT-6.1 Sol Max
   because AA shows the same terminal and Q&A scores for that pair. GPT-6.2
   Sol Xhigh scored 58 versus 54 on terminal work and 51 versus 60 on Q&A,
   with lower cost and elapsed time. A terminal-heavy run can justify the
   alternative without changing the default. [AA-CC][aa-cc]
3. For a protection or policy change, account for the cost of a missed refusal.
   PA's judgment favors deeper reasoning and a second vendor for independent
   review when the review policy and available models allow it. For a
   mechanical sweep with tight acceptance checks, PA's judgment allows a
   lighter model. For a long refactor, compare codebase Q&A, repository work,
   usable context and the remaining subscription window.
4. State the original profile, actual client and session kind, model and
   effort, and reason for any deviation in the PR or handoff. A documented
   choice for one session does not add a pair to PA's lookup.

### Evidence for PA's pending lookup decisions

- **Claude 5.6 to Codex.** For Sonnet 5.6 Medium, Sol 6.2 High is a comparison
  to consider: Terminal scores are 57 and 54, Q&A is 51 for both, and
  FrontierCode scores are 43 and 38. For Opus 5.6 Medium, Sol 6.1 Max is closer
  on Q&A (60 versus 57), while Sol 6.2 Xhigh is closer on Terminal
  (58 versus 63, compared with 54 for Sol 6.1 Max). The Sonnet and Opus
  configurations lead the listed Sol configurations on FrontierCode at Medium.
  [AA-CC][aa-cc]
- **Google and Antigravity.** Compare Neon High with Helium High for a
  repository or terminal task. AA reports FrontierCode/Terminal/Q&A scores of
  41/65/60 for Neon and 35/60/46 for Helium, with the task cost and time shown
  above. Carbon High scored 64 on Q&A versus 60 for Neon High and took
  33.6 versus 23.3 minutes per task. PA can choose which trade-offs to test
  against a real session. These are Antigravity CLI results. [AA-AG][aa-ag]
- **System card.** Anthropic reports FrontierCode results at different efforts
  and runs Terminal-Bench 4.1 at Max in Claude Code's bare harness. Those
  measurements help explain the 5.6 release. Keep them separate from the
  AA agent table because the evaluators and run configurations differ.
  [Claude 5.6 system card, sections 8.4 and 8.5][claude-card]

## References

All sources below were read on **2026-12-22** unless otherwise stated.

- Anthropic [models and context][claude-models], [Claude Code selection and
  effort][claude-code], [standard API prices (AP)][ap] and [subscription
  limits][claude-usage].
- OpenAI [Codex model availability][codex-models], [reasoning configuration][codex-config],
  [Codex plan and usage][codex-pricing], and standard API pricing
  and reasoning levels for [Sol 6.1][sol61], [Sol 6.2][sol62], [Terra 6.1][terra61] and [Luna][luna].
- Google [Gemini model and token limits][gemini-models], [Gemini API prices
  (GP)][gp], and [Antigravity model picker, levels and plans][antigravity].
- Artificial Analysis [Claude Code versus Codex (AA-CC)][aa-cc] (also read
  2026-12-21 for PA's original lookup) and [Antigravity CLI versus Codex
  (AA-AG)][aa-ag]. Compare configurations on the same task suite.
- [SWE-bench Verified][swe-verified] and [SWE-bench Pro v2][swe-pro] measure
  repository issue resolution on different task sets. [Terminal-Bench][terminal]
  measures terminal work. [Aider polyglot][aider] tests code editing across
  languages in Aider. [Arena][arena] captures preferences in its own comparisons.
  Use those as additional context and keep their scores tied to their harness
  and version.

[original-plan]: https://github.com/folotp/pa-agent-kit/blob/a8ef4d5d7ea007ccb6243060cad2048f90e568fc/harness/docs/github-access-implementation-plan.md#24-models-and-effort
[claude-card]: https://assets.claude.com/7996e9381a207d0a7254bfc3aa6d8a39cb4f5fa9.pdf
[claude-models]: https://platform.claude.com/docs/en/models/overview
[claude-code]: https://code.claude.com/docs/en/model-config
[ap]: https://platform.claude.com/docs/en/about-claude/pricing#model-pricing
[claude-usage]: https://support.claude.com/en/articles/11647753-how-do-usage-and-length-limits-work
[codex-models]: https://learn.chatgpt.com/docs/models
[codex-config]: https://learn.chatgpt.com/docs/config-file/config-reference
[codex-pricing]: https://learn.chatgpt.com/docs/pricing
[sol61]: https://developers.openai.com/api/docs/models/gpt-6.1-sol
[sol62]: https://developers.openai.com/api/docs/models/gpt-6.2-sol
[luna]: https://developers.openai.com/api/docs/models/gpt-6-luna
[terra61]: https://developers.openai.com/api/docs/models/gpt-6.1-terra
[gemini-models]: https://aistudio.google.com/docs/models
[gp]: https://aistudio.google.com/docs/pricing
[antigravity]: https://antigravity.google/docs/models/?app=antigravity
[aa-cc]: https://artificialanalysis.ai/agents/coding-agents/comparisons/codex-vs-claude-code
[aa-ag]: https://artificialanalysis.ai/agents/coding-agents/comparisons/antigravity-cli-vs-codex
[swe-verified]: https://www.swebench.com/#verified
[swe-pro]: https://labs.scale.com/leaderboard/swe_bench_pro_public_v2?tab=full
[terminal]: https://www.tbench.ai/
[aider]: https://aider.chat/docs/leaderboards/
[arena]: https://arena.ai/leaderboard

## Change log

- 2026-12-22 · Moved PA's lookup and profiles into the core for #361, added
  dated catalogue and cost evidence, and recorded unmapped Claude releases
  and the Google decision in #376.
- 2026-12-21 · PA set the Claude Code to Codex lookup for coding tasks.
