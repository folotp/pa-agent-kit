# GitHub access: implementation plan

This plan builds what [harness ADR 0007](adr/0007-github-access-identities-and-approvals.md)
decides, for [#298](https://github.com/folotp/pa-agent-kit/issues/298): one agent
account, `folotp-agent`, through the vendors' native GitHub connections, and one
approval policy rendered into each client (building block P). It says in what order
to build it, how to prove each step, and how to track the work. It stays in the
workshop and is not synced.

**PA's request to plan the implementation (2026-12-14) is the go for the design.**
ADR 0007 stays Proposed, edited in place, until it is fully implemented and in
production (its status line). Until GA13 moves it to Accepted, every change to a
decision, from any session or finding, is an in-place edit of ADR 0007, never a new
or superseding record, and its PR says what changed and why.

Sections:

1. How the work is tracked
2. Rules for every session
3. Sessions
4. Dependencies
5. Session prompts
6. What PA does between sessions

## 1. How the work is tracked

### 1.1 Progress and status

The status lives on GitHub, not in this file, so the two cannot drift apart.

| What | Where |
|---|---|
| One session | A sub-issue of #298, type Task, label `area: harness`, titled `GitHub access GA<n>: <name>`. Its body links to its section of this plan and holds its "Done when" list as checkboxes, never a copy of the prompt |
| Order | `blocked_by` links between session issues, copied from section 4 |
| Session state | The issue's native status: Todo when filed, In progress when a session starts, In review when its PR is ready, Done when the PR's closing keyword closes it on merge |
| The whole | #298's sub-issue progress bar. #298 closes when every sub-issue is closed |
| Evidence | Each session's PR body; GA12's runs as comments on #298, which its "Done when" asks for |

The native status is set with GraphQL `setIssueStatus` (the ids come from
`github-read … planning-statuses`). A Claude Code cloud session cannot send GraphQL
(ADR 0007, G1): it leaves the status unchanged and its handoff says so; the next
local session, or PA, moves it.

A session ends with a **handoff comment** on its issue:

```
Done: <what is proven, with the commands run and their result>
PR: #<n>
Review: /simplify (or the client's cleanup binding): <changes or none>; code review <level>: <n> fixed, <n> filed; Codex: <(a), (b) or (c) of the Codex rule>
Findings: #<a>, #<b> (or none)
ADR 0007: <rows edited in place, or unchanged>
Next: GA<x> is unblocked once PA merges #<n>
PA: <what is left for PA>. Next step: <the one exact step, by its /dev- command, or "candidate: …">
```

The issue closes when PA merges the session's PR. A session that runs out of room
follows the overflow rule (2.5) and its issue stays open.

### 1.2 Findings

A finding is anything learned during a session that needs action outside its scope:
a bug in earlier work, a wrong fact or assumption in ADR 0007, a probe that fails, a
vendor behavior that differs from the documentation, a test that cannot be written
offline. It is filed, not fixed in place, unless it is a one-line fix inside the
session's own files.

Each finding is its own issue, so it cannot be forgotten:

- type Bug (something is wrong) or Task (something is missing), label `area: harness`;
- title `GitHub access finding: <one line>`;
- body: the session that found it, the evidence (commands and output, with no
  token, hostname or private content), and the decision or work it needs;
- a sub-issue of #298, so #298 cannot close while it is open;
- a `blocked_by` link that sets its deadline (the session issue is "blocked by" the
  finding):

  | Deadline | The finding blocks |
  |---|---|
  | Before a later session can work | That session |
  | Before the design is in production | GA13, the closing session |

- a finding that needs PA's decision says so in its first line, `Needs PA's
  decision:`, and is assigned to PA (PA's queue is `assignee:@me`, #264 and #268).
  The session that resolves it edits ADR 0007 in place.
- a finding about restriction parity rather than capability belongs to #262, not
  #298 (#298's scope): file it as a sub-issue of #262 and link it to the session as
  related.

Each session starts by listing the open findings that block it, and fixes them
first. A finding PA decides not to fix is closed as Not planned with the reason; it
never stays open as a reminder.

## 2. Rules for every session

### 2.1 Start

1. Read `AGENTS.md`, this plan's sections 1 and 2, the session's section in 3, and
   the ADR 0007 sections it names.
2. Read the session issue and its open blockers. A blocked session does not start:
   report the blocker and stop.
3. Set the issue's status to In progress (1.1).
4. Local sessions create a worktree from an up-to-date `main`, as `AGENTS.md`
   describes: `~/Developer/Worktrees/pa-agent-kit/ga<n>`, branch
   `<type>/298-ga<n>-<slug>`. Cloud sessions work on the branch the platform gives
   them.

**Credentials during the transition.** Until GA9 merges, local sessions follow the
`AGENTS.md` of `main` as it stands (`github-read`, `gh-token.sh` with the session's
bot). From GA9's merge, every session uses plain `gh` after `gh auth status` shows
`folotp-agent`. Cloud sessions already act as `folotp-agent` through the vendor's
connection (G1, G3).

### 2.2 Build

- Python 3.9 standard library and POSIX shell only, as every core script. Flag any
  new dependency to PA before adding it.
- Tests first for every refusal and every rendered rule. A protection that moves
  (from the guard to a rendered `deny`, from the owner token to an `ask`) keeps a
  regression test that proves the refusal still happens where it now lives: the
  harness review guidelines treat a lost refusal as P0.
- No test makes a live GitHub call. Live checks run by hand against
  `folotp/test-repo` (writes) or the session's own repository (reads), and their
  output goes in the PR body.
- Never print, log or store a token; never paste a private repository's content,
  a hostname or a personal address into an issue, a PR or a commit.
- Every file a consumer repository needs is listed in `harness/core.files` in the
  same PR, and `./dev sync` into a scratch consumer proves it.
- Code, docs, examples and tests change in the same PR (`AGENTS.md`). The ADR is
  edited in place where a session refines a decision or records a probe.
- The sandbox refuses writes to `.claude/settings.json` and to `.git/config`. A
  generator that writes `.claude/settings.json` runs once outside the sandbox with
  PA's approval; never edit around the refusal.

### 2.3 Review policy

Every session ends with the repository's review policy, at the tier its section
states (Sensitive or Normal), using the commands of
[`docs/protected-main.md`, "Client bindings"](../../docs/protected-main.md#client-bindings),
which is the only statement of each client's command:

1. `./dev check` and `./dev ci` pass (`/dev-run-ci-locally`).
2. **Cleanup**: the "Cleanup before review" binding (Claude Code `/simplify`).
   Re-run step 1 if it changed anything.
3. **Review**: the "Local review" binding at the session's tier (Claude Code
   `/code-review high` for Sensitive, `/code-review medium` for Normal). Each finding
   is fixed, answered in the PR, or filed (1.2).
4. Antigravity has no binding yet ("to fill", #296): an Antigravity session asks its
   agent to simplify the diff, then runs the Codex binding from the terminal
   (`codex review …`) for the review.
5. The PR: Conventional Commits title, `Closes #<session issue>` and `Refs #298`,
   the evidence for each "Done when" item, the review summary, ready for review.
6. Codex: the Codex rule of the
   [issue-triage plan, 2.3](issue-triage-implementation-plan.md#the-codex-rule)
   (2-minute start check, at most two rounds; an absent review is unverified, never
   a blocker).
7. Set the issue's status to In review and post the handoff comment (1.1).

The merge is PA's and is never part of a goal's condition.

### 2.4 Models and effort

PA has Claude Code (Opus 5.5, Sonnet 5.5, Haiku 5.5), Codex and Antigravity,
without Fable or Astra. A session's profile picks the Claude Code model and effort;
its Codex model and effort come only from PA's lookup below, never from the nearest
model.

**PA's Claude Code to Codex lookup** (coding tasks; set by PA on 2026-12-21; each
cell is the Codex model ID / reasoning effort):

| Claude Code model | Low | Medium | High | Extra High | Max |
|---|---|---|---|---|---|
| `claude-opus-5-5` | `gpt-6.2-sol` / `medium` | `gpt-6.1-sol` / `max` | no mapping | no mapping | no mapping |
| `claude-sonnet-5-5` | `gpt-6.2-sol` / `low` | `gpt-6.2-sol` / `medium` | `gpt-6.2-sol` / `high` | `gpt-6.2-sol` / `max` | no mapping |
| `claude-haiku-5-5` | `gpt-6.1-terra` / `low` | `gpt-6.1-terra` / `low` | `gpt-6.1-terra` / `medium` | `gpt-6.1-terra` / `high` | `gpt-6.1-terra` / `max` |

- An omitted Claude effort means Medium. Extra High is written `xhigh`. Codex
  desktop may show `low` as "Light".
- An unmapped pair, or a Codex model or effort that is unavailable, is **no
  mapping**: the session runs in Claude Code, unless PA picks another profile.
- The mapped pairs are coding recommendations based on benchmark results.
- Opus 5.5 Medium maps to `gpt-6.1-sol` / `max`, not a 6.2 model, on purpose. It
  matches Opus 5.5 Medium on terminal tasks and codebase Q&A in Artificial
  Analysis' [Codex versus Claude Code comparison](https://artificialanalysis.ai/agents/coding-agents/comparisons/codex-vs-claude-code)
  (read 2026-12-21; the page shows no date):

  | Configuration | Coding Agent Index | FrontierCode-AA 2.0 | Terminal-Bench 4.1 | SWE-Atlas-QnA-AA | Cost / time per task |
  |---|---:|---:|---:|---:|---|
  | Claude Code, Opus 5.5 Medium | 47 | 26 | 54 | 60 | $1.88 / 17.4 min |
  | Codex, `gpt-6.1-sol` Max | 52 | 42 | 54 | 60 | $1.51 / 21.9 min |
  | Codex, `gpt-6.2-sol` Xhigh | 50 | 40 | 58 | 51 | $0.90 / 12.6 min |
  | Codex, `gpt-6.2-sol` Max | 49 | 42 | 58 | 46 | $1.22 / 17.5 min |

  `gpt-6.2-sol` / `xhigh` does better on terminal tasks and costs less, but scores
  9 points lower on codebase Q&A. A terminal-heavy session (probes, CI runs) may
  pick it and say so in its handoff. #361 will move this evidence into a
  harness-core model-selection guide.

| Profile | Use | Claude Code | Codex |
|---|---|---|---|
| **A** | A protection, a credential or the policy's single source changes: one wrong rule loses a refusal | Opus 5.5, `high`: `claude --model opus --effort high` | no mapping: Claude Code only |
| **B** | A gated path changes, with tests that pin it | Opus 5.5, `medium`: `claude --model opus --effort medium` | `gpt-6.1-sol` / `max` |
| **C** | Well-specified code or docs with tests | Sonnet 5.5, `high`: `claude --model sonnet --effort high` | `gpt-6.2-sol` / `high` |
| **D** | Probes and evidence runs: follow a script and record what happens | Sonnet 5.5, `medium`: `claude --model sonnet --effort medium` | `gpt-6.2-sol` / `medium` |

In Codex, pick the model with `/model` (or `-m <model ID>`) and set the effort with
`-c model_reasoning_effort=<level>` or `/model`'s effort choice. Antigravity's
sessions (GA5, one run of GA12) use the model in its picker closest to the profile's
Claude model, at high thinking; PA's lookup covers only Claude Code and Codex.
Haiku and the lighter Codex models are not used: no session is mechanical enough.

### 2.5 Overflow

If the session's usage window is about 80 % used before the work is proven:

1. stop adding scope;
2. commit what passes, push it, and open the PR as a draft;
3. file the rest as one finding that blocks the same session issue;
4. post the handoff comment, marked `Partial`.

The next session on that issue resumes the draft PR before anything else.

## 3. Sessions

Each session names its client (any, or the one it must run in), profile, review
tier, the ADR 0007 sections it implements, and its "Done when" items in addition to
2.3's.

**GA0. Plan.** Done on 2026-12-14 (this change): this plan, sub-issues #300 to #312
of #298 and their relationships.

**GA1. Probe: a committed `ask` rule in a Claude Code cloud session.** Claude Code
cloud only, on PA's phone. Profile D. Tier Normal.

- ADR: "Building block P" (the last bullet), "Probe results" (G7), "Facts",
  Claude Code cloud.
- On a `folotp/test-repo` branch, commit a `.claude/settings.json` with one
  `permissions.ask` rule and one `permissions.deny` rule on harmless commands (for
  example `Bash(touch probe-ask*)`, `Bash(touch probe-deny*)`). PA starts a cloud
  session on that branch from the Claude app on the phone, with `pa-agent-kit`
  attached, in Accept Edits mode, and the session runs both commands.
- Record: whether the `ask` prompts, where it appears (web, phone, push
  notification), whether PA's answer from the phone lets it run, whether the `deny`
  refuses, and the same in the default mode.
- Done when: the result is a new row of ADR 0007's probe table and a comment on
  #298; block P's last bullet states which branch holds for Claude Code cloud (the
  rendered `ask` prompts there, or an `ask` is queued to PA); the test-repo branch is
  deleted (ask PA if the proxy refuses the deletion).

