# 0001 — Issue triage and the issue state machine in the harness core

- **Status:** Accepted on 2027-01-01, when triage goes to production in
  pa-agent-kit (session R10 of the
  [implementation plan](../issue-triage-implementation-plan.md), #246). Until
  then it was Proposed and edited in place (PA, 2026-12-07 and 2026-12-10).
  From now on it is append-only: a changed decision is a new ADR. D11, D13 and
  D16 §3 are amended by [0009](0009-triage-started-on-request.md) (triage
  started on request has its own daily limit), and D16 §4 by
  [0011](0011-the-judge-sees-earlier-comments.md) (the judge sees every trusted
  comment). D13 and D16 §7 and §10 are also amended by
  [0012](0012-room-for-the-judge-to-finish-its-answer.md) (the turn and output
  limits). It replaces
  the former records 0001, 0002 and 0003. Those three were Accepted but had not
  shipped. PA merged them into this record on 2026-12-07, as the owner's
  exception described in
  [`docs/adr/README.md`](../../../docs/adr/README.md) ("Append-only
  convention"). Numbers 0002 and 0003 are retired. Their text stays in git
  history and on #166.
- **Date:** 2026-12-07, simplified in place on 2026-12-12 (Appendix A, rows
  62 to 88), aligned in place with harness
  [ADR 0007](0007-github-access-identities-and-approvals.md) on 2026-12-14
  (row 92); the Antigravity exception added on 2026-12-23 (row 95); accepted
  on 2027-01-01 (row 102)
- **Deciders:** PA (repository owner)
- **Amends:** root
  [ADR 0003](../../../docs/adr/0003-same-behavior-in-every-client-and-session-kind.md),
  by adding the approved exception X26 ([D11](#d11-execution), "Antigravity")
- **Consulted:** Codex, author of the first design; Claude, author of the
  revised designs, the spikes #177 and #187, the field probes and this record;
  a review panel of agents over three rounds (see "Review")

## Summary

Triage prepares issues, and the owner decides what gets implemented. Agents
implement what the owner scheduled, within a ceiling the owner sets.

- **Principles.**
  - Deterministic code wherever a rule gives the right answer; a model
    wherever judgment improves the result.
  - All model judgment runs in GitHub Actions, the same for every client.
    Sessions run only the deterministic command and the shared issue skill.
  - Skills come before agents, and an agent never carries policy.
  - Autonomy is in v1 (D15). Features for outside contributors are deferred
    unless autonomy needs them.
- **Fixed writer.** A deterministic writer classifies each issue (native type,
  the Priority field, area labels) and records its relationships and its
  state. A model is used only where judgment is needed, in one small bounded
  call in Actions (D16).
- **State.** It lives in native GitHub data: the status, the assignee, "blocked
  by" links, sub-issues and fields. From these, triage derives one of nine
  states, and each state names who acts next (D3).
- **The assignee means "it's PA's move".** The writer assigns PA when the move
  becomes PA's and unassigns PA when it passes on. The assignment is also the
  notification (D10). PA's whole queue is `assignee:@me`.
- **Summary comment.** Each issue has one comment that opens with a plain
  headline: who acts next, and what to do.
- **Scheduling.** Triaged issues wait in Backlog. The owner moves an issue to
  Todo, which schedules it.
- **"Fix issue #n now"**, said to a session, runs every step after PA's yes
  to one client permission prompt (D6).
- **Multi-step work** is a parent issue with sub-issues: design, implement,
  deploy, verify, fix. Agents create the steps through the command. Each PR
  closes its own sub-issue, and the parent closes when every step is done (D5).
- **Autonomy.** The Risk field, three stop levels and machine acceptors are v1
  features (D15). Merging, incidents and deployment belong to
  [#268](https://github.com/folotp/pa-agent-kit/issues/268).

The owner's actions, and where each one happens:

| Action | Where |
|---|---|
| See what waits for me | The saved view `assignee:@me` |
| Schedule (Todo) | The issue's status, or a board card |
| "Fix #n now" | A session |
| Apply a proposed priority | The issue sidebar |
| Answer a question | A comment on the issue |
| Read the headline | The summary comment |

Tables meant for operators (commands, configuration keys, variables, the
cheat sheet) live in [`harness/issue-triage.md`](../../issue-triage.md),
which is normative for its synced version. This record holds the decisions.

Map of the decisions:

| Group | Decisions |
|---|---|
| Placement | D1 |
| Vocabulary | D2 |
| States and transitions | D3, D4 |
| Work structure | D5 |
| Claims and directive | D6 |
| Relationships | D7 |
| Trust | D8 |
| Writer and proposals | D9 |
| Attribution, summary, notification | D10 |
| Execution | D11 |
| Forms, views and Projects | D12 |
| Configuration | D13 |
| Adoption | D14 |
| Autonomy and what is out of scope | D15 |
| Cost | D16 |
| Connection points | D17 |

## Context and problem statement

PA wants one issue-triage capability for every repository that uses the
harness core ([#166](https://github.com/folotp/pa-agent-kit/issues/166)),
from Claude Code, Codex and Antigravity, and from a GitHub Action. It has to:

- validate or assign the type, priority and areas;
- close exact duplicates;
- record relationships;
- keep a state machine that separates what waits for PA from what an agent
  can implement, with PA in control of the queue;
- support autonomous agents that implement low-risk work within a ceiling;
- share one core across `pa-agent-kit` (public), `ha-config` and
  `network-config` (private, Free plan), and unknown consumers, while each
  repository can extend it.

The design was built on #166 in steps:

- designs v1 to v3;
- a review (R1–R20);
- PA's decisions (Appendix A);
- spikes #177 and #187;
- live probes;
- a three-round panel review;
- the simplification of 2026-12-12 (Appendix A, rows 62 to 88).

Facts that shaped it:

1. **Issue fields became available for personal accounts** (2026-11-11). PA
   created GitHub's defaults: Priority (Urgent, High, Medium, Low), Effort,
   Start date and Target date.
2. **Field visibility.** A Restricted field is hidden from the agent Apps on
   a public repository. PA made Priority Public on 2026-12-07, and the bot now
   reads #166's value (Medium).
3. **Spike #177.** gh-aw is rejected.
4. **Spike #187.** The agent Apps cannot write, or list, a user-owned
   Project.
5. **v3 §14 probes** (2026-12-04): used in D3, D6, D7 and D10.
6. **ADR logs per component**
   ([#189](https://github.com/folotp/pa-agent-kit/issues/189)). This record
   stays in the workshop (`harness/docs/adr/`) and is not synced.
7. **Field write probes** (2026-12-07, fixtures `folotp/test-repo` #26–#30,
   closed).
   - The bot reads field definitions, option IDs and `visibility` through
     `repository.issueFields`. `user.issueFields` is refused.
   - It writes values directly, through `setIssueFieldValue`, or through
     REST with a numeric `field_id` and the option name. Other fields stay
     untouched, and `delete: true` clears a value.
   - The timeline records `issue_field_added` and `issue_field_removed`.
8. **The legacy labels did not work as state** (2026-12-12). In ha-config,
   none of its 20 `blocked-upstream` issues ever had the label removed, all 7
   closed ones still carry it, and none links to its upstream. Native links
   and fields replace them (D3, D14).

## Decision drivers

- **Native first.** Use GitHub's native features unless there is a good
  reason not to.
- **The owner controls the implementation queue.**
- **Low cognitive load.** Nobody should have to remember how triage works.
  - GitHub itself says what to do: the headline, the assignee queue and saved
    views.
  - Names are plain.
- **One shared vocabulary and a clear next actor.**
- **Human decisions survive.** The exceptions are listed (D10).
- **Public repositories.** Untrusted text never widens what the writer may
  do, never becomes anyone's instructions, and never triggers unbounded model
  runs.
- **A fixed core, configured at the edges.**
- **Cost of every execution.**
  - Native features first, deterministic code second, AI only for judgment.
  - The cheapest suitable model, a bounded and scripted call, and no tools.
- **The same behaviour in every client and session kind.** Model judgment is
  not local, so no client has a different path (AGENTS.md). One approved
  exception: Antigravity (D11, row 95).
- **No credentials of its own** (PA, 2026-12-08; row 92). Triage creates and
  stores no credential. GitHub access uses only:
  - in sessions, local and cloud, in every client: the **agent account**
    (`folotp-agent`) through the session's own credential (harness
    [ADR 0007](0007-github-access-identities-and-approvals.md), Option D; the
    transition is that ADR's [plan](../github-access-implementation-plan.md),
    §2.1);
  - the official Claude App, through Claude Code workflows, existing or new:
    their Claude Code step acts with the Claude App's permissions, and they
    share the existing `CLAUDE_CODE_OAUTH_TOKEN` secret;
  - the `GITHUB_TOKEN` that GitHub issues to each Actions job and revokes at
    its end, which nobody creates or stores. The triage workflow's
    deterministic job writes with it, as `github-actions[bot]`;
  - #268's acceptor App, in Actions only, once #268 builds it (D15).

  **No credential of PA's** exists in any session or automation (ADR 0007,
  decision 3). **PA's acts** in this record (owner settings, the pause
  variable, the forms repository) are ADR 0007's `pa` class: the agent
  prepares a link or the exact setting, and PA does it in GitHub.
- **GitHub's limits.**
  - Issues have no conditional write.
  - Relationship writes take the numeric REST `id`, not the number.
  - Some writes are dropped silently: an unenabled field, an unassignable
    assignee, a type set without push access.
  - GitHub changes statuses on its own (D3).
  - REST search ignores `field.` and refuses `status:`.
  - Free private repositories do not enforce rulesets.
- **Harness and credential limits.**
  - Core scripts use the Python 3.9 standard library.
  - Codex's default local sandbox has no network (ADR 0007, G5). The core's
    permission profile admits GitHub's two hosts, so a command needs no
    escalation, and only the `ask` rows of the core's GitHub policy prompt.
  - The reader uses the session's own credential (ADR 0007's effect on
    [0006](0006-cross-repository-issue-work-and-reads.md)).
  - **A Claude Code cloud session sends no GraphQL** (ADR 0007, G1; root
    ADR 0003's exception X16). The reader's evidence operations and the
    claim's `createLinkedBranch` are GraphQL, so **triage's commands refuse
    there**, naming that exception, and write nothing; the skill keeps its
    REST actions (create, comment, relate). This is the only statement of
    the limit; the rest of this record cites it as "the GraphQL limit".
  - `CLAUDE_CODE_OAUTH_TOKEN` is meant for Claude Code itself, not for
    direct API calls.

## Considered options

| Choice | Options | Chosen |
|---|---|---|
| Phase | (a) eight `state:` labels; (b) labels mirrored to statuses; (c) **native status, assignee, relationships and fields**; (d) native only, no assignee | c |
| Who schedules | (a) triage; (b) triage with veto; (c) **the owner** | c |
| Multi-step work | (a) one issue; (b) always split; (c) **split when needed, by agents** | c |
| Priority | (a) labels; (b) **the owner's Priority field, default options**; (c) the field renamed P0–P3 | b |
| PA's move | (a) labels; (b) a field; (c) **the assignee** | c |
| Areas | (a) **labels**; (b) a field | a |
| Proposals | (a) **text only**; (b) native suggestions; (c) gh-aw | a |
| Review states | (a) one per deliverable; (b) **one `in-review` state, the deliverable says what is reviewed** | b |
| Claims | (a) comment records with a settle delay; (b) **the atomic creation of the issue's linked branch** | b |
| Triggers | (a) issue events plus a `pull_request` fan-out; (b) issue events plus a daily sweep that may call a model; (c) **issue events, the owner's comments, #218's dispatch and a weekly sweep with no model** | c |
| Where judgment runs | (a) the session's model; (b) pinned local subagents; (c) **Actions only** | c |
| Extension | (a) **fixed core, configured edges**; (b) pluggable states | a |

## Decision outcome

### D1. Placement and documents

| Part | Owner | Path | Synced |
|---|---|---|---|
| Policy constants: states, transitions, categories, rubric, trust, reason codes, headline phrases, thresholds, engineering limits | Core | `harness/lib/issue_triage/` | Yes |
| Fixed command | Core | `harness/issue-triage` (`#!/usr/bin/python3 -IB`) | Yes |
| Reader operations | Core | `harness/lib/github_read.py` | Yes |
| The shared issue skill `github-issues`, and `dev-file-upstream` | Core | `harness/skills/` | Yes |
| The generated PA Marketplace plugin that packages those two skills | Workshop | `plugins/` (built, never hand-edited) | Marketplace |
| Plan prompt and plan schema (versioned, byte-stable) | Core | `harness/lib/issue_triage/` | Yes |
| Operator and extension guide (normative: cheat sheet, commands, configuration, variables) | Core | [`harness/issue-triage.md`](../../issue-triage.md) | Yes, from the implementation PR |
| Starter workflow, configuration, issue forms, creation contract | Core | `harness/templates/` | Yes (templates) |
| This record; the acceptance list | Workshop | `harness/docs/` | No |
| Triage's tests (D17) | Workshop | `tests/test_issue_triage_*.py`, run by `./dev ci` | No |
| Configuration; the pause variable | Repository | `.github/issue-triage.json`; the Actions variable `TRIAGE_AUTONOMY` | No |
| Installed workflow; forms | Repository, or the owner's public `.github` repository for forms | `.github/` | No |

- The implementation PRs:
  - add the core paths to `harness/core.files`;
  - update `docs/harness-core.md` ("Core or workshop") and
    `docs/protected-main.md` (the area source);
  - make `./dev check` compare the guide's tables with the core constants,
    which also drive `explain`.
- The implementation must satisfy
  [`harness/docs/issue-triage-acceptance.md`](../issue-triage-acceptance.md).
  Its documentation includes examples and recovery steps.
- No `.github/issue-triage.json` means triage is inactive, and the check
  passes.
- The plugin is generated from the core's skills by a build step.
  `./dev check` fails when a copy drifts from its source. A harness repository
  loads the core's copy only and never a second one (D11).

### D2. Vocabulary: types, priority and areas

**Types.** The configuration maps each enabled native type to a core
category:

| Category | Meaning | Readiness evidence | PA's account |
|---|---|---|---|
| `defect` | Behaviour violated, or a live system failed | Reproduction or observed impact | Bug, Incident |
| `change` | A new or changed capability | The problem and the outcome wanted | Feature |
| `work` | Chores, maintenance, migrations, investigations | A scope | Task |
| `unmanaged` | Not triaged here | None | none |

- PA adds the native type **Incident** in GitHub's settings, from the
  agent's prepared steps (ADR 0007's `pa` class). Incident response itself
  belongs to #268 (D15).
- Classification follows design v1:
  - by the requested outcome;
  - a type only when the evidence supports exactly one;
  - conflicting evidence flagged;
  - every type write read back.
- An enabled type with no mapping does not refuse the configuration. Its
  issues become PA's move (reason `unmapped-type`), and `adopt-check` warns.
- Triage has no code for the legacy type labels. The migration converts them
  once (D14).

**Priority.** It is always the owner's single-select field **Priority**, with
GitHub's default options (PA, 2026-12-07). A label-based priority is not part
of the design. The design v1 rubric becomes the option descriptions:

| Option | Former | Scheduling decision |
|---|---|---|
| Urgent | P0 | Interrupt current work: immediate material harm, or an essential function unavailable without a workable alternative |
| High | P1 | Ahead of ordinary work: substantial impact, a material blocker, or a deadline with a concrete consequence |
| Medium | P2 | The normal course of work: value established |
| Low | P3 | When capacity permits: limited impact, flexible timing, or a good workaround |

- Triage sets a missing priority only on clear evidence. It never changes a
  human-set one; instead it proposes the change in the headline (D9).
- Managed fields are **Public** in a public repository. `adopt-check`
  requires `visibility: ALL` there.
- The writer:
  - resolves field and option IDs itself;
  - writes one field at a time through `setIssueFieldValue`;
  - never calls `PUT` and never POSTs an empty array;
  - reads every write back.
- Triage does not touch Effort, Start date or Target date.

**Risk** is a second owner's single-select field, with the options Low,
Medium and High. It exists for autonomy (D15). Only a value the owner set
counts. Triage proposes a value in the summary and never writes one.

**Areas** are per-repository labels, configured with path prefixes or
directory patterns. Areas also label PRs, and fields are owner-wide, so a
field does not fit. The writer never adds a label that does not exist.

### D3. State model

**Statuses.**

| Kind | Statuses |
|---|---|
| Open | Backlog (not scheduled), Todo (scheduled), In progress, In review |
| Closed | Done, Not planned, Duplicate |

Statuses are matched by `id` or `category`, never by name, through one
adapter. In progress and In review share GitHub's `started` category, so the
configuration may name the In review status id (`in_review_status_id`, PA's
decision, 2026-12-13, #276); the adapter then matches it by that id and takes
the other `started` status as In progress. Without the key the adapter takes
the two in the order the repository lists them (In progress first) and refuses
any other layout: a `started` category that does not hold exactly two
statuses, or a pair listed In review first, derives "unknown status" and the
issue becomes PA's move (`inconsistent`). A configured id that is not one of
the two `started` statuses derives the same way, and `adopt-check` reports it.

**Native features are required** (PA, 2026-12-08). Triage runs only where
GitHub offers native issue statuses, issue types and issue fields, in
user-owned repositories: an organization-owned repository fails
`adopt-check` in v1, since nothing maps an organization to the people who
schedule, accept and receive notifications.
`adopt-check` fails without them, and triage stays inactive there. No
fallback is designed or built for repositories without them.

**PA's move and blockers.**

- **The assignee means "it's PA's move."** The writer assigns PA when the move
  becomes PA's, and unassigns PA when it passes on, but only where it made the
  assignment: the summary records that it did. An assignment that a person
  made is never undone by the writer. The assignment means PA's **direct
  action** is needed, so it holds in two places: a question or an exception
  (state `waiting-pa`) and a review (`in-review`, with the owner as next
  actor). An issue to schedule (`ready-to-schedule`) is not assigned: PA pulls
  from the Backlog when PA chooses, so the assignee list stays the short list
  of what needs PA now (PA, 2026-12-13, #237).
- **No hold labels.** The reason of a `waiting-pa` move is a **reason code**
  from the core's table (see "Reason codes" below), recorded in the summary.
  The headline and the "Why" line say it in plain words.
- **PA's answer** is the act the reason names; or a comment, for a question; or
  PA unassigning themself, which means "seen, leave it". The writer records
  the answer, so the same condition is not raised again.
- **A question for PA** is a comment plus the assignment. PA's reply by comment
  unassigns PA and lets the work resume (row 4).
- **Open blocker:** an open native `blocked_by` issue, in this or another
  repository. A parent with open sub-issues derives `blocked` as well. These
  native links are the only blockers: no label stands for one (D7).
- **Triaged:** a valid summary for the current **revision**. The revision is
  the SHA-256 of the normalized title and body: whitespace, checkbox state
  and HTML comments are ignored. The deterministic stub summary of an
  outsider's issue (D8) does not count as triaged.

**Scheduling.** An issue is scheduled when its status is Todo or later. A
scheduling act is recorded only when it comes from one of these:

- the owner, through the status or a board card;
- GitHub, when the owner assigns someone;
- a directive (`take`);
- an agent creating the steps of a parent the owner scheduled (D5): they
  inherit the parent's scheduling;
- an agent returning an already scheduled issue to Todo (`release`, a failed
  verification).

Attribution stays as the guard for autonomy:

- In Actions, use the current `status_changed` sender. An assignment counts
  only when evidence ties it to GitHub's resulting status transition. When an
  unrelated update makes the status delivery stale and the sender can no
  longer be verified, a fresh owner status move is required. The summary
  asks the owner to move the issue to Backlog and then to Todo again.
  The Actions judge skips while the writer would wait for that move.
  An assignment that moves the status sends several deliveries in the same
  second, in any order: `assigned` and `status_changed`. An issue created
  with an assignee also sends `opened`, `typed` and a first `status_changed`
  to Backlog (live, 2026-12-31; #510). While nothing else has updated the
  issue since the assignment, only the delivery of the move to Todo is judged.
  The runs of the others write nothing about an unattributed Todo: a summary
  edit would make that queued delivery stale. Its run then applies row 5.
- Locally, the issue timeline names the actor of the newest status change.
  GitHub's own move (`wasAutomated`) is attributed to the `AssignedEvent`
  stamped within a minute of it: the owner's assignment makes it the owner's
  scheduling act; the writer's recorded assignment of PA makes it the
  writer's own (below). Any other automated move is unexplained. The timeline
  is read from its end; when the read stops at its page limit before it
  reaches that status change, the timeline is incomplete evidence (D11) and
  row 5 neither attributes nor reverts the move (#277, #278).
- Locally, an unexplained Todo counts as the owner's only while the effective
  autonomy level is `off` (D15). Above `off`, it does not: row 5 leaves it
  alone, neither reverting it nor counting it as the owner's act (#289).
- **GitHub keeps no event for a native status change** (live, R4,
  2026-12-13; #289, PA's decision 2026-12-13): neither the GraphQL timeline nor
  REST's events show who set a status, GitHub's own move after an assignment
  included. Locally, every status change is therefore unexplained, and
  `matches_record` cannot hold. The writer finds a move back to Backlog (row
  6) by comparing the status with the one its summary recorded
  (`status_seen`), and counts it as the owner's only at autonomy `off`, as for
  an unexplained Todo. The reader does not ask for the timeline's Projects event
  either: it needs a scope the agent account does not hold, and carries no native
  status (#459). A local run does not attribute a native status change:
  attribution comes only from the Actions `status_changed` sender (R8, if V24
  holds), the writer's own records and GitHub's documented automations (the
  `AssignedEvent` link). Above `off`, an unexplained move is left alone.
- A Todo or later set by anyone else, a machine identity included, is reverted
  by the writer to its previous status, and the move becomes PA's
  (`unauthorized-schedule`).
- **The writer's own assignment of PA** moves a Backlog issue to Todo, because
  GitHub does that when a person is assigned (table below). The writer
  restores the previous status in the same run and records it. A
  `status_changed` event from the writer's identity that matches that record
  is not a scheduling act. Locally, the record is `pa_assigned_by_writer`
  in the summary, and the event is GitHub's move caused by a machine
  identity's assignment of PA: when the restore did not happen, row 5
  restores the status instead of raising a request.

**Derived states.** Exactly one applies: the first rule that matches.

| # | State | Rule | Headline (what the owner reads) |
|---|---|---|---|
| 1 | `closed` | Closed | CLOSED: <reason> |
| 2 | `unmanaged` | The type maps to `unmanaged` | Not triaged here |
| 3 | `waiting-pa` | The summary records an open request to PA, and PA is assigned | YOUR MOVE: <reason in plain words> |
| 4 | `needs-triage` | Not triaged for the current revision, reopened since the last run, or inconsistent | Triage is pending |
| 5 | `blocked` | An open blocker, or open sub-issues | Waiting for: #a, #b (<n> of <m> done) |
| 6 | `ready-to-schedule` | Backlog | YOUR MOVE: schedule it, or close it |
| 7 | `ready-for-implementation` | Todo, no active claim | Scheduled: nobody has started |
| 8 | `in-progress` | Todo or In progress, with an active claim | In progress: <claimant> since <date> |
| 9 | `in-review` | In review, with the review evidence for its deliverable | By next actor (D17): YOUR REVIEW: <what> (#PR, design or result); or "In review: fixing findings"; or "In review: automated review pending" |

The headline phrases are fixed core constants, in English, and they need no
model.

**Review evidence** by deliverable:

| Deliverable | Review evidence |
|---|---|
| `design` | An open, ready design PR, or the design comment recorded by `request-review --artifact` |
| `implementation` | An open, ready, linked PR |
| `verification` | The **latest** result recorded for it is `pass` |
| `operation` | Not reviewed: an owner-performed operation is PA's move (`owner-operation`) once it is scheduled and has no open blocker; while blocked it derives `blocked` |

While the deliverable is not known (the issue has no `## Deliverable` section
and no triage has recorded one), an open, ready, linked PR is the review
evidence: it is what made GitHub set In review. A run that judges the issue not
ready records no deliverable, so this can last several runs (#519).

**Inconsistent combinations.** The writer never creates these, and a run
names each one:

- In progress with an open blocker;
- In progress with no active claim;
- In review without the review evidence for its deliverable;
- a closed issue still assigned to PA by the writer's record.

Each is resolved by D4: reconcile fixes what needs no judgment, and the rest
becomes PA's move (`inconsistent`).

**Deliverables.** Every triaged issue has one:

| Deliverable | Ends when |
|---|---|
| `design` | Its PR merges, or the owner or a machine acceptor closes it after accepting the design comment |
| `implementation` | Its PR merges |
| `operation` | A deployment or a tag push. In v1 the owner performs it and closes it as Done, and the closure is its record. A machine performer belongs to #268. A version-bump PR is an `implementation` |
| `verification` | `complete --result pass`, accepted by the owner or a machine acceptor |

**Verification evidence.** The guide recommends Claude Code's built-in
`/verify` skill to whoever claims a `verification` step, where the repository
has something to run: it builds and runs the change and keeps its recipe in
the repository. The core does not depend on it; `complete` records the result
whatever produced it. How each repository tests is assessed in
[#222](https://github.com/folotp/pa-agent-kit/issues/222).

**Statuses GitHub sets itself** (documented, 2026-11-23). They are actor G.
They happen only when the PR author or the assigner may set statuses.

| Event | Status change |
|---|---|
| A linked draft PR | No status, Backlog or Todo → In progress |
| A ready PR, or a draft marked ready | → In review |
| The last ready PR goes back to draft, closes or is unlinked | → In progress |
| A person is assigned | No status or Backlog → Todo |
| An agent such as Copilot is assigned | No status, Backlog or Todo → In progress |
| An assignment while a ready PR is linked | → In review |
| A reopen | Backlog, unless the reopener chose a status |

Work that GitHub starts this way on an unscheduled issue is reverted, and the
move becomes PA's (`started-before-scheduling`). Every other human status
change by the owner is kept and reassessed. A conflict becomes PA's move
(`conflict`).

**Reason codes.** A core table with one plain-language line per code, and the
act or condition that resolves it (row 4). It is used in the headline, by
`queue owner`, and to avoid re-raising an answered request:

- `unmapped-type`, `owner-operation`, `inconsistent`, `conflict`, `question`;
- `unauthorized-schedule`, `unauthorized-close`, `started-before-scheduling`;
- `untrusted-unreviewed`, `schema-rejected`;
- `pr-merged-after-reopen`, `pr-closed-unmerged`;
- `step-not-planned`, `parent-closed`, `parent-reopened`, `parent-unscheduled`,
  `parent-complete`;
- `blocker-not-planned`, `edited-while-claimed`, `split-changed`;
- `stale-claim`, `repeated-failure`, `pr-merged-unlinked`.

### D4. Transitions

Actors:

- **T:** triage (reconcile or a plan);
- **I:** an implementer (`claim`, `release`, `request-review`, `complete`,
  `take`);
- **O:** the owner, or a machine acceptor holding the capability the row needs
  (D8): `accept_design` or `accept_verification` for row 11;
- **H:** another human, or a machine identity acting outside its role;
- **G:** GitHub.

`explain` prints this table for the synced version. Scheduling rows are keyed
on the **status change and its actor**, from any open state. The other rows
are keyed on the derived state.

The Writes column is what `mode: apply` writes. In `mode: propose`, a T write
that needs judgment becomes a proposal (D9): summary text. Row 2's model plan
is such a write. Rows that undo an unauthorized act (rows 5 and 13), the status
corrections of D3's inconsistent combinations (rows 8 and 11), PA's assignment
and the I rows write in either mode.

| # | From | To | Actor | Writes | Guard |
|---|---|---|---|---|---|
| 1 | new or reopened | `needs-triage` | G | Backlog, or the chosen status | None |
| 2 | `needs-triage` | `ready-to-schedule`, or its derived state | T | Full summary, including the split proposal; Backlog where no status; PA assigned where the move is PA's. An outsider's issue gets the stub summary and row 3 (`untrusted-unreviewed`) | Readiness evidence. A human-written issue gets the model pass (D16); an agent-created one gets deterministic validation and the duplicate check (D7) |
| 3 | any open | `waiting-pa` | T or I | Record the reason code in the summary; assign PA; a question is also a comment | A reason in the table applies, and the summary records no answer to the same condition with unchanged evidence (`inconsistent` is exempt). `stale-claim` after 14 days without activity; `repeated-failure` at 2 failed results of one verification |
| 4 | `waiting-pa` | its derived state | T | Record the answer; unassign PA where the writer assigned them | The reason is resolved: the act its reason code names, a comment by PA on a question, or PA unassigning themself ("seen, leave it"); or its condition no longer holds. An edit alone is not an answer |
| 5 | status none or Backlog | status Todo or later | O, or G by O's assignment; else H, G by someone else, or G from a non-owner's PR | The owner's act: record the scheduler and the revision, unassign PA. Any other: revert to the previous status and row 3 (`unauthorized-schedule` or `started-before-scheduling`). A local run above autonomy `off` leaves an unattributable move alone | The revision equals the analyzed one. A machine identity never schedules |
| 6 | status Todo or later | Backlog | O | Record it. Every open step of a parent returns to Backlog and its claim becomes void (D6). A step with an assignee, a linked branch or an open linked PR also gets row 3 (`parent-unscheduled`) | Unscheduling |
| 7 | `ready-for-implementation`, or any open for `take` | `in-progress` | I `claim`, or I `take` | `claim`: create the issue's linked branch (D6), record the claimant in the summary, In progress. `take`: the directive, Todo, the steps (row 14), then the same claim | `claim`: no active claim, no open blocker or step, and a machine identity stays within the autonomy level and the issue's Risk (D15). `take`: the owner's directive after a permission prompt |
| 8 | `in-progress` | `ready-for-implementation` | I `release` | Record the release in the summary: the branch stays and stops counting as a claim; Todo | None |
| 9 | `in-progress` | `in-review` | I `request-review [--artifact <url>]`, or G (a PR or design PR marked ready), then T | In review; the summary links the evidence | An active claim and the review evidence. A linked PR by a machine identity or the owner records itself as the claim |
| 10 | `in-progress` (verification) | `in-review`, or Todo | I `complete --result pass\|fail --evidence <url>` | `pass`: the result, In review. `fail`: the result, Todo, the claim released; the implementer creates the "Fix" Bug step through the command, and a "Redeploy" `operation` step where the repository needs one, under the parent, both Todo | An active claim; evidence for both results. At 2 failed results of one verification, no step is created and row 3 applies (`repeated-failure`) |
| 11 | `in-review` | `closed` (Done), or `in-progress` | O (closes, or sets In progress for rework), or G (merge, or PR back to draft or closed unmerged), then T | Done: record the PR or acceptance, unassign PA. Rework: In progress. A changes-requested review changes only the next actor (D17) | Design: merged, or accepted by O. Implementation: merged. Verification: closed by O, never by the identity that claimed it or produced its evidence. Rework needs an active claim; else row 3 (`pr-closed-unmerged`) |
| 12 | any open | `needs-triage` | T | Mark the revision stale | The revision changed. Claimed: status kept and row 3 (`edited-while-claimed`). A scheduled parent whose proposed split changed: row 3 (`split-changed`) |
| 13 | any | `closed`, or `needs-triage` | O, H, G, T | A closure: unassign PA. An exact duplicate (D7): Duplicate with `duplicate_issue_id`. A Done closure by H: reopen with the previous status and row 3 (`unauthorized-close`). A duplicate closure whose post-write check fails: reopen and explain. A linked PR merged after a reopen, with the issue still open: row 3 (`pr-merged-after-reopen`); a claimed branch merged with no PR link: row 3 (`pr-merged-unlinked`) | Not planned and Duplicate closures by H stay. A Done closure counts only from the owner, a merge (row 11) or a machine acceptor |
| 14 | parent and its steps | `closed` (Done), `blocked`, or `waiting-pa` | T, or I `split` | `split`: create each step from the parent's recorded split (the implementer's command): summary, Todo, sub-issue link, `blocked_by` order; open steps in Backlog return to Todo instead. The parent closes when every step is Done or Duplicate (in `mode: propose`: a proposal and row 3, `parent-complete`) | Scheduled by O or a directive; revision unchanged; no active claim on the parent. A step Not planned: row 3 (`step-not-planned`). A parent reopened after its last step closed: row 3 (`parent-reopened`). A parent closed with open steps: row 3 (`parent-closed`) on each |

The writer refuses any other transition. A repository may make a row
stricter, never add one.

### D5. Work structure, pull requests and auto-close

**Parent and sub-issues** (PA, 2026-12-07).

- The parent is the outcome, and it stays open until verified. It has no
  deliverable of its own.
- Triage proposes a split when the work has a design step, needs several
  PRs, or needs a step after merge (deploy, verify). The split goes into the
  parent's summary: each step's title, deliverable, scope, acceptance
  criteria and order.
- Small work stays a single issue, and its PR closes it.
- **The writer never creates issues** (PA, 2026-12-12). Agents create the
  steps and the Fix steps through the command (`split`, `complete`), from the
  recorded split, once the owner scheduled the parent. Triage's Actions jobs
  only write the issue and its links. Before creating missing steps, an
  implementer reserves the source and split revision through GitHub's unique
  ref creation. Concurrent runs cannot create separate copies of the same
  steps. The reservation is an unlinked ref under `triage-reservations/`.
  On interruption, a retry can reuse steps that already exist. The step
  reservation records its run and has the claim transitions' lease (D6,
  #317). A stopped split, and a verification's Fix and Redeploy steps with
  their `complete`, are adopted the same way (#318).
- **Finding the steps that exist** (#318). Each step's first line is a stable
  marker naming its source and step. The source's summary records the steps
  that a finished run created (`generated.steps`). It also records, with
  their commits, the step reservations that run's lookup covered and whose
  holder could no longer write when the scan began: its own, one with its
  stop marker, or one past its lease (`generated.settled`). A ref made again
  under a settled name is a new run, and it is unsettled.
  - A lookup reads the recorded and linked steps in one read.
  - Whenever an unsettled reservation of the step group exists, it also
    reads the issue list newest first. It reads back to the intent commit
    of the oldest such reservation, less one minute, and at most two pages.
    That window is the only place where a create the summary does not record
    can be, including one whose response was lost.
  - A reservation with its stop marker sent no write and created nothing, so
    it is not counted. Neither is the run's own reservation.
  - A step of the same source found outside the current plan (another
    plan's) is recorded too, so settling its reservation never hides it.
  - A candidate counts only with a machine author. It is reused only with
    the recorded title, scope and native type. Two issues with one marker
    of the source refuse, whether the marker is in the current plan or not.
  - A scan that cannot reach back within two pages is incomplete. When every
    step is already proven by the record or a link, the run goes on and
    settles nothing, so the duplicate check stays pending. Otherwise the run
    refuses. Before the reservation it refuses without writing. After it,
    the run has sent no write, so its stop marker lets a retry adopt the
    reservation at once.
  - An unsettled reservation that keeps the window too long, such as one
    made before this record existed, stays with PA. Once PA has checked what
    its run created, PA deletes that ref, and it no longer bounds the scan.
- `claim` refuses any parent with a recorded split: the work is in its steps.
  For an uncreated split it points to `split` or `take`.
- **Inheritance.** Each step records its own scheduling in its summary: the
  parent's scheduling, and the parent's number. Unscheduling the parent
  cascades (row 6).
- **A failed verification** has the implementer create the Fix and Redeploy
  steps (row 10), under the verification's parent, or as top-level issues when
  it has none. **The failure cap stays:** at 2 failed results of one
  verification, no more steps are created and the move becomes PA's.
  Triage never writes code: the fix is done by whoever claims the Fix step.
- The parent derives `blocked` while steps are open. A step's `closed` event
  makes the same run reconcile its parent (row 14).

**Pull requests.**

- A PR is **linked** when GitHub records the link (a closing keyword or a
  Development link) and it targets the default branch of the same
  repository.
- **A merged linked PR closes its issue in every repository** (PA,
  2026-12-07). The repository setting "Auto-close issues with merged linked
  pull requests" stays on (V15). With sub-issues, each PR closes its own
  step, and a design PR closes the design step.
- Agent PRs link the issues they close: one or more managed issues, each
  scheduled, fully delivered by the PR, not claimed by another identity,
  and not a parent with a split (PA, 2026-12-08; D17). Partial work cites
  `Refs #n`, which never closes. An agent never writes a closing
  keyword for any other issue, in a PR title, body or commit message.
  Enforcing this, the exemption list and PR review belong to
  [#218](https://github.com/folotp/pa-agent-kit/issues/218).
- An outsider's linked PR is listed only. It counts neither for the state nor
  for claims.
- Triage reads a linked PR's state (open, closed, draft, merged) and head
  SHA from GitHub. Everything else about its review comes only from #218's
  readiness function (D17).

### D6. Claims and the owner's directive

**A claim is the atomic creation of the issue's linked branch** (PA,
2026-12-12), through `createLinkedBranch`. The core derives the branch name
from the issue number and recorded releases, so two claimants try to create
the same ref. V27 on folotp/test-repo #102 returned one link and one
`linkedBranch: null` response. An independent read found one linked branch.
A null result ends the attempt before any claim record or status write,
even when the winning ref is visible in a subsequent read.

1. **Preconditions** of `claim`:
   - `ready-for-implementation`;
   - the revision is unchanged;
   - no open blocker or step, and no uncreated split;
   - no active claim, and no open linked PR or branch;
   - the issue's author is the owner or a machine identity;
   - for a machine identity, the autonomy level allows the issue's Risk (D15).
2. **Create the branch.** Win: record the claimant (client, identity, branch)
   in the summary, and set In progress. Lose: stop.
3. **Active claim:** the issue's linked branch that is not recorded as released.
   - A linked PR by the owner or a machine identity, recorded by row 9, is also
     an active claim, until it closes or merges.
   - A claim ends when its branch is deleted, its PR closes or merges, it is
     released, the issue is closed or reopened, the owner moves the issue to
     Backlog or back to Todo, or the parent is unscheduled.
   - **Claim checkpoint** (#319). A reopen or an owner reset is read from the
     timeline after the claim's start. A long-running claim keeps that
     evidence through a checkpoint in the summary's claim, `checked`. It
     records that a complete read found no reopen and no attributed owner
     reset from the claim's start to `through`. It also keeps the newest
     status change, the assignment that caused it and PA's newest
     assignment, as GitHub returned them. It is proposed only from a read
     that reached the newest status change. The next read stops at the later of the claim's start and
     `through`, and attributes a status change from the checkpoint when the
     newer events hold none. The checkpoint is stored with the summary
     text. It is advanced only after a read that held more than one page past
     the current horizon. A repeated run's summary text therefore does not
     change, and the checkpoint adds a summary edit at most once per page of
     new events. It is never advanced past a reset or a reopen. A
     window that is still longer than six pages after the checkpoint is
     incomplete evidence.
4. **Release** is recorded in the summary. The branch stays available for
   the next implementer and no longer counts. Since an existing ref cannot
   win an atomic creation, a later claim uses the next deterministic suffix
   (`issue-42-2`, then `issue-42-3`). The previous branch remains linked as
   released work.
5. **Staleness.** A claim with no activity for 14 days assigns PA
   (`stale-claim`). It is never released automatically.

App bots cannot be assignees (V29). The agent account, a user, could be
one but never is: the assignee means PA's move (D3). The branch and the
summary are the claim's record.

**One agent identity** (ADR 0007). Every client acts as the agent account,
so the claim records the client beside the identity, for attribution only.
Any session of the agent account may continue, release or complete its
claim; the atomic branch creation still lets only one session win it. The
agent account never accepts what it claimed or evidenced (D8, D15).

**Transitions of a claim, and their recovery** (R5, #320; #317). A release,
`request-review`, `complete`, `ask` and `take --reset-claim` change a claim
in several writes. One claim snapshot (the claim generation and the summary's
transition counter) admits one transition at a time. The command reserves
it through GitHub's unique ref creation,
`triage-reservations/issue-<n>-transition-<hash>`, before its first write.
Its final summary save advances the counter or ends the claim. The next
transition then reserves a new name.

- **The reservation records its run.** The ref points at an intent commit
  that names the issue, the operation, the identity and the client. A random
  nonce keeps two runs' commits distinct, since git names a commit by its
  content (the live replay found two adopters sharing one). The commit
  reuses the default branch's tree, so it changes no file. GitHub's commit date
  starts a 10-minute lease. That is far above a command's run time, and long
  enough for GitHub's reads to settle a write whose response was lost.
- **A resumer tells three cases apart**, with one read of the reservation's
  refs:
  - *active*: the lease is running and no stop marker exists. It refuses and
    names the time to retry.
  - *stopped before any mutation*: the holder wrote `<ref>-stopped` because
    it sent no write after its win. The resumer adopts at once.
  - *stopped with writes*: the lease has passed. The resumer adopts and
    resumes from what the issue shows.

  Adoption is itself a unique ref creation (`-recovery-1` to `-recovery-3`),
  so two resumers still have one winner. It is open only to the holder's
  identity. A reservation that names another identity, one with no intent
  commit (made before #317), and a chain whose every recovery stopped go to
  PA.
- **Resuming never replays an unconfirmed write.** The adopter reads the issue
  after the lease and sends only the writes whose effect is absent. A status
  move is confirmed by the timeline: the holder identity's change from the
  status the summary recorded, after the summary or the recorded result, with
  the reservation still present. A stop marker counts only at the holder's
  own commit. An
  interrupted release finishes without its status write, and a failing
  `complete` creates its Fix step after its confirmed move to Todo. A move by
  PA, or one that GitHub's history cannot attribute, stays with PA, as does a
  passing result that may be PA's rework decision.
- **The adopter fences the holder.** Its first write saves the summary with
  a history line naming the recovered ref. While a run holds an issue's
  reservation, it re-reads the summary before every save and every hand-off
  write (the question, PA's assignment, the status). A holder that resumes
  after the lease, such as on a Mac that slept, therefore stops at its next
  write. The window left is one write that the holder had
  already checked, which belongs to the same transition and is idempotent:
  the same window as a race with PA.

**"Fix issue #n now"** (PA, 2026-12-07; row 92). The session runs
`issue-triage take <n>`, which **always needs PA's yes**: `take` is an `ask`
row of ADR 0007's policy, so the client asks PA before it runs, and that yes
is the directive. The command holds no prompt of its own, since an agent
that controls the terminal could answer one (#239). The recorded directive
is the client's assertion of PA's yes, not a proof: client rules are early
warnings (ADR 0007), as the terminal prompt was. The rendered rule covers each
form that a client's rule can express (a direct path, `python3`, `./dev x`), and
the guard covers every other spelling (row 96).
Where an `ask` cannot reach PA, block P's fallback applies: the session
comments the request on the issue and assigns PA. `migrate` follows the same
rule, and neither command is registered before its `ask` row is rendered in
Claude Code and Codex. Antigravity has no rendered rule yet, so both are refused
there (D11, "Antigravity").

`take` runs no model of its own. When the issue is not triaged for its
revision, the session reads it and asks PA in the chat instead. Then, in one
run, it:

1. reopens the issue if it is closed and the approved command says so (the
   session asks PA in the chat first);
2. records the directive (client, time) and sets Todo, which counts as
   scheduling;
3. creates or re-schedules the steps (row 14), unless the owner says no
   split;
4. claims the first unblocked step, or the issue itself;
5. prints a brief of 40 lines or fewer: scope, criteria, deliverable, branch,
   claim.

`take` reports each guard that still fails, in the chat, with the owner's
choices. For example, against another active claim: stop, wait, or move the
issue back to Todo where GitHub supplies its owner attribution, or confirm
`take --reset-claim` to void a branch claim explicitly. The reset also
recovers a linked branch whose claimant record was interrupted. An open PR
keeps its claim until it closes. It refuses an outsider's issue. The
`@claude` comment path is not in v1.

### D7. Duplicates and relationships

**Duplicates.**

- Auto-close only an exact duplicate: one older, open issue in the same
  repository, same failure or outcome, all material scope, **both authors
  trusted**.
- Each of these makes a match a proposal instead:
  - extra scope;
  - several targets;
  - a closed precedent;
  - only a shared symptom, mention or similar title;
  - an outsider's issue on either side;
  - a "possibly related" score.

  Two reports of one symptom needing separate fixes are not duplicates. A
  score alone never authorizes a closure.
- Candidates come from the deterministic scorer (D16). The writer records why
  it closed, and links the canonical issue.
- **An agent-created issue skips the duplicate verdict only when its creator
  cited its duplicate candidates** (`## Duplicate candidates`, with each
  candidate, or "none: <why>"). Without the citation it gets the full pass.
- The writer resolves every issue number to its numeric REST `id` itself
  (`duplicate_issue_id`, sub-issue, dependency, "relates to"). It refuses IDs
  from a plan, and requires an open target in the same repository.
- Before writing, it re-reads both issues. After writing, it reads back the
  state, the reason, the status and `duplicateOf`. If the target closed in
  between, it reopens the issue (row 13).
- A pair that a human reopened after a machine closure is never closed again.

**Relationships.**

| Edge | Use |
|---|---|
| Sub-issue | A concrete decomposition |
| `blocked_by` | One must finish first, in this repository or another |
| "Relates to" | Related; native, same repository, read back |

- The writer inspects both ends and the existing parent, checks existing
  edges and cycles, applies once, and reads back both ends. The cycle check
  follows the open blockers only, as far as four issues; a longer or
  unreadable chain makes the edge a proposal.
- Conflicts, cycles and an ambiguous direction go to a proposal.
- An edge to an outsider's issue in this repository is a proposal. Another
  repository's issue is linked when the reader sees it (its author is not
  judged); otherwise the edge is proposed.

**Blockers replace labels.**

- **"Needs an ADR first"** is a blocking decision issue whose deliverable is
  the ADR, linked with `blocked_by`. No `needs-adr` label is used.
- **An upstream blocker on GitHub** gets a native cross-repository
  `blocked_by`. V30 confirms it for a repository outside PA's account. **An
  upstream outside GitHub** gets a local tracking issue as the `blocked_by`
  target. No `blocked-upstream` label is used.
- The writer links a cross-repository edge only where the reader sees both
  ends; otherwise it proposes the edge in the summary.

**Issues that agents create** follow the **creation contract** (PA,
2026-12-07), defined in the core's templates:

- the native type;
- the priority when known;
- `## Scope`, `## Acceptance criteria`, `## Deliverable` and
  `## Duplicate candidates`;
- the relationship links.

The forms use the same headings (D12). The deterministic validation reads
them, so a conforming agent-created issue needs no model. The creating
session runs no triage; the Actions jobs validate it. An issue created through
a chat client's GitHub connection is the agent account's, since the
vendors' connections act as it (ADR 0007): it is agent-created, validated
deterministically when it follows the creation contract and given the full
pass otherwise (D16). It no longer counts as written by PA (row 92).

### D8. Trust and untrusted text

- **Trusted:**
  - the repository owner (OWNER);
  - machine identities, by numeric ID, from the configuration. These are
    GitHub Bots and the agent account (`folotp-agent`, a GitHub User). A
    repository that installs the Actions jobs lists `github-actions[bot]`.

  Everyone else is an **outsider**. Human approvers and outsider tiers are
  deferred (D15).
- **Capabilities.** The owner holds all of them:
  - `schedule`: schedule an issue (D3). Only the owner holds it.
  - `accept_design` and `accept_verification`: accept a design or a
    verification. A **machine acceptor** may hold them in v1, per risk class
    (D15): when the effective autonomy level allows the issue's Risk.
    Two rules are permanent: nobody accepts a step they claimed or whose
    evidence they produced, and no machine identity ever holds
    `approve_untrusted` (reserved for the deferred approval of an outsider's
    issue, which nobody holds in v1).
- **An outsider's issue** gets no model run and no agent work. It gets a
  deterministic **stub summary**, the **stub-and-hold guard** that a public
  repository keeps: "Outsider's issue. Triage does not read it, and no agent
  will work on it. Close it, or file your own issue from it." The move is PA's
  (`untrusted-unreviewed`). `claim` and `take` refuse it, and it is not
  "triaged". Moving it to Todo changes nothing: row 5 treats the move as the
  owner's act, and `claim` still refuses the issue.
- **Evidence.** Every item is provenance-tagged: the owner, a machine
  identity, or an outsider. The model sees only trusted items.
- **An outsider's edit.** GitHub keeps the original author on an issue body
  or a comment, and on a user-owned repository every collaborator can edit
  both. The provenance of a body or comment is therefore the author's,
  unless its **last editor** is not trusted (or GitHub names none): then it
  is an outsider's. An issue body so edited makes the issue an outsider's
  issue (stub-and-hold). A comment so edited is dropped from the judgment
  projection, and a summary so edited is invalid and reported as spoofed,
  so the previous valid summary stands. A trusted editor changes nothing.
  The editor comes from GraphQL (`issue-editor`, `issue-comment-editors`):
  the REST objects carry none.
- **The agent account** (ADR 0007) is a machine identity in every repository
  that uses triage, listed beside `github-actions[bot]`. The three `folotp-*` App
  bots, which wrote PA's agents' issues before the agent account did, are listed in
  pa-agent-kit so that those issues are not an outsider's (PA, 2026-12-30). Anything
  that still acts as one of them is therefore trusted. A bot leaves the list
  when PA no longer needs its issues triaged, or at once if its App's key may be
  in other hands.
- **Sanitization.** It applies to every string the writer posts, quoted or
  model-written:
  - fences longer than any backtick run;
  - markers stripped;
  - @mentions neutralized;
  - closing keywords broken;
  - no outsider's title or link in a stub headline.
- Text is data, never shell input. No `vars.*` value is interpolated into a
  `run:` step.

### D9. Writer, modes and proposals

**Writer.**

- `evidence` builds the full, provenance-tagged bundle for the code.
  `evidence --for-model` builds the **judgment projection**, the only input
  a model sees (D16).
- A plan must pass a strict schema:
  - `additionalProperties: false`;
  - enums;
  - string length caps;
  - an operation-count cap.

  A rejected plan writes nothing, and the move becomes PA's
  (`schema-rejected`).
- **Proposals are text only** (PA, 2026-12-12). A proposal is summary text:
  the type, a label, a closure, relationships, a priority, an assignee. The
  headline carries priority proposals: "Proposed: Priority High (now Medium).
  To apply: issue sidebar › Priority". There are no native suggestions.
- `apply` is the only writer.
  - **Scope.** Writes are limited to the issue and its links. Its operations
    may target only:
    - the run's issue;
    - the existing steps of the run's issue (rows 6 and 14);
    - the run's issue's parent, for row 14;
    - edges incident to the run's issue.

    Everything else is `withheld: out of scope`.
  - **Per write.** It re-reads live state, enforces D4, uses additive and
    removal endpoints, reads every write back, and records status and field
    writes as `pending`, then `done`, in the summary. A value already live is
    not written again. An error answer is not the result: the read-back is
    (GitHub answers HTTP 500 to assignee writes it makes, #291; seen again in R8 with
    `GITHUB_TOKEN` and the agent account).
  - **Assignees.** The only assignee it ever writes is PA (D3). It never
    assigns anyone else.

**Modes.** `mode: propose` (the default) or `apply`.

| Mode | Plan application | Reconcile |
|---|---|---|
| `propose` | Writes only the summary | Writes only what needs no judgment: PA's assignment, the initial Backlog, D3's reverts, and the status corrections that D3's inconsistent combinations call for (In progress without a claim → Todo; In review without review evidence, with a claim → In progress) |
| `apply` | Writes | Writes |

- The explicit operations write in either mode: `take`, `claim`, `release`,
  `request-review`, `complete`, `split`, and row 6 after the owner
  unschedules.
- The command `preview <n>` writes nothing. It doubles as "why is #n here?".

**Direct writes** of the type and the priority carry `rationale` and
`confidence`. A write whose confidence is not HIGH becomes a proposal. Read-back
reports each write as applied or failed.

**No gh-aw** (#177). It is rejected for these reasons:

- a paid API key;
- the symlinked skills;
- actionlint;
- every change needs PA to push and merge;
- no status or "blocked by" outputs;
- write-capable jobs;
- the wrong-issue closure in the replay.

Reconsider when all of these hold:

- a subscription credential is accepted;
- skills are not symlinked, or the checkout can widen;
- actionlint understands its lock syntax;
- a plan can reach a custom job without the built-in writers.

### D10. Attribution, summary, notification and reconciliation

**Attribution.** The last actor of each managed construct:

| Construct | Source |
|---|---|
| Status | The `status_changed` sender in Actions. Locally: the writer's records, GitHub's documented automations, else a human |
| Type | `issue_type_added`, `issue_type_changed`, `issue_type_removed` |
| Field | `issue_field_added`, `issue_field_removed` (V7) |
| Assignee | `assigned`, `unassigned`, compared with the summary's record of PA's assignment |

A human-set value is never changed automatically, except in these cases:

1. PA's assignment removed by D4 row 4, where the writer assigned PA;
2. an unauthorized scheduling reverted (row 5);
3. a parent closed when its steps are done (row 14);
4. a Done closure by someone without the capability, reopened (row 13).

The writer may change its own machine-set values.

**The marker.** One is defined: `<!-- harness-triage:summary v1 rev=N -->`,
alone on the first line of a comment, where `N` is the summary's own count
from 1. A summary counts only from a machine identity resolved by D8.
**The newest valid summary wins**: the one with the highest comment ID, so an edit in place never reorders them. Anything else
that claims the marker, a marker in the issue body included, is ignored,
never folded in, and reported as spoofed (R2). The summary JSON holds
everything else: provenance, directives, claims, releases, results, design
artifacts and the split.

**The summary comment** has one fixed layout, in English:

```
<!-- harness-triage:summary v1 rev=N -->
**<HEADLINE>**
Why: <plain reason; never a code>
Do next: <the one action, and where>
Since: <YYYY-MM-DD>
Proposed: <any proposal, with how to apply it>

| Type | Priority | Risk | Area | Delivers | Steps | Blocked by | Duplicates |
<one row, plain words; who set each value>

Scope … Acceptance criteria … Questions …
History: <dates of the main events>
<details><summary>Details for tools</summary>
state · revision · input_hash · cost counters · JSON (schema 1)
</details>
```

- The headline, "Why" and "Do next" come from the core's fixed phrase table
  and reason codes, so they cost no model.
- The summary is pinned only when no other comment is pinned.
- JSON fields are only added within one schema version.

**Notification** (PA, 2026-12-12). There is no @mention. **The assignment
notifies PA** (V28), and the assignee queue is the list. A question for PA is
a comment plus the assignment (D3). The writer posts no notification comment.

**Idempotency and handoff.**

- A repeated event changes nothing.
- A retry recognises completed steps from live state.
- A fresh session continues from the summary alone.

### D11. Execution

**Local runs.**

- The configuration is read from `origin/<default>`.
- Reads use the session's own credential within the core's read budget.
  "Evidence incomplete" withholds dependent writes.
- Writes run as the agent account through the session's credential, with no
  wrapper (ADR 0007).
  - **`take` and `migrate` are `ask` rows** of ADR 0007's policy, rendered
    into each client (Antigravity: see the exception below).
  - Every other subcommand (`apply`, `claim`, `release`, `request-review`,
    `complete`, `split`, `ask`, the skill's `create`, `edit`, `comment`, `relate`,
    `close`, `reopen` and `duplicate`, the read-only ones) is `allow`.
- **No model runs locally**, except in the one-time backtest replay (D16 §7).
  A session runs the deterministic command and the
  shared issue skill, which calls the command (below).
- **Reader operations** (ten; R1 built seven, PA's record of 2026-12-12, R2 added `user`, and #272 added the two editor reads):
  - `labels`;
  - `issue-timeline` (newest events first, read from the end: a run reads
    back until it reaches the summary's last edit and the newest status
    change, or the claim checkpoint when it is newer (D6, #319), at most six
    pages of 50; a read stopped there is incomplete evidence);
  - `issue-relationships` (sub-issues, parent, blocked by, blocking,
    relates to; every target is `owner/repo#number` with its state, in this
    repository or another, and one the reader cannot see is an explicit
    unreadable entry);
  - `issue-development` (linked PRs and branches, a PR's closing issues);
  - `issue-fields` (definitions and values);
  - `planning-statuses`;
  - `repo-variable` (one Actions variable: the `TRIAGE_AUTONOMY` pause, D15).
  - `user` (one public profile: the numeric ID and type of a machine
    identity that the configuration names by login, D8).
  - `issue-editor` and `issue-comment-editors` (the last editor of the
    issue body and of each comment, D8).

  Not reader operations: `issue-blockers` (`issue-relationships` carries the
  targets of `blocked_by`), `repo-settings` (the `repository` operation covers
  it) and `pr-readiness` (D17, built with #218).

**The shared issue skill, `github-issues`** (PA, 2026-12-12). One skill covers
every issue action: create, edit, comment, relate, split, claim, release, ask
PA, complete, close, reopen, duplicate, and "what is waiting for me"
(`assignee:@me`). Pull-request actions stay with #218.

- **It works in PA's repositories.** For a repository outside them, it hands
  off to `dev-file-upstream`: the agent prepares the post, PA publishes it
  (ADR 0007, decision 5), and the agent reads it back and links the upstream
  issue locally.
- **It reads each repository's triage configuration at runtime**, so it never
  contains the vocabulary. Where a shell exists, it calls the command. In every
  case, the Actions jobs enforce the policy afterwards.
- **Distribution.** The source stays in the harness core. A build step
  generates a PA Marketplace plugin containing `github-issues` and
  `dev-file-upstream`, and `./dev check` fails if the copies drift. A harness
  repository does not load a second copy.
- A chat client's GitHub connector, which acts as the agent account
  (ADR 0007), may create issues and set types and fields (V31). R6 checks
  each client but Antigravity; where it cannot, the skill says so.

**Antigravity: an approved exception** (PA, 2026-12-23; row 95). Triage ships
without its Antigravity checks, because PA has no Antigravity subscription for
now.

| | |
|---|---|
| Difference | `take` and `migrate` are refused in Antigravity, since no rendered rule asks PA there (root ADR 0003, row X18; #401). The skill, "fix #n now" and the connector (V31) are not checked live there |
| Affects | Antigravity sessions only. The Actions jobs, and so all model judgment, are the same for every client |
| What an agent does there instead | It does not run `take` or `migrate`. It queues PA's request (D6: a comment and the assignment), and PA can say "fix #n now" in Claude Code or Codex. Every other subcommand is `allow`, as elsewhere |
| Exit condition | [#404](https://github.com/folotp/pa-agent-kit/issues/404) passes: an `ask` reaches PA in Antigravity (no committed rule can carry it, root ADR 0006; a guard `force_ask` prompt is the candidate), and the live checks are done |

The refusal is code, not only an instruction: the guard makes it for every
spelling of the two commands (AT-CD-23), so that Antigravity never runs them
without PA's yes.

**Actions.** The starter `issue-triage.yml` and `issue-triage-retry.yml` pass
actionlint and `check-pins`. The agent installs them through a PR, since a
workflow change is an `ask` (ADR 0007, decision 4), and PA merges it.
`issue-triage.yml` has **two jobs**: one
deterministic, one for judgment. A weekly sweep runs the deterministic job only.

- **Triggers.**
  - `issues`, with explicit types: `opened`, `reopened`, `edited` (title or
    body), `closed`, `assigned`, `unassigned`, `status_changed`, `typed`,
    `untyped`, `field_added`, `field_removed`;
  - `issue_comment` (`created`), only for the owner's comments: it is PA's
    reply that resumes work (D3);
  - `workflow_dispatch`, with a numeric `issue` input, from the owner,
    #218's review workflow (D17) or the daily retry (below);
  - `schedule`, weekly (PA, 2026-12-12): the sweep, below.

  There is no `pull_request` trigger: PR events arrive through #218's
  dispatch (D17).
- **The weekly sweep.** It runs `reconcile` only, never `judge`, so it calls
  no model and costs only Actions minutes. It lists the open issues, derives
  each one's state, and for any issue whose recorded summary differs from the
  derived state it runs the writer's rows that need no judgment. It raises
  stale claims (row 3, `stale-claim`). It creates no issues. It handles at
  most the core's limit of issues per run: it cuts the open issues, in number
  order, into groups of that size, and the week picks one (PA, 2026-12-30,
  #442). Weeks are counted from a fixed day, so the change of year skips no
  group, and no position is stored. Ordering by last update was dropped: a
  sweep that changes nothing moves no update time, so the same issues came
  back every week. With more than one group, an issue waits as many weeks as
  there are groups. Closing or opening issues can move it between groups, so it
  can then wait longer.
  The sweep resolves the machine identities and lists the duplicate
  candidates once, not for each issue, so that a full group stays within the
  workflow token's hourly request limit (#487). On a rate-limit answer the sweep
  stops, names the issue it was on and those it did not start, and fails.
  The sweep catches what an event missed: a webhook GitHub dropped, or a claim
  that went quiet.

  GitHub disables scheduled workflows in a public repository after 60 days
  without repository activity, and does not say so. `adopt-check` and
  `queue owner` report a sweep that has not run for more than 8 days. A
  dormant public repository has nothing to reconcile, so a lapsed sweep costs
  little.
- **The daily retry of capped issues** (#522; PA, 2026-12-31). When the daily
  cap stops an issue's judgment, `judge` hands "cap reached" to `reconcile`,
  which records the day in the summary (`capped`) and says there when triage
  tries again. A second starter workflow, `issue-triage-retry.yml`, runs each
  day shortly after midnight UTC, when the count resets. It starts
  `issue-triage.yml` through `workflow_dispatch` on the issues that an earlier
  day's cap stopped, longest waiting first, and at most half of the cap (D13),
  so that a backlog leaves the other half to the day's own events. A schema
  repair uses one more call, so a retried issue can use two.
  - Each run it starts is an ordinary run, counted in its own day. An issue
    that the cap stops again keeps its place. What a day does not start waits
    for the next.
  - Only this mark starts a retry, so an issue pending for another reason is
    not judged again because of it. The mark goes when a judgment runs, when
    the issue no longer needs one, or when it waits for PA's move to Todo. A run
    that learns nothing from `judge`, such as the weekly sweep, leaves it.
  - The retry calls no model, writes to no issue and reads no secret. Its one
    job has `contents: read`, `issues: read` and `actions: write`, the last to
    start runs. No job holds both `issues: write` and `actions: write`.
  - It is a file of its own because the check for a silent weekly sweep counts
    the scheduled runs of `issue-triage.yml`: a daily one there would hide a
    sweep that stopped. `adopt-check` reports when the file is missing.
- **Jobs.** The default is `permissions: {}`. Checkouts use the default
  branch with `persist-credentials: false`. A `setup` step turns variables
  into validated, clamped outputs, and only those outputs reach expressions.

  | Job | Permissions | Secrets | Does |
  |---|---|---|---|
  | `judge` | `contents: read`, `issues: read`, `actions: read` | `CLAUDE_CODE_OAUTH_TOKEN`; no `id-token` | First, deterministically and read-only, decides whether D16 needs a model, and counts today's completed judge runs: at the core's daily cap it stops with "cap reached". Then one isolated Claude Code print-mode call, and a plan as output. Group `issue-triage-judge`, `queue: max` (V22), so one runs at a time. Skipped without the secret |
  | `reconcile` | `contents: read`, `issues: write`, `pull-requests: read`, `checks: read` | None | Derives the state; validates the plan's schema and scope; runs the writer (D9); records the `status_changed` sender; reconciles the parent when a step closes. Runs after `judge`, whether or not it ran; the weekly sweep runs it alone |

- **Concurrency.** Per-issue runs use `issue-triage-<number>`,
  `cancel-in-progress: false`, and `queue: max` (V22), so no pending run is
  replaced: a `status_changed` event's sender exists only in that event, and
  it is the proof of a scheduling act (D3). Every run re-derives the whole
  state, so queued runs are idempotent.
- **Other rules.**
  - Failures fail the job.
  - `GITHUB_TOKEN` writes start no runs. App writes are reconciled
    idempotently.
  - Local explicit operations are not serialized with Actions. The atomic
    claim and read-back bound that risk.

### D12. Forms, views and Projects

**Issue forms.**

- The core ships starter forms (Bug, Incident, Feature, Task) and a
  `config.yml` with `blank_issues_enabled: false`.
- PA's account keeps them as **default community health files** in a public
  `folotp/.github` repository, which PA creates from the agent's prepared
  steps (ADR 0007's `pa` class). Repositories
  without their own template folder use them: here pa-agent-kit and
  network-config. ha-config keeps and migrates its own.
- A form sets the native `type`. Its **dropdowns** (Priority, and the area where
  the repository lists areas) are read by the deterministic validation, which
  **sets the matching field or label for a trusted author only**. For an
  outsider, the answers are text and nothing more. A form sets no assignee.
- A form's dropdowns never spare the model pass: **an issue written by a person
  always gets the full pass** (D16).
- **Incidents** keep their own form fields; severity is the native Priority
  field, never a SEV label. Incident response belongs to #268 (D15).
- The form headings are the **creation contract** (D7):

  | Form | Headings |
  |---|---|
  | Bug | What happened, Expected behaviour, Steps to reproduce, optional Regression test |
  | Incident | Affected system, Impact (who and what), Started (date and 24 h time), Detected how, Current state (ongoing, mitigated, resolved), Mitigation so far, optional Regression test |
  | Feature | Problem, Outcome wanted |
  | Task | Scope |
  | All | Optional Acceptance criteria and Deliverable |

- The forms' help text says that a maintainer reviews every report, nothing
  starts until then, and a priority answer is only an opinion.
- `adopt-check` reads the effective forms, local or the owner's.

**Owner view** (PA, 2026-12-12). The owner's cross-repository queue is one
**saved view on GitHub's issues dashboard**: `is:issue is:open
assignee:@me`. It is native, private, spans every repository, and needs no bot
access. Grouped by status, it separates the issues to schedule, the questions
and the reviews. `queue owner` prints the same list for one repository.

**Projects.** A private Project is optional, and display-only:

- the agent identities cannot read or write it (#187);
- the Free plan allows one auto-add workflow per Project, so it cannot fill
  itself from three repositories;
- only public repositories and Public fields appear in a public Project.

### D13. Configuration and the extension contract

**Fixed by the core:**

- states, precedence, statuses and how they are matched;
- reason codes;
- transitions, deliverables, the writer, the schema and the marker;
- trust, categories, capabilities and the rubric;
- headline phrases, in English;
- thresholds, the models of each task and the **engineering limits**.

The engineering limits are:

| Limit | Value |
|---|---|
| Reads per run | 250 |
| Searches per run | 10 |
| Model turns | 2, plus 1 repair |
| Timeout | 3 minutes |
| Output tokens | 2 000 |
| Projection | 16 KB |
| Claim stale timer | 14 days |
| Issues per weekly sweep | 50 |
| Model runs per day | 20 |
| Capped issues retried per day | 10 |
| Failed verifications before PA decides | 2 |

They are tuned in the core, by a release.

**`.github/issue-triage.json`** is reviewed through a PR and read from the
default branch. The guide (§4.1) is normative for every key and sub-key:

- required: `version`, `machine_identities`, `types`, `priority`
  (`field`, `levels`);
- optional: `areas`, `mode` (`propose` or `apply`), and `autonomy`, the
  ceiling (D15): `off` (the default), `low`, `medium` or `high`.

Unknown keys, unmanaged labels and unsupported versions are refused.
`machine_identities` and `autonomy` change trust or enforcement, so they get
owner review, with CODEOWNERS where present. There is no key for legacy labels
(D14).

**One Actions repository variable: `TRIAGE_AUTONOMY`**, the pause (D15). It
can only lower the level the configuration allows.

| Variable | Default | Bounds |
|---|---|---|
| `TRIAGE_AUTONOMY` | `high` | `off`, `low`, `medium`, `high` |

- The effective level is the lower of the ceiling and the variable. The
  default `high` lowers nothing.
- An unset variable (absent, or the empty string that Actions gives an unset
  one) lowers nothing; a value that is only whitespace is refused.
- An unreadable variable is not an unset one: a loop that cannot read it does
  not start (D15).
- A value outside the bounds is refused, and the level becomes `off`: the
  fail-closed reading of a value that could only have been meant to lower it.
- `adopt-check` prints the effective level, the ceiling and the variable.
- Collaborators can write variables, so a pause is the only thing the variable
  can do, and the ceiling stays in the reviewed file. The agent account is a
  collaborator (ADR 0007): writing an Actions variable is a `deny` row of the
  core's GitHub policy, an early warning rather than a boundary, so an agent
  could still lift a pause. The ceiling and the emergency stop are the
  boundaries (D15).
- Variables are set at repository level. `adopt-check` warns on
  organization-level ones.
- PA sets it in the repository's settings (ADR 0007's `pa` class).

**Repository automation** reads the state (`queue --json`, or a
machine-authored summary's JSON), acts only on what triage does not manage,
and never writes a managed construct.

**Versioning.**

- `adopt-check` prints the accepted versions.
- A schema change ships a migration note in the guide.
- A sync that drops a version fails `./dev check` in the sync PR.

### D14. Adoption, migration, backtest and cutover

1. **`adopt-check`** is read-only. It **fails** when native issue statuses,
   issue types or issue fields are missing (D3). It reports types, statuses,
   priority and Risk visibility, the auto-close setting, configuration, the
   pause variable, overlapping workflows, forms and migration sizes. It does
   not check credentials: the agent account's access is
   [ADR 0007](0007-github-access-identities-and-approvals.md)'s
   ([#298](https://github.com/folotp/pa-agent-kit/issues/298)). Every report
   ends with the numbered adoption steps, and the next one to run.
2. **PA's own acts** (ADR 0007's `pa` class: the agent prepares each one, a
   link or the exact setting, and PA does it in GitHub):
   - the Incident type, and the Priority and Risk fields, Public;
   - the variable;
   - the `folotp/.github` forms repository;
   - the saved view; the guide gives the filter.

   The workflow is the agent's PR, an `ask` (ADR 0007, decision 4), which PA
   merges.
3. **`migrate`** takes the legacy mapping as **one-time input**, in owner-approved
   batches with read-back. It sets native types and fields, deletes the legacy
   labels, and rewrites the forms. Triage has no code for legacy labels
   afterwards, and the configuration has no key for them.
   - `devex`, `infra` and `chore` become Task;
   - `automation`, `integration` and `feature` become Feature;
   - `bug` becomes Bug;
   - P1, P2 and P3 become High, Medium and Low.

   A conflict, such as ha-config#1216 and #1232, goes to PA; the field is
   never overwritten.
   - **Machine identities:** ha-config's `machine_identities` lists
     `github-actions[bot]`, which its release watcher uses.
   - **Blockers:**
     - each of the 10 open `needs-adr` issues gets a decision issue, linked
       with `blocked_by`;
     - ha-config#138 is filed upstream, then linked with `blocked_by`;
     - #140 gets a tracking issue;
     - #414 keeps its existing link.
   - **Old workflow:** ha-config's existing Sonnet-per-issue workflow is
     retired at cutover.
4. **Backtest.** Instead of a pilot, the gate is **a backtest on both
   repositories plus 10 reviewed live decisions** (R9):
   - the backtest replays triage, in `mode: propose`, over a **sample** of the
     closed and open issues of ha-config and pa-agent-kit, not over every
     issue (PA, 2026-12-30);
   - past types and priorities are not scored, because PA finds them
     unreliable. PA marks proposals right or wrong instead: on the 10 live
     decisions in pa-agent-kit, and on 10 open ha-config issues;
   - the gate stays: no wrong closure and no overwritten human value;
   - a cost review (D16) accompanies the 10 live decisions.

   Then `mode: apply` goes in through a reviewed PR (R10). The gate was met on
   2027-01-01 (#245, PR #525); row 102 gives the numbers.
5. **ha-config cutover:** switching the writer and disabling its old
   workflow happen in one change.
6. **network-config** adopts after ha-config.

### D15. Autonomy, and what is out of scope

**Autonomy is in v1** (PA, 2026-12-12). PA lets agents take low-risk issues
through development, test, approval and fixes, within limits. These are v1
features:

- **Risk.** A native single-select issue field (D2): Low, Medium, High. A value
  counts only when the owner set it: triage proposes one and never writes
  it, and an unattributable value counts as unset. An unset Risk allows no
  autonomous act. A PR's risk is the higher of its issue's risk and the risk of
  the paths it touches (#218).
- **Machine acceptors.** A machine identity may hold `accept_design` and
  `accept_verification` for an issue whose Risk the effective level allows
  (D8). Never `approve_untrusted`, and never for a step it claimed or produced
  evidence for. A machine acceptor is a distinct identity, never
  `github-actions[bot]`, so attribution keeps showing who did what. With one
  agent identity (D6), the acceptor is #268's App in Actions; until #268
  builds it, acceptances are PA's. PR approval
  follows #218's policy, which keeps the same room.
- **Claiming.** A machine identity claims a `ready-for-implementation` issue
  (D6) only when the effective level allows its Risk. Scheduling stays the
  owner's: a machine never schedules.
- **Three stop levels:**
  - **Emergency stop:** remove the agent account's collaborator access to
    the repository and block the account from PA's account (both native;
    together they cut every session's writes at once, whatever the client
    or connection, including comments on a public repository, which a
    non-collaborator can still post), and suspend the installation of any
    App that acts in its jobs (ADR 0007);
  - **Pause:** the variable `TRIAGE_AUTONOMY` (D13), which can only lower the
    level;
  - **Ceiling:** the `autonomy` key of the reviewed configuration file
    (default `off`); raising it needs a merged PR.

  Every autonomous claimant reads the effective level before each `claim` and
  each acceptance. A loop that cannot read the pause variable does not start
  (fail closed). V26 checks that each cloud session kind can read it as the
  agent account before cloud loops are allowed there. `mode` does not stop explicit operations, so it is not the
  switch.
- **Where loops run.** On the owner's Mac and in cloud sessions, as the agent
  account (PA, 2026-12-08; row 92), except in Claude Code cloud sessions (the
  GraphQL limit). Actions jobs write as `github-actions[bot]`,
  which PA keeps because it shows who did what. `GITHUB_TOKEN` writes start
  no runs, so a PR, merge or tag that must trigger CI or a release comes from
  the agent account or an App identity.
- **Kept invariants.** Every autonomous act carries provenance in the summary
  and is read back. The failure cap and the daily model cap bound it. The three
  stop levels can halt it. A refusal by the guard, a hook or the gate stays
  final. No credential of PA's in any session or automation (ADR 0007).
  Agents merging is a core rule (`AGENTS.md`),
  changed only by a core decision.

**Out of scope**, with where each part goes:

| Topic | Where it goes |
|---|---|
| Autonomy beyond triage: merging, incidents (response, postmortem) and deployment | [#268](https://github.com/folotp/pa-agent-kit/issues/268). Triage keeps the extension points above consistent with it |
| PR review and approval, merge readiness, the owner's PR queue, the PR-link exemptions, the closing-keyword rule | [#218](https://github.com/folotp/pa-agent-kit/issues/218), through D17's connection points |
| CODEOWNERS in each repository, as the map of who reviews which path (and, later, where a machine approver may approve) | [#218](https://github.com/folotp/pa-agent-kit/issues/218); pa-agent-kit keeps `* @folotp` meanwhile |
| Tag protection | [#219](https://github.com/folotp/pa-agent-kit/issues/219) |
| The upstream tool for organization discussions | [#220](https://github.com/folotp/pa-agent-kit/issues/220) |
| GitHub access, identities, the agent account's scopes and the core's GitHub policy | Harness [ADR 0007](0007-github-access-identities-and-approvals.md) ([#298](https://github.com/folotp/pa-agent-kit/issues/298)); the App permission baseline of [#224](https://github.com/folotp/pa-agent-kit/issues/224) still applies to the Apps that act in Actions |
| Testing methodology, test libraries, `/verify` and evals per repository; AI corrections as test cases | [#222](https://github.com/folotp/pa-agent-kit/issues/222), through D17's connection points |
| Anthropic's PR tools (`/code-review`, `/autofix-pr`, `/ship`, `/steward`, Claude Ship, Claude Approvals) | [#218](https://github.com/folotp/pa-agent-kit/issues/218): they act on PRs, not issues |
| Human approvers; outsider tiers and the approval of an outsider's issue; reporter questions; a directive through a GitHub comment (`@claude`) | Deferred. They return only where autonomy needs them |
| Label-based priority; Effort and the dates | Not part of the design |
| A status adapter review | At statuses' general availability |
| Spike leftovers (gh-aw CLI, spike-187 in test-repo) | Candidate steps for PA |

### D16. Cost discipline for AI steps

**1. Order of preference.**

| Tool | Steps |
|---|---|
| Native GitHub | Forms set the type; merges close issues; automatic statuses; the assignee queue; saved views |
| Deterministic code | Reconcile; the writer; evidence; queues; checks; migrate; areas from paths; trust; reason codes; the duplicate scorer; headlines; the validation of agent-created issues; contract and form sections |
| AI, judgment only | Gaps in type, priority or area; readiness; the duplicate verdict on high-scoring candidates; a scope where the contract sections are missing; the split proposal |

**2. Who gets the model pass.**

- **Agent-created issues get deterministic validation:** the creation contract's
  sections, the type, and the cited duplicate candidates (D7). A conforming
  one needs no model.
- **Issues written by people always get the full pass** (PA, 2026-12-12):
  `CLASSIFY`, `JUDGE` and readiness, even when the form's dropdowns were
  filled in. An issue written through PA's connector counts as written by PA.

**3. No model run** in any of these cases:

- nothing is open;
- the `input_hash` is unchanged;
- the author is an outsider;
- the daily cap is reached (the summary says so, and the daily retry judges the
  issue on a later day: D11);
- the issue is migrated, "scope pending" and unscheduled;
- Actions would withhold the plan pending an attributable Todo move (D5).

The `input_hash` covers the judgment projection, the task class (`CLASSIFY`
or `JUDGE`), and the prompt and rubric versions. The model is recorded
separately. A checkbox tick does not change the hash. After row 2 records a
"not ready" question, the writer caches the settled input without marking
the revision triaged. An edit or owner answer that changes the judgment
projection is eligible for a new judgment. Changes to projected issue states
also change the hash. The writer gathers the same context before applying a
plan so it can discard a judgment based on a stale state. The settled hash
incorporates blocker edges the writer added and verified, while retaining the
judged snapshot of other edges.

**4. The judgment projection.** It holds:

- the title and body, without HTML comments;
- the contract or form sections;
- trusted comments since the last summary;
- the high-scoring candidates' titles, with their contract sections (Scope,
  Acceptance criteria) or, without them, their body, up to 2 KB each.
  When a candidate is cut, the verdict can only propose a duplicate,
  never close one (D7);
- up to 20 readable native blockers with their current GitHub states, plus
  states of same-repository issue references from the title, body and judged
  comments. Inspect the first 12 distinct references and reuse blocker or
  duplicate-listing state where available. At most eight individual issue
  reads fill gaps using the same reader budget, with no search. Exclude pull
  requests, unreadable targets and target text from this state lookup. A
  missing state is unknown. State metadata grants no authority over an issue;
- the configured areas.

It is capped at 16 KB of canonical JSON. When it is larger, the body is cut
first, then the oldest comments are dropped, then the lowest-scoring
candidates, then the longest section is cut. If needed, issue context is
dropped, with native blockers kept ahead of textual references. The projection
lists what was cut (R2). A candidate by an outsider is left out, and an outsider's issue has
no projection. "Since the last summary" means after the newest valid
summary's comment. The full bundle never reaches a model.

**5. The duplicate scorer** is token-set similarity on the normalized title
and the first 1 KB of the body: the Jaccard index of their sets of letter and
digit runs of two characters or more, case folded, with HTML comments and
checkbox states ignored (R2). It scores the newest 300 issues, open or closed,
with pull requests not counted, reading at most 20 pages:

| Score | Treatment |
|---|---|
| Below 0.35 | Dropped |
| 0.35 to 0.6 | Listed in the summary as "possibly related", without a model |
| 0.6 or more | Sent to `JUDGE` |

The backtest measures precision per band.

**6. Models by task, named by family.** They are core constants:

| Task | Model | Effort |
|---|---|---|
| `CLASSIFY` | `haiku` | `low` |
| `JUDGE` | `sonnet` | `medium` |

- No fallback model. An unavailable model is recorded, and the writes wait.
- A `max_tokens` stop is "budget reached".

**7. Where the model runs: Actions only**, with one exception below. Claude Code print mode, the
credential's intended use, through `anthropics/claude-code-action` pinned by
SHA. A pinned CLI is the fallback, if V21 fails. The call:

- runs from an empty `$RUNNER_TEMP`;
- uses `--setting-sources ""`, `--strict-mcp-config` and `--tools ""`;
- uses the core's `--system-prompt-file` and `--json-schema`;
- takes `--model` and `--effort` from the core's constants, with
  `--max-turns` and `--no-session-persistence`. The action's Agent SDK uses
  `stream-json` on the wire and exposes the structured plan as JSON.
  The standalone CLI fallback uses `--output-format json`.

It never calls the API directly. No client runs a model for triage, so Claude
Code, Codex and Antigravity behave the same.

**The one exception: the backtest replay** (PA, 2026-12-30). R9's replay (D14 §4)
may run the model locally on PA's Mac, about 45 runs in one sitting. It writes
nothing to GitHub. It is a one-time measurement in the workshop: no
command, skill or consumer gains a local model run, and the exception ends with
the backtest.

**8. Scripts.** The step lists its commands: `evidence --for-model`, the plan,
`validate`, `apply`. There is no ad hoc exploration.

**9. Caching.** The static prompt, rubric and schema come first and are
byte-stable; the projection comes last. Cache reads are recorded.

**10. Measured.**

- Each run records the model, effort, tokens (cache included), turns,
  duration and any skip reason.
- The summary keeps cumulative counters.
- `queue --json --cost` rolls them up, with agreement per model.
- The backtest includes a cost review.

### D17. Connection points with PR review and testing

PR review ([#218](https://github.com/folotp/pa-agent-kit/issues/218)) and
testing ([#222](https://github.com/folotp/pa-agent-kit/issues/222)) are
designed later. **The contract is native data** (PA, 2026-12-12): what #218
and #222 read is GitHub's own data (the status, the assignee, the Risk field,
linked branches and PRs, the PR's review state, machine-authored comments),
not a format of triage's own. The summary JSON is derived output for tools
(`queue --json`), and nothing outside triage depends on its layout. This
section is the whole contract, so each can be built without changing the state
machine.

**PR review (#218 defines; triage consumes).**

| Connection | Contract |
|---|---|
| What triage reads | From GitHub: a linked PR's state (open, closed, draft, merged) and its head SHA. Everything else about review (review decision, threads, checks, findings) only through #218's **readiness function** |
| Readiness function | A core library that triage runs in its own process, from the synced core, with the default branch's configuration. #218's command wraps the same function. Triage never takes a check run, a status or a comment as the result, because a PR's own workflow could fake one |
| Readiness result | `{pr, head_sha, verdict, reasons[]}`, with `verdict` one of `ready`, `needs-implementer`, `pending-automated`, `unknown`. It is bound to `head_sha` and recomputed on every run. A changes-requested review or an unresolved thread always gives `needs-implementer`. Only PRs by the owner or a machine identity, in the same repository, are assessed; other PRs stay listed only (D5) |
| Until #218 ships | A core stub decides from GitHub's review decision alone: changes requested gives `needs-implementer`, anything else `ready`. A read failure gives `unknown` |
| Next actor | Inside `in-review`, `next_actor` is `owner`, `implementer`, `automated-reviewer`, `machine-approver` or `none`. `ready`, a design comment and a verification name the owner, or a machine approver where D15 allows; `needs-implementer` names the implementer; `pending-automated` names the automated reviewers. `unknown` names the owner, with "readiness unknown" (PA, 2026-12-08): it errs toward the owner's attention, never toward autonomy |
| Headlines | `owner`: "YOUR REVIEW: <what> (#PR)"; `implementer`: "In review: fixing findings (#PR)"; `automated-reviewer`: "In review: automated review pending (#PR)"; `unknown`: "YOUR REVIEW: readiness unknown (#PR)". Fixed phrases, no model. The owner as next actor is also PA's assignment (D3) |
| Rework | A changes-requested review leaves the status In review (GitHub keeps a ready PR there) and changes only `next_actor`. Row 11 stays for a PR back to draft, closed unmerged, or the owner's rework |
| Wake-up | #218's own workflow dispatches `issue-triage.yml` with the linked issue's number after a review or a PR change (PA, 2026-12-08). Its dispatch job holds `actions: write` only, uses `GITHUB_TOKEN` (V14), and runs on Actions-supported events for same-repository PRs: `pull_request_review` (`submitted`, `dismissed`) and `pull_request` (`synchronize`, `ready_for_review`, `converted_to_draft`, `closed`); never on `pull_request_target`. A resolved thread has no Actions trigger, so it reaches triage at the PR's next review or push; no webhook receiver is added |
| Link rule | #218 is the authority for the closing-keyword rule and its exemptions (D5 points to it). A PR may close several managed issues (PA, 2026-12-08). Its readiness check lists every issue the PR closes, and fails a non-exempt PR that closes none, or that closes an issue that is not scheduled, is claimed by another identity, or is a parent with a split. "Fully delivered" is the author's declaration in the PR body; partial work uses `Refs #n`. Each closed issue derives its own state from the same PR, which is the active claim of each (row 9). Triage makes the move PA's (`pr-merged-unlinked`) when a claimed branch merges with no link |
| Risk | The native Risk field (D2, D15). #218 reads it and applies "higher of the issue's risk and the paths' risk"; a PR with no linked issue takes the highest risk unless it is exempt |
| Separation of duties | The claimant is the identity the summary records. #218's policy applies D8's rule to PRs: no approval by the claimant or by the identity that pushed the head |

**Testing (#222 defines how to test; triage records).**

| Connection | Contract |
|---|---|
| Verification evidence | `complete <n> --result pass\|fail --evidence <url>…`, evidence required for both (PA, 2026-12-08): a CI run, a PR, a comment or a committed `/verify` recipe path. Triage checks the URL's shape and repository, never the content. The command records each result as a machine-authored comment on the verification issue, and the summary counts them; #222 defines the test identifiers |
| Regression test slot | Bug and Incident forms, and the creation contract, gain an optional `## Regression test` heading: a test identifier or path, or "none: <why>". Triage checks its shape only: a test identifier or path, or a line starting `none:` with a reason; a bare URL does not count. The Fix step body (row 10) puts the failed result's evidence under `## Failure evidence` and leaves `## Regression test` empty for the implementer |
| Acceptance criteria | Criteria are a Markdown list. The summary stores each as `AC<n>`; IDs never renumber, and new items append. A test cites `<repo>#<issue>/AC<n>` |
| AI corrections | A correction of an agent is not an issue: it goes straight into #222's test library (PA, 2026-12-08). Triage has no path for it |
| Triage's own tests | Offline unit, replay and state-enumeration tests live in `tests/test_issue_triage_*.py` and run in `./dev ci`; the fast subset also runs in `./dev check`. Live checks run by hand against the disposable test repository, outside CI. Each scenario of the acceptance list gets a stable ID with its test, and `./dev check` fails on an ID without a test or a test that cites an unknown ID |
| Model quality | Writer and `apply` tests replay recorded plans, with no model. A model run over the classification fixtures happens only when the prompt, rubric or plan schema version changes; the owner starts it, and D16's counters report it |
| Test selection | `areas.paths` is already a path-to-component map; #222 reuses it for "run only relevant tests" or says why not |
| `/verify` | The recommendation (D3) follows #222's outcome; the core depends only on the evidence shape |

### Verify before relying on it

Probe numbers are never reused; a number that is missing was retired.

| # | Check | Result or fallback |
|---|---|---|
| V5 | Apps read and write fields | **Done** (Claude App), and for `GITHUB_TOKEN`: the workflow set Priority on test-repo#146 and #164 |
| V7 | The event for a changed field value (community: events may collapse) | Unattributable values are human-set |
| V8, V9 | Field definitions and visibility readable; per-field writes | **Done** |
| V10 | A form `type` on a user repository, with the author as actor | **Passed** (R8, test-repo#144): the form's type is set, with the author as actor |
| V11 | The automatic statuses and the `status_changed` sender, including the status after the writer's own assignment of PA | **Passed** (R8). The owner's move reaches the run as `status_changed` with the owner as sender (run 52145987805), and the writer's own assignment is restored to Backlog (test-repo#144). A delivery that another update overtakes while its run is queued is stale, and the owner must move the status again (run 52133346406). GitHub keeps no timeline or REST event for a native status change (#289) |
| V12 | Manual links and the Apps' PRs in `closedByPullRequestsReferences`; `state_reason` on merge | Manual links documented; fallback: timeline events |
| V13 | `createLinkedBranch` with the App tokens, then with the agent account's token | Passed for the Codex App on folotp/test-repo in V27, and for the agent account in R6: its live `take` on test-repo#107 claimed the first step (#240) |
| V14 | A `GITHUB_TOKEN` dispatch starts a run | **Passed** (R8): the dispatch made with the workflow token started run 52131289444 |
| V15 | The auto-close setting is on | `adopt-check` |
| V21 | `claude-code-action` runs with D16's flags from `$RUNNER_TEMP`, with no tools, in two turns (the structured output is the second) | **Passed** at a limit of 2 (R8). With `--max-turns 1` the model returned `success` after 2 turns and the pinned action failed the step, so the limit is 2 |
| V22 | `queue: max` keeps every pending run | **Passed** (R8): three events queued for test-repo#144 all ran |
| V23 | `GITHUB_TOKEN` with `contents: read` sets the type | **Passed** (R8, run 52131289639): the type was set and cleared, both HTTP 200 |
| V24 | `typed`, `untyped`, `status_changed` and `assigned` fire for `GITHUB_TOKEN` and App writes | **Passed for App and agent-account writes; not for `GITHUB_TOKEN`** (R8): the workflow token's writes start no run, which GitHub documents, so the writer's own writes need no later run |
| V25 | Status descriptions and saved views can be set by API | **Status descriptions: no way to set them** (#437): GitHub's [issue status documentation](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses) lists fixed statuses and offers no editing, so triage asks for none and depends on none. Saved views: the owner sets them in the UI; the guide gives the filter |
| V26 | Each cloud session kind reads a repository variable as the agent account (REST) | Cloud loops stay off in that kind |
| V27 | **An atomic linked-branch claim:** two concurrent `createLinkedBranch` calls for one issue and one branch name give exactly one winner, and no second branch links to the issue | Passed on folotp/test-repo #102. One returned `issue-102`, the other returned `linkedBranch: null`. The read-back found one linked branch. |
| V28 | **A bot's assignment notifies PA:** the assignment of the owner by an App or by `GITHUB_TOKEN` reaches the owner's notifications | PA reads the assignee queue; a notification channel is a new decision for PA |
| V29 | **App bots cannot be assignees:** assigning an App identity is refused or dropped | The branch and the summary stay the claim's record |
| V30 | **A cross-repository `blocked_by` to a repository outside PA's account:** the link can be written and read back | A local tracking issue is the `blocked_by` target |
| V31 | **A chat client's GitHub connector can create issues and set types and fields:** in each client PA uses, acting as the agent account (Antigravity: #404) | The skill says what the client cannot do, and hands the creation to a session. **Checked by PA (R6, 2026-12-26, test-repo#131 and #132):** Claude's connector set the type and the priority; ChatGPT's set neither, only the title |

### How the sub-issues' findings were used

| Source | Finding | Where used |
|---|---|---|
| #177 Q2–Q4, Q6 | gh-aw costs, incompatibilities, operations | D9 |
| #177 Q5, security notes | Injected `duplicate_of`; closing keyword in quoted text | D7, D5, D8, D9 |
| #177 / #183 | Extra App scopes | D14: #224 owns the baseline; PA trims them |
| #187 F1–F6, F8, F10, F13 | Apps cannot write or list user Projects | D12 |
| #187 Q3, F9 | Auto-add, close → Done | D12 |
| #187 F7 | One auto-add on Free | D12: a saved view instead of a private Project |
| #187 F12 | Restricted fields not in public Projects | D2, D12 |

## Positive consequences

- The owner acts in a few places: a status, a comment, the sidebar and the
  assignee queue. GitHub tells them what to do.
- State, relationships and priority are native and visible.
- Multi-step work stays open until verified, with one scheduling act.
- Untrusted text cannot forge records, steer other issues, or start work.
- Most runs cost no model tokens. The rest make one small, isolated call in
  Actions on the cheapest suitable model.
- Autonomous agents work within a ceiling the owner controls, and three stop
  levels halt them.
- Consumers get a stable contract and normative tables in one place.

## Negative consequences and accepted trade-offs

- **Several public previews**: statuses, forms and boards.
- **Priority proposals are applied by hand.**
- **Work waits for the owner**: nobody else schedules.
- **More issues for multi-step work**, and failed verifications add steps.
- **Public fields expose priority** on public repositories.
- **Derived state**, so inconsistencies are reported, not prevented.
- **Attribution is partial locally.**
- **The claim depends on GitHub's atomic ref creation** (V27).
- **Local runs are less isolated than Actions, and not serialized with it.**
- **The sweep is weekly and has no model.** A missed event or a quiet claim
  waits at most a week, or until the issue's next event or `queue stale`. A
  public repository can lose the schedule after 60 days without activity.
- **An outsider's issue is held and ignored** until the owner files their own.
- **Engineering limits change only through a core release.**
- **One agent identity** (D6): only the summary names the client, and machine
  acceptance waits for #268's acceptor App.
- **The agent account can lift a pause** (D13).
- **No triage command in a Claude Code cloud session** (the GraphQL limit).

## Known limitations

Gaps that were weighed and left open (PA, 2026-12-13). No one is expected to
fix one unless it causes a problem; a problem reopens it.

- **Edits are checked on the evidence path only (#272).** The last-editor
  rule of D8 applies to the issue under triage and its comments. `queue`
  (its recorded summaries and claimant comments) and the duplicate
  candidates take provenance from the author alone, so an outsider's edit of
  a trusted comment or issue body is not seen there. Closing it costs one
  editor read per listed issue, against the read budget.

## Pros and cons of the options

### Phase representation

- **Chosen:** native status, assignee, relationships and fields. It is native,
  and it needs no label.
- **Rejected:**
  - `state:` labels, which contradict the status;
  - mirrored labels, which make two sources of truth;
  - native-only with no assignee, which hides the queue.

### Scheduling by the owner

- **Pro:** control, and the guard that autonomy depends on.
- **Con:** work waits for one person.

### One review state

- **Pro:** two fewer states. A new deliverable needs no new state, and the
  headline names what is reviewed.
- **Con:** `queue review` must group by deliverable.

### One variable, the rest in the core

- **Pro:** nothing a collaborator can write widens anything: the variable only
  lowers.
- **Con:** engineering knobs change through a core release.

### The assignee queue

- **Pro:** native, private, across repositories, no bot access needed, and the
  assignment notifies.
- **Con:** GitHub's assignment automation touches the status (D3), which the
  writer undoes.

### Model judgment in Actions only

- **Pro:** the same for every client; the cheapest suitable model, isolated, and
  within the credential's intended use.
- **Con:** no local triage when Actions is unavailable.

## Review

| Round | Reviewer | Model | Lens |
|---|---|---|---|
| 1, 2 | GitHub platform expert | Opus | Accuracy against GitHub's documentation and API |
| 1, 2 | Security reviewer | Opus | Untrusted input, Actions, tokens |
| 1, 2, 3 | State-machine reviewer | Opus | Completeness, consistency, sequences over time |
| 1 | Consumer-docs reviewer | Sonnet | Extension guide |
| 1 | Traceability auditor | Sonnet | Nothing earlier lost |
| 2 | AI cost-efficiency reviewer | Sonnet | PA's cost requirement |
| 2 | Docs and traceability reviewer | Sonnet | Consistency, conventions |
| 3 | Simplification reviewer | Opus | Complexity and maintenance hotspots |
| 3 | PA-simulation reviewer | Sonnet | Low cognitive load, self-explanation |

Round 3 also re-ran a deterministic model of D3: 0 gaps over every
combination of its inputs. The 2026-12-12 simplification changed the inputs,
so session R3 re-runs the enumeration (acceptance AT-SM-02). Every finding is
applied in place or decided by PA (Appendix A).

## Appendix A. PA's decisions on #166

A decision marked "Superseded" is kept as history; the row that replaces it says
what holds now.

| # | Date | Decision |
|---|---|---|
| 1 | 2026-12-04 | Native statuses replace `state:` labels; native first unless there is a good reason |
| 1a | 2026-12-04 | Native status, native "blocked by". Superseded in part by 63: no hold labels |
| 2 | 2026-12-04 | Model triage for trusted authors only |
| 3 | 2026-12-04 | Reviewer acceptance suffices for a design |
| 4 | 2026-12-04 | The global relationship rule points to triage once it is adopted |
| 5 | 2026-12-04 | No guard tripwire in v1 |
| 6 | 2026-12-04 | Queues cover the current repository |
| 7 | 2026-12-04 | Stale timers. Superseded by 65: only the claim timer, 14 days, remains |
| 8 | 2026-12-04 | A disposable test repository |
| 9 | 2026-12-04, confirmed 2026-12-05 | No reporter-reply trigger in v1. Superseded by 63: no reporter state |
| 10 | 2026-12-04 | Retire `skill` and `memory-audit` |
| 11 | 2026-12-04 | Pilot exit. Superseded by 79: a backtest plus 10 reviewed live decisions |
| 12 | 2026-12-05 | Native issue approvals. Superseded by 71: proposals are text only |
| 13 | 2026-12-05 | No gh-aw |
| 14 | 2026-12-07 | Priority is the native field, with default options |
| 15 | 2026-12-07 | Managed fields are Public; Priority made Public |
| 16 | 2026-12-07 | Holds stay labels. Superseded by 63 |
| 17 | 2026-12-07 | Effort and the dates are not managed |
| 18 | 2026-12-07 | Merged PRs close their issue, everywhere |
| 19 | 2026-12-07 | PR review goes to #218; tag protection to #219 |
| 20 | 2026-12-07 | Agent PRs link their issue; a design that changes files is a PR |
| 21 | 2026-12-07 | Fixed core, configured edges |
| 22 | 2026-12-07 | Types Bug, Feature, Task, plus a new Incident |
| 23 | 2026-12-07 | One ADR, edited in place until production |
| 24 | 2026-12-07 | Parent with sub-issues when needed |
| 25 | 2026-12-07 | The owner schedules. The opt-in `schedule: auto` is superseded by 63 |
| 26 | 2026-12-07 | "Fix #n now" runs every step |
| 27 | 2026-12-07 | Tunable limits are repository variables. Superseded by 76: one variable |
| 28 | 2026-12-07 | "Relates to"; retire means archive; no `pull_request` fan-out. Retire means archive is superseded by 77 |
| 29 | 2026-12-07 | Field-suggestion defect reported upstream. Superseded by 71: no suggestions |
| 30 | 2026-12-07 | Cost discipline (D16) |
| 31 | 2026-12-07 | Issue forms: yes |
| 32 | 2026-12-07 | Local AI in pinned subagents. Superseded by 62: all judgment runs in Actions |
| 33 | 2026-12-07 | Issue creation contract |
| 34 | 2026-12-07 | Lazy scope for the migrated backlog |
| 35 | 2026-12-07 | Only the owner schedules; unattributed scheduling is no approval |
| 36 | 2026-12-07 | `take` always prompts; the comment path after v1 |
| 37 | 2026-12-07 | Steps created as Todo; the parent closes when its steps are Done or Duplicate. Who creates them is superseded by 64 |
| 38 | 2026-12-07 | Trim the App scopes; the `folotp/.github` forms repository; owner token for owner operations. Superseded in part by 92 |
| 39 | 2026-12-07 | Label-based priority removed from the design: always the native field |
| 40 | 2026-12-07 | Five tunable variables. Superseded by 76 |
| 41 | 2026-12-07 | A failed verification creates the Fix and Redeploy steps. Who creates them is superseded by 64 |
| 42 | 2026-12-07 | An owner's edit keeps the issue scheduled; the owner is asked only if the split changed |
| 43 | 2026-12-07 | An outsider's issue: one move with a stub summary. Superseded by 69: stub and hold only |
| 44 | 2026-12-07 | A smaller pilot; the owner's queue as saved views; a notification. Superseded by 79, 74 and 70 |
| 45 | 2026-12-08 | No new credentials: the `folotp-claude` App, the official Claude App and the per-run `GITHUB_TOKEN`; the owner token only in attended steps. Superseded in part by 92 |
| 46 | 2026-12-08 | Recommend `/verify` for verification evidence, without a dependency |
| 47 | 2026-12-08 | Incident form inspired by the `engineering` plugin. The Postmortem step is superseded by 80: incidents go to #268 |
| 48 | 2026-12-08 | Keep room for autonomous approval and delivery of low-risk work. Made v1 features by 80 |
| 49 | 2026-12-08 | Actions writes stay `github-actions[bot]`: it shows who did what |
| 50 | 2026-12-08 | Approver capabilities split (schedule, approve untrusted, accept design, accept verification). Human approvers are deferred by 69 |
| 51 | 2026-12-08 | `TRIAGE_MAX_VERIFY_FAILURES`, default 2. Superseded by 76: a core constant, still 2 |
| 52 | 2026-12-08 | `schedule: auto` skips issues with a proposed split. Superseded by 63 |
| 53 | 2026-12-08 | Autonomous loops later on the Mac and in cloud sessions; three stop levels, fail closed. Made v1 features by 80 |
| 54 | 2026-12-08 | D17 connection points with #218 and #222; #218's workflow may wake triage for the linked issue |
| 55 | 2026-12-08 | Unknown readiness shows the owner, "readiness unknown", with no hold |
| 56 | 2026-12-08 | `complete` requires evidence for pass and fail |
| 57 | 2026-12-08 | AI corrections go straight into #222's test library, not into issues |
| 58 | 2026-12-08 | A PR may close several issues, each scheduled, fully delivered, not claimed by another identity and not a parent with a split; partial work uses `Refs #n` |
| 59 | 2026-12-08 | CODEOWNERS for each repository is decided in #218 |
| 60 | 2026-12-08 | Native statuses, types and fields are required; nothing is built for repositories without them |
| 61 | 2026-12-08 | v1 supports user-owned repositories only; an organization-owned one fails `adopt-check` |
| 62 | 2026-12-12 | Principles: deterministic code where a rule gives the right answer and a model where judgment improves it; **all model judgment runs in GitHub Actions**, the same for every client; no local launcher and no pinned subagents; skills before agents, and an agent never carries policy (D11, D16) |
| 63 | 2026-12-12 | D3 simplified: **the assignee means "it's PA's move"**, assigned and unassigned by the writer only where it made the assignment. No hold labels and no reporter state; the reason code lives in the summary; native blockers only; scheduling attribution stays as the guard for autonomy; no `schedule: auto` |
| 64 | 2026-12-12 | D4 simplified to 14 rows for the work protocol. D5: the writer never creates issues; agents create splits and Fix steps through the command; the failure cap stays |
| 65 | 2026-12-12 | D6: a claim is the atomic creation of the issue's linked branch (V27), replacing nonce comments and the settle delay; a stale claim assigns PA; `take` stays and always prompts |
| 66 | 2026-12-12 | D7 kept. An agent-created issue skips the duplicate verdict only when its creator cited its duplicate candidates |
| 67 | 2026-12-12 | Blockers replace labels: "needs an ADR first" is a blocking decision issue; an upstream blocker on GitHub is a native cross-repository `blocked_by` (V30), and one outside GitHub gets a local tracking issue. ha-config's `blocked-upstream` was never maintained |
| 68 | 2026-12-12 | D1, D2 and D12 kept. D12: forms gain dropdowns, and they set fields for trusted authors only |
| 69 | 2026-12-12 | D8 simplified to the owner plus machine identities. Machine acceptor capabilities are in v1, per risk class, never `approve_untrusted`, never for a step the machine claimed or produced evidence for. Human approvers and outsider tiers are deferred; a public repository keeps the stub-and-hold guard |
| 70 | 2026-12-12 | D10: the newest summary wins; English only (#249 closes as Not planned); no @mention, since the assignment notifies PA (V28); a question for PA is a comment plus an assignment, and PA's reply unassigns PA |
| 71 | 2026-12-12 | D9: proposals are text only; writes are limited to the issue and its links; the field-suggestion workaround W1 is retired |
| 72 | 2026-12-12 | D11: two Actions jobs, one deterministic and one for judgment; no sweep. Amended by 88 |
| 73 | 2026-12-12 | The shared issue skill `github-issues`: one skill for every issue action, working in PA's repositories and handing off to `dev-file-upstream` elsewhere; it reads each repository's configuration at runtime; the source stays in the core and a build step generates a PA Marketplace plugin, with `./dev check` failing on drift. R6 checks each chat client's GitHub connector (V31) |
| 74 | 2026-12-12 | D12: the owner's queue is the saved view `assignee:@me` |
| 75 | 2026-12-12 | D13: the keys are `version`, `machine_identities`, `types`, `priority`, `areas`, `mode` and `autonomy`; no `legacy_labels` key |
| 76 | 2026-12-12 | D13: one variable, `TRIAGE_AUTONOMY` (the pause). The model families, the daily cap, the stale timer and the failure cap are core constants |
| 77 | 2026-12-12 | D14: the migration takes the legacy mapping as one-time input, sets native types and fields, deletes the labels and rewrites the forms; triage has no code for legacy labels afterwards. The check of the App permission baseline moves to #224 |
| 78 | 2026-12-12 | D14, the legacy mapping: `devex`, `infra` and `chore` become Task; `automation`, `integration` and `feature` become Feature; `bug` becomes Bug; P1, P2 and P3 become High, Medium and Low; conflicts go to PA. ha-config's machine identities include `github-actions[bot]`; the 10 `needs-adr` issues get decision issues; ha-config#138 is filed upstream, #140 gets a tracking issue, #414 keeps its link; ha-config's old workflow is retired at cutover |
| 79 | 2026-12-12 | D14: **a backtest on both repositories plus 10 reviewed live decisions** replaces the 4-week pilot |
| 80 | 2026-12-12 | D15: the extension points become v1 features: the Risk field, the three stop levels and machine acceptors. Merging, incidents and deployment move to #268, which this issue blocks |
| 81 | 2026-12-12 | D16: agent-created issues get deterministic validation; issues written by people always get the full model pass, even when the form's dropdowns were filled in; an issue written through PA's connector counts as written by PA. Superseded in part by 92 |
| 82 | 2026-12-12 | D17: the contract is native data |
| 83 | 2026-12-12 | The sessions: R0 to R10 replace S0 to S8.2, with the models, efforts and dependencies of the implementation plan |
| 84 | 2026-12-12 | New probes: V27 (atomic linked-branch claim), V28 (a bot's assignment notifies PA), V29 (App bots cannot be assignees), V30 (a cross-repository `blocked_by` outside PA's account), V31 (a chat client's connector creates issues and sets types and fields) |
| 85 | 2026-12-12 | Autonomy beyond triage belongs to #268; triage only keeps its extension points consistent with it |
| 86 | 2026-12-12 | The estimates: about 6,500 lines remain, out of about 9,700; about 110 acceptance scenarios, out of 190; 11 sessions instead of 14 plus a pilot |
| 87 | 2026-12-12 | PA's review of the open points: the writer's restoring of Backlog after it assigns PA is approved (D3, V11); outsiders' stub-only handling, the native-data reading of D17 and the core constants of D13 are approved; the autonomy level semantics of D15 are approved; no milestones remain for triage |
| 88 | 2026-12-12 | D11: a weekly sweep runs the deterministic job only, with no model, at most 50 issues per run; `adopt-check` and `queue owner` report a sweep silent for more than 8 days. Replaces the no-sweep line of row 72 |
| 89 | 2026-12-13 | D8: a body or comment whose last editor is not trusted is an outsider's, whoever wrote it (#272); two GraphQL reads supply the editor. Proposed by the session that built it, for PA's review |
| 90 | 2026-12-13 | D3: PA is assigned only where PA's direct action is needed (a request, PA's review); an issue ready to schedule waits in the Backlog unassigned, and PA pulls from it (PA, #237) |
| 91 | 2026-12-13 | D3, D7, D9 refined by R4 (#237): row 6 is found against the status the summary recorded, since GitHub keeps no event for a native status change (#289, PA's decision pending); the cycle check follows open blockers; another repository's readable issue is linked; an error answer is settled by the read-back (#291) |
| 92 | 2026-12-14 | Aligned in place with harness ADR 0007 (#298; PA's decisions of 2026-12-14): the agent account in every session, no credential of PA's, PA's acts prepared by the agent, `take` and `migrate` as `ask` rows with no prompt in the command (replacing the owner-Keychain option pending on #239), one identity for every client, the new emergency stop, chat-connector issues as agent-created, the GraphQL limit. Triage's Actions writer stays `GITHUB_TOKEN` (PA, #307; ADR 0007 decision 11). Applied by the impact assessment on #166; approved by PA on 2026-12-14 (PR #315): `take`'s approval, chat-connector issues, the emergency stop, the pause risk and machine acceptance |
| 93 | 2026-12-20 | D5, D6 refined by the R5 finding #317: a claim transition's reservation records its run in an intent commit with a 10-minute lease and a stop marker, a stopped holder's identity adopts it through one-winner recovery refs, a resumer sends only the writes the issue does not show, and the adopter's summary save fences the holder. Pending PA's approval in the PR |
| 94 | 2026-12-20 | D5, D6 refined by the R5 findings #318 and #319: one record shape, a checkpoint in the issue's summary. `generated` names a source's steps and the finished step reservations its lookup covered, by commit, so steps are found without a repository-wide scan, and a scan back to the oldest unsettled reservation finds an unrecorded or unconfirmed create. A stopped split is adopted. The claim's `checked` bounds the reset and reopen evidence and keeps the newest status change. Pending PA's approval in the PR |
| 95 | 2026-12-23 | D6, D11: **triage is delivered without Antigravity**, an approved exception to the same behaviour in every client. Its checks move from R6 (#240) to #404, outside #166, and GA5 (#304) no longer blocks R6. How it holds, proposed by the session that recorded it, for PA's review in the PR: `take` and `migrate` are refused in Antigravity until #404 |
| 96 | 2026-12-26 | D6, D11 refined by R6 (#240): `take` and `migrate` are registered behind their `ask` row. The rendered rules ask for the forms they can express, and the guard stops every other spelling: it asks PA in an attended Claude Code session and refuses elsewhere, naming the queue. `take` on a closed issue needs `--reopen` in the command that PA approves. The skill's issue actions are subcommands of `issue-triage`, so that each one gets the configuration, link and authorship checks: an agent closes only an agent's issue, never as completed, and reopens only what a machine closed. The generated plugin is `github-issues`. A new link or claim branch is read back with waits, since the live `take` found that GitHub may show it a moment late. Pending PA's approval in the PR |
| 97 | 2026-12-27 | D16: the judgment's turn limit is 2, not 1. `--json-schema` returns the plan through a second turn, and the pinned action fails a run that exceeds its limit (V21, live in R8). No tool is added. Proposed by the session that built R8, for PA's review |
| 98 | 2026-12-30 | D11 refined by #442: the weekly sweep takes one group of at most 50 open issues, in number order, chosen by the count of weeks, instead of the least recently updated 50. Decided by PA |
| 99 | 2026-12-30 | D14 §4 and D16 §7: the backtest replays a sample of both repositories instead of every issue. Past types and priorities are not scored, because PA finds them unreliable; PA marks proposals right or wrong on the 10 live decisions in pa-agent-kit and on 10 open ha-config issues. No wrong closure and no overwritten human value stay the gate. The replay may run the model locally on PA's Mac, about 45 runs in one sitting, as the only exception to "Actions only". Decided by PA |
| 100 | 2026-12-30 | D8: pa-agent-kit lists `folotp-claude[bot]`, `folotp-codex[bot]` and `folotp-antigravity[bot]` as machine identities, because they opened many of its issues. This replaces "listed only while something still writes as one". Decided by PA |
| 101 | 2026-12-31 | D11, D13, D16 refined by #522: an issue that the daily model cap stops says so in its summary, and a second workflow, `issue-triage-retry.yml`, starts triage on it again after the count resets, at most 10 issues a day, so that half of the cap stays for new events. Its one job holds `actions: write` and no secret. The cap stays 20. Approved by PA |
| 102 | 2027-01-01 | **Accepted** with R10 (#246), which sets `mode: apply` in pa-agent-kit. The gate of D14 §4 is met (#245): 284 pa-agent-kit and 391 ha-config issues checked without a model and 37 model runs, with no human value overwritten; PA judged both replayed closures right, accepted the cost, and reviewed ten live decisions and ten ha-config proposals. The statements about ADR 0007 were checked against `main`: the Codex network statement, V5 and V13 were brought up to date. Root ADR 0003 gains X26 |

## Links

- [#166](https://github.com/folotp/pa-agent-kit/issues/166):
  [v3](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7420323289),
  [amendment after #177](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7442853943),
  [amendment 2](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7445063011),
  [§14 probes](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7427702190),
  [the simplification of 2026-12-12](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7656604299)
- [#177](https://github.com/folotp/pa-agent-kit/issues/177),
  [#187](https://github.com/folotp/pa-agent-kit/issues/187),
  [#189](https://github.com/folotp/pa-agent-kit/issues/189),
  [#218](https://github.com/folotp/pa-agent-kit/issues/218),
  [#219](https://github.com/folotp/pa-agent-kit/issues/219),
  [#220](https://github.com/folotp/pa-agent-kit/issues/220),
  [#222](https://github.com/folotp/pa-agent-kit/issues/222),
  [#224](https://github.com/folotp/pa-agent-kit/issues/224),
  [#268](https://github.com/folotp/pa-agent-kit/issues/268),
  [#298](https://github.com/folotp/pa-agent-kit/issues/298),
  [#404](https://github.com/folotp/pa-agent-kit/issues/404) and
  [harness ADR 0007](0007-github-access-identities-and-approvals.md)
- [`harness/issue-triage.md`](../../issue-triage.md),
  [`harness/docs/issue-triage-acceptance.md`](../issue-triage-acceptance.md),
  [`harness/docs/issue-triage-implementation-plan.md`](../issue-triage-implementation-plan.md)
- GitHub documentation:
  - [issue statuses](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses)
  - [status webhooks](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/issue-status-webhooks-and-workflows)
  - [issue fields](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/managing-issue-fields)
  - [field values REST](https://docs.github.com/en/rest/issues/issue-field-values)
  - [issue forms](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms)
  - [default community health files](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)
  - [workflow events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issues)
  - [variables](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-variables)
- Claude Code: [CLI reference](https://code.claude.com/docs/en/cli-reference),
  [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)
