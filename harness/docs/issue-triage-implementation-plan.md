# Issue triage: implementation plan

This plan builds what [harness ADR 0001](adr/0001-issue-triage-and-state-machine.md)
decides, for [#166](https://github.com/folotp/pa-agent-kit/issues/166). The
implementation must satisfy the [acceptance scenarios](issue-triage-acceptance.md).
The operator guide [`harness/issue-triage.md`](../issue-triage.md) is normative for
commands, configuration and variables. This plan says only in what order to build
them, how to prove each step works, and how to track the work. It stays in the
workshop and is not synced.

**The plan was simplified on 2026-12-12** (PA's decision record on #166, comment
7656604299). Sessions S0 to S8.2 are replaced by **R0 to R10**: 11 sessions instead
of 14 plus a pilot. Sessions S0, S1.1 and S1.2 were built before that decision
(issues #231 and #232 are closed); R0 prunes what they built to match the amended
ADR. Autonomy beyond triage (merging, incidents, deployment) belongs to
[#268](https://github.com/folotp/pa-agent-kit/issues/268), which #166 blocks.

**ADR 0001 stays a work in progress until the full implementation is complete**
(PA, 2026-12-10). Until R10 moves it to Accepted, every change to a decision,
from any session or finding, is an in-place update of ADR 0001: never a new ADR,
never a supersession. Each update says in its PR what changed and why.

Sections:

1. How the work is tracked
2. Rules for every session
3. Sessions
4. Dependencies
5. Session prompts
6. What PA does between sessions

## 1. How the work is tracked

### 1.1 Progress

The status lives on GitHub, not in this file, so the two cannot drift apart.

| What | Where |
|---|---|
| One session | A sub-issue of #166, type Task, titled `Triage R<n>: <name>`, with a link to its section of this plan. The issue holds no copy of the session prompt |
| Order | `blocked_by` links between session issues, copied from section 4 |
| The whole | #166's sub-issue progress bar. #166 closes when every sub-issue is closed |
| Acceptance coverage | The traceability check in `./dev check`: it prints the scenario IDs with a passing test out of the total, and the pending IDs by session |

Each session issue's body holds a link to its section of this plan and its "Done when"
list as checkboxes. A session ends with a **handoff comment** on its issue:

```
Done: <what is proven, with the commands run and their result>
PR: #<n>
Findings: #<a>, #<b> (or none)
Next: R<x> is unblocked once PA merges #<n>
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
  | Before a later session | That session |
  | Before triage is in production | R10, the closing session |

- a finding that needs PA's decision, such as a change to an ADR decision, says
  so in its first line. The session that resolves it updates ADR 0001 in place, never
  through a new or superseding record (see the rule at the top).

Each session starts by listing the open findings that block it, and fixes them
first. A finding that PA decides not to fix is closed as Not planned with the
reason; it never stays open as a reminder.

## 2. Rules for every session

### 2.1 Start

1. Read `AGENTS.md`, this plan's section for the session, and the ADR decisions it
   names. Read only the acceptance sections it names.
2. Check the session issue and its open blockers (`./harness/github-read claude`).
   A blocked session does not start: report the blocker.
3. Create the worktree from an up-to-date `main`, as `AGENTS.md` describes:
   `~/Developer/Worktrees/pa-agent-kit/triage-r<n>`, branch `feat/triage-r<n>`.

### 2.2 Build

- Python 3.9 standard library only, as every core script (ADR, "Harness and
  credential limits"). Flag any new dependency to PA before adding it.
- Tests first for every acceptance scenario in scope: `tests/test_issue_triage_*.py`,
  each citing its scenario ID. Fixtures are recorded GitHub JSON under
  `tests/fixtures/issue_triage/`, never a live call.
- Test layout:
  - **Unit** tests (`unittest`, Python 3.9 standard library) cover the constants, the
    tables and the pure functions. They compare the constants with the ADR and the guide
    as they are, never with a copy, so a fixture cannot drift from the document.
  - **Replay** tests feed recorded GitHub JSON and recorded plans through the reader and
    the writer, with no model and no network. A recording is one file,
    `tests/fixtures/issue_triage/<operation>/<case>.json`, exactly as GitHub returned
    it minus credentials; the first session that needs one creates the directory.
  - **State enumeration** (R3): one parameterized test over every combination of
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
  - The pending sessions in `tests/triage_pending.py` are R0's assignment, by section and
    by keyword. A session that finds a scenario belongs elsewhere moves the ID in that
    file.
- Live checks run only against the disposable repository `folotp/test-repo`, by
  hand, never in CI. Their outputs go in the PR body.
- Documentation changes in the same PR: the guide where behaviour shows, the ADR
  where a decision was refined.
- A finding outside the session's scope is filed (1.2) and not fixed in place.
- No model runs outside the Actions judge job (ADR D16). A session's tests replay
  recorded plans.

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
| Opus 5.5, `high` | The evidence boundary, the writer, the work protocol and the skill, where one wrong guard breaks an invariant | `claude --model opus --effort high` |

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
| `/verify` | Live sessions (R4, R5, R8): build, run and keep the recipe |
| `/dev-read-github-actions-log` | R8, R9, and any red CI check |
| `/dev-run-with-owner-token` | PA's owner steps (section 6), never inside an automated path |
| `/dev-harness-sync` | R10, for the consuming repositories |
| `/dev-file-upstream` | A `V` probe that shows a GitHub defect worth reporting |
| `/steward` | Typed by PA after a PR opens, to watch CI and reviews until merge |

## 3. Sessions

The sizes are estimates of changed lines, tests included. A session's gate is
inside its "Done when". About 6,500 lines remain in the whole of triage, out of
about 9,700 before the simplification.

**R0. Apply the simplification.** Sonnet 5.5, `high`. Done on 2026-12-12 (this
change; there is no prompt below, since it is the session that wrote them).

- ADR 0001 amended in place for every verdict D1 to D17, with the new probes V27 to
  V31 and Appendix A rows 62 to 86; the guide; this plan; the acceptance list cut to
  about 110 scenarios.
- The built constants (S1.1, S1.2) pruned of what the record drops, with
  `autonomy` and `TRIAGE_AUTONOMY` added.
- The sub-issues of #166 remapped to R1 to R10.

Built before R0 and kept: the traceability check, the package
`harness/lib/issue_triage/` (states, transitions, reason codes, phrases, limits,
configuration, variables, `explain`), and the command `harness/issue-triage` with
`explain` and `validate`. The guide is still out of `harness/core.files` until R7.

**R1 (#233). Reader.** Sonnet 5.5, `high`. About 600 lines.

- The seven operations of ADR D11 in `harness/lib/github_read.py`: `labels`,
  `issue-timeline`, `issue-relationships` (its targets include those of
  `blocked_by` links, in this repository or another), `issue-development`,
  `issue-fields`, `planning-statuses`, `repo-variable`; paging and the read budget
  (150 reads, 10 searches). `pr-readiness` belongs to #218.
- Tests on recorded responses; a live smoke run of each operation on
  `folotp/test-repo` (read-only), including a cross-repository `blocked_by` target.
- Probes recorded in the ADR's "Verify" table where the reads answer them: V5 (read
  side), V7, V12, V30 (read side).
- Acceptance: "Budgets and adoption" (read budget).
- Done when: every operation returns the documented shape on test-repo; the
  budget refusal is tested.

**R2 (#234). Evidence, provenance, sanitization and the scorer.** Opus 5.5, `high`.
About 800 lines.

- `evidence <n>`: the full provenance-tagged bundle; the revision hash (D3); the
  newest valid summary from a machine identity, with spoofs reported (D10); trust
  (the owner, machine identities, everyone else an outsider; D8); provenance.
- `evidence <n> --for-model`: the judgment projection (16 KB cap, 2 KB per
  candidate) and the `input_hash` (D16).
- The duplicate scorer and its bands (D16 §5).
- Sanitization of every posted string (D8); the outsider's stub summary.
- Acceptance: "Trust and untrusted text", "Cost (D16)" (projection, hash and
  validation rows), "Duplicates and relationships" (scorer rows), "Summary and
  PA's move" (newest summary).
- Done when: `evidence` and `evidence --for-model` on five test-repo issues (the
  owner's, an outsider's, a spoofed marker, a long body, a near-duplicate pair)
  match the expected bundles saved as fixtures; nothing is written.

**R3 (#235). Rules, next actor, summary, the assignee queue and lint.** Sonnet 5.5,
`high`. About 700 lines.

- The status adapter (match by `id` or `category`); derivation of the nine states
  (D3) with precedence; inconsistent combinations; review evidence per deliverable;
  the readiness stub and `next_actor` (D17).
- D4's rows as guarded transitions, with refusal of any other transition and a
  repository's rules only stricter; the plan schema and prompt files, versioned and
  byte-stable (D9, D16); `validate` of a plan (schema, caps, scope, and the configured types and areas: a value outside
  them is withheld with a reason and never written, #279).
- Summary rendering in the fixed layout (D10), English only; PA's assignment rule
  (assign when the move becomes PA's, unassign only what the writer assigned; the
  Backlog status restore of D3).
- `preview <n>`, `queue [owner|review|implement|triage|stale] [--json]`, where
  `queue owner` is the `assignee:@me` list, and `lint <n>`, the deterministic
  validation of an agent-created issue against the creation contract (D16 §2).
- The reconcile planner: for a derived state and a mode, the writes it would make,
  with none performed.
- Acceptance: "State machine" (derivation, enumeration and planning rows), "Summary
  and PA's move", "Proposals", "Contract and clients" (`preview` and `queue` write
  nothing).
- Done when: a state-enumeration test covers every combination of D3's inputs with
  exactly one state each; a replay test applies each D4 row to a recorded state and
  checks the planned writes; `preview` on test-repo prints a state for each of the
  five fixture issues. No write path exists yet.

**R4. Writer.** Opus 5.5, `high`. About 900 lines.

- `apply <n>` as the only writer: re-read before each write, additive and removal
  endpoints, read-back, `pending` then `done` records in the summary, the scope of
  D9 (the issue and its links), the only assignee being PA.
- Summary upsert (the newest summary wins; pinning when no other comment is pinned);
  PA's assignment and unassignment, with the record of what the writer assigned.
- The rows that need no judgment: reverts (row 5, from `facts.schedule_event`, which
  derives `via_assignment` and `matches_record` from the timeline and the summary,
  #278, and never on a timeline cut at its page limit, #277), the revision change (row 12),
  closures and reopens (row 13), PA's answers (row 4), the parent and its steps
  (rows 6 and 14, except creating issues).
- Type, field and label writes as D2 requires (one field at a time, no empty array).
- Relationships (D7): numeric IDs resolved by the writer, cycle and conflict checks,
  cross-repository `blocked_by` and local tracking issues, read-back of both ends;
  duplicates and the post-check.
- Acceptance: "State machine" (the writing rows), "Duplicates and relationships",
  "Classification" (write and read-back rows), "Trust and untrusted text" (scope and
  schema rows).
- Done when: every row above runs on test-repo in `mode: apply` and in
  `mode: propose`, and a second run of the same event changes nothing
  (idempotency); an exact duplicate closes and a reopened pair is never closed
  again; every write is read back; the PR lists the issue numbers used.

**R5. Work protocol and autonomy controls.** Opus 5.5, `high`. About 900 lines.

- The Risk field and its attribution (D2, D15); `claim` by the atomic creation of the
  issue's linked branch (D6), `release`, `request-review [--artifact]`,
  `complete --result --evidence` (row 10: the failure cap and the Fix and Redeploy
  steps, created by the command), `split` (the steps of a scheduled parent), `take`
  (D6), and the question for PA (a comment plus the assignment).
- Scheduling attribution (row 5), and stale claims (row 3).
- The autonomy controls: the effective level from the `autonomy` key and
  `TRIAGE_AUTONOMY`, read before each claim and acceptance; fail closed; machine
  acceptors within the level; the emergency stop.
- The V27 probe, run first: where the atomic claim fails, autonomous claims stay
  off and the ADR is amended in place.
- Acceptance: "Claims and the directive", "Autonomy controls (D15)", "State machine"
  (the work-protocol rows).
- Done when: two concurrent claims on test-repo settle to one winner; `take` on
  a closed parent reopens, schedules, creates steps and claims the first one, in
  one prompt; a machine claim is refused at `off` and at a Risk above the level; a
  regression test shows `take` prompting.

**R6. The skill, the command, the client bindings, the plugin and the connector
check.** Opus 5.5, `high`. About 700 lines.

- The skill `github-issues` (D11): every issue action through the command, reading
  the repository's configuration at runtime, holding no vocabulary; the hand-off to
  `dev-file-upstream` for a repository outside PA's.
- The command's remaining surface for the skill (create, edit, comment, relate,
  ask PA).
- The guard and command bindings for Claude Code, Codex and Antigravity: `apply`
  allowlisted exactly, `claim`, `release`, `request-review`, `complete` and
  `split` allowed by name, `take` and `migrate` always prompting (D11). These are
  protection changes: the harness review guidelines apply (P0 if a refusal is lost).
- The build step that generates the PA Marketplace plugin with `github-issues` and
  `dev-file-upstream`, and the `./dev check` drift check; a harness repository
  loads only the core's copy.
- The connector check (V31): whether each chat client's GitHub connector can create
  issues and set types and fields.
- Acceptance: "The `github-issues` skill", "Contract and clients" (the three
  clients, no local model).
- Done when: the skill runs each action on test-repo from Claude Code; PA runs the
  same from Codex and confirms one escalation for `apply`; a regression test shows
  `take` and `migrate` prompting in each client binding; the drift check fails on
  an edited copy.

**R7. Migration and templates.** Sonnet 5.5, `high`. About 700 lines. Can run beside
R5.

- `migrate` (D14): the legacy mapping as one-time input, batches with read-back, the
  conflict list, the blocker handling; `adopt-check` (D14 §1), which fails without the
  native features and reports a configured `in_review_status_id` that is not one of the
  repository's `started` statuses (build `statuses.Adapter(definitions, in_review_id=...)` and report its `UnknownStatus`, #276).
- `harness/templates/`: the four issue forms with dropdowns and `config.yml` (D12),
  the creation contract, a starter `.github/issue-triage.json`.
- `harness/core.files` (add the guide and every other triage path);
  `docs/harness-core.md` ("Core or workshop"); `docs/protected-main.md` (the area
  source); the guide's "design, not implemented" notice removed.
- Acceptance: "Budgets and adoption" (migration and adoption rows), "Classification"
  (migration and form rows).
- Done when: `adopt-check` on test-repo and on pa-agent-kit prints a complete report
  and fails on a deliberately missing native feature (fixture); `migrate` moves one
  batch on test-repo and reads it back; `./dev sync` into a scratch consumer brings
  every triage path.

**R8. The two Actions jobs.** Sonnet 5.5, `high`. About 600 lines.

- `harness/templates/issue-triage.yml`: the triggers (including the weekly `schedule`), the
  `judge` and `reconcile` jobs and the permissions of D11; the sweep runs `reconcile` alone,
  at most 50 issues per run, and `adopt-check` and `queue owner` report one silent for more
  than 8 days; the `setup` step that validates variables;
  `anthropics/claude-code-action` pinned by SHA, with D16 §7's flags; the daily cap
  count; concurrency with `queue: max`.
- Tests: actionlint, `check-pins`, `tests/test_workflows.py` cases for permissions
  and for no `vars.*` in a `run:` step.
- After PA installs the workflow in test-repo: the "Actions" acceptance rows live;
  probes V10, V11, V14, V21 to V24 written into the ADR's "Verify" table; failures
  filed as findings or handled by the documented fallback.
- Acceptance: "Actions", "Cost (D16)" (model rows).
- Done when: the workflow passes every offline check; every "Actions" row is green
  on test-repo; the daily cap stops a model run at the limit; the cost review
  covers Actions runs.

**R9. Backtest and 10 reviewed live decisions.** Sonnet 5.5, `high`. Size: fixes only.

- The backtest over ha-config and pa-agent-kit, in `mode: propose` (D14 §4): wrong
  closures, overwritten human values, precision per scorer band and cost.
- Ten live decisions, each reviewed by PA.
- Acceptance: "Budgets and adoption" (the backtest row).
- Done when: the report is in the PR; PA has reviewed ten live decisions; every
  failure is filed as a finding or fixed.

**R10 (#246). Gate and production.** Opus 5.5, `high`. Closing session.

- The backtest gate checked (no wrong closure, no overwritten human value, an
  acceptable cost); the `mode: apply` PR; the ADR moved to Accepted; ha-config and
  network-config adoption filed as issues in those repositories, linked to #166
  (cutover there: D14 §5 and §6).
- Done when: every finding is closed; the gate numbers are in the PR; PA merges
  and #166 closes.

## 4. Dependencies

A session starts only after the PRs of the sessions it depends on are merged.

```mermaid
graph LR
  R0 --> R2
  S1[S1.1, S1.2 built] --> R1 --> R2
  R2 --> R3 --> R4 --> R5 --> R6
  R4 --> R7 --> R8
  R4 --> R8
  PA[PA's install] --> R8
  R6 --> R9
  R8 --> R9 --> R10
```

| Session | Depends on | Can run beside |
|---|---|---|
| R0 | PA's approval of 2026-12-12 | R1 |
| R1 | S1.1 (built) | R0 |
| R2 | R0, R1 | — |
| R3 | R2 | — |
| R4 | R3 | — |
| R5 | R4 | R7 |
| R6 | R5 | R8 |
| R7 | R4 | R5 |
| R8 | R4, R7, PA's install of the workflow | R6 |
| R9 | R6, R8 | — |
| R10 | R9, every finding | — |

## 5. Session prompts

Paste each prompt into a fresh session in the main checkout, started with the
command of its profile (2.5).

### R1 (#233)

`claude --model sonnet --effort high`

```
/goal Issue #233 is done per its "Done when" list, proven in a ready PR with live read outputs from folotp/test-repo, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R1 (issue #233) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R1). Add the seven reader operations of ADR D11 to harness/lib/github_read.py (labels, issue-timeline, issue-relationships, issue-development, issue-fields, planning-statuses, repo-variable) with the read budget, tested on recorded responses under tests/fixtures/issue_triage/. Then run each operation live on folotp/test-repo through ./harness/github-read claude (read-only), including a cross-repository blocked_by target, and record what V5, V7, V12 and V30 learn in the ADR's "Verify" table. Any GraphQL field that GitHub does not return as documented is a finding (plan §1.2). Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### R2 (#234)

`claude --model opus --effort high`

```
/goal Issue #234 is done per its "Done when" list, with the five fixture bundles proven, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R2 (issue #234) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R2). This is the trust boundary: ADR D8 and D10's marker rule are invariants, and untrusted text must never widen what the writer does. Build `evidence` and `evidence --for-model`, the revision hash, the summary marker (the newest valid summary from a machine identity wins; spoofs are reported), trust (the owner, machine identities, everyone else an outsider), provenance, the judgment projection, input_hash, the duplicate scorer, sanitization and the outsider's stub summary. Create the five fixture issues of the plan's R2 gate on folotp/test-repo (as the claude bot; the outsider's issue needs PA: ask), record their bundles, and prove the gate. No model runs. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment.
```

### R3 (#235)

`claude --model sonnet --effort high`

```
/goal Issue #235 is done per its "Done when" list, including a state-enumeration test with exactly one state per combination and a replay test of every D4 row, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R3 (issue #235) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R3). Derivation of ADR D3's nine states through one status adapter, inconsistent combinations, review evidence, the D17 readiness stub and next_actor, D4's rows as guarded transitions with refusal of anything else, the versioned plan prompt and schema (byte-stable) and plan validation with scope withholding, the D10 summary layout in English, PA's assignment rule (including the Backlog status restore), `preview`, `queue` (`queue owner` is the assignee:@me list) and `lint`, and the reconcile planner for both modes (D9). No code path may write. Prove it on the five test-repo fixture issues. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment.
```

### R4 (#237)

`claude --model opus --effort high`

```
/goal Issue #237 is done per its "Done when" list, with every listed D4 row run live on folotp/test-repo in both modes and an idempotent second run, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R4 (issue #237) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R4). `apply` is the only writer: re-read, write, read back, pending/done records, the scope of D9 (the issue and its links), PA as the only assignee ever written, proposals as text only. Add relationships and duplicates per ADR D7 (numeric ids resolved by the writer, cycle checks, cross-repository blocked_by and local tracking issues, post-checks, row 13) and the parent and step rows of D5 that do not create issues. Writes run as one wrapped command, ./harness/gh-token.sh claude -- harness/issue-triage apply …, against folotp/test-repo only. Use /verify to keep the live recipe in the repository. Any GitHub behaviour that differs from the ADR is a finding; do not work around it silently. Finish with /dev-run-ci-locally, /simplify, /code-review high, the PR and the handoff comment.
```

### R5 (#239)

`claude --model opus --effort high`

```
/goal Issue #239 is done per its "Done when" list, with a regression test proving take still prompts, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R5 (issue #239) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R5). Start with probe V27 on folotp/test-repo: two concurrent createLinkedBranch calls on one issue. If it fails, autonomous claims stay off and you amend ADR D6 in place. Then build claim (the atomic branch creation), release, request-review, complete (row 10, the failure cap, the Fix and Redeploy steps created by the command), split, take, the question for PA, scheduling attribution and stale claims per ADR D4 to D6, and the autonomy controls of D15: the effective level from the autonomy key and TRIAGE_AUTONOMY read before every claim, fail closed, machine acceptors within the level, never approve_untrusted. The harness review guidelines in AGENTS.md apply: no refusal may be lost. Prove the two-claim race and `take` on folotp/test-repo with /verify. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### R6 (#240)

`claude --model opus --effort high`

```
/goal Issue #240 is done per its "Done when" list, with a regression test per client proving take and migrate still prompt and a drift check that fails on an edited plugin copy, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R6 (issue #240) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R6). Write the core skill `github-issues` with /skill-creator's guidance for the description: every issue action through the issue-triage command, the repository's configuration read at runtime, no vocabulary in the skill, a hand-off to dev-file-upstream for a repository outside PA's. Add the command surface it needs, the guard and command bindings for Claude Code, Codex and Antigravity per ADR D11 (apply allowlisted exactly, take and migrate always prompting), the build step that generates the PA Marketplace plugin with github-issues and dev-file-upstream, and the ./dev check drift check. Check each chat client's GitHub connector (V31) and record the result. No model runs locally. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment, which tells PA to run the same from Codex.
```

### R7 (#241)

`claude --model sonnet --effort high`

```
/goal Issue #241 is done per its "Done when" list, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R7 (issue #241) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R7). `migrate` per ADR D14 §3 with the legacy mapping as one-time input, `adopt-check` per D14 §1 (the App permission baseline is #224's, not yours), the four issue forms with dropdowns and config.yml per D12, the creation contract and a starter configuration in harness/templates/; list every triage path in harness/core.files; update docs/harness-core.md, docs/protected-main.md and harness/issue-triage.md. Run adopt-check on folotp/test-repo and on this repository and paste both reports; run one migrate batch on test-repo. Prove the sync by running ./dev sync into a scratch consumer. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### R8 (#243)

`claude --model sonnet --effort high`

```
/goal Issue #243 is done per its "Done when" list, with actionlint, check-pins and the workflow tests green and the Actions rows proven on folotp/test-repo, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R8 (issue #243) of harness/docs/issue-triage-implementation-plan.md (§2, then §3 R8). harness/templates/issue-triage.yml per ADR D11 and D16 §7: permissions: {} by default, the judge and reconcile jobs' permissions exactly, setup outputs as the only expression input, claude-code-action pinned by full SHA, queue: max, the owner-only issue_comment trigger and the weekly schedule, whose sweep runs reconcile alone (no model, at most 50 issues). Add workflow tests. The handoff comment gives PA the exact /dev-run-with-owner-token step to install the workflow and the variable in folotp/test-repo; once PA has installed it, drive the "Actions" acceptance rows live, reading every run with /dev-read-github-actions-log, run probes V10, V11, V14 and V21 to V24 and write each result into the ADR's "Verify" table. Use /dev-file-upstream only with PA's approval. Finish with /dev-run-ci-locally, /code-review high, the PR and the handoff comment.
```

### R9 (#245)

`claude --model sonnet --effort high`

```
/goal Issue #245 is done: the backtest of ADR D14 §4 has run on ha-config and pa-agent-kit, its report is in a ready PR, PA has reviewed ten live decisions, and Codex is handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session R9 (issue #245) of harness/docs/issue-triage-implementation-plan.md (§2, §3 R9). Replay triage over closed and open issues of both repositories in mode propose, compare each proposal with what PA decided, and report wrong closures, overwritten human values, precision per duplicate-scorer band and cost (queue --json --cost). Then run ten live decisions and ask PA to review each. File every failure as a finding; fix only what is small. The handoff comment tells PA whether the gate of D14 §4 is met.
```

### R10 (#246)

`claude --model opus --effort high`

```
/goal Issue #246 is done: the backtest gate of ADR D14 §4 is measured and met, every sub-issue of #166 except this one is closed, and the mode-apply PR is ready, with Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session R10 (issue #246) of harness/docs/issue-triage-implementation-plan.md (§3 R10). Check the backtest and the ten reviewed decisions against the gate. If the gate fails, file findings and stop. Otherwise open the PR that sets mode apply and moves the ADR to Accepted, and file the ha-config and network-config adoption issues in those repositories, linked to #166. The handoff comment tells PA that merging closes #166 and that autonomy beyond triage continues in #268.
```

## 6. What PA does between sessions

| When | PA's step | Command |
|---|---|---|
| After every session | Read the PR and Codex's review; merge | `/steward` on the PR while it waits |
| Before R2 | Open one issue on test-repo from an account that is not a collaborator, for the outsider fixture | — (candidate) |
| Before R2 | Create the Risk field (Low, Medium, High) and make it Public, next to Priority | `/dev-run-with-owner-token` |
| R5, R6 | Run "fix #n now" from Codex and confirm one escalation for `apply` | — (candidate) |
| Before R8 | Install the workflow and the `TRIAGE_AUTONOMY` variable in test-repo | `/dev-run-with-owner-token` |
| Before R9 | The Incident type; status descriptions; the `folotp/.github` forms repository; the saved view; the workflow and variable in pa-agent-kit | `/dev-run-with-owner-token` |
| R9 | Review the ten live decisions | — |
| R10 | Give the explicit "go" and merge the `mode: apply` PR | — |