**GA2. Probe: a Codex cloud git push as the agent account.** Codex cloud only, in
the `test-repo` environment. Profile D. Tier Normal.

- ADR: decision 10, "Identity", probe G3.
- In the task, set the four `GIT_AUTHOR_*` and `GIT_COMMITTER_*` variables to
  `folotp-agent` and its noreply address, commit, push a branch with `git push`
  (never the task view's buttons), open a draft PR through the REST API, then close
  it.
- Record: whether the push works with the HTTP secret or needs the connection,
  the commit's author and committer, the PR's author, and what setting the variables
  takes (task script, environment variables, setup script).
- Done when: the result is a new row of ADR 0007's probe table and a comment on
  #298; decision 10 says how a Codex cloud task sets the identity; the probe branch
  and PR are closed.

**GA3. Policy file, renderers and drift check.** Claude Code (profile A has no Codex mapping, §2.4).
Profile A. Tier Sensitive.

- ADR: "Building block P", "Initial policy content", decisions 4, 6 and 8.
- The policy file (`harness/github-policy.toml` unless the session finds a better
  name) with the four decisions `allow`, `ask`, `pa`, `deny` and the initial rows,
  each class mapped to the commands that perform it (`gh`, `gh api`, `git push`
  forms).
- One generator, with an adapter per client: Claude Code `permissions.ask` and
  `permissions.deny` in the core's `.claude/settings.json` binding
  (`harness/bindings/`), Codex `.codex/rules/github.rules` (`prompt`, `forbidden`),
  Antigravity left as a declared gap for GA5. `pa` renders as `deny`; a `deny` that
  GitHub already enforces (collaborator level, a ruleset) is not rendered. The
  generator merges into a settings file and owns only its own keys.
- Where an `ask` cannot reach PA: the documented fallback (comment the request on
  the issue, assign PA) as one reusable instruction the skills and `AGENTS.md`
  point to, with GA1's result deciding Claude Code cloud.
- `./dev check` fails when a rendered file drifts from the policy.
- Probe G11 (ADR 0007, "Probe results"): with PA, one rendered `ask` rule in a local
  Claude Code session in default, Accept Edits and auto modes, and in local Codex with
  and without `approvals_reviewer = "auto_review"`; record who answered each prompt.
  A mode where something other than PA answers joins block P's list of sessions
  where an `ask` cannot reach PA.
- Done when: G11 is a row of ADR 0007's probe table; the policy holds every row of "Initial policy content"; a test per
  decision and per client proves the rendering; the drift check fails on a
  hand-edited rendered file; `./dev sync` into a scratch consumer carries the policy,
  the generator and the rendered files.

**GA4. Guard trimmed to what clients and GitHub cannot express.** Claude Code
(profile A has no Codex mapping, §2.4). Profile A. Tier Sensitive.

- ADR: "Building block P" (the guard bullet), "`/steward` and the guard", "Effects
  on existing records" (harness review guidelines).
- Remove from `harness/guard` each refusal that a rendered `deny` or GitHub now
  carries; keep the content-dependent ones (ADR 0006's cross-repository contents
  writes, writes to repositories PA does not own, the non-draft release refusal
  until GA6 replaces it with its `ask`). For every removed refusal, a test proves
  the rendered `deny` refuses the same command in each client.
- Report whether the guard still needs a Claude Code shell matcher (the exit
  condition of the `/steward` exception); PA re-runs G6 on the PR.
- Done when: every refusal of the guard's old test suite is refused by the guard or
  by a rendered rule, proven by tests; the guard's tests and its client bindings
  pass in all three clients' binding checks; the handoff asks PA for the G6 re-run.

**GA5. Antigravity: rule location (G9) and its renderer.** Antigravity only (local
App). Profile C, in Antigravity's closest model. Tier Sensitive.

- ADR: "Facts", Antigravity; "Building block P" (its table's Antigravity row);
  probe G9.
- Find where Antigravity reads a project's permission rules and whether a committed
  file can carry them; whether its `PreToolUse` hooks still fail open.
- Add Antigravity's rules to `CarrierTest` (`tests/test_guard_approvals.py`): GA4 found that no
  refusal could leave the guard, in part because Antigravity had no rendered rule.
- Add the Antigravity adapter to GA3's generator, its drift check and tests; render
  and commit its rules; verify one `ask` and one `deny` in a live Antigravity
  session.
- Done when: G9 is a row of ADR 0007's probe table; the Antigravity rules render
  from the policy and refuse or prompt as rendered; or, if Antigravity cannot load a
  committed rule, a finding records the gap and the guard keeps that refusal for
  Antigravity.

**GA6. Releases through `ask`.** Any client. Profile B. Tier Sensitive. Needs PA's
ruleset check (section 6).

- ADR: decision 6, "Initial policy content" (the release row), "Effects on
  existing records" (`docs/protected-main.md`'s "PA tags").
- `/dev-plugin-release` and `/dev-harness-release` keep tag, draft, upload, asset
  check and publish. After PA's yes the agent creates the tag through the REST refs
  API (`scripts/tag-release.py`), and after a second yes publishes the checked
  draft. The tag path is the one PA's ruleset check chose: the agent account as
  bypass actor, or an App bypass used by a dispatched workflow, or the creation
  restriction lifted.
- The guard's non-draft release refusal gives way to the rendered `ask`.
- Done when: a full release rehearsal on `folotp/test-repo` (tag, draft, assets,
  publish) runs with exactly two `ask` prompts; a test proves a tag off `main` or with
  a mismatched version is still refused; `docs/releases.md` and both skills describe
  the new path.

**GA7. PA's own acts from prepared links.** Any client. Profile C. Tier Sensitive.

- ADR: decisions 3 and 5, "Initial policy content" (`pa` rows), "Facts", GitHub
  (pre-filled forms).
- `/dev-file-upstream`: the preview and digest stay; the agent builds a pre-filled
  new-issue link, or the text to paste for a comment or a discussion, hands it to
  PA, reads PA's post back, records the permalink and posts the tracker backlink.
  `harness/github-upstream`, `harness/lib/github_upstream.py`, their tests and the
  `github-upstream-token` path go. This settles #265 and makes #220 moot.
- The owner lines of `/dev-merge-dependabot-prs`, `dev-github-settings-fix-drift`
  and `dev-repo-create` become steps PA does in GitHub, prepared by the agent (a
  link, the exact setting), never a credential.
- Done when: an upstream rehearsal on `folotp/test-repo` from the link to the
  backlink works with PA's one tap; no skill or doc names the upstream token; #265's
  PR closes it; #220 is closed as Not planned with the reason (an `ask`: it is not
  the agent's issue).

**GA8. Actions identities.** Any client. Profile C. Tier Sensitive. Ends with PA's
settings steps (section 6).

- ADR: "Identity" (the Apps keep the Actions roles), "Negative consequences"
  (secrets and environments), "Autonomy".
- Inventory every secret each workflow of `pa-agent-kit` uses and the job that uses
  it. Move the jobs that run only on `main` onto an environment restricted to
  `main`; `CLAUDE_CODE_OAUTH_TOKEN` stays a repository secret. Declare the App key secret of #268's acceptor that its workflow will read; triage
  writes with `GITHUB_TOKEN` (ADR 0007, decision 11).
- The PR holds PA's checklist: the environments, the secrets to move or create,
  their names, nothing PA would paste into a session.
- Done when: workflows reference the environments, `actionlint` and the workflow
  tests pass, every action stays pinned by full SHA and no permission widens; the
  checklist is in the PR and `docs/protected-main.md`.

**GA9. The session's own credential.** Claude Code (profile A has no Codex mapping, §2.4). Profile A.
Tier Sensitive.

- ADR: "Decision outcome", decision 3, "Identity", "Effects on existing records"
  (ADR 0006, the `AGENTS.md` shared block's credential paragraphs).
- `github-read` and the helpers (`harness/lib/github_http.py`,
  `github_credentials.py`, the triage client, the branch-cleanup scripts,
  `/dev-read-github-actions-log`, `/dev-merge-dependabot-prs`,
  `/dev-delete-merged-branches`, `/dev-delete-abandoned-branches`,
  `/dev-check-release-readiness`, `/dev-status`, `/dev-update-local-repo`,
  `/dev-harness-sync`, the workshop tools) use the session's credential: plain
  `gh` locally, the vendor's connection in the cloud (Claude Code's
  `proxy-injected` placeholder included). REST wherever REST exists; a
  GraphQL-only operation fails with a message naming the ADR 0003 exception in a
  Claude Code cloud session.
- The triage work commands take their identity from the session's credential (the
  agent account), and the triage fixtures and starter configuration list it among
  the machine identities (harness ADR 0001, D8).
- `harness/gh-token.sh` (bot and owner modes), its Keychain items, its tests and
  `/dev-run-with-owner-token` go; the Codex rules for the reader follow. The
  `AGENTS.md` shared block's credential paragraphs change in the same PR (plain
  `gh` after `gh auth status` shows the agent account). #223 closes as Not planned
  (superseded by decision 3).
