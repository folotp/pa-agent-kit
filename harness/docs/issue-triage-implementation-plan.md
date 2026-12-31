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

**The plan was aligned with harness ADR 0007 on 2026-12-14**
([#298](https://github.com/folotp/pa-agent-kit/issues/298); ADR 0001, Appendix A
row 92; the impact assessment is on #166). R5 was built without `take`'s approval,
which R6 wires to its `ask` row; section 4 gives the order, with the ADR 0007
sessions each one waits for.

**Antigravity is an approved exception** (PA, 2026-12-23; ADR 0001 D11, Appendix A
row 95). Triage is delivered without it: its checks moved from R6 to
[#404](https://github.com/folotp/pa-agent-kit/issues/404), which is not a sub-issue of #166, and GA5 (#304) no longer blocks R6.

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
Review: cleanup (<binding>): <changes or none>; local review <level>: <n> fixed, <n> filed; Codex: <outcome per §2.3>
Findings: #<a>, #<b> (or none)
ADR 0001: <decisions edited in place, or unchanged>
Next: R<x> is unblocked once PA merges #<n>
PA: <what is left for PA>. Next step: <the one exact step, by its /dev- command, or "candidate: …">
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
2. Check the session issue and its open blockers, including the ADR 0007 session
   issues it is blocked by. A blocked session does not start: report the blocker.
3. Create the worktree from an up-to-date `main`, as `AGENTS.md` describes:
   `~/Developer/Worktrees/pa-agent-kit/triage-r<n>`, branch `feat/triage-r<n>`.

**GitHub access.** Every session uses plain `gh` as `folotp-agent`, with the login the
session already has ([GitHub access guide](../github-access.md)). The prompts call it
"the session's GitHub access".

**Local sessions only.** Triage's evidence reads and the claim are GraphQL, which a
Claude Code cloud session cannot send (ADR 0007, G1). Every session runs in a local
Claude Code or Codex session on PA's Mac.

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
- No model runs outside the Actions judge job (ADR D16), except in R9's backtest
  replay (D16 §7). A session's tests replay recorded plans.

### 2.3 Done

A session is done only when it can prove it. Every session's "Done when" list
includes these, in addition to its own items:

- `./dev check` and `./dev ci` pass (skill `/dev-run-ci-locally`);
- the session's acceptance IDs have passing tests, and the coverage check shows
  the new count;
- the review policy, at the tier the session's section states (below);
- the PR is open as the session's identity (the bot until GA9, the agent account
  after), with Conventional Commits, `Closes #<session issue>` and `Refs #166`,
  the evidence for each "Done when" item and the review summary in its body;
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

#### The review policy

Every session ends with the review policy of the
[GitHub access plan, §2.3](github-access-implementation-plan.md#23-review-policy),
steps 1 to 4 (checks, cleanup, review at the session's tier, Antigravity's
fallback), whose commands come from `docs/protected-main.md`, "Client bindings";
then the PR, the Codex rule above and the handoff comment.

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

Each session names a profile from the [cross-client planning guide](../model-selection/plan-sessions-across-ai-clients.md#profiles)
and its review tier. Use the guide to configure the named client.

### 2.6 Skills

| Skill | Used in |
|---|---|
| `/goal` | Every session prompt starts with one: the session's "Done when" as a condition the session keeps working toward. Its Codex part points to the Codex rule in 2.3 and never makes the goal wait on PA. If your client has no `/goal`, the line still states the done condition |
| `/dev-run-ci-locally` | Every session, before the commit and before the push |
| `/simplify` (or the client's cleanup binding) | Every session, before the review |
| `/code-review high` or `medium` (or the client's review binding) | Every session, at its tier |
| `/verify` | Live sessions (R5, R6, R8): build, run and keep the recipe |
| `/dev-read-github-actions-log` | R8, R9, and any red CI check |
| `/dev-harness-sync` | R10, for the consuming repositories |
| `/dev-file-upstream` | A `V` probe that shows a GitHub defect worth reporting: the agent prepares the post, PA publishes it (ADR 0007, decision 5) |

## 3. Sessions

The sizes are estimates of changed lines, tests included. A session's gate is
inside its "Done when". About 6,500 lines remain in the whole of triage, out of
about 9,700 before the simplification.

**R0. Apply the simplification.** Profile C. Done on 2026-12-12 (this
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

**R1 (#233). Reader.** Profile C. About 600 lines.

- The seven operations of ADR D11 in `harness/lib/github_read.py`: `labels`,
  `issue-timeline`, `issue-relationships` (its targets include those of
  `blocked_by` links, in this repository or another), `issue-development`,
  `issue-fields`, `planning-statuses`, `repo-variable`; paging and the read budget
  (ADR 0001's engineering limits). `pr-readiness` belongs to #218.
- Tests on recorded responses; a live smoke run of each operation on
  `folotp/test-repo` (read-only), including a cross-repository `blocked_by` target.
- Probes recorded in the ADR's "Verify" table where the reads answer them: V5 (read
  side), V7, V12, V30 (read side).
- Acceptance: "Budgets and adoption" (read budget).
- Done when: every operation returns the documented shape on test-repo; the
  budget refusal is tested.

**R2 (#234). Evidence, provenance, sanitization and the scorer.** Profile A.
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

**R3 (#235). Rules, next actor, summary, the assignee queue and lint.** Profile C. About 700 lines.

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

**R4. Writer.** Profile A. About 900 lines.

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

**R5 (#239). Work protocol and autonomy controls.** Profile B, tier Sensitive. Local,
any client. About 900 lines. Done on 2026-12-16; the text below is the scope it was
built to.

Paused on 2026-12-14 before its PR (handoff on #239): V27 passed (test-repo#102); the
command surface, Risk and pause checks, attribution, stale claims, step reservations
and the failure cap are built; 355 triage tests and `./dev check` were green. Open: a
fresh review of the fixes made after the first one, and `take`'s approval, which
that review found an agent could answer. ADR 0007 settles it (row 92), so R5 resumes
without it:

- Rebase the worktree on `main`, keeping its D6 refinements (released-branch
  suffixes, step reservations, `take --reset-claim`) beside row 92.
- `take` keeps its logic and offline tests (AT-CD-13), with no prompt and no TTY
  check, but its command entry is not registered: R6 registers it behind its `ask`
  row, so `main` never carries a `take` that runs unapproved.
- One agent identity (D6): any session of the claim's identity may continue,
  release or complete it (AT-AU-09); the agent account never accepts what it
  claimed or evidenced (AT-AU-05).
- Acceptance: "Claims and the directive" and "Autonomy controls (D15)", except the
  rows pending under R6; "State machine" (the work-protocol rows).
- Done when: two concurrent claims settle to one winner (done, V27); a machine claim
  is refused at `off` and at a Risk above the level; `take` is not a registered
  subcommand; the post-review fixes have had a fresh review at tier Sensitive.

**R6 (#240). `take`'s approval, the skill, the command, the generated plugin and the
connector check.** Profile A, tier Sensitive. Local only, Claude Code only
(profile A has no Codex mapping), with PA present to answer prompts. About 800 lines. Runs after R5, R7 (which builds
`migrate`) and GA9 (#308), whose dependencies include GA3's policy. Antigravity is
out of scope (#404).

- `take` and `migrate`: register their command entries; the `ask` rows for `take` and `migrate` are in
  ADR 0007's policy and rendered by GA3 for Claude Code and Codex. Those rows list only
  the direct paths. Nothing asks PA for an interpreter
  (`python3 harness/issue-triage take 5`) or for `./dev x harness/issue-triage take 5`:
  no rendered rule matches them and the guard lets them pass (checked on 2026-12-24).
  So R6 first covers every form that runs either command, in the policy file where a
  client's rule can express the form and in the guard where it cannot, and only then
  registers the commands. Its regression test fails when either row is lost or changes,
  or when a form escapes (AT-CD-16). No rule is
  rendered for Antigravity, so the guard refuses both commands there, in every form
  that runs them, with a message that names the queue and #404 (AT-CD-23). A closed issue reopens
  only when the approved command says so (AT-CD-11). Where an `ask` cannot reach PA,
  block P's fallback queues the request through R5's question for PA (AT-CD-15).
  Live: `take` on the disposable parent test-repo#107 prompts once, creates its two
  steps, claims the first, prints a brief of 40 lines or fewer, and a second run
  duplicates nothing (AT-CD-08, AT-CD-12, AT-AU-08). Which modes reach PA is GA3's
  probe G11; R6 does not repeat it.
- The skill `github-issues` (D11): every issue action through the command, reading
  the repository's configuration at runtime, holding no vocabulary; the hand-off to
  `dev-file-upstream` in GA7's form (the agent prepares, PA posts, the agent reads
  back and links).
- The command's remaining surface for the skill (create, edit, comment, relate,
  close, reopen, duplicate; `split`, `claim`, `release`, `complete` and `ask` exist
  since R5), on the session's own credential; its refusal under the GraphQL limit
  (AT-CC-13); every subcommand but `take` and `migrate` an `allow`, with no
  escalation in Codex (AT-CC-03). The session itself runs in Claude Code, so
  AT-CC-03 is checked from a short local Codex session on the same branch, which PA
  starts.
- The build step that generates the PA Marketplace plugin with `github-issues` and
  `dev-file-upstream`, and the `./dev check` drift check; a harness repository loads
  only the core's copy.
- The connector check (V31): whether each chat client's GitHub connector, acting as
  the agent account, can create issues and set types and fields (not Antigravity's,
  #404).
- ADR 0001 D6 and the guide (`harness/issue-triage.md`) describe the result.
- Acceptance: the rows pending under R6 in `tests/triage_pending.py`.
- Done when: the live `take` above; the skill runs each action on test-repo from a
  local session; Antigravity is refused `take` and `migrate`, proven offline by the
  guard's tests; the drift check fails on an edited copy; V31 is recorded.

**R7 (#241). Migration and templates.** Profile C, tier Normal. Local, any client.
About 700 lines. Done on 2026-12-16.

- `migrate` (D14): the legacy mapping as one-time input, batches with read-back, the
  conflict list, the blocker handling. Like `take` in R5, its command entry stays
  unregistered (R6 registers both behind their `ask` rows); the live batch runs
  through a workshop recipe fixed to `folotp/test-repo`, beside
  `tools/workshop/live_triage_work.py`; `adopt-check` (D14 §1), which fails without the
  native features and reports a configured `in_review_status_id` that is not one of the
  repository's `started` statuses (build `statuses.Adapter(definitions, in_review_id=...)` and report its `UnknownStatus`, #276). `adopt-check` checks no credential (ADR 0007 owns access).
- `harness/templates/`: the four issue forms with dropdowns and `config.yml` (D12),
  the creation contract, a starter `.github/issue-triage.json` whose
  `machine_identities` lists the agent account and `github-actions[bot]`.
- The adoption steps of `adopt-check` and the guide: PA's own acts (D14 §2) as steps
  the agent prepares (a link or the exact setting); the workflow as the agent's PR.
- `harness/core.files` (add the guide and every other triage path);
  `docs/harness-core.md` ("Core or workshop"); `docs/protected-main.md` (the area
  source); the guide's "design, not implemented" notice removed.
- Acceptance: "Budgets and adoption" (migration and adoption rows), "Classification"
  (migration and form rows).
- Done when: `adopt-check` on test-repo and on pa-agent-kit prints a complete report
  and fails on a deliberately missing native feature (fixture); `migrate` moves one
  batch on test-repo and reads it back; `./dev sync` into a scratch consumer brings
  every triage path.

**R8 (#243). The two Actions jobs.** Profile C, tier Sensitive (a workflow's
permissions). Local, any client. About 600 lines. Runs after R7 and GA9 (#308);
related to GA8 (#307).

- `harness/templates/issue-triage.yml`: the triggers (including the weekly `schedule`), the
  `judge` and `reconcile` jobs and the permissions of D11; the sweep runs `reconcile` alone,
  at most 50 issues per run, and `adopt-check` and `queue owner` report one silent for more
  than 8 days; the `setup` step that validates variables;
  `GH_TOKEN: ${{ github.token }}` in the environment of each step that runs a triage
  command, because GA9 (#308) sends every API request through `gh`, which needs it in
  Actions;
  `anthropics/claude-code-action` pinned by SHA, with D16 §7's flags; the daily cap
  count; concurrency with `queue: max`. The secrets follow GA8's inventory.
- Tests: actionlint, `check-pins`, `tests/test_workflows.py` cases for permissions
  and for no `vars.*` in a `run:` step.
- The install in test-repo is the agent's PR (a workflow change is an `ask`, ADR 0007
  decision 4), made from a separate checkout of `folotp/test-repo` (under
  `~/Developer/Worktrees/test-repo/`), since branches and PRs are written only in the
  current checkout's repository; PA merges it; PA sets `TRIAGE_AUTONOMY` from the exact setting the
  handoff gives. Then the "Actions" acceptance rows live; probes V10, V11, V14, V21 to
  V24 written into the ADR's "Verify" table; finding #291 re-checked with
  `GITHUB_TOKEN` and the agent account; failures filed as findings or handled by the
  documented fallback.
- Acceptance: "Actions", "Cost (D16)" (model rows).
- Done when: the workflow passes every offline check; every "Actions" row is green
  on test-repo; the daily cap stops a model run at the limit; the cost review
  covers Actions runs; #291 has its answer.

**Installation in pa-agent-kit, before R9.** Tier Sensitive (a workflow's
permissions and the trusted identities). Not a session: two steps, in this order.

1. **Migrate the old labels** (D14 §3). `bug` becomes Bug, `enhancement` becomes
   Feature, and `priority:high`, `priority:medium` and `priority:low` become High,
   Medium and Low. The agent previews the whole migration without writing. After PA's
   yes to it, `migrate` runs in batches of at most five issues, each behind its
   prompt, and the result is read back. A type or priority that is already set is
   never overwritten, and every other label stays. `migrate` handles issues only, and
   it retires a label only when no issue or pull request carries it. The same yes
   therefore covers removing the old labels from the pull requests that carry them,
   which the agent does with `gh api` before the retirement. This step comes first,
   so that its changes start no triage run.
2. **Install the workflow.** `.github/workflows/issue-triage.yml` is the template with
   this repository's core path (`harness/`, not `.harness/`); a test refuses any other
   difference except the pinned action versions, which Dependabot raises only in the
   workflow. The same PR adds the old bot accounts to `machine_identities` (PA,
   2026-12-30), because they wrote many of the older issues. `mode` stays `propose`.
   Before PA merges it: the `CLAUDE_CODE_OAUTH_TOKEN` Actions secret exists, and the
   `TRIAGE_AUTONOMY` variable is `off`.

- Done when: no issue or pull request carries one of the five old labels and they are
  retired; the workflow is on `main` and its first run is read.

**R9 (#245). Backtest and 10 reviewed live decisions.** Profile C, tier Normal.
Local, any client. Size: fixes only.

- The backtest over a sample of issues from ha-config and pa-agent-kit, in
  `mode: propose` (D14 §4): wrong closures, overwritten human values, precision per
  scorer band and cost. Past types and priorities are not scored: PA finds them
  unreliable.
- The replay may run the model locally on PA's Mac, about 45 runs in one sitting (the
  exception of D16 §7). It writes nothing to GitHub.
- PA marks each proposal right or wrong on ten live decisions in pa-agent-kit and on
  10 open ha-config issues.
- Acceptance: "Budgets and adoption" (the backtest row).
- Done when: the report is in the PR; PA has marked the ten live decisions and the 10
  ha-config proposals; every failure is filed as a finding or fixed.

**R10 (#246). Gate and production.** Profile B, tier Sensitive. Local, any client.
Closing session.

- The backtest gate checked (no wrong closure, no overwritten human value, an
  acceptable cost); the `mode: apply` PR; the ADR moved to Accepted, with every
  reference to ADR 0007 true of `main` (GA9 merged); ha-config and network-config
  adoption filed as issues in those repositories, linked to #166 (cutover there:
  D14 §5 and §6).
- Done when: every finding is closed; the gate numbers are in the PR; PA merges
  and #166 closes.

## 4. Dependencies

A session starts only after the PRs of the sessions it depends on are merged.
`GA<n>` are the sessions of the [GitHub access plan](github-access-implementation-plan.md)
(ADR 0007, #298).

```mermaid
graph LR
  R0 --> R2
  S1[S1.1, S1.2 built] --> R1 --> R2
  R2 --> R3 --> R4 --> R5 --> R6
  R7 --> R6
  GA9 --> R6
  R4 --> R7 --> R8
  GA9 --> R8
  R8 --> R9 --> R10
  R6 --> R10
```

| Session | Depends on | Can run beside |
|---|---|---|
| R0 to R5, R7 | Done | — |
| R6 (#240) | GA9 (#308); R5 and R7 are done | R8, R9 |
| R8 (#243) | GA9 (#308); R4, R7 and GA8 (#307) are done | R6 |
| R9 (#245) | R8, then the installation in pa-agent-kit (section 3) | R6 |
| R10 (#246) | R6, R9, every finding | — |

## 5. Session prompts

Paste each prompt into a fresh local session started with its profile (2.5), in the
client it names. A client without `/goal` reads the first line as the done
condition. The prompts of R1 to R5 and R7, which are done, are in git history.

### R6 (#240)

Local only, Claude Code only, with PA present to answer prompts. Profile A.

```
/goal Issue #240 is done per its "Done when" list: take is registered behind its ask row with a regression test for the take and migrate rows, take ran live on folotp/test-repo#107 with one prompt answered by PA and no duplicate on a second run, the github-issues skill runs each action on folotp/test-repo, take and migrate are refused in Antigravity by a tested guard rule, the command refuses cleanly under the GraphQL limit, the plugin drift check fails on an edited copy, V31 is recorded, in a ready PR, and Codex is handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R6 (issue #240) of harness/docs/issue-triage-implementation-plan.md (§1, §2, then §3 R6). Read ADR 0001 D6, D11 and rows 92 and 95, harness ADR 0007's building block P, its initial policy and probe G11. The harness review guidelines in AGENTS.md apply: no refusal may be lost. Register the command entries of take and migrate and add the regression test that fails when the policy's take or migrate row is lost, is anything but ask, or misses a form that runs the command. The rows of main miss two forms, an interpreter (python3 harness/issue-triage take) and ./dev x: cover every form before you register the commands, in the policy file where a client's rule can express it and in the guard where it cannot; edit no rendered binding by hand. Antigravity is an approved exception (ADR 0001 D11, row 95): make the guard refuse take and migrate there, in every form that runs them, with its regression test (AT-CD-23), and run no live check in it (#404). Queue a take that cannot reach PA through R5's question for PA. Run take live on folotp/test-repo#107 with /verify (PA answers the client's prompt), then a second run. Write the core skill github-issues with /skill-creator's guidance for the description: every issue action through the issue-triage command on the session's own credential, the configuration read at runtime, no vocabulary, and the hand-off to dev-file-upstream in its ADR 0007 form. Add the command surface it needs (§3 R6 lists it, with close, reopen and duplicate), its refusal under ADR 0001's GraphQL limit, the build step that generates the PA Marketplace plugin with github-issues and dev-file-upstream, and the ./dev check drift check. Ask PA to check each chat client's GitHub connector (V31), except Antigravity's, and record it. Ask PA to start a short local Codex session on this branch for AT-CC-03. Update ADR 0001 D6 and harness/issue-triage.md. No model runs locally. Finish with the plan's review policy (§2.3) at tier Sensitive, the ready PR and the handoff comment.
```

### R8 (#243)

Local, any client. Profile C.

```
/goal Issue #243 is done per its "Done when" list, with actionlint, check-pins and the workflow tests green, the workflow installed in folotp/test-repo through a PR PA merged, the Actions rows proven there and #291 answered, in a ready PR, and Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Implement session R8 (issue #243) of harness/docs/issue-triage-implementation-plan.md (§1, §2, then §3 R8). harness/templates/issue-triage.yml per ADR D11 and D16 §7: permissions: {} by default, the judge and reconcile jobs' permissions exactly, setup outputs as the only expression input besides GH_TOKEN: ${{ github.token }} in the environment of each step that runs a triage command (gh needs it), claude-code-action pinned by full SHA, queue: max, the owner-only issue_comment trigger and the weekly schedule, whose sweep runs reconcile alone (no model, at most 50 issues); the secrets as GA8's inventory (#307) says. Add workflow tests. Install the workflow in folotp/test-repo as your PR there, from a separate test-repo checkout under ~/Developer/Worktrees/test-repo/ (branches and PRs are written only in the current checkout's repository; a workflow change is an ask, harness ADR 0007 decision 4) and give PA, in the handoff, the PR to merge and the exact TRIAGE_AUTONOMY setting to make. Once PA has done both, drive the "Actions" acceptance rows live, reading every run with /dev-read-github-actions-log, run probes V10, V11, V14 and V21 to V24 and write each result into the ADR's "Verify" table, and re-check finding #291 with GITHUB_TOKEN and the agent account. A GitHub defect worth reporting goes through /dev-file-upstream, which PA posts. Finish with the plan's review policy (§2.3) at tier Sensitive, the ready PR and the handoff comment.
```

### R9 (#245)

Local, any client. Profile C.

```
/goal Issue #245 is done: the backtest of ADR D14 §4 has run on ha-config and pa-agent-kit, its report is in a ready PR, PA has marked ten live decisions in pa-agent-kit and 10 proposals on open ha-config issues, and Codex is handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session R9 (issue #245) of harness/docs/issue-triage-implementation-plan.md (§1, §2, then §3 R9). Replay triage in mode propose over a sample of closed and open issues of both repositories, and report wrong closures, overwritten human values, precision per duplicate-scorer band and cost (queue --json --cost). Do not score past types and priorities: PA finds them unreliable. The replay may run the model locally on PA's Mac, about 45 runs in one sitting (ADR D16 §7, the only exception), and writes nothing to GitHub. Quote no private content of ha-config in this public repository: counts and issue numbers only. Then run ten live decisions in pa-agent-kit and ask PA to mark each right or wrong, with the proposals for 10 open ha-config issues. File every failure as a finding; fix only what is small. Finish with the plan's review policy (§2.3) at tier Normal, the ready PR and the handoff comment, which tells PA whether the gate of D14 §4 is met.
```

### R10 (#246)

Local, any client. Profile B.

```
/goal Issue #246 is done: the backtest gate of ADR D14 §4 is measured and met, every sub-issue of #166 except this one is closed, and the mode-apply PR is ready, with Codex handled per plan §2.3 (satisfied when Codex did not start within 2 minutes, or its findings are handled within two rounds, or the rest is listed for PA).

Run session R10 (issue #246) of harness/docs/issue-triage-implementation-plan.md (§1, §2, then §3 R10). Check the backtest and the ten reviewed decisions against the gate. If the gate fails, file findings and stop. Otherwise check that every statement of ADR 0001 about harness ADR 0007 is true of main, open the PR that sets mode apply and moves the ADR to Accepted, and file the ha-config and network-config adoption issues in those repositories, linked to #166, with no private content quoted here. Finish with the plan's review policy (§2.3) at tier Sensitive, the ready PR and the handoff comment, which tells PA that merging closes #166 and that autonomy beyond triage continues in #268.
```

## 6. What PA does between sessions

ADR 0007 removes the owner token: each step below is PA's own act in GitHub, which
the session before it prepares (a link, a PR to merge or the exact setting).

| When | PA's step | Command |
|---|---|---|
| After every session | Read the PR, the review summary and Codex's review; merge | — |
| Before R2 | Open one issue on test-repo from an account that is not a collaborator, for the outsider fixture | — (candidate) |
| Before R2 | Create the Risk field (Low, Medium, High) and make it Public, next to Priority | — (candidate) |
| R6 | Answer the live `take`'s prompt; check each chat client's connector (V31), except Antigravity's; start a short Codex session for AT-CC-03 | — (candidate) |
| R8 | Merge the agent's workflow PR in test-repo; set `TRIAGE_AUTONOMY` there | — (candidate) |
| Before R9 | The Incident type; the `folotp/.github` forms repository; the saved view; in pa-agent-kit, set the variable to `off`, approve the label migration, then merge the workflow PR | — (candidate) |
| R9 | Mark the ten live decisions and the proposals for 10 open ha-config issues right or wrong | — |
| R10 | Give the explicit "go" and merge the `mode: apply` PR | — |
