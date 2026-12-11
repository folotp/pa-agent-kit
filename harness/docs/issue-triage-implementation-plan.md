# Issue triage: phased implementation plan

This plan builds what [harness ADR 0001](adr/0001-issue-triage-and-state-machine.md)
decides, for [#166](https://github.com/folotp/pa-agent-kit/issues/166). The
implementation must satisfy the [acceptance scenarios](issue-triage-acceptance.md).
The operator guide [`harness/issue-triage.md`](../issue-triage.md) is normative for
commands, configuration and variables. This plan says only in what order to build
them, how to prove each step works, and how to track the work. It stays in the
workshop and is not synced.

**ADR 0001 stays a work in progress until the full implementation is complete**
(PA, 2026-12-10). Until S8.2 moves it to Accepted, every change to a decision,
from any session or finding, is an in-place update of ADR 0001: never a new ADR,
never a supersession. Each update says in its PR what changed and why.

Sections:

1. How the work is tracked
2. Rules for every session
3. Phases and sessions
4. Dependencies
5. Session prompts
6. What PA does between sessions

## 1. How the work is tracked

### 1.1 Progress

The status lives on GitHub, not in this file, so the two cannot drift apart.

| What | Where |
|---|---|
| One session | A sub-issue of #166, type Task, titled `Triage S<phase>.<n>: <name>` |
| One phase | A milestone, `Triage P<n>: <name>`. GitHub shows its progress bar |
| Order | `blocked_by` links between session issues, copied from section 4 |
| The whole | #166's sub-issue progress bar. #166 closes when every sub-issue is closed |
| Acceptance coverage | The traceability check that session S1.1 adds to `./dev check`: it prints the scenario IDs with a passing test out of the total, and the pending IDs by session |

Each session issue's body holds a link to its section of this plan and its "Done
when" list as checkboxes. A session ends with a **handoff comment** on its issue:

```
Done: <what is proven, with the commands run and their result>
PR: #<n>
Findings: #<a>, #<b> (or none)
Next: S<x.y> is unblocked once PA merges #<n>
```

The issue closes when PA merges the session's PR, through the PR's closing
keyword. A session that runs out of time follows the overflow rule (2.4), and its
issue stays open.

### 1.2 Findings

A finding is anything learned during a session that needs action outside the
session's scope: a bug in earlier work, a wrong assumption in the ADR, a failed
`V` probe, a missing reader operation, a test that cannot be written offline.

Each finding is its own issue, so it cannot be forgotten:

- type Bug (something is wrong) or Task (something is missing);
- title `Triage finding: <one line>`;
- body: the session that found it, the evidence, and the decision or work
  needed;
- a sub-issue of #166, so #166 cannot close while it is open;
- a `blocked_by` link that sets its deadline (the session issue is "blocked by"
  the finding):

  | Deadline | The finding blocks |
  |---|---|
  | Before the current phase ends | The phase's gate session (the last session of the phase) |
  | Before a later session | That session |
  | Before triage is in production | S8.2, the closing session |

- a finding that needs PA's decision, such as a change to an ADR decision, says
  so in its first line. The session that resolves it updates ADR 0001 in place, never
  through a new or superseding record (see the rule at the top).

Each session starts by listing the open findings that block it, and fixes them
first. A finding that PA decides not to fix is closed as Not planned with the
reason; it never stays open as a reminder.

### 1.3 Creating the tracking

S0 below creates the milestones, the session issues, the sub-issue links and the
`blocked_by` links in one bot run, then posts the list on #166.

## 2. Rules for every session

### 2.1 Start

1. Read `AGENTS.md`, this plan's section for the session, and the ADR decisions it
   names. Read only the acceptance sections it names.
2. Check the session issue and its open blockers (`./harness/github-read claude`).
   A blocked session does not start: report the blocker.
3. Create the worktree from an up-to-date `main`, as `AGENTS.md` describes:
   `~/Developer/Worktrees/pa-agent-kit/triage-s<phase>-<n>`, branch
   `feat/triage-s<phase>-<n>`.

### 2.2 Build

- Python 3.9 standard library only, as every core script (ADR, "Harness and
  credential limits"). Flag any new dependency to PA before adding it.
- Tests first for every acceptance scenario in scope: `tests/test_issue_triage_*.py`,
  each citing its scenario ID. Fixtures are recorded GitHub JSON under
  `tests/fixtures/issue_triage/`, never a live call.
- Test layout (settled in S1.1, with `engineering:testing-strategy`):
  - **Unit** tests (`unittest`, Python 3.9 standard library) cover the constants, the
    tables and the pure functions. They compare the constants with the ADR and the guide
    as they are, never with a copy, so a fixture cannot drift from the document.
  - **Replay** tests feed recorded GitHub JSON and recorded plans through the reader and
    the writer, with no model and no network (S2.1 and later). A recording is one file,
    `tests/fixtures/issue_triage/<operation>/<case>.json`, exactly as GitHub returned
    it minus credentials; the first session that needs one creates the directory.
  - **State enumeration** (S3.1): one parameterized test over every combination of
    D3's inputs; it asserts exactly one state each.
  - **Live** checks stay by hand on `folotp/test-repo`, outside CI, with their output
    in the PR body.
  - Helpers have no `test_` prefix, so discovery skips them: `tests/triage_support.py`
    (paths, the ADR's tables), `tests/triage_ids.py` (`covers`, `pending`) and
    `tests/triage_pending.py` (the scenario IDs whose test a later session writes).
  - **Traceability.** A test (or test class) cites the acceptance IDs it proves with
    `@covers("AT-…")`. The ID of a scenario with no test yet is listed in
    `tests/triage_pending.py` under the session that writes it; that session removes
    the ID in the PR that adds the test. `./dev check` runs
    `tools/workshop/check_triage.py` (through `harness.toml`), which fails on an ID
    with neither, on a citation of an unknown ID, on an ID both covered and pending,
    and on a duplicate or malformed ID; it also compares the guide's tables with the
    constants and runs the fast subset (`tests/test_issue_triage_*.py`). It prints
    the IDs with a passing test out of the total, and the pending IDs by session.
    The IDs and their rules are in the
    [acceptance list](issue-triage-acceptance.md#scenario-ids-and-traceability).
  - The pending sessions in `tests/triage_pending.py` are S1.1's estimate, assigned
    by section and by keyword. A session that finds a scenario belongs elsewhere moves
    the ID in that file.
- Live checks run only against the disposable repository `folotp/test-repo`, by
  hand, never in CI. Their outputs go in the PR body.
- Documentation changes in the same PR: the guide where behaviour shows, the ADR
  where a decision was refined.
- A finding outside the session's scope is filed (1.2) and not fixed in place.

### 2.3 Done

A session is done only when it can prove it. Every session's "Done when" list
includes these, in addition to its own items:

- `./dev check` and `./dev ci` pass (skill `/dev-run-ci-locally`);
- the session's acceptance IDs have passing tests, and the coverage check shows
  the new count;
- `/code-review` at `high` on the branch, with its findings fixed or filed;
- the PR is open as the bot, with Conventional Commits, `Closes #<session issue>`
  and `Refs #166`, and the evidence for each "Done when" item in its body;
- Codex: handled per the Codex rule below (2-minute start check, at most two
  rounds);
- the handoff comment is posted (1.1).

#### The Codex rule

This is the only statement of the rule. A session prompt's `/goal` line and a
session issue's "Done when" checkbox point here, so they cannot drift. A `/goal`
line also carries the one clause of point 5, word for word, because the Stop hook
judges the goal from the line and the transcript alone. It follows `AGENTS.md` ("Read Codex's review before reporting a PR
ready. An absent review is unverified."): a review that arrives is read, and an
absence after the wait is unverified, not a failure. The goal's Stop hook re-checks
the transcript each time a reply ends, and it cannot connect a Codex account or
merge, so the rule must never make a goal unreachable without PA.

1. **Start check.** After the PR is open and ready, wait 2 minutes for Codex to
   start. "Started" means any Codex sign of life on the PR: a Codex review, a
   comment from the Codex connector, or a reaction from it. If none appears within
   2 minutes, the Codex item is satisfied as "not started, unverified" and the goal
   is satisfied. The PR body and the handoff comment say so.
2. **Review.** If Codex starts, the session waits for its review, reads it, and
   fixes or answers each finding. It pushes, replies to each thread with the
   fixing commit and resolves it.
3. **Two rounds at most.** A round is one Codex review of one pushed commit, with
   its findings handled. After the second round the session may push its fixes but
   does not request a third review. Anything Codex raised after round two, and any
   finding still open, goes into the PR body and the handoff comment as "left for
   PA", and the goal is satisfied. PA decides whether to ask for another round.
4. **Cannot review.** If Codex answers that it cannot review (no account connected,
   quota, error), that counts as "not started": the goal is satisfied and the item
   is unverified.
5. **Satisfied states.** The goal names these so the Stop hook can judge it from the
   transcript. The Codex item is satisfied when one holds:
   (a) Codex did not start within 2 minutes;
   (b) Codex reviewed and its findings are handled, within two rounds;
   (c) two rounds are used and the rest is listed for PA.

The merge is never part of a goal's condition: merging stays PA's. A condition that
needs PA to act before it can be met is a bug in the goal.

### 2.4 Overflow

The sessions are sized for one 5-hour window of the Claude Pro plan at the stated
model and effort. If `/usage` shows about 80 % of the window used before the work
is proven:

1. stop adding scope;
2. commit what passes on the branch, and push it as a draft PR;
3. file the rest as one finding that blocks the same session's successor;
4. post the handoff comment, marked `Partial`.

The next session in the same window resumes the draft PR before anything else.

### 2.5 Models and effort

| Profile | When | Start command |
|---|---|---|
| Sonnet 5.5, `high` | Most sessions: well-specified code with tests | `claude --model sonnet --effort high` |
| Opus 5.5, `high` | The state machine, the writer and the trust boundary, where one wrong guard breaks an invariant | `claude --model opus --effort high` |
| Sonnet 5.5, `medium` | Templates, documentation, tracking chores | `claude --model sonnet --effort medium` |

Opus uses a Pro window several times faster than Sonnet. The Opus sessions are
therefore the narrowest ones. Do not raise effort to `xhigh` or `max` on Pro: the
window ends before the proof.

### 2.6 Skills

| Skill | Used in |
|---|---|
| `/goal` | Every session prompt starts with one: the session's "Done when" as a condition the session keeps working toward. Its Codex part points to the Codex rule in 2.3 and never makes the goal wait on PA. If your client has no `/goal`, the line still states the done condition |
| `/dev-run-ci-locally` | Every session, before the commit and before the push |
| `/code-review high` | Every session, before the PR |
| `/simplify` | Sessions that add over about 500 lines, before `/code-review` |
| `engineering:testing-strategy` | S1.1, to design the fixture and replay layout |
| `/verify` | Live sessions (S4.x, S5.1, S7.2): build, run and keep the recipe |
| `/dev-read-github-actions-log` | Phase 7, and any red CI check |
| `/dev-run-with-owner-token` | PA's owner steps (section 6), never inside an automated path |
| `/dev-harness-sync` | Phase 8, for the consuming repositories |
| `/dev-file-upstream` | A `V` probe that shows a GitHub defect worth reporting |
| `/steward` | Typed by PA after a PR opens, to watch CI and reviews until merge |

## 3. Phases and sessions

Each phase ends with a **gate**: what must be proven before the next phase starts.
The sizes are estimates of changed lines, tests included.

### Phase 0. Tracking

**S0. Create the tracking.** Sonnet 5.5, `medium`. Size: none (GitHub only).
Done on 2026-12-10: issues #231 to #246, listed on
[#166](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7607481302).

- Milestones P1 to P8; one issue per session S1.1 to S8.2; each a sub-issue of
  #166, with its milestone; `blocked_by` links from section 4; a comment on #166
  listing them.
- Done when: the reader shows every issue, link and milestone; #166's sub-issue
  list matches section 3.

### Phase 1. Foundations (offline)

**S1.1 (#231). Acceptance IDs, traceability and core constants.** Sonnet 5.5, `high`.
About 900 lines.

- Stable IDs on every acceptance scenario (`AT-<section>-<nn>`), edited into
  `issue-triage-acceptance.md`.
- The traceability check (ADR D17, "Triage's own tests"): `./dev check` fails on
  an ID without a test or a test citing an unknown ID; a test may be marked
  `pending(<session>)` until its session, and the check lists pending IDs by
  session.
- The package `harness/lib/issue_triage/` with the fixed constants of D13: states
  and precedence, holds, reason codes, the D4 transition table as data,
  deliverables, categories, the rubric, headline phrases (English and French),
  thresholds, engineering limits, the six variables with defaults and bounds.
- The command `harness/issue-triage` (`#!/usr/bin/python3 -IB`) with `explain`.
- `./dev check` compares the guide's tables with the constants (D1).
- ADR: D1, D3, D4, D10 (markers, phrases), D13, D17.
- Done when: `issue-triage explain` prints the 33 rows identical to the ADR; the
  guide comparison fails on a deliberately edited row (test); every scenario has
  an ID.

**S1.2 (#232). Configuration and variables.** Sonnet 5.5, `high`. About 700 lines.
Gate session of phase 1.

- Loading `.github/issue-triage.json` from `origin/<default>`; every key of guide
  §4.1; refusals (unknown key, unsupported version, `automatic_writer: "local"`,
  `priority.labels`, unmanaged labels); approvers in both shapes; no file means
  inactive.
- Variables: clamping, defaults, model names by family only (`opus`, `fable` and
  versioned IDs refused).
- `issue-triage validate` for a configuration file.
- Acceptance: "Contract and clients" (configuration and variable rows), "Budgets
  and adoption" (variable rows).
- List the command `issue-triage` in `harness/core.files` (decided by PA, 2026-12-11,
  on finding #248). The guide stays out until S6.2, so a consumer gets an inert
  command that prints the core tables and validates a configuration; the phase 1
  gate then tests the real synced path.
- **Phase 1 gate:** `./dev ci` green; `explain` and `validate` work from a synced
  copy (`./dev sync` into a scratch consumer); no live call made.

### Phase 2. Reading (read-only live)

**S2.1 (#233). Reader operations.** Sonnet 5.5, `high`. About 800 lines.

- The ten operations of D11 in `harness/lib/github_read.py`: `labels`,
  `issue-timeline`, `issue-relationships`, `issue-development`, `issue-fields`,
  `planning-statuses`, `collaborator-permission`, `issue-suggestions`,
  `repo-settings`, `pr-readiness`; paging and the read budget (150 reads, 10
  searches).
- Tests on recorded responses; a live smoke run of each operation on
  `folotp/test-repo` (read-only).
- Probes recorded in the ADR's "Verify" table where the reads answer them: V16,
  V19, V20 (read side).
- Done when: every operation returns the documented shape on test-repo; the
  budget refusal is tested.

**S2.2 (#234). Evidence, trust and sanitization.** Opus 5.5, `high`. About 1,000 lines.
Gate session of phase 2.

- `evidence <n>`: the full provenance-tagged bundle; the revision hash (D3); the
  summary, claim and release markers, counted only from machine identities, with
  spoofs reported (D10); trust tiers and approver capabilities (D8); provenance
  inheritance.
- `evidence <n> --for-model`: the judgment projection (16 KB cap, 2 KB per
  candidate) and the `input_hash` (D16).
- The duplicate scorer and its bands (D16 §4).
- Sanitization of every posted string (D8).
- Acceptance: "Trust and untrusted text", "Cost (D16)" (projection, hash and
  scorer rows), "Duplicates and relationships" (scorer rows).
- **Phase 2 gate:** `evidence` and `evidence --for-model` on five test-repo issues
  (owner, outsider, spoofed marker, long body, near-duplicate pair) match the
  expected bundles saved as fixtures; nothing written.

### Phase 3. Decision (pure, offline)

**S3.1 (#235). State derivation, summary and read-only commands.** Opus 5.5, `high`.
About 1,000 lines.

- The status adapter (match by `id` or `category`); derivation of the ten states
  (D3) with precedence; inconsistent combinations; review evidence per
  deliverable; the readiness stub and `next_actor` (D17).
- Summary rendering in the fixed layout (D10), English and French; the
  notification template.
- `preview <n>` and `queue [owner|review|implement|triage|stale] [--json]`.
- Acceptance: "State machine" (derivation rows), "Summary and notification"
  (rendering rows), "Contract and clients" (`preview` and `queue` write nothing).
- Done when: a state-enumeration test covers every combination of status, holds,
  blockers, claims and evidence, with exactly one state each; `preview` on
  test-repo prints a state for each of the five fixture issues.

**S3.2 (#236). Transition engine, plan schema and reconcile planner.** Opus 5.5,
`high`. About 900 lines. Gate session of phase 3.

- D4 rows as guarded transitions; refusal of any other transition; repository
  rules may only make a row stricter.
- The plan schema and prompt files, versioned and byte-stable (D9, D16 §8); the
  `validate` of a plan (schema, caps, scope: `withheld: out of scope`).
- The reconcile planner: for a derived state and a mode, the list of writes it
  would make, with no write performed. `mode: propose` turns judgment writes into
  proposals (D9).
- Acceptance: "State machine" (transition rows), "Proposals and approvals"
  (planning rows).
- **Phase 3 gate:** a replay test applies each D4 row to a recorded state and
  checks the planned writes; `preview` shows the planned writes; still no write
  path exists.

### Phase 4. Writing (live on test-repo)

**S4.1 (#237). Writer core.** Opus 5.5, `high`. About 1,000 lines.

- `apply <n>` as the only writer: re-read before each write, additive and removal
  endpoints, read-back, `pending` then `done` records in the summary, scope
  enforcement, never an assignee.
- Summary upsert, fold of two summaries, pinning when no other comment is pinned;
  the owner notification once per condition key.
- The reconcile rows that need no judgment: holds (rows 2, 8, 9, 33), reverts
  (rows 12, 32), revision change (row 24), closures (row 30), row 31.
- Field, type and label writes as D2 requires (one field at a time, no empty
  array, no field suggestion: W1); native suggestions for holdable kinds (D9).
- Acceptance: "State machine" (rows above), "Summary and notification",
  "Classification" (write and read-back rows).
- Done when: every row above runs on test-repo in `mode: apply` and in
  `mode: propose`, and a second run of the same event changes nothing
  (idempotency); the PR lists the issue numbers used.

**S4.2 (#238). Structure writes.** Opus 5.5, `high`. About 1,000 lines. Gate session of
phase 4.

- Relationships (D7): numeric IDs resolved by the writer, cycle and conflict
  checks, read-back of both ends; duplicates (row 7, post-check and row 29).
- Work structure (D5): split creation (row 13), unscheduling (row 14), parent
  rows 25 to 27, row 28.
- The W1 entry and its probe in `docs/workaround-register.md`.
- Acceptance: "Duplicates and relationships", "State machine" (rows above).
- **Phase 4 gate:** on test-repo, a parent with a three-step split is scheduled,
  its steps are created and ordered, the steps close and the parent closes; an
  exact duplicate closes and a reopened pair is never closed again; every write
  read back.

### Phase 5. Operations and the model path

**S5.1 (#239). Claims, the directive and client bindings.** Opus 5.5, `high`. About 900
lines.

- `claim`, `release`, `request-review [--artifact]`, `complete --result
  --evidence` (rows 16 to 23, row 21's Fix and Redeploy steps and the
  `TRIAGE_MAX_VERIFY_FAILURES` cap), and `take` (D6), with the settle delay.
- The guard and command bindings for Claude Code, Codex and Antigravity: `apply`
  allowlisted exactly, the four claim commands allowed by name, `take`,
  `provision` and `migrate` always prompting (D11). These are protection changes:
  the harness review guidelines apply (P0 if a refusal is lost).
- Acceptance: "Claims and the directive".
- Done when: two concurrent claims on test-repo settle to one winner; `take` on
  a closed parent reopens, schedules, creates steps and claims the first one, in
  one prompt; a regression test shows `take` prompting in each client binding.

**S5.2 (#240). Planner subagents and the skill.** Sonnet 5.5, `high`. About 800 lines.
Gate session of phase 5.

- The generated subagents `issue-triage-classifier` (`haiku`) and
  `issue-triage-judge` (`sonnet`), from the core prompt and schema, with only
  their tools (D16 §6).
- The skill `harness/skills/dev-issue-triage/` with a script per mode (D16 §7);
  the no-model cases (D16 §2); cost counters in the summary; `queue --json
  --cost`.
- Replay tests on recorded plans; one model run over the classification fixtures,
  started by PA (D17, "Model quality").
- Acceptance: "Cost (D16)", "Classification" (model rows), "Contract and
  clients" (three clients).
- **Phase 5 gate:** "fix issue #n now" runs end to end on test-repo from Claude
  Code; PA runs the same from Codex and confirms one escalation for `apply`; the
  cost review of the fixture run is in the PR.

### Phase 6. Adoption tooling

**S6.1 (#241). `adopt-check`, `provision` and `migrate`.** Sonnet 5.5, `high`. About 900
lines.

- `adopt-check` (D14 §1), reading the App permission baseline from
  `harness/gh-token.md` without copying it; native features required; the
  numbered steps and the next one.
- `provision` (hold labels, descriptions, `retire` labels); `migrate` in batches
  of 20 with read-back, the priority label mapping and its disagreement list.
- Acceptance: "Budgets and adoption".
- Done when: `adopt-check` on test-repo and on pa-agent-kit prints a complete
  report and fails on a deliberately missing native feature (fixture);
  `migrate` moves one batch on test-repo and reads it back.

**S6.2 (#242). Templates, core listing and documents.** Sonnet 5.5, `medium`. About 700
lines. Gate session of phase 6. Can run in parallel with phase 4 or 5 for its
template half.

- `harness/templates/`: the four issue forms and `config.yml` (D12), the creation
  contract, a starter `.github/issue-triage.json`.
- `harness/core.files` (the command `issue-triage` is already listed since S1.2; add the
  guide and every other triage path); `docs/harness-core.md` ("Core or workshop");
  `docs/protected-main.md` (the area source); the guide's "synced from the
  implementation PR" note removed.
- **Phase 6 gate:** `./dev sync` into a scratch consumer brings every triage path;
  `adopt-check` there points to the right next step.

### Phase 7. Actions

**S7.1 (#243). The starter workflow.** Sonnet 5.5, `high`. About 700 lines.

- `harness/templates/issue-triage.yml`: triggers, jobs and permissions of D11;
  the `setup` step that validates and clamps variables; the `plan` job through
  `anthropics/claude-code-action` pinned by SHA, with D16 §6's flags; the cap
  count; the sweep; concurrency with `queue: max`.
- Tests: actionlint, `check-pins`, `tests/test_workflows.py` cases for permissions
  and for no `vars.*` in a `run:` step.
- Acceptance: "Actions" (offline rows).
- Done when: the workflow passes every offline check; PA has the install command
  for test-repo (a bot cannot push workflows).

**S7.2 (#244). Live Actions acceptance and probes.** Sonnet 5.5, `high`. Size: fixes
only. Gate session of phase 7.

- After PA installs the workflow in test-repo: the "Actions" acceptance rows live;
  probes V1, V2, V4, V5 (open part), V10 to V13, V17, V21 to V24; results written
  into the ADR's "Verify" table; failures filed as findings or handled by the
  documented fallback.
- **Phase 7 gate:** every "Actions" row green on test-repo; the daily cap stops a
  model run at the limit; the cost review covers Actions runs.

### Phase 8. Rollout

**S8.1 (#245). Adopt in pa-agent-kit, pilot start.** Sonnet 5.5, `medium`.

- PA's owner steps (section 6); `.github/issue-triage.json` in `mode: propose`;
  `provision`; `migrate` in batches; the pilot's start date recorded on #166.
- Done when: `adopt-check` passes on pa-agent-kit; one new issue gets a summary
  from the Action.

The pilot then runs for 4 weeks or 20 issues (D14 §4). No session is needed
during it; findings from it are filed as usual.

**S8.2 (#246). Pilot review and production.** Opus 5.5, `high`. Closing session.

- The pilot gate measured (wrong closures, overwritten values, agreement, cost);
  the `mode: apply` PR; the ADR moved to Accepted; ha-config and network-config
  adoption filed as issues in those repositories, linked to #166 (cutover there:
  D14 §5 and §6).
- Done when: every finding is closed; the gate numbers are in the PR; PA merges
  and #166 closes.

## 4. Dependencies

A session starts only after the PRs of the sessions it depends on are merged.

```mermaid
graph LR
  S0 --> S1.1 --> S1.2 --> S2.2
  S1.1 --> S2.1 --> S2.2
  S2.2 --> S3.1 --> S3.2 --> S4.1 --> S4.2 --> S5.1
  S3.2 --> S5.2
  S4.1 --> S5.2
  S2.1 --> S6.1
  S4.1 --> S6.1
  S1.2 --> S6.2
  S5.2 --> S6.2
  S4.2 --> S7.1
  S5.1 --> S7.1
  S5.2 --> S7.1
  S6.2 --> S7.1
  S7.1 --> S7.2 --> S8.1
  S6.1 --> S8.1
  S8.1 --> pilot[4-week pilot] --> S8.2
```

| Session | Depends on | Can run beside |
|---|---|---|
| S1.1 | S0 | — |
| S1.2 | S1.1 | S2.1 |
| S2.1 | S1.1 | S1.2 |
| S2.2 | S1.2, S2.1 | — |
| S3.1 | S2.2 | — |
| S3.2 | S3.1 | — |
| S4.1 | S3.2 | — |
| S4.2 | S4.1 | S6.1 |
| S5.1 | S4.2 | S5.2 |
| S5.2 | S3.2, S4.1 | S5.1, S6.1 |
| S6.1 | S2.1, S4.1 | S4.2, S5.x |
| S6.2 | S1.2 (templates), S5.2 (skill paths in `core.files`) | phases 4 and 5 |
| S7.1 | S4.2, S5.1, S5.2, S6.2 | — |
| S7.2 | S7.1, and PA's workflow install | — |
| S8.1 | S6.1, S7.2 | — |
| S8.2 | S8.1, the pilot, every finding | — |

## 5. Session prompts

Paste each prompt into a fresh session in the main checkout, started with the
command of its profile (2.5).

### S0

`claude --model sonnet --effort medium`

```
/goal Every session of harness/docs/issue-triage-implementation-plan.md §3 has a sub-issue of #166 with its milestone and the blocked_by links of §4, and #166 has a comment listing them.

Read harness/docs/issue-triage-implementation-plan.md §1 and §3–4. As the claude bot (harness/gh-token.sh claude -- gh …), create milestones "Triage P1: Foundations" to "Triage P8: Rollout", one Task issue per session (title "Triage S<x.y>: <name>", body = link to its plan section + its "Done when" items as checkboxes), add each as a sub-issue of #166, set its milestone, and add the blocked_by links of §4. Use the REST numeric ids for relationships. Read everything back with ./harness/github-read claude, then comment on #166 with the table of sessions and issue numbers. Write nothing else.
```

### S1.1 (#231)

`claude --model sonnet --effort high`

```
/goal Issue #231 is done per its "Done when" list and plan §2.3, proven in a ready PR.

Implement session S1.1 of harness/docs/issue-triage-implementation-plan.md (read §2 first, then §3 S1.1). Use the skill engineering:testing-strategy to settle the test, fixture and traceability layout before writing code, and record that layout in the plan's §2.2 if it changes anything. Assign stable IDs to every scenario in harness/docs/issue-triage-acceptance.md, add the traceability check to ./dev check, create harness/lib/issue_triage/ with the D13 constants and the D4 table as data, and the harness/issue-triage command with `explain`. ./dev check must compare harness/issue-triage.md's tables with the constants. File findings per plan §1.2. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment on #231.
```

### S1.2 (#232)

`claude --model sonnet --effort high`

```
/goal Issue #232 is done per its "Done when" list, the phase 1 gate in plan §3 is proven, in a ready PR.

Implement session S1.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S1.2). Start by listing open findings that block #232 and fix them first. Configuration loading and refusals per harness/issue-triage.md §4.1 and ADR D13, the six variables per §4.2, `issue-triage validate`. Tests cite the acceptance IDs. Prove the phase 1 gate: sync the core into a scratch consumer with ./dev sync and run explain and validate there; paste the output in the PR. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S2.1 (#233)

`claude --model sonnet --effort high`

```
/goal Issue #233 is done per its "Done when" list, proven in a ready PR with live read outputs from folotp/test-repo, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S2.1 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S2.1). Add the ten reader operations of ADR D11 to harness/lib/github_read.py with the read budget, tested on recorded responses under tests/fixtures/issue_triage/. Then run each operation live on folotp/test-repo through ./harness/github-read claude (read-only) and record V16, V19 and V20's read side in the ADR's "Verify" table. Any GraphQL field that GitHub does not return as documented is a finding (plan §1.2). Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S2.2 (#234)

`claude --model opus --effort high`

```
/goal Issue #234 is done per its "Done when" list and the phase 2 gate in plan §3 is proven, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S2.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S2.2). This is the trust boundary: ADR D8 and D10's marker rules are invariants, and untrusted text must never widen what the writer does. Build `evidence` and `evidence --for-model`, the revision hash, marker parsing with spoof reports, trust tiers and capabilities, provenance, the judgment projection, input_hash, the duplicate scorer and sanitization. Create the five fixture issues of the phase 2 gate on folotp/test-repo (as the claude bot; the outsider issue needs PA: ask), record their bundles, and prove the gate. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment.
```

### S3.1 (#235)

`claude --model opus --effort high`

```
/goal Issue #235 is done per its "Done when" list, including a state-enumeration test with exactly one state per combination, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S3.1 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S3.1). Derivation of ADR D3's ten states through one status adapter, inconsistent combinations, review evidence, the D17 readiness stub and next_actor, the D10 summary layout in English and French, `preview` and `queue`. No code path may write. Prove it on the five test-repo fixture issues. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S3.2 (#236)

`claude --model opus --effort high`

```
/goal Issue #236 is done per its "Done when" list and the phase 3 gate in plan §3 is proven, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S3.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S3.2). ADR D4's rows as guarded transitions with refusal of anything else, the versioned plan prompt and schema (byte-stable), plan validation with scope withholding, and the reconcile planner for both modes (D9). Still no write path. The replay test of the phase 3 gate covers every D4 row. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S4.1 (#237)

`claude --model opus --effort high`

```
/goal Issue #237 is done per its "Done when" list, with every listed D4 row run live on folotp/test-repo in both modes and an idempotent second run, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S4.1 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S4.1). `apply` is the only writer: re-read, write, read back, pending/done records, scope enforcement, never an assignee, W1 for fields. Writes run as one wrapped command, ./harness/gh-token.sh claude -- harness/issue-triage apply …, against folotp/test-repo only. Use /verify to keep the live recipe in the repository. Any GitHub behaviour that differs from the ADR is a finding; do not work around it silently. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment.
```

### S4.2 (#238)

`claude --model opus --effort high`

```
/goal Issue #238 is done per its "Done when" list and the phase 4 gate in plan §3 is proven live on folotp/test-repo, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S4.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S4.2). Relationships and duplicates per ADR D7 (numeric ids resolved by the writer, cycle checks, post-checks, row 29), work structure per D5 (rows 13, 14, 25–28), and the W1 entry with its probe in docs/workaround-register.md. Use /verify for the live recipe. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment.
```

### S5.1 (#239)

`claude --model opus --effort high`

```
/goal Issue #239 is done per its "Done when" list, with a regression test per client proving take, provision and migrate still prompt, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S5.1 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S5.1). Claims, release, request-review, complete (row 21 and the failure cap) and take per ADR D6, then the guard and command bindings for Claude Code, Codex and Antigravity per D11. The harness review guidelines in AGENTS.md apply: no refusal may be lost. Prove the two-claim race and `take` on folotp/test-repo with /verify. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S5.2 (#240)

`claude --model sonnet --effort high`

```
/goal Issue #240 is done per its "Done when" list and the phase 5 gate in plan §3 is proven, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S5.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S5.2). Generate the classifier (haiku) and judge (sonnet) subagents from the core prompt and schema, with only their tools; write harness/skills/dev-issue-triage/ with one script per mode (ADR D16 §7), using /skill-creator's guidance for the description; add the no-model cases, cost counters and `queue --json --cost`. Tests replay recorded plans. Then ask PA to start the one model run over the classification fixtures and put its cost review in the PR. Run "fix issue #n now" end to end on folotp/test-repo. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment, which tells PA to run the same from Codex.
```

### S6.1 (#241)

`claude --model sonnet --effort high`

```
/goal Issue #241 is done per its "Done when" list, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S6.1 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S6.1). adopt-check per ADR D14 §1, reading the App permission baseline from harness/gh-token.md (one definition, never copied); provision and migrate per D14 §2–3, both prompting. Run adopt-check on folotp/test-repo and on this repository and paste both reports; run one migrate batch on test-repo. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S6.2 (#242)

`claude --model sonnet --effort medium`

```
/goal Issue #242 is done per its "Done when" list and the phase 6 gate in plan §3 is proven, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S6.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S6.2). Forms and config.yml per ADR D12, the creation contract and a starter configuration in harness/templates/; list every triage path in harness/core.files; update docs/harness-core.md, docs/protected-main.md and harness/issue-triage.md. Prove the gate by syncing into a scratch consumer and running adopt-check there. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S7.1 (#243)

`claude --model sonnet --effort high`

```
/goal Issue #243 is done per its "Done when" list, with actionlint, check-pins and the workflow tests green, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session S7.1 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S7.1). harness/templates/issue-triage.yml per ADR D11 and D16 §6: permissions: {} by default, the job table's permissions exactly, setup outputs as the only expression input, claude-code-action pinned by full SHA, queue: max. Add workflow tests. The handoff comment gives PA the exact /dev-run-with-owner-token step to install the workflow and the variables in folotp/test-repo. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### S7.2 (#244)

`claude --model sonnet --effort high`

```
/goal Issue #244 is done per its "Done when" list and the phase 7 gate in plan §3 is proven on folotp/test-repo, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session S7.2 of harness/docs/issue-triage-implementation-plan.md (§2, then §3 S7.2). Drive the "Actions" acceptance rows live on folotp/test-repo, reading every run with /dev-read-github-actions-log. Run probes V1, V2, V4, V5, V10–V13, V17, V21–V24 and write each result into the ADR's "Verify" table; apply the documented fallback where one fails and file a finding where none exists. Use /dev-file-upstream only with PA's approval. Finish with /dev-run-ci-locally, /code-review high, the PR (fixes and ADR results) and the handoff comment.
```

### S8.1 (#245)

`claude --model sonnet --effort medium`

```
/goal adopt-check passes on pa-agent-kit, triage runs in mode propose, and #245 records the pilot's start date, with Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session S8.1 of harness/docs/issue-triage-implementation-plan.md (§2, §3 S8.1 and §6). Check that PA's owner steps are done (adopt-check names the missing ones), add .github/issue-triage.json in mode propose through a PR, then run provision and migrate (each prompts). Open one test issue and show the Action's summary. Post the pilot's start date and gate on #166.
```

### S8.2 (#246)

`claude --model opus --effort high`

```
/goal The pilot gate of ADR D14 §4 is measured and met, every sub-issue of #166 except this one is closed, and the mode-apply PR is ready, with Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session S8.2 of harness/docs/issue-triage-implementation-plan.md (§3 S8.2). Measure the pilot from the summaries and queue --json --cost: wrong closures, overwritten human values, agreement, cost. If the gate fails, file findings and stop. Otherwise open the PR that sets mode apply and moves the ADR to Accepted, and file the ha-config and network-config adoption issues in those repositories, linked to #166. The handoff comment tells PA that merging closes #166.
```

## 6. What PA does between sessions

| When | PA's step | Command |
|---|---|---|
| After every session | Read the PR and Codex's review; merge | `/steward` on the PR while it waits |
| Before S2.2 | Open one issue on test-repo from an account that is not a collaborator, for the outsider fixture | — (candidate) |
| S5.2 | Start the one model run over the classification fixtures; run "fix #n now" from Codex | — (candidate) |
| Before S7.2 | Install the workflow and the `TRIAGE_*` variables in test-repo | `/dev-run-with-owner-token` |
| Before S8.1 | The Incident type; status descriptions; the `folotp/.github` forms repository; the saved views; the workflow and variables in pa-agent-kit | `/dev-run-with-owner-token` |
| After S8.1 | Use issues normally for 4 weeks; set the values triage proposes, or dismiss them | — |
| S8.2 | Give the explicit "go" and merge the `mode: apply` PR | — |