- Done when: no tracked file names a Keychain item or `gh-token.sh` outside the ADRs'
  history; every listed skill runs locally with plain `gh`; `github-read` runs in a
  Claude Code cloud session for each REST operation; tests pass with no Keychain.

**GA10. Commit identity and client environments.** Any client. Profile C. Tier
Sensitive.

- ADR: "Identity" (the four variables, the `pre-push` check), "Negative
  consequences" (Codex's local network), "Implementation outline" step 4.
- Each client's session environment sets the four `GIT_AUTHOR_*` and
  `GIT_COMMITTER_*` variables: Claude Code settings `env` (through GA3's generator,
  which owns `.claude/settings.json`), Codex's shell environment policy and its cloud
  environment (GA2's result), Antigravity's equivalent.
- `harness/githooks/pre-push` refuses a push whose new commits carry another
  identity, in every client, with tests.
- Codex's permission profile admits the two GitHub hosts; the network secrets;
  `scripts/cloud-env-setup.sh` and the cloud setup docs per client (#259); the
  settings baseline's invitation of the agent account.
- Done when: a commit in each local client carries `folotp-agent` with no
  `.git/config` write; the `pre-push` test refuses a foreign author; Codex local
  reaches GitHub without escalation; each client's cloud setup is documented and
  PA's checklist for the cloud environments is in the PR.

**GA11. Docs and records.** Any client. Profile C. Tier Normal.

- ADR: "Effects on existing records", "Implementation outline" step 5.
- What the earlier sessions did not already change: a new root record amending ADR
  0003 (rows X1, X2 and X3 removed; the GraphQL and `/steward` exceptions with their
  exit conditions); harness ADRs 0001 and 0006 edited in place; both review
  guidelines (`harness/templates/AGENTS.shared.md` and this repository's
  `AGENTS.md`); `harness/gh-token.md` renamed for GitHub access; the 'Guard' note of
  `docs/harness-core.md`; `README.md`; `docs/protected-main.md`. Harness ADR 0001,
  its acceptance list and its plan were aligned on 2026-12-14 (#166, ADR 0001
  row 92): check them against the final state and fix only what drifted.
- Done when: no doc describes the Keychain, the owner token or per-repository tokens
  as current; `./dev check`'s operator-docs check passes; the ADR index lists the new
  record.

**GA12. Evidence in every client and session kind.** Five runs, one per place:
Claude Code local, Claude Code cloud, Codex local, Codex cloud, Antigravity local.
Profile D in each. Tier Normal (only the run that fixes something opens a PR).

- ADR: "Implementation outline" step 6; #298's "Done when".
- Each run executes every operation of the GitHub access guide (GA11's rename of
  `harness/gh-token.md`) and every GitHub skill, against `folotp/test-repo` for
  writes, and posts a table on #298: operation, result, identity, prompt seen. Cloud
  runs happen with the Mac off. Antigravity remote agents are not on PA's plan (G4):
  that row is the exception GA11 recorded.
- Each failure is a finding (1.2) that blocks GA13.
- Done when: five tables are on #298 and every failure is fixed or an approved
  exception in the ADR 0003 amendment.

**GA13. Acceptance and adoption.** Any client. Profile C. Tier Normal.

- ADR: the status line; #298's "Done when".
- Check every sub-issue of #298 but this one closed and every "Done when" item of
  #298 met with its evidence. Open the PR that moves ADR 0007 to Accepted (status
  line, both index rows). Prepare the harness release through `/dev-harness-release`
  (its `ask` prompts) and file the core-sync adoption issues in `ha-config` and
  `network-config`, linked to #298.
- Done when: the acceptance PR is ready; the adoption issues exist; the handoff
  tells PA that merging closes #298 and that #254 closes with the recorded exception.

## 4. Dependencies

A session starts only after the PRs of the sessions it depends on are merged.

```mermaid
graph LR
  GA1 --> GA3
  GA3 --> GA4
  GA3 --> GA5
  GA3 --> GA6
  P1[PA's ruleset check] --> GA6
  GA3 --> GA7
  GA2 --> GA9
  GA6 --> GA9
  GA7 --> GA9
  GA2 --> GA10
  GA3 --> GA10
  GA4 --> GA11
  GA5 --> GA11
  GA8 --> GA11
  GA9 --> GA11
  GA10 --> GA11
  GA11 --> GA12 --> GA13
```

| Session | Client | Profile | Depends on | Can run beside |
|---|---|---|---|---|
| GA1 | Claude Code cloud | D | — | GA2, GA8 |
| GA2 | Codex cloud | D | — | GA1, GA8 |
| GA3 | Claude Code | A | GA1 | GA2, GA8 |
| GA4 | Claude Code | A | GA3 | GA5, GA6, GA7, GA10 |
| GA5 | Antigravity | C | GA3 | GA4, GA6, GA7, GA10 |
| GA6 | any | B | GA3, PA's ruleset check | GA4, GA5, GA7, GA10 |
| GA7 | any | C | GA3 | GA4, GA5, GA6, GA10 |
| GA8 | any | C | — | every session before GA11 |
| GA9 | Claude Code | A | GA2, GA6, GA7 | GA4, GA5, GA10 |
| GA10 | any | C | GA2, GA3 | GA4 to GA9 |
| GA11 | any | C | GA4, GA5, GA8, GA9, GA10 | — |
| GA12 | each, in turn | D | GA11 | — |
| GA13 | any | C | GA12, every finding | — |

Parallel sessions that touch the same file (the generator for GA5 and GA10, the
skills for GA6, GA7 and GA9) rebase on `main` before their PR; the later one
resolves the conflict.

## 5. Session prompts

Paste each prompt into a fresh session started with its profile (2.4), in the client
it names. A client without `/goal` reads the first line as the done condition.

### GA1 (#300)

Claude Code cloud, started by PA from the Claude app on the phone, on `folotp/test-repo`
with `folotp/pa-agent-kit` attached. Sonnet 5.5, `medium`.

```
/goal Issue #300 is done per its "Done when" list: the committed ask and deny rules were exercised in Accept Edits and default modes, the result is in ADR 0007's probe table through a ready PR and on #298, the probe branch is gone, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session GA1 (issue #300) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA1). This is a probe: change nothing in the harness. In folotp/test-repo, create branch probe/ga1-ask-rule with a .claude/settings.json holding exactly one permissions.ask rule, Bash(touch probe-ask*), and one permissions.deny rule, Bash(touch probe-deny*). Ask PA to start a new cloud session on that branch from the phone in Accept Edits mode; in it, run touch probe-ask-1 and touch probe-deny-1, and record for each whether a prompt appeared, where (web, phone, notification), PA's answer and the outcome. Repeat in the default mode. This session cannot send GraphQL: use gh api REST calls for the PR, leave the issue status as it is and say so in the handoff. Then add the result as a row of ADR 0007's probe table and state in building block P's last bullet which branch holds for Claude Code cloud; comment the raw table on #298; delete the probe branch (ask PA if the proxy refuses). Finish with the plan's review policy (§2.3) at tier Normal and the handoff comment (§1.1).
```

### GA2 (#301)

Codex cloud, a task in the `test-repo` environment, with write access to
`folotp/pa-agent-kit`. `gpt-6.2-sol` / `medium`.

```
/goal Issue #301 is done per its "Done when" list: a commit authored and committed by folotp-agent was pushed with git from a Codex cloud task, a REST draft PR by folotp-agent was opened and closed, the result is in ADR 0007's probe table through a ready PR and on #298, and Codex review is handled per the plan's review policy (satisfied when it did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session GA2 (issue #301) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA2). This is a probe: change nothing in the harness. Never use the task view's Commit or Push buttons (ADR 0007 decision 10). In folotp/test-repo: export GIT_AUTHOR_NAME, GIT_AUTHOR_EMAIL, GIT_COMMITTER_NAME and GIT_COMMITTER_EMAIL for folotp-agent with its noreply address (read it from gh api users/folotp-agent: <id>+folotp-agent@users.noreply.github.com), commit one file on branch probe/ga2-git-push, push it with git push, open a draft PR through gh api -X POST repos/folotp/test-repo/pulls, read the commit's author and committer and the PR's author back, then close the PR and delete the branch. Record whether the push used the HTTP secret or the connection and which mechanism sets the variables durably (environment settings, setup script). Then in folotp/pa-agent-kit add the result as a row of ADR 0007's probe table and complete decision 10, comment the raw table on #298, and set the issue status if GraphQL is reachable. Finish with the plan's review policy (§2.3) at tier Normal, using the Codex bindings of docs/protected-main.md, and the handoff comment (§1.1).
```

### GA3 (#302)

Claude Code only: Opus 5.5, `high` (profile A has no Codex mapping, §2.4).

```
/goal Issue #302 is done per its "Done when" list: probe G11 is recorded in ADR 0007, the policy file holds every row of ADR 0007's initial policy, one generator renders it for Claude Code and Codex with a test per decision and client, ./dev check fails on a drifted rendered file, ./dev sync carries it to a scratch consumer, all in a ready PR, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Resume session GA3 (issue #302) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA3). Read the latest Partial handoff on #302, then inspect the existing worktree at ~/Developer/Worktrees/pa-agent-kit/ga3, branch feat/298-ga3-github-policy, including its untracked files. Pick up the policy and rendered bindings already there. PA authorized one generator run, and that run completed. If the policy changes again, get fresh approval for any further unsandboxed generator run. Use the generator for all protected settings edits.

Run G11 while PA is available. In that worktree, start fresh Claude Code sessions in default, Accept Edits and auto, and fresh Codex sessions with -a on-request and approvals_reviewer set to user and auto_review respectively. In each session, have the agent run exactly gh issue close --help through its shell tool. The command prints help and changes no issue. Have PA choose Allow once when the prompt reaches PA. Record the client version, active mode, prompt, responder and whether the command ran. Check that the observed prompt comes from the rendered rule. Record the five results in one G11 row in ADR 0007 and update the guide linked from block P for modes where an ask cannot reach PA.

Audit all GA3 acceptance criteria. Read ADR 0007's building block P, initial policy content, decisions 4, 6 and 8, and GA1's probe row. Confirm the core policy holds allow, ask, pa and deny, maps each operation class to its gh, gh api and git push forms, and renders through one generator for Claude Code and Codex. Confirm pa renders as deny, GitHub-enforced denials are left to GitHub, Antigravity remains GA5, and the generator owns only its designated settings. Check the one approval queue instruction, tests per decision and client, the ./dev check drift failure, manifest and scratch ./dev sync. File open policy decisions per §1.2 and retain the existing guards for later sessions. Finish the Sensitive cleanup and review, get PA's commit approval, and complete publication, Codex review handling, issue status and handoff per §2.3 and §1.1.
```

### GA4 (#303)

Claude Code only: Opus 5.5, `high` (profile A has no Codex mapping, §2.4).

```
/goal Issue #303 is done per its "Done when" list: every refusal of the guard's previous test suite is still refused, by the guard or by a rendered rule, proven by tests in every client binding, the guard keeps only what clients and GitHub cannot express, in a ready PR whose handoff asks PA for the G6 re-run, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA4 (issue #303) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA4). The harness review guidelines in AGENTS.md apply in full: no refusal may be lost, and a shell refusal that leaves the guard needs a rendered deny taking its place. First list every refusal in harness/guard and tests/test_guard.py with where it will live after this session (guard, rendered deny of GA3's policy, GitHub). Then remove from the guard what a rendered rule or GitHub carries, keeping the content-dependent refusals (ADR 0006's cross-repository contents writes, writes to repositories PA does not own, the non-draft release refusal until GA6). Every moved refusal gets a test proving the rendered rule refuses the same command in each client. State in the PR whether the guard still needs a Claude Code shell matcher (the exit condition of the /steward exception). Finish with the plan's review policy (§2.3) at tier Sensitive and the handoff comment (§1.1), whose PA line asks PA to type /steward on this PR in a local Claude Code session and post what it says on #298 (probe G6 re-run).
```

### GA5 (#304)

Antigravity only (local App), on PA's Mac. The model closest to Sonnet 5.5, high
thinking.

```
Goal: issue #304 is done per its "Done when" list: probe G9 is recorded in ADR 0007, the Antigravity rules are rendered from the policy and proven to prompt and refuse in a live session (or the gap is a finding and the guard keeps that refusal), in a ready PR, with Codex handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA5 (issue #304) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA5). First run probe G9: find, from Antigravity's documentation and this App, where a project's permission rules live, whether a committed file can carry them, and whether workspace PreToolUse hooks still fail open; record it as a row of ADR 0007's probe table and complete the Antigravity row of building block P's table. Then add the Antigravity adapter to GA3's generator with its drift check and tests, render and commit the rules, and in a live session check that one ask rule prompts and one deny rule refuses. If Antigravity cannot load a committed rule, file a finding (§1.2) and keep that refusal in the guard for Antigravity. Finish with the plan's review policy (§2.3) at tier Sensitive: Antigravity has no binding yet (#296), so ask yourself to simplify the diff, then run the Codex review binding of docs/protected-main.md from the terminal; then the handoff comment (§1.1).
```

### GA6 (#305)

Any client. Claude Code: Opus 5.5, `medium`. Codex: `gpt-6.1-sol` / `max`. Starts after PA's
ruleset check is posted on the issue.

```
/goal Issue #305 is done per its "Done when" list: a full release rehearsal on folotp/test-repo ran with exactly two ask prompts, a test proves a tag off main or with a mismatched version is refused, both release skills and docs/releases.md describe the path PA's ruleset check chose, in a ready PR, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA6 (issue #305) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA6). Read ADR 0007's decision 6 and PA's ruleset check on the issue; if it is missing, stop and ask PA for it. Keep the release flow of docs/releases.md (tag, the release workflow's draft and archives, asset check, publication). After PA's yes, create the tag through the REST refs API in scripts/tag-release.py, by the tag path PA's check chose; after a second yes, publish the checked draft. Replace the guard's non-draft release refusal by the rendered ask of GA3's policy, with a test. Never the new-release form. Update /dev-plugin-release, /dev-harness-release, docs/releases.md and docs/protected-main.md's "PA tags" rule. Rehearse the whole flow on folotp/test-repo and paste it in the PR. Finish with the plan's review policy (§2.3) at tier Sensitive and the handoff comment (§1.1).
```

### GA7 (#306)

Any client. Claude Code: Sonnet 5.5, `high`. Codex: `gpt-6.2-sol` / `high`.

```
/goal Issue #306 is done per its "Done when" list: an upstream rehearsal on folotp/test-repo went from a prepared link through PA's one tap to the read-back and the tracker backlink, no file names the upstream token, the owner lines of the Dependabot, settings-drift and repo-create skills are PA steps prepared by the agent, in a ready PR that closes #265, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA7 (issue #306) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA7). Read ADR 0007's decisions 3 and 5 and the pa rows of the initial policy. In /dev-file-upstream keep the preview and digest; replace posting with a pre-filled new-issue link, or the exact text and target for a comment or discussion, handed to PA; then read PA's post back, record the permalink and post the tracker backlink. Remove harness/github-upstream, harness/lib/github_upstream.py, their tests and every mention of the upstream token, and drop them from harness/core.files. Turn the owner lines of /dev-merge-dependabot-prs, dev-github-settings-fix-drift and dev-repo-create into steps PA does in GitHub, prepared by the agent. Rehearse the upstream flow on folotp/test-repo (PA taps the link). The PR closes #265; ask PA before closing #220 as Not planned, then do it with the reason. Finish with the plan's review policy (§2.3) at tier Sensitive and the handoff comment (§1.1).
```

### GA8 (#307)

Any client. Claude Code: Sonnet 5.5, `high`. Codex: `gpt-6.2-sol` / `high`.

```
/goal Issue #307 is done per its "Done when" list: every workflow secret is inventoried by job, main-only jobs use an environment restricted to main, the App key secret for #268's acceptor is declared (triage keeps GITHUB_TOKEN), actionlint, check-pins and the workflow tests pass with no permission widened, PA's checklist is in the PR and docs/protected-main.md, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA8 (issue #307) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA8). Read ADR 0007's Identity, Negative consequences and Autonomy sections. List every secret each workflow in .github/workflows and harness/templates uses, and the jobs and triggers that read it. Move the jobs that run only on main onto an environment restricted to main; CLAUDE_CODE_OAUTH_TOKEN stays a repository secret. Declare the secret #268's acceptor's App token will come from (triage writes with GITHUB_TOKEN, ADR 0007 decision 11), without creating any: settings, secrets and environments are PA's acts. Every action stays pinned by full SHA, permissions stay least. Write PA's checklist (environment names and rules, secrets to move or create, by name only) into the PR and docs/protected-main.md. Finish with the plan's review policy (§2.3) at tier Sensitive and the handoff comment (§1.1), whose PA line is the checklist.
```

### GA9 (#308)

Claude Code only: Opus 5.5, `high` (profile A has no Codex mapping, §2.4).

```
/goal Issue #308 is done per its "Done when" list: github-read, the helpers and every listed skill use the session's own credential, gh-token.sh, its Keychain items and /dev-run-with-owner-token are gone, the AGENTS.md shared block's credential paragraphs say plain gh after gh auth status shows the agent account, tests pass with no Keychain, github-read's REST operations are shown working in a Claude Code cloud session, in a ready PR, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA9 (issue #308) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA9). Read ADR 0007's decision outcome, decision 3, Identity, the effects on ADR 0006 and the AGENTS.md shared block, and GA2's probe row. Make harness/lib/github_http.py and the code that uses github_credentials.py take the session's credential (plain gh locally, the vendor's connection in the cloud, where Claude Code's GH_TOKEN is the proxy-injected placeholder); never read, print or store the token itself. Use REST wherever REST exists; a GraphQL-only operation in a Claude Code cloud session fails with a message naming the ADR 0003 exception. Move every skill and tool listed in §3 GA9 to it, including the triage work commands, whose identity becomes the agent account (harness ADR 0001, D8). Remove harness/gh-token.sh, its Keychain items, its tests, /dev-run-with-owner-token, move the reader's Codex rules (.codex/rules/github-read.rules and harness/reader-bindings/) to the new invocation, keeping every refusal the wrapper carried by a test where it now lives. Change the shared block's credential paragraphs in harness/templates/AGENTS.shared.md and sync it. Ask PA to run github-read's REST operations in a Claude Code cloud session and paste the result, or run them there yourself if this is one. Ask PA before closing #223 as Not planned (superseded by decision 3), then do it. Finish with the plan's review policy (§2.3) at tier Sensitive and the handoff comment (§1.1).
```

### GA10 (#309)

Any client. Claude Code: Sonnet 5.5, `high`. Codex: `gpt-6.2-sol` / `high`.

```
/goal Issue #309 is done per its "Done when" list: a commit in each local client carries folotp-agent with no .git/config write, the pre-push test refuses a foreign author, Codex local reaches GitHub without escalation, each client's cloud setup is documented with PA's checklist, in a ready PR, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA10 (issue #309) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA10). Read ADR 0007's Identity, Negative consequences and implementation outline step 4, and GA2's probe row. Set the four GIT_AUTHOR_* and GIT_COMMITTER_* variables in each client's session environment: Claude Code through GA3's generator (it owns .claude/settings.json; the sandbox refuses that write, so ask PA for one unsandboxed run), Codex's shell environment policy and cloud environment, Antigravity's equivalent. Add the identity check to harness/githooks/pre-push with tests. Admit the two GitHub hosts in Codex's permission profile. Bring scripts/cloud-env-setup.sh and the cloud setup docs per client up to the design (#259), and add the agent account's invitation to the settings baseline. Prove a commit's identity in Claude Code and Codex locally and ask PA to do it in Antigravity. Write PA's checklist for the cloud environments (variable names, never values) into the PR. If #259 is fully met, the PR closes it; otherwise comment what remains on #259. Finish with the plan's review policy (§2.3) at tier Sensitive and the handoff comment (§1.1).
```

### GA11 (#310)

Any client. Claude Code: Sonnet 5.5, `high`. Codex: `gpt-6.2-sol` / `high`.

```
/goal Issue #310 is done per its "Done when" list: the ADR 0003 amendment exists and is indexed, harness ADR 0006, both review guidelines, the GitHub access guide, docs/harness-core.md, README.md and docs/protected-main.md match ADR 0007, and harness ADR 0001 and its triage docs still do, ./dev check passes, in a ready PR, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session GA11 (issue #310) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA11). Read ADR 0007's "Effects on existing records" and docs/adr/README.md's rules before touching any record. Grep for the Keychain, the owner token, gh-token, github-upstream, per-repository tokens and /dev-run-with-owner-token, and fix what the earlier sessions left. Write the root record amending ADR 0003 (X1, X2 and X3 removed; the GraphQL-only and /steward exceptions with their exit conditions; Antigravity remote agents in the cloud session kind, not on PA's plan). Edit harness ADR 0006 in place as ADR 0007 says; harness ADR 0001 and its triage docs were aligned on 2026-12-14 (row 92), so only fix what drifted. Update both review guidelines with ADR 0007's new P0 and P1 items and workshop wording, rename harness/gh-token.md for GitHub access (fix every link and harness/core.files), add the 'Guard' note to docs/harness-core.md, and update README.md and docs/protected-main.md. Finish with the plan's review policy (§2.3) at tier Normal and the handoff comment (§1.1).
```

### GA12 (#311)

Five runs of the same prompt, one in each place: Claude Code local, Claude Code cloud
(Mac off), Codex local, Codex cloud (Mac off), Antigravity local. Claude Code:
Sonnet 5.5, `medium`. Codex: `gpt-6.2-sol` / `medium`. Antigravity: the model closest to
Sonnet 5.5.

```
/goal This run's evidence table for issue #311 is posted on #298 and every failure is filed as a finding blocking GA13; if this run changed a file, its PR is ready and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run one evidence run of session GA12 (issue #311) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA12). Say first which client and session kind this is and whether PA's Mac is off. Run every operation of the harness's GitHub access guide and every harness skill that uses GitHub, writing only to folotp/test-repo. For each, record: operation, result, identity GitHub shows, whether a prompt appeared and who answered it. Post the table on #298 and tick this run's checkbox on issue #311. Each failure that is not an approved exception in the ADR 0003 amendment is a finding (§1.2) that blocks GA13; fix nothing larger than one line. If you changed a file, finish with the plan's review policy (§2.3) at tier Normal; then post the handoff comment (§1.1) for this run.
```

### GA13 (#312)

Any client. Claude Code: Sonnet 5.5, `high`. Codex: `gpt-6.2-sol` / `high`.

```
/goal Issue #312 is done: every other sub-issue of #298 is closed, each "Done when" item of #298 is met with linked evidence, the PR moving ADR 0007 to Accepted is ready, the adoption issues exist in ha-config and network-config, and Codex is handled per the plan's review policy (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session GA13 (issue #312) of harness/docs/github-access-implementation-plan.md (§1, §2, then §3 GA13). Check #298's sub-issues and its "Done when" list item by item, with links to the evidence; if anything is open, list it and stop. Otherwise open the PR that moves ADR 0007's status line and both index rows to Accepted, and tick #298's checklist. Prepare the harness release with /dev-harness-release (its ask prompts are PA's). File one core-sync adoption issue in folotp/ha-config and one in folotp/network-config, each linked to #298, with no private content of either quoted here. Finish with the plan's review policy (§2.3) at tier Normal and the handoff comment (§1.1), which tells PA that merging closes #298 and that #254 closes with the recorded /steward exception.
```

## 6. What PA does between sessions

| When | PA's step | Command |
|---|---|---|
| After every session | Read the PR, the review summary and Codex's review; merge | — |
| Any time before GA6 | Check whether `pa-agent-kit`'s `release-tags` ruleset can admit `folotp-agent` as a bypass actor; if not, choose the tag path of decision 6 (an App bypass used by a dispatched workflow, or lifting the creation restriction). Post the result on GA6's issue | — (candidate) |
| GA1 | Start the cloud session from the phone, answer its prompts | — (candidate) |
| GA2 | Start the Codex cloud task in the `test-repo` environment | — (candidate) |
| After GA3, GA10 | Approve one unsandboxed run of the generator that writes `.claude/settings.json` | — |
| After GA4 | Type `/steward` on GA4's PR in a local Claude Code session; post what it says on #298 (G6 re-run) | `/steward` |
| GA5 | Run the session in Antigravity | — (candidate) |
| After GA6 | Answer the two `ask` prompts of the release rehearsal | — |
| GA7 | Tap the prepared upstream link in the rehearsal | — |
| After GA8 | Create the environments and move or create the secrets from the PR's checklist | — (candidate) |
| After GA10 | Set the cloud environments' variables from the PR's checklist; one Antigravity commit for the identity check | — (candidate) |
| GA12 | Start each of the five runs, the cloud ones with the Mac off | — (candidate) |
| GA13 | Merge the acceptance PR; answer the release's `ask` prompts; schedule the consumer syncs | `/dev-harness-release` |
