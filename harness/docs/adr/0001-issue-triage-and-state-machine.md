# 0001 — Issue triage and the issue state machine in the harness core

- **Status:** Proposed. This record is a work in progress, and it is edited in
  place until triage reaches production (PA, 2026-12-07). It becomes
  Accepted only when the full implementation is complete (session S8.2 of
  the [implementation plan](../issue-triage-implementation-plan.md)). Until
  then, every change to a decision is an update of this record, never a
  supersession (PA, 2026-12-10). It replaces the
  former records 0001, 0002 and 0003. Those three were Accepted but had not
  shipped. PA merged them into this record on 2026-12-07, as the owner's
  exception described in
  [`docs/adr/README.md`](../../../docs/adr/README.md) ("Append-only
  convention"). Numbers 0002 and 0003 are retired. Their text stays in git
  history and on #166.
- **Date:** 2026-12-07
- **Deciders:** PA (repository owner)
- **Consulted:** Codex, author of the first design; Claude, author of the
  revised designs, the spikes #177 and #187, the field probes and this record;
  a review panel of agents over three rounds (see "Review")

## Summary

Triage prepares issues, and the owner decides what gets implemented.

- **Fixed writer.** A deterministic writer classifies each issue (native type,
  the Priority field, area labels) and records its relationships and its
  state. A model is used only where judgment is needed, in one small bounded
  call (D16).
- **State.** It lives in native GitHub data: the status, two hold labels,
  "blocked by" links and sub-issues. From these, triage derives one of ten
  states, and each state names who acts next (D3).
- **Summary comment.** Each issue has one comment that opens with a plain
  headline: who acts next, and what to do.
- **Scheduling.** Triaged issues wait in Backlog. The owner or an approver
  moves an issue to Todo, which schedules it. For an outsider's issue, the
  same move is the approval.
- **"Fix issue #n now"**, said to a session, runs every step after one
  permission prompt (D6).
- **Multi-step work** is a parent issue with sub-issues: design, implement,
  deploy, verify, fix. Each PR closes its own sub-issue, and the parent closes
  when every step is done (D5).

The owner's four actions, and where each one happens:

| Action | Where |
|---|---|
| Schedule (Todo) | The issue's status, or a board card |
| "Fix #n now" | A session |
| Apply a proposed priority | The issue sidebar |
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
| Out of scope | D15 |
| Cost | D16 |

## Context and problem statement

PA wants one issue-triage capability for every repository that uses the
harness core ([#166](https://github.com/folotp/pa-agent-kit/issues/166)),
from Claude Code, Codex and Antigravity, on demand and from a GitHub Action.
It has to:

- validate or assign the type, priority and areas;
- close exact duplicates;
- record relationships;
- keep a state machine that separates what waits for PA from what an agent
  can implement, with PA in control of the queue;
- share one core across `pa-agent-kit` (public), `ha-config` and
  `network-config` (private, Free plan), and unknown consumers, while each
  repository can extend it.

The design was built on #166 in steps:

- designs v1 to v3;
- a review (R1–R20);
- PA's decisions (Appendix A);
- spikes #177 and #187;
- live probes;
- a three-round panel review.

Seven facts changed it after the former records:

1. **Issue fields became available for personal accounts** (2026-11-11). PA
   created GitHub's defaults: Priority (Urgent, High, Medium, Low), Effort,
   Start date and Target date.
2. **Field visibility.** A Restricted field is hidden from the agent Apps on
   a public repository.
   - PA made Priority Public on 2026-12-07, and the bot now reads #166's
     value (Medium).
   - On ha-config#1232 the field says Medium, while its label says
     `priority:P3`.
3. **Spike #177.** Native approvals hold suggested changes on a Free private
   user repository. gh-aw is rejected.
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
   - **A field suggestion is dropped silently,** although GitHub documents
     `add_field`. A type suggestion was held in the same repository. This is
     workaround W1.

## Decision drivers

- **Native first.** Use GitHub's native features unless there is a good
  reason not to.
- **The owner controls the implementation queue.**
- **Low cognitive load.** Nobody should have to remember how triage works.
  - GitHub itself says what to do: the headline, label descriptions, status
    descriptions and saved views.
  - Names are plain.
- **One shared vocabulary and a clear next actor.**
- **Human decisions survive.** The exceptions are listed (D10).
- **Public repositories.** Untrusted text never widens what the writer may
  do, never becomes anyone's instructions, and never triggers unbounded model
  runs.
- **A fixed core, configured at the edges.** The tunable limits change
  without a PR.
- **Cost of every execution.**
  - Native features first, deterministic code second, AI only for judgment.
  - The cheapest suitable model, a bounded and scripted call, and the tools
    the step needs.
- **No new credentials** (PA, 2026-12-08). GitHub access uses only:
  - the existing `folotp-claude` App, locally through `gh-token.sh`;
  - the official Claude App, through Claude Code workflows, existing or new:
    their Claude Code step acts with the Claude App's permissions, and they
    share the existing `CLAUDE_CODE_OAUTH_TOKEN` secret;
  - the `GITHUB_TOKEN` that GitHub issues to each Actions job and revokes at
    its end, which nobody creates or stores. The triage workflow's
    deterministic jobs write with it, as `github-actions[bot]`.

  The **owner token** serves only steps that are already attended: owner
  operations (`/dev-run-with-owner-token`, one prompt each) where an API
  exists. It is never used in an automated or autonomous path.
- **GitHub's limits.**
  - Issues have no conditional write.
  - Relationship writes take the numeric REST `id`, not the number.
  - Some writes are dropped silently: an unenabled field, an unassignable
    assignee, a type set without push access, a field suggestion.
  - API label writes create missing labels.
  - GitHub changes statuses on its own.
  - REST search ignores `field.` and refuses `status:`.
  - Free private repositories do not enforce rulesets.
  - Public repositories' scheduled workflows stop after 60 idle days.
  - A Free-plan Project allows one auto-add workflow.
- **Harness and credential limits.**
  - Core scripts use the Python 3.9 standard library.
  - Codex needs one approval per wrapped command.
  - The reader's private grant covers the current checkout only.
  - `CLAUDE_CODE_OAUTH_TOKEN` is meant for Claude Code itself, not for
    direct API calls.

## Considered options

| Choice | Options | Chosen |
|---|---|---|
| Phase | (a) eight `state:` labels; (b) labels mirrored to statuses; (c) **native status, native relationships, two hold labels**; (d) native only | c |
| Who schedules | (a) triage; (b) triage with veto; (c) **the owner and approvers, with an opt-in `schedule: auto`** | c |
| Multi-step work | (a) one issue; (b) always split; (c) **split when needed** | c |
| Priority | (a) labels; (b) **the owner's Priority field, default options**; (c) the field renamed P0–P3 | b |
| Holds | (a) **labels**; (b) a field | a |
| Areas | (a) **labels**; (b) a field | a |
| Proposals | (a) text only; (b) **native suggestions where GitHub holds them, text otherwise**; (c) gh-aw; (d) gh-aw plus the writer | b |
| Review states | (a) one per deliverable; (b) **one `in-review` state, the deliverable says what is reviewed** | b |
| Limits | (a) the configuration file; (b) all in variables; (c) **six tunable variables, other knobs as core constants** | c |
| Triggers | (a) issue events plus a `pull_request` fan-out; (b) **issue events plus a daily sweep** | b |
| Model location | (a) the session's model, a direct API call; (b) **subagents pinned by family name locally; Claude Code print mode in Actions** | b |
| Extension | (a) **fixed core, configured edges**; (b) pluggable states | a |

## Decision outcome

### D1. Placement and documents

| Part | Owner | Path | Synced |
|---|---|---|---|
| Policy constants: states, holds, transitions, categories, rubric, trust, reason codes, headline phrases, thresholds, engineering limits | Core | `harness/lib/issue_triage/` | Yes |
| Fixed command | Core | `harness/issue-triage` (`#!/usr/bin/python3 -IB`) | Yes |
| Reader operations | Core | `harness/lib/github_read.py` | Yes |
| Skill `/dev-issue-triage` and the planner subagents (generated from the core prompt and schema) | Core | `harness/skills/dev-issue-triage/` | Yes |
| Plan prompt and plan schema (versioned, byte-stable) | Core | `harness/lib/issue_triage/` | Yes |
| Operator and extension guide (normative: cheat sheet, commands, configuration, variables) | Core | [`harness/issue-triage.md`](../../issue-triage.md) | Yes, from the implementation PR |
| Starter workflow, configuration, issue forms, creation contract | Core | `harness/templates/` | Yes (templates) |
| This record; the acceptance list | Workshop | `harness/docs/` | No |
| Triage's tests (D17) | Workshop | `tests/test_issue_triage_*.py`, run by `./dev ci` | No |
| Configuration; tunable limits | Repository | `.github/issue-triage.json`; Actions variables `TRIAGE_*` | No |
| Installed workflow; forms | Repository, or the owner's public `.github` repository for forms | `.github/` | No |

- The implementation PR:
  - adds the core paths to `harness/core.files`;
  - updates `docs/harness-core.md` ("Core or workshop") and
    `docs/protected-main.md` (the area source);
  - makes `./dev check` compare the guide's tables with the core constants,
    which also drive `explain`.
- The implementation must satisfy
  [`harness/docs/issue-triage-acceptance.md`](../issue-triage-acceptance.md).
  Its documentation includes examples and recovery steps.
- No `.github/issue-triage.json` means triage is inactive, and the check
  passes.

### D2. Vocabulary: types, priority and areas

**Types.** The configuration maps each enabled native type to a core
category:

| Category | Meaning | Readiness evidence | PA's account |
|---|---|---|---|
| `defect` | Behaviour violated, or a live system failed | Reproduction or observed impact | Bug, Incident |
| `change` | A new or changed capability | The problem and the outcome wanted | Feature |
| `work` | Chores, maintenance, migrations, investigations | A scope | Task |
| `unmanaged` | Not triaged here | None | none |

- PA adds the native type **Incident** with the owner token.
- Classification follows design v1:
  - by the requested outcome;
  - a type only when the evidence supports exactly one;
  - conflicting evidence flagged;
  - every type write read back.
- An enabled type with no mapping does not refuse the configuration. Its
  issues get `waiting:pa` (reason `unmapped-type`), and `adopt-check` warns.
- Legacy type labels are converted on every run, and in batches by
  `migrate`.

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
  human-set one; instead it proposes the change in the headline (W1).
- Managed fields are **Public** in a public repository. `adopt-check`
  requires `visibility: ALL` there.
- The writer:
  - resolves field and option IDs itself;
  - writes one field at a time through `setIssueFieldValue`;
  - never calls `PUT` and never POSTs an empty array;
  - never sends a field suggestion (W1);
  - reads every write back.
- Triage does not touch Effort, Start date or Target date.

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
adapter.

**Native features are required** (PA, 2026-12-08). Triage runs only where
GitHub offers native issue statuses, issue types and issue fields, in
user-owned repositories: an organization-owned repository fails
`adopt-check` in v1, since nothing maps an organization to the people who
schedule, accept and receive notifications.
`adopt-check` fails without them, and triage stays inactive there. No
fallback is designed or built for repositories without them.

**Holds and blockers.**

- **Hold:** at most one of `waiting:pa` (the owner must act) and
  `waiting:reporter`. Every `waiting-pa` state carries the label, with a
  **reason code** from the core's table (see "Reason codes" below), so
  saved searches find it.
- **Open blocker:** an open `blocked_by` issue. A parent with open
  sub-issues derives `blocked` as well.
- **Triaged:** a valid summary for the current **revision**. The revision is
  the SHA-256 of the normalized title and body: whitespace, checkbox state
  and HTML comments are ignored. The deterministic stub summary of an
  untrusted, unapproved issue (D8) does not count as triaged.

**Scheduling.** An issue is scheduled when its status is Todo or later. A
scheduling act is recorded only when it comes from one of these:

- the owner or an approver with `schedule` (D8), through the status or a board card;
- GitHub, when such an approver assigns someone;
- a directive (`take`);
- the writer: for sub-issues it creates under a scheduled parent (D5); when
  it returns an already scheduled issue to Todo (`release`, a failed
  verification); or under `schedule: auto` for a trusted, unheld,
  triaged issue with a human at its origin and no proposed split (row 5).

Attribution:

- In Actions, the actor is the `status_changed` sender or the `assigned`
  actor.
- Locally, an unexplained Todo counts as the owner's on a trusted author's
  issue. This is a documented residual risk. It is never an approval of an
  untrusted author's issue, and it no longer holds once any autonomy level
  above `off` is enabled (D15).
- A Todo or later set by anyone else is reverted by the writer to its
  previous status, with `waiting:pa` (`unauthorized-schedule`).

**Derived states.** Exactly one applies: the first rule that matches.

| # | State | Rule | Headline (what the owner reads) |
|---|---|---|---|
| 1 | `closed` | Closed | CLOSED: <reason> |
| 2 | `unmanaged` | The type maps to `unmanaged` | Not triaged here |
| 3 | `waiting-pa` | `waiting:pa` | YOUR MOVE: <reason in plain words> |
| 4 | `needs-triage` | Not triaged for the current revision, reopened since the last run, or inconsistent | Triage is pending |
| 5 | `waiting-reporter` | `waiting:reporter` | Waiting for the reporter: <question> |
| 6 | `blocked` | An open blocker, or open sub-issues | Waiting for: #a, #b (<n> of <m> done) |
| 7 | `ready-to-schedule` | Backlog | YOUR MOVE: schedule it, or close it |
| 8 | `ready-for-implementation` | Todo, no active claim, no assignee | Scheduled: nobody has started |
| 9 | `in-progress` | Todo or In progress, with an active claim or any assignee | In progress: <claimant> since <date> |
| 10 | `in-review` | In review, with the review evidence for its deliverable | By next actor (D17): YOUR REVIEW: <what> (#PR, design or result); or "In review: fixing findings"; or "In review: automated review pending" |

The headline phrases are fixed core constants, and they need no model.

**Review evidence** by deliverable:

| Deliverable | Review evidence |
|---|---|
| `design` | An open, ready design PR, or the design comment recorded by `request-review --artifact` |
| `implementation` | An open, ready, linked PR |
| `verification` | The **latest** result recorded in the summary is `pass` |
| `operation` | Not reviewed: an owner-performed operation gets `waiting:pa` (`owner-operation`) once it is scheduled and has no open blocker; while blocked it derives `blocked` |

**Inconsistent combinations.** The writer never creates these, and a run
names each one:

- In progress with an open blocker;
- In progress with no claim and no assignee;
- In review without the review evidence for its deliverable;
- both holds;
- `waiting:reporter` on a status other than Backlog;
- a hold on a closed issue.

Each is resolved by D4: reconcile fixes what needs no judgment, and the rest
gets `waiting:pa` (`inconsistent`).

**Deliverables.** Every triaged issue has one:

| Deliverable | Ends when |
|---|---|
| `design` | Its PR merges, or an approver closes it after accepting the design comment |
| `implementation` | Its PR merges |
| `operation` | A deployment or a tag push. In v1 the owner performs it and closes it as Done, and the closure is its record. A later performer other than the owner ends it with an evidenced record, like a verification (D15). A version-bump PR is an `implementation` |
| `verification` | `complete --result pass`, accepted by an approver |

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

Work that GitHub starts this way on an unscheduled issue is reverted, with
`waiting:pa` (`started-before-scheduling`). An untrusted PR author changes no
status, and the sweep reports such PRs. Every other human status change is
kept and reassessed. A conflict gets `waiting:pa` (`conflict`).

**Reason codes.** A core table with one plain-language line per code, and the
act or condition that resolves it (row 9). It is used in the headline, by
`queue owner`, and to avoid re-raising an answered hold:

- `unmapped-type`, `owner-operation`, `inconsistent`, `conflict`;
- `unauthorized-schedule`, `unauthorized-close`, `started-before-scheduling`,
  `confirm-scheduling`;
- `untrusted-unreviewed`, `untrusted-scope`, `schema-rejected`;
- `pr-merged-after-reopen`, `pr-closed-unmerged`;
- `step-not-planned`, `parent-closed`, `parent-reopened`, `parent-unscheduled`,
  `parent-complete`;
- `blocker-not-planned`, `edited-while-claimed`, `split-changed`;
- `suggestion-applied-not-held`, `cross-repository-edge`;
- `stale-claim`, `stale-hold`, `repeated-failure`, `pr-merged-unlinked`.

### D4. Transitions

Actors:

- **T:** triage (reconcile or a plan);
- **I:** an implementer (`claim`, `release`, `request-review`, `complete`,
  `take`);
- **O:** the owner or an approver holding the capability the row needs (D8): `schedule` for scheduling rows (or `approve_untrusted` on an outsider's issue), `accept_design` or `accept_verification` for row 22;
- **H:** another human;
- **G:** GitHub.

`explain` prints this table for the synced version. Scheduling rows are keyed
on the **status change and its actor**, from any open state. The other rows
are keyed on the derived state.

The Writes column is what `mode: apply` writes. In `mode: propose`, a T write
that needs judgment becomes a proposal (D9): summary text, or a native
suggestion where approvals are on. Rows 5, 6, 7 and 25 are such writes. Holds,
the initial Backlog, D3's reverts, rows 13 and 14 (the consequences of an
owner's act) and the I rows write in either mode.

| # | From | To | Actor | Writes | Guard |
|---|---|---|---|---|---|
| 1 | new or reopened | `needs-triage` | G | Backlog, or the chosen status | None |
| 2 | any open | `waiting-pa` | T or I | Add `waiting:pa`, with a reason code; remove `waiting:reporter` if present, so one hold remains (the summary keeps the reporter's open question); nothing else | A reason in the table applies, and the summary records no owner answer to the same condition with unchanged evidence (`inconsistent` is exempt) |
| 3 | `needs-triage`, status none or Backlog | `ready-to-schedule` | T | Backlog; full summary, including the split proposal | Readiness evidence; repository guards. Migrated issues: "scope pending" |
| 4 | `needs-triage`, status Todo or later | its derived state | T | Summary only, status kept; re-bind the analyzed revision | The scheduling was recorded (D3); a trusted author, or an approver's approval bound to this revision (D8). `waiting:pa` (`split-changed`) when the proposed split changed |
| 5 | `needs-triage` or `ready-to-schedule` | `ready-for-implementation` | T | Todo (`mode: propose`: a proposal) | `schedule: auto`; trusted author, and a human at the issue's provenance root (an agent-created issue never schedules itself); no proposed split (the owner schedules a parent, then row 13 runs); no hold; triaged |
| 6 | `needs-triage` | `blocked` | T or I | A `blocked_by` link (`mode: propose`, T: a proposal) | The blocker is an issue |
| 7 | `needs-triage` | `closed` (Duplicate) | T | Duplicate with `duplicate_issue_id` (`mode: propose`: a close suggestion where approvals are on, V17, else a proposal) | D7 |
| 8 | `waiting-reporter` | `needs-triage` | T | Remove the label | The reporter replied or edited after the question |
| 9 | `waiting-pa` | its derived state | T | Remove the label if still present; record the answer | The reason is resolved: the act its reason code names (for example scheduling with `approve_untrusted` for `untrusted-unreviewed`, a type mapping for `unmapped-type`) or its condition no longer holds; or the owner removed the label, an explicit "seen, leave it". A comment or an edit alone is not an answer |
| 10 | `blocked` | its derived state | T | None | Every blocker closed as Done (Not planned: row 2, `blocker-not-planned`; Duplicate: a proposal to move the edge) |
| 11 | status none or Backlog | status Todo or later | O, or G by O's assignment | Record the scheduler and the revision; on a parent with a split, row 13 follows | The revision equals the analyzed one |
| 12 | status none or Backlog | status Todo or later | H, G by someone without `schedule`, or G from a non-owner's PR | Revert to the previous status; row 2 (`unauthorized-schedule` or `started-before-scheduling`) | — |
| 13 | a scheduled parent with a recorded split | `blocked` | T, or I `take` | Create each step from the parent's summary: marker, summary, status Todo, sub-issue link, `blocked_by` order. Existing open writer-created steps in Backlog return to Todo instead, and lose a `parent-unscheduled` hold; closed steps are left alone. Deterministic, no model | Scheduled by O or a directive; revision unchanged; no active claim on the parent |
| 14 | status Todo or later | Backlog | O | Record it. The writer returns every open writer-created step (Todo, In progress or In review) to Backlog, and their claims become void (D6). A step with a human assignee or an open linked PR also gets row 2 (`parent-unscheduled`), so the owner decides what happens to that work | Unscheduling |
| 15 | any open, not closed | `in-progress` | I `take` | Directive record, Todo, row 13 if needed, a claim, In progress | The owner's directive after a permission prompt (D6) |
| 16 | `ready-for-implementation` | `in-progress` | I `claim` | Claim record; In progress; a linked branch where possible | D6 |
| 17 | `ready-for-implementation` | `in-progress` or `in-review` | G (a linked PR by a trusted author or machine identity), then T | T records the PR as an active claim | Scheduled |
| 18 | `in-progress` | `ready-for-implementation` | I `release` | Release record, naming the claim's linked branch, which then stops counting as a claim (D6); Todo | None |
| 19 | `in-progress` | `in-review` | I `request-review [--artifact <url>]`, or G (a PR or design PR marked ready), then T | In review; the summary links the evidence | An active claim and the review evidence |
| 20 | `in-progress` (verification) | `in-review`, or `closed` (Done) | I `complete --result pass --evidence <url>` | Result in the summary; In review. Under `schedule: auto`, still In review: a verification is always accepted by an approver | An active claim |
| 21 | `in-progress` (verification) | `blocked` | I `complete --result fail --evidence <url>` | Result in the summary; status Todo; claim released. The writer creates a "Fix" Bug step and, when the repository needs one, a "Redeploy" `operation` step under the parent, both Todo. A verification without a parent gets them as top-level issues, Todo, linked as related. The redeploy step is `blocked_by` the fix; the verification is `blocked_by` both | An active claim; evidenced failure (PA, 2026-12-07). The summary counts this verification's failed results: at `TRIAGE_MAX_VERIFY_FAILURES` (default 2), no step is created and row 2 applies (`repeated-failure`) |
| 22 | `in-review` | `closed` (Done) | O (closes), or G (merge), then T | Remove holds; record the PR or acceptance | Design: merged, or accepted by O. Implementation: merged. Verification: closed by O |
| 23 | `in-review` | `in-progress` | O (In progress: rework), or G (PR back to draft or closed unmerged), then T. A changes-requested review is not this row: it changes only the next actor (D17) | In progress | An active claim; else row 2 (`pr-closed-unmerged`) |
| 24 | any open | `needs-triage` | T | Remove holds; mark the revision stale | The revision changed. Untrusted author, scheduled: approval revoked, back to Backlog, and its writer-created steps follow row 14 (Backlog, claims void, `parent-unscheduled` where work exists) and lose the inherited approval. Claimed: approval revoked if untrusted, status kept, row 2 (`edited-while-claimed`) |
| 25 | parent, every step closed | `closed` (Done) | T | Close the parent. In `mode: propose`: a proposal, and row 2 (`parent-complete`) so the owner accepts or reopens work | Every step is Done or Duplicate; the parent has no deliverable of its own; not reopened since its last step closed (else row 2, `parent-reopened`) |
| 26 | parent, a step Not planned | `waiting-pa` | T | Row 2 (`step-not-planned`) | Every step closed |
| 27 | parent closed with open steps | (steps) `waiting-pa` | T | Row 2 (`parent-closed`) on each open step | — |
| 28 | any open | `waiting-pa` | T | Row 2 (`pr-merged-after-reopen`) | A linked PR merged after the last reopen |
| 29 | `closed` (Duplicate by triage) | `needs-triage` | T | Reopen; explain | D7's post-write check failed |
| 30 | any | `closed` | O, H, G, D7 | Remove holds | Any closure, except a Done closure by H: that is row 32 |
| 31 | `waiting-pa` (`owner-operation`) | `blocked` | T | Remove `waiting:pa` | An open blocker appeared on the operation step; row 2 raises the hold again once it is unblocked |
| 32 | `closed` (Done) by H | `needs-triage` | T | Reopen with the previous status; row 2 (`unauthorized-close`) | A Done closure by someone without the deliverable's capability (D8), not by a merge (row 22). Not planned and Duplicate closures by H stay (row 30) |
| 33 | `needs-triage` | `waiting-reporter` | T | Add `waiting:reporter`; the summary asks the reporter one question | A required fact (form or readiness) is missing and only the reporter can supply it; status Backlog; no `waiting:pa`. The sweep finds the reply (no reporter-reply trigger in v1, decision 9) |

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
- **Creation.** When the parent is scheduled (by O or a directive), row 13
  creates every step as Todo, deterministically. Blocked steps derive
  `blocked`, and they become ready when unblocked. Nobody schedules each
  step.
- `claim` refuses any parent with a recorded split, created or not: the
  work is in its steps. For an uncreated split it points to `take` or to
  scheduling instead, in every `mode`, so the parent stays open until
  verified.
- **Inheritance** is checked at creation. Each step records its own
  scheduling (provenance in its summary JSON). Two cascades remain:
  - unscheduling the parent (row 14);
  - revoking an untrusted parent's approval (row 24): the steps lose the
    inherited approval and follow row 14.
- **A failed verification** creates the Fix and Redeploy steps
  automatically (row 21), under its parent, or as top-level issues when the
  verification has none. Triage never writes code: the fix is done by
  whoever claims the Fix step.
- The parent derives `blocked` while steps are open. A step's `closed` event
  makes the `parent` job dispatch its parent's run (D11, row 25).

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
- Untrusted authors' linked PRs are listed only. They count neither for the
  state nor for claims.
- Triage reads a linked PR's state (open, closed, draft, merged) and head
  SHA from GitHub. Everything else about its review comes only from #218's
  readiness function (D17).

### D6. Claims and the owner's directive

**Claims** are write-once records:

1. **Preconditions:**
   - `ready-for-implementation`;
   - the revision is unchanged;
   - no open blocker or step, and no uncreated split;
   - no active claim;
   - no open trusted linked PR or branch;
   - no assignee.
2. **Post** a comment whose first line is
   `<!-- harness-triage:claim v1 nonce=… -->`, with the client, the
   identity, a nonce and the branch.
3. **Active claim:** the earliest valid claim by `created_at`, then by ID.
   - Only machine identities and trusted authors count.
   - A trusted linked PR recorded by row 17 is also an active claim, until
     it closes or merges. So is a trusted linked branch (a Development link
     by a trusted identity), until it is deleted, its PR closes, or the
     claim that linked it is released or void; the branch then stays for
     the next implementer to reuse or delete, and no longer counts. So the
     queue never offers work that `claim` refuses.
   - A claim is void after a release
     (`<!-- harness-triage:release v1 nonce=… -->`, same identity and
     nonce), a close, a reopen, a human Todo or Backlog, or the parent's
     unscheduling.
4. **Settle.** Lose: withdraw. Win: wait the settle delay (10 seconds), then
   re-read.
5. **The winner** sets In progress and links its branch (`createLinkedBranch`
   where possible). App bots cannot be assigned, so the record is the trace.
6. **Staleness.** A silent claim gets `waiting:pa` (`stale-claim`). It is
   never released automatically.

**"Fix issue #n now"** (PA, 2026-12-07). The session runs
`issue-triage take <n>`, which **always asks for the owner's permission**
locally. Then, in one run, it:

1. offers to reopen the issue if it is closed;
2. triages it if needed, through the pinned planner, asking any question in
   the chat instead of putting a hold, and recording the answers;
3. records the directive (client, time) and sets Todo, which counts as
   scheduling and approval;
4. creates or re-schedules the steps (row 13), unless the owner says no
   split;
5. claims the first unblocked step, or the issue itself;
6. prints a brief of 40 lines or fewer: scope, criteria, deliverable, branch,
   claim.

`take` reports each guard that still fails, in the chat, with the owner's
choices. For example, against another active claim: stop, wait, or set the
issue to Todo, which voids that claim. When the `input_hash` matches, no model
is called. The `@claude` comment path is not in v1.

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
  - an untrusted author;
  - a "possibly related" score.

  Two reports of one symptom needing separate fixes are not duplicates. A
  score alone never authorizes a closure.
- Candidates come from the deterministic scorer (D16). The writer records why
  it closed, and links the canonical issue.
- The writer resolves every issue number to its numeric REST `id` itself
  (`duplicate_issue_id`, sub-issue, dependency, "relates to"). It refuses IDs
  from a plan, and requires an open target in the same repository.
- Before writing, it re-reads both issues. After writing, it reads back the
  state, the reason, the status and `duplicateOf`. If the target closed in
  between, it reopens the issue (row 29).
- In `mode: propose`, an exact-duplicate closure is a close suggestion where
  approvals are on (V17). Its acceptance is post-checked.
- A pair that a human reopened after a machine closure is never closed again.

**Relationships.**

| Edge | Use |
|---|---|
| Sub-issue | A concrete decomposition |
| `blocked_by` | One must finish first |
| "Relates to" | Related; native, same repository, read back |

- The writer inspects both ends and the existing parent, checks existing
  edges and cycles, applies once, and reads back both ends.
- Conflicts, cycles, an ambiguous direction or another repository go to
  `waiting:pa` (`cross-repository-edge`) or to a proposal.
- An edge to an untrusted, unscheduled issue is a proposal.

**Issues that agents create** follow the **creation contract** (PA,
2026-12-07), defined in the core's templates:

- the native type;
- the priority when known;
- `## Scope`, `## Acceptance criteria` and `## Deliverable`;
- the relationship links.

The forms use the same headings (D12). The deterministic pre-pass reads them,
so a conforming issue needs no model. With `automatic_writer: actions`, the
creating session runs no triage. PA's global rule becomes: "follow the
creation contract, then run `/dev-issue-triage apply` unless the repository's
automatic writer is the Action". This is PA's follow-up (design decision 4).

### D8. Trust and untrusted text

- **Trusted:**
  - OWNER;
  - MEMBER, with write permission checked live for organizations;
  - COLLABORATOR with write permission, checked live;
  - machine identities, by numeric ID.
- **Approvers** hold up to four separate capabilities (PA, 2026-12-08):
  - `schedule`: schedule an issue (D3);
  - `approve_untrusted`: approve an outsider's issue for triage, by
    scheduling it. On an outsider's issue this capability alone authorizes
    that scheduling act (rows 11 and 12), without `schedule`;
  - `accept_design`: accept a design;
  - `accept_verification`: accept a verification.

  The owner holds all four. The configured `approvers` are numeric IDs, each
  with all four or a named subset (D13). In v1 a machine identity is refused
  for every capability. Two rules are permanent: a machine identity never
  holds `approve_untrusted`, and nobody but the owner accepts a step they
  claimed or whose evidence they produced.
- **An untrusted author's issue** gets no model run. It gets a deterministic
  **stub summary** headed: "Outsider's issue. Moving it to Todo approves its
  text for triage and schedules it. To refuse, close it." It also gets
  `waiting:pa` (`untrusted-unreviewed`). It is not "triaged".
- **Approval.** An approver with `approve_untrusted` schedules the issue, attributed in Actions or by
  a directive. The approval binds the revision at that moment.
  - The model triage then **runs** and writes the scope.
  - A later edit by the untrusted author revokes the approval (row 24).
- **Provenance.** Machine-created issues inherit their source's tier and
  approval, recorded in their summary JSON.
- **Evidence.** Every item is provenance-tagged. Scope and criteria must cite
  trusted items, and the writer checks the citations. Otherwise row 2
  applies (`untrusted-scope`).
- **Sanitization.** It applies to every string the writer posts, quoted or
  model-written:
  - fences longer than any backtick run;
  - markers stripped;
  - @mentions neutralized, except the core's fixed owner notification (D10);
  - closing keywords broken;
  - no untrusted title or link in a stub headline.
- Text is data, never shell input. No `vars.*` value is interpolated into a
  `run:` step.

### D9. Planner, writer, modes and proposals

**Planner and writer.**

- `evidence` builds the full, provenance-tagged bundle for the code.
  `evidence --for-model` builds the **judgment projection**, the only input
  a model sees (D16).
- A plan must pass a strict schema:
  - `additionalProperties: false`;
  - enums;
  - string length caps;
  - an operation-count cap.

  A rejected plan writes nothing, and row 2 applies (`schema-rejected`).
- `apply` is the only writer.
  - **Scope.** Its operations may target only:
    - the run's issue;
    - sub-issues it creates;
    - the existing writer-created steps of the run's issue (rows 13, 14,
      27);
    - the run's issue's parent, for row 25, and for row 21's sub-issue
      links of the Fix and Redeploy steps it creates;
    - the top-level Fix and Redeploy issues it creates for row 21 when the
      verification has no parent;
    - edges incident to the run's issue, or between issues created in the
      same run.

    Everything else is `withheld: out of scope`.
  - **Per write.** It re-reads live state, enforces D4, uses additive and
    removal endpoints, reads every write back, and records status and field
    writes as `pending`, then `done`, in the summary.
  - It never adds an assignee: GitHub would schedule the issue.

**Modes.** `mode: propose` (the default) or `apply`.

| Mode | Plan application | Reconcile |
|---|---|---|
| `propose` | Writes only the summary, plus native suggestions where approvals are on | Writes only what needs no judgment: holds, the initial Backlog, and D3's reverts |
| `apply` | Writes | Writes |

- The explicit operations write in either mode: `take`, `claim`, `release`,
  `request-review`, `complete`, `provision`, `migrate`, and rows 13 and 14
  after the owner schedules or unschedules.
- The command `preview <n>` writes nothing. It doubles as "why is #n here?".

**Proposals.**

- **Native suggestions** (decision 12, kept in v1). The type, an added
  label and a closure are held where GitHub supports it. Each carries
  `rationale`, `confidence` and `suggest: true` (`isSuggestion` for a
  closure). They are used for:
  - a human-set value;
  - every holdable change in `mode: propose`.
- Everything else is summary text: status, relationships, removals,
  assignees and **field values**. The headline carries priority proposals:
  "Proposed: Priority High (now Medium). To apply: issue sidebar › Priority".
- > **Workaround W1** (reported upstream on
  > [community #189141](https://github.com/orgs/community/discussions/189141#discussioncomment-20232556)):
  > GitHub drops field suggestions silently. Priority proposals are
  > headline text, `mode: propose` writes no field, and no field write
  > carries `suggest: true`. Exit: a probe sees a field suggestion held.
- **Direct writes** of holdable kinds carry `rationale` and `confidence`.
  The automation level (default Cautious: HIGH confidence applies) may hold
  one. Read-back reports each write as applied, held or failed.
- **Outcomes.**
  - `GET …/issues/{n}/suggestions` gives `state` (`pending`, `applied`,
    `approved`, `dismissed`, `replaced`, `invalidated`) and `resolved_by`.
  - An accepted value is human-set. A dismissed one is not re-proposed for
    the same revision. `invalidated` means unknown.
- **Per repository.**
  - `adopt-check` checks that suggestions are held, and `provision` records
    the owner's confirmation.
  - Until then, and in public repositories until V1 passes, proposals are
    text.
  - A suggestion that GitHub applies instead of holding is reported, not
    restored. It raises `waiting:pa` (`suggestion-applied-not-held`) and
    stops further suggestions.
- **No gh-aw** (#177). It is rejected for these reasons:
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
| Accepted suggestion | `resolved_by` |

A human-set value is never changed automatically, except in these four cases:

1. holds removed by D4's hold-ending rows;
2. an unauthorized scheduling reverted (row 12);
3. an approval revoked by an edit (row 24);
4. a parent closed when its steps are done (row 25).

The writer may change its own machine-set values.

**Markers.** Three are defined:

- `<!-- harness-triage:summary v1 rev=N -->`;
- `<!-- harness-triage:claim v1 nonce=… -->`;
- `<!-- harness-triage:release v1 nonce=… -->`.

A summary counts only from a machine identity (numeric ID, `user.type ==
Bot`). Claims and releases may also come from trusted authors. Anything else
is ignored, never folded in, and reported as spoofed. The summary JSON holds
everything else: provenance, directives, results, design artifacts and the
split.

**The summary comment** has one fixed layout:

```
<!-- harness-triage:summary v1 rev=N -->
**<HEADLINE>**
Why: <plain reason; never a code>
Do next: <the one action, and where>
Since: <YYYY-MM-DD> · flagged as stale after <n> days
Proposed: <any proposal, with how to apply it>

| Type | Priority | Area | Delivers | Steps | Blocked by | Duplicates |
<one row, plain words; who set each value>

Scope … Acceptance criteria … Questions …
History: <dates of the main events>
<details><summary>Details for tools</summary>
state · revision · input_hash · cost counters · JSON (schema 1)
</details>
```

- The headline, "Why" and "Do next" come from the core's fixed phrase table
  and reason codes, so they cost no model.
- The phrases are in English by default. `"language": "fr"` uses the core's
  French table (PA's option, D13).
- The sweep edits the summary silently.
- The summary is pinned only when no other comment is pinned.
- Two valid summaries are folded into the oldest. JSON fields are only added
  within one schema version.

**Notification** (PA, 2026-12-07). When an issue newly becomes the owner's
move (`waiting-pa`, `ready-to-schedule`, or `in-review` whose next actor
is the owner or an approver, D17), the writer posts one short comment. No
notification while the implementer or the automated reviewers have the
move. It is a fixed template with
no model text, and it is posted once per condition key:

> @<owner> Your move: <headline>. Details in the triage summary above.

`"notify_owner": false` turns this off, and `adopt-check` reports the
setting. The notification is the only @mention the writer ever posts.

**Idempotency and handoff.**

- A repeated event changes nothing.
- A retry recognises completed steps from live state.
- A fresh session continues from the summary alone.

### D11. Execution

**Local runs.**

- The configuration is read from `origin/<default>`.
- Reads use the read-only App token within the core's read budget.
  "Evidence incomplete" withholds dependent writes.
- Writes run as one wrapped command: `gh-token.sh <bot> -- issue-triage
  apply …`, which is one Codex escalation.
  - `apply` is allowlisted exactly.
  - `claim`, `release`, `request-review` and `complete` are allowed by name.
  - **`take`, `provision` and `migrate` always prompt.**
- The skill forbids every other issue write during triage. The residual
  direct-`gh` risk is documented, and v1 adds no guard rule (design
  decision 5).
- The model step runs in a pinned planner subagent (D16).
- **Reader operations** (consolidated):
  - `labels`;
  - `issue-timeline`;
  - `issue-relationships` (sub-issues, parent, blocked by, blocking,
    relates to);
  - `issue-development` (linked PRs and branches, a PR's closing issues);
  - `issue-fields` (definitions and values);
  - `planning-statuses`;
  - `collaborator-permission`;
  - `issue-suggestions`;
  - `repo-settings`;
  - `pr-readiness` (D17: the PR's state, head, review decision, threads and
    checks, for the readiness function).

**Actions.** The starter `issue-triage.yml` passes actionlint and
`check-pins`. The owner installs it with the owner token.

- **Triggers.**
  - `issues`, with explicit types: `opened`, `reopened`, `edited` (title or
    body), `closed`, `assigned`, `unassigned`, `unlabeled` (holds only),
    `status_changed`, `typed`, `untyped`, `field_added`, `field_removed`;
  - `workflow_dispatch`, with a numeric `issue` input, from the owner, the
    sweep, the `parent` job, or #218's review workflow (D17);
  - a daily `schedule` at a fixed local time (`timezone:`).

  There is no `pull_request` trigger and no comment trigger: PR events
  arrive through #218's dispatch (D17).
- **Jobs.** The default is `permissions: {}`. Checkouts use the default
  branch with `persist-credentials: false`. A `setup` step turns variables
  into validated, clamped outputs, and only those outputs reach expressions.

  | Job | Permissions | Secrets | Does |
  |---|---|---|---|
  | `reconcile` | `contents: read`, `issues: write`, `pull-requests: read`, `checks: read`, `actions: read` | None | Derives the state; applies the rows that need no judgment (row 13 included); decides whether a model is needed; records the `status_changed` sender; outputs the parent's number when a step closes |
  | `parent` | `actions: write` | None | Only when `reconcile` output a parent: dispatches the parent's run, which reconciles it in its own concurrency group. A separate job, so that no job holds both `issues: write` and `actions: write` |
  | `plan` | `contents: read`, `issues: read`, `actions: read` | `CLAUDE_CODE_OAUTH_TOKEN`; no `id-token` | Only when D16 needs a model. Group `issue-triage-plan`, `queue: max` (V22), so one runs at a time. Its first step counts today's completed plan runs; at `TRIAGE_MODEL_RUNS_PER_DAY` it stops with "cap reached" and no model call, which makes the cap exact under concurrent events. Then one isolated Claude Code print-mode call. Skipped without the secret |
  | `apply` | `contents: read`, `issues: write`, `pull-requests: read`, `checks: read` | None | Validates the plan's schema and scope; runs the writer |
  | `sweep` | `contents: read`, `issues: read`, `pull-requests: read`, `actions: write` | None | Dispatches per-issue runs within its cap, for issues where reconcile would write: inconsistent issues; closed blockers; answered holds; Backlog or Todo issues with an unreflected open linked PR or trusted linked branch; parents whose steps are all closed; steps whose parent is closed or in Backlog; `in-review` issues whose PR head or reviews changed, or whose linked PR closed, since the last run; issues in Todo or later with no recorded scheduler (a missed or failed `status_changed` run), which reconcile reverts or records. Lists status-less issues without a summary for `migrate`. Flags staleness and a disabled schedule |

- **Concurrency.** Per-issue runs use `issue-triage-<number>`,
  `cancel-in-progress: false`, and `queue: max` (V22), so no pending run is
  replaced: a `status_changed` event's sender exists only in that event, and
  it is the proof of a scheduling act (D3). Every run re-derives the whole
  state, so queued runs are idempotent.
- **Other rules.**
  - Failures fail the job.
  - `GITHUB_TOKEN` writes start no runs. App writes are reconciled
    idempotently.
  - **One automatic writer:** `automatic_writer` is `none` or `actions`.
    `github-actions[bot]` is a machine identity only under `actions`.
  - Local explicit operations are not serialized with Actions. The claim
    protocol and read-back bound that risk.

### D12. Forms, views and Projects

**Issue forms.**

- The core ships starter forms (Bug, Incident, Feature, Task) and a
  `config.yml` with `blank_issues_enabled: false`.
- PA's account keeps them as **default community health files** in a public
  `folotp/.github` repository, created with the owner token. Repositories
  without their own template folder use them: here pa-agent-kit and
  network-config. ha-config keeps and migrates its own.
- A form sets the native `type` only. It cannot set a field. It sets no
  managed label and no assignee.
- **Incidents** borrow their structure from the `incident-response` skill of
  Anthropic's `engineering` plugin, without depending on it. Severity is the
  native Priority field, never a SEV label. When an Incident's impact is
  recorded, triage proposes a last **Postmortem** step in its split
  (deliverable `design`): a blameless write-up with the timeline, the root
  cause (five whys) and the follow-up issues, a regression test among them
  (D17). The owner removes it before
  scheduling when it is not worth it.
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

**Owner views** (PA, 2026-12-07). The owner's cross-repository queue is a set
of **saved views on GitHub's issues dashboard**. They are native, private,
span every repository, and need no bot access. The guide gives their exact
filters:

1. "Your move": `is:issue is:open user:<owner> label:waiting:pa`;
2. "To schedule": `is:issue is:open user:<owner> status:Backlog
   -label:waiting:reporter -label:waiting:pa`;
3. "In review": `is:issue is:open user:<owner> status:"In review"`.

`queue owner` prints the same three groups.

A **private "Your queue" Project** is documented as an optional alternative,
with its limits:

- the bots cannot read or write it;
- the Free plan allows one auto-add workflow per Project, so it cannot fill
  itself from three repositories (#187 F7);
- items must be added by the owner, or through a form's `projects:` key.

**Public Projects** are optional and display-only.

- Only public repositories and Public fields appear in them.
- The Apps cannot write them.
- With status sync on, a card move is the mover's status edit: scheduling if
  the mover is an approver, reverted otherwise.

**Native descriptions.** `provision` writes the descriptions of the hold
labels:

- `waiting:pa`: "Your move. Read the triage summary. Removed automatically."
- `waiting:reporter`: "Waiting for the reporter's reply."

Status descriptions are set by the owner with the owner token, where the API
allows:

- Backlog: "Not scheduled. The owner decides."
- Todo: "Scheduled."
- In review: "Waiting for a review or a decision."

### D13. Configuration and the extension contract

**Fixed by the core:**

- states, precedence, statuses and how they are matched;
- holds and reason codes;
- transitions, deliverables, the writer, the schema and markers;
- trust tiers, categories, levels and the rubric;
- headline phrases (English and French);
- thresholds, the settle delay and the **engineering limits**.

The engineering limits are:

| Limit | Value |
|---|---|
| Reads per run | 150 |
| Searches per run | 10 |
| Model turns | 1, plus 1 repair |
| Timeout | 3 minutes |
| Output tokens | 2 000 |
| Projection | 16 KB |
| Reporter stale timer | 30 days |
| Claim stale timer | 14 days |

The pilot tunes them in the core.

**`.github/issue-triage.json`** is reviewed through a PR and read from the
default branch. The guide (§4.1) is normative for every key and sub-key:

- required: `version`, `machine_identities`, `types`, `priority`
  (`field`, `levels`);
- optional: `mode` (`propose` or `apply`), `automatic_writer` (`none` or
  `actions`), `schedule` (`manual` or `auto`), `approvers`, `areas`,
  `legacy_labels`, `readiness`, `approvals`, `notify_owner` (default true),
  `language` (`en` or `fr`), and `pilot` (a smaller gate, D14).

`approvers` is a list of logins, each holding all four capabilities, or an
object that maps each capability (`schedule`, `approve_untrusted`,
`accept_design`, `accept_verification`) to logins (D8).

Unknown keys, unmanaged labels and unsupported versions are refused.
`machine_identities`, `approvers` and `readiness` change trust or
enforcement, so they get owner review, with CODEOWNERS where present.

**Tunable limits: six Actions repository variables** (PA, 2026-12-07;
the sixth on 2026-12-08). Actions reads them. A local run reads them only
for an explicit operation that needs one (`complete` reads
`TRIAGE_MAX_VERIFY_FAILURES`), through the bot's Actions variables: read
where the App has it (#224); otherwise it uses the default and says so.

`TRIAGE_MODEL_RUNS_PER_DAY` caps the **automatic** model runs in Actions.
A local run is started by a person in an attended session, and D16's per-run
limits bound it (turns, timeout, output). It reads the variable where the
bot can and refuses any model call when it is 0, so 0 stops triage's AI
everywhere. The local runs are counted in the summaries and in
`queue --json --cost`.

| Variable | Default | Bounds |
|---|---|---|
| `TRIAGE_MODEL_RUNS_PER_DAY` | 20 | 0–200 |
| `TRIAGE_SWEEP_DISPATCHES_PER_DAY` | 20 | 0–200 |
| `TRIAGE_MODEL_CLASSIFY` | `haiku` | `haiku`, `sonnet` |
| `TRIAGE_MODEL_JUDGE` | `sonnet` | `haiku`, `sonnet` |
| `TRIAGE_STALE_PA_DAYS` | 14 | 1–365 |
| `TRIAGE_MAX_VERIFY_FAILURES` | 2 | 1–5 |

- An out-of-bounds value is **clamped** to the nearest bound, and an unset
  one uses the default.
- `adopt-check` prints the effective value, the default and the bounds.
- Collaborators can write variables, so the bounds are the protection.
- Variables are set at repository level. `adopt-check` warns on
  organization-level ones.
- The owner sets them with the owner token.
- Models are family names, never versions.

**Repository automation** reads the state (`queue --json`, or a
machine-authored summary's JSON), acts only on what triage does not manage,
and never writes a managed construct.

**Versioning.**

- `adopt-check` prints the accepted versions.
- A schema change ships a migration note in the guide.
- A sync that drops a version fails `./dev check` in the sync PR.

### D14. Adoption, migration, pilot and cutover

1. **`adopt-check`** is read-only. It **fails** when native issue statuses,
   issue types or issue fields are missing (D3). It reports labels, types, statuses,
   priority visibility, suggestions, the auto-close setting, configuration,
   variables, overlapping workflows, forms, migration sizes, the sweep, and
   the Apps' permissions.
   - It **fails** when an agent App (claude, codex, antigravity, read with
     `gh-token.sh <bot> --info`) holds a scope, or a level, above its row of
     the `gh-token.md` "App permission baseline": the common baseline
     (Contents, Pull requests and Issues read and write, plus the listed
     reads) and that App's reviewed additions. It names each failing scope.
     Workflows, Administration write, Secrets, Variables write, Actions
     write, Pages, Projects and any other write all fail; Administration read
     fails for every App but claude, and Discussions write fails.
   - That section is the one definition of the baseline, reviewed in
     [#224](https://github.com/folotp/pa-agent-kit/issues/224) (PA,
     2026-12-08). The implementation reads it from one place and does not
     copy the list. App permissions change only on each App's settings page,
     by PA.
   - The vendor Apps (the official Claude App and the ChatGPT Codex
     Connector) are outside the baseline: their vendor sets their
     permissions and the bot cannot read them. `adopt-check` reports them as
     not checked.
   - Every report ends with the numbered adoption steps, and the next one to
     run.
2. **`provision`**, owner-approved, creates the hold labels with their
   descriptions and archives the `retire` labels. Owner-token operations
   (`/dev-run-with-owner-token`, one prompt each):
   - the Incident type, and Public managed fields (done for Priority);
   - the status descriptions;
   - the variables;
   - the workflow;
   - the `folotp/.github` forms repository;
   - the saved views, where the API allows; otherwise the guide gives the
     filters.
3. **`migrate`** runs in owner-approved batches of 20, with read-back.
   - Type labels become types.
   - Priority labels become the field (P0 or `critical` → Urgent, P1 or
     `high` → High, P2 or `medium` → Medium, P3 or `low` → Low). A
     disagreement (ha-config#1232) keeps both and is listed for the owner;
     the field is never overwritten. The labels are archived when unused.
   - Old issues get Backlog, a deterministic classification and "scope
     pending" (lazy scope). A model writes the scope only when the issue is
     scheduled or taken.
4. **Pilot** in `mode: propose`. The gate:
   - at least 20 new or reopened issues, or 4 weeks;
   - no wrong closure;
   - no overwritten human value;
   - at least 90 % agreement, measured from the values the owner sets and
     the suggestions accepted or dismissed;
   - a cost review (D16).

   **Small repositories** (PA, 2026-12-07) may set `"pilot": {"min_issues":
   5}`. After 4 weeks with at least that many issues and no wrong closure or
   overwritten value, the owner gives an explicit "go". Then `mode: apply`
   goes in through a reviewed PR.
5. **ha-config cutover:** switching the writer and disabling its old
   `issue-triage.yml` happen in one change.
6. **network-config** adopts after ha-config, with the smaller pilot.

### D15. Out of scope, with where each part goes

| Topic | Where it goes |
|---|---|
| PR review and approval, merge readiness, the owner's PR queue, the PR-link exemptions, the closing-keyword rule | [#218](https://github.com/folotp/pa-agent-kit/issues/218), through D17's connection points |
| CODEOWNERS in each repository, as the map of who reviews which path (and, later, where a machine approver may approve) | [#218](https://github.com/folotp/pa-agent-kit/issues/218); pa-agent-kit keeps `* @folotp` meanwhile |
| Tag protection | [#219](https://github.com/folotp/pa-agent-kit/issues/219) |
| The upstream tool for organization discussions | [#220](https://github.com/folotp/pa-agent-kit/issues/220) |
| A directive through a GitHub comment (`@claude`) | After v1 |
| The agent Apps' permission baseline, `gh-token.md` and `adopt-check`'s list | Reviewed in [#224](https://github.com/folotp/pa-agent-kit/issues/224); defined in `gh-token.md` (D14) |
| Label-based priority | Not part of the design (PA, 2026-12-07) |
| Effort and the dates | Not managed |
| A reporter-reply trigger; a guard tripwire; a cross-repository queue command | Future improvements (design decisions 9 and 5; saved views meanwhile) |
| A status adapter review | At statuses' general availability |
| Spike leftovers (gh-aw CLI, spike-187 in test-repo) | Candidate steps for PA |
| Testing methodology, test libraries, `/verify` and evals per repository; AI corrections as test cases | [#222](https://github.com/folotp/pa-agent-kit/issues/222), through D17's connection points |
| Anthropic's PR tools (`/code-review`, `/autofix-pr`, `/ship`, `/steward`, Claude Ship, Claude Approvals) | [#218](https://github.com/folotp/pa-agent-kit/issues/218): they act on PRs, not issues |

**Room for more autonomy later** (PA, 2026-12-08). PA may later let Claude
or another agent approve low-risk PRs, and let autonomous agents take
low-risk issues through development, test, approval, deployment and fixes.
v1 does none of this, but it must not need a redesign. The extension points:

- **Risk.** v1 records none. Its place is a native single-select issue field,
  like Priority; never a label. A value that unlocks autonomy counts only
  when an approver set it: triage only proposes it, and an unattributable
  value counts as unset. A PR's risk is the higher of its issue's risk and
  the risk of the paths it touches (#218).
- **Scheduling.** `schedule: auto` (row 5) already lets triage schedule a
  trusted, unheld issue with a human origin and no split. A later rule can
  limit it to a risk class.
- **Claiming.** The claim protocol (D6) already serves agents by machine
  identity. An autonomous loop is a claimant that runs `claim` on
  `ready-for-implementation` within the caps of D13 and D16.
- **Accepting.** Approver capabilities are separate (D8). v1 refuses a
  machine identity for each. An amendment can grant a machine
  `accept_design` or `accept_verification` per risk class, never
  `approve_untrusted`, and never for a step it claimed or produced evidence
  for. A machine acceptor is a distinct identity, never
  `github-actions[bot]`, so attribution keeps showing who did what. PR
  approval follows #218's policy, which keeps the same room.
- **Operations.** `operation` steps are owner-performed in v1 (D3). A
  machine deployment needs a path through the repository's gate that needs
  no owner token, since the owner token is never automated. It ends with an
  evidenced record, like a verification.
- **Fix loops.** `TRIAGE_MAX_VERIFY_FAILURES` (row 21) already bounds
  repeated failures.
- **Where loops run.** On the owner's Mac, through the `folotp-claude` App,
  and in Claude Code cloud sessions, through the official Claude App (PA,
  2026-12-08). Actions jobs write as `github-actions[bot]`, which PA keeps
  because it shows who did what. `GITHUB_TOKEN` writes start no runs, so a
  PR, merge or tag that must trigger CI or a release comes from an App
  identity. A deployment that needs the local network runs from the Mac.
- **Stopping it.** Three levels, each reserved now and built with the
  first autonomous loop:
  - **Emergency stop:** suspend the App installation (native; it cuts the
    agents' GitHub access at once);
  - **Pause:** a repository variable, `TRIAGE_AUTONOMY` (reserved), which can
    only lower the level;
  - **Ceiling:** an `autonomy` key in the reviewed configuration file
    (reserved, default `off`); raising it needs a merged PR.

  Every autonomous claimant reads the effective level before each `claim`.
  A loop that cannot read the pause variable does not start (fail closed). A
  probe (V26) checks that cloud sessions can read it before cloud loops are
  allowed. An implementation-runs budget is reserved beside it, apart from
  `TRIAGE_MODEL_RUNS_PER_DAY`, which counts triage only. `automatic_writer`
  and `mode` do not stop explicit operations, so they are not the switch.
- **Kept invariants.** Every autonomous act carries provenance in the
  summary and is read back. Budgets and caps bound it. The three stop levels
  above can halt it. A refusal by the guard, a hook or the gate stays final.
  No new credentials. Agents merging is a core rule (`AGENTS.md`), changed
  only by a core decision.

### D16. Cost discipline for AI steps

**1. Order of preference.**

| Tool | Steps |
|---|---|
| Native GitHub | Forms set the type; merges close issues; automatic statuses; suggestions; saved views; label descriptions |
| Deterministic code | Reconcile; the writer; evidence; queues; checks; provision; migrate; legacy conversion; areas from paths; trust; holds and reason codes; staleness; the duplicate scorer; the split creation; headlines; notifications; contract and form sections |
| AI, judgment only | Gaps in type, priority or area; the duplicate verdict on high-scoring candidates; a scope where the contract sections are missing; the split proposal |

**2. No model run** in any of these cases:

- nothing is open;
- the `input_hash` is unchanged;
- the author is untrusted and not approved;
- the cap is reached;
- the issue is migrated, "scope pending" and unscheduled.

The `input_hash` covers the judgment projection, the task class (`CLASSIFY`
or `JUDGE`), and the prompt and rubric versions. The model is recorded
separately, so a different client does not force a re-run. A reporter's
reply changes the hash. A checkbox tick does not.

**3. The judgment projection.** It holds:

- the title and body, without HTML comments;
- the contract or form sections;
- trusted comments since the last summary, and the reporter's replies;
- the high-scoring candidates' titles, with their contract sections (Scope,
  Acceptance criteria) or, without them, their body, up to 2 KB each.
  When a candidate is cut, the verdict can only propose a duplicate,
  never close one (D7);
- the configured areas.

It is capped at 16 KB. The full bundle never reaches a model.

**4. The duplicate scorer** is token-set similarity on the normalized title
and the first 1 KB of the body:

| Score | Treatment |
|---|---|
| Below 0.35 | Dropped |
| 0.35 to 0.6 | Listed in the summary as "possibly related", without a model |
| 0.6 or more | Sent to `JUDGE` |

The pilot measures precision per band.

**5. Models by task, named by family.**

| Task | Model | Effort |
|---|---|---|
| `CLASSIFY` | `haiku` by default | `low` |
| `JUDGE` | `sonnet` by default | `medium` |

- No fallback model. An unavailable model is recorded, and the writes wait.
- A `max_tokens` stop is "budget reached".

**6. Where the model runs.**

- **Actions:** Claude Code print mode, the credential's intended use,
  through `anthropics/claude-code-action` pinned by SHA. A pinned CLI is the
  fallback, if V21 fails. The call:
  - runs from an empty `$RUNNER_TEMP`;
  - uses `--setting-sources ""`, `--strict-mcp-config` and `--tools ""`;
  - uses the core's `--system-prompt-file` and `--json-schema`;
  - takes `--model` and `--effort` from the validated outputs, with
    `--max-turns`, `--no-session-persistence` and `--output-format json`.

  It never calls the API directly.
- **Locally:** never on the session's model (PA, 2026-12-07). The skill
  passes the projection to `issue-triage-classifier` (`model: haiku`) or
  `issue-triage-judge` (`model: sonnet`).
  - Their definitions are generated from the core prompt and schema, so one
    prompt exists.
  - They have only the tools their step needs: context-mode search, no
    shell, no writes.
  - The session sees result lines only.
  - Codex and Antigravity follow the same script.

**7. Scripts.** Each skill mode lists its commands: `evidence --for-model`,
the planner, `validate`, `apply`. There is no ad hoc exploration.
Context-mode handles output over about 20 lines.

**8. Caching.** The static prompt, rubric and schema come first and are
byte-stable; the projection comes last. Cache reads are recorded.

**9. Measured.**

- Each run records the model, effort, tokens (cache included), turns,
  duration and any skip reason.
- The summary keeps cumulative counters.
- `queue --json --cost` rolls them up, with agreement per model.
- The implementation PR includes a cost review on the acceptance fixtures.

### D17. Connection points with PR review and testing

PR review ([#218](https://github.com/folotp/pa-agent-kit/issues/218)) and
testing ([#222](https://github.com/folotp/pa-agent-kit/issues/222)) are
designed later. This section is the whole contract between them and triage,
so each can be built without changing the state machine (PA, 2026-12-08).

**PR review (#218 defines; triage consumes).**

| Connection | Contract |
|---|---|
| What triage reads | From GitHub: a linked PR's state (open, closed, draft, merged) and its head SHA. Everything else about review (review decision, threads, checks, findings) only through #218's **readiness function** |
| Readiness function | A core library that triage runs in its own process, from the synced core, with the default branch's configuration. #218's command wraps the same function. Triage never takes a check run, a status or a comment as the result, because a PR's own workflow could fake one |
| Readiness result | `{pr, head_sha, verdict, reasons[]}`, with `verdict` one of `ready`, `needs-implementer`, `pending-automated`, `unknown`. It is bound to `head_sha` and recomputed on every run. A changes-requested review or an unresolved thread always gives `needs-implementer`. Only trusted, same-repository PRs are assessed; fork PRs stay listed only (D5) |
| Until #218 ships | A core stub decides from GitHub's review decision alone: changes requested gives `needs-implementer`, anything else `ready`. A read failure gives `unknown` |
| Next actor | Inside `in-review`, `next_actor` is `owner`, `approver`, `implementer`, `automated-reviewer` or `none`; `machine-approver` is reserved (D15). `ready`, a design comment and a verification name the owner or an approver; `needs-implementer` names the implementer; `pending-automated` names the automated reviewers. `unknown` names the owner, with "readiness unknown" (PA, 2026-12-08): it errs toward the owner's attention, never toward autonomy, and adds no hold |
| Headlines | `owner` or `approver`: "YOUR REVIEW: <what> (#PR)"; `implementer`: "In review: fixing findings (#PR)"; `automated-reviewer`: "In review: automated review pending (#PR)"; `unknown`: "YOUR REVIEW: readiness unknown (#PR)". Fixed phrases, no model |
| Rework | A changes-requested review leaves the status In review (GitHub keeps a ready PR there) and changes only `next_actor`. Row 23 stays for a PR back to draft, closed unmerged, or the owner's rework |
| Wake-up | #218's own workflow dispatches `issue-triage.yml` with the linked issue's number after a review or a PR change (PA, 2026-12-08). Its dispatch job holds `actions: write` only, uses `GITHUB_TOKEN` (V14), and runs on Actions-supported events for same-repository PRs: `pull_request_review` (`submitted`, `dismissed`) and `pull_request` (`synchronize`, `ready_for_review`, `converted_to_draft`, `closed`); never on `pull_request_target`. A resolved thread has no Actions trigger (`pull_request_review_thread` is a webhook event only), so it reaches triage at the PR's next review or push, or at the daily sweep; no webhook receiver is added. Triage itself keeps no `pull_request` trigger (decision 28) |
| Link rule | #218 is the authority for the closing-keyword rule and its exemptions (D5 points to it). A PR may close several managed issues (PA, 2026-12-08). Its readiness check lists every issue the PR closes, and fails a non-exempt PR that closes none, or that closes an issue that is not scheduled, is claimed by another identity, or is a parent with a split. "Fully delivered" is the author's declaration in the PR body; partial work uses `Refs #n`. Each closed issue derives its own state from the same PR, which is the active claim of each (row 17). Triage adds `waiting:pa` (`pr-merged-unlinked`) when a claim's linked branch merges with no link |
| Risk | The summary JSON reserves `risk: {value, set_by, attributable}`, null in v1. #218 reads it and applies "higher of the issue's risk and the paths' risk"; a PR with no linked issue takes the highest risk unless it is exempt |
| Separation of duties | The summary JSON exposes `claim.identity`. #218's policy applies D8's rule to PRs: no approval by the claimant or by the identity that pushed the head |

**Testing (#222 defines how to test; triage records).**

| Connection | Contract |
|---|---|
| Verification evidence | `complete <n> --result pass\|fail --evidence <url>…`, evidence required for both (PA, 2026-12-08): a CI run, a PR, a comment or a committed `/verify` recipe path. Triage checks the URL's shape and repository, never the content. The summary JSON records `results[]: {result, at, by, evidence[], tests[]}`; #222 defines the `tests[]` identifiers |
| Regression test slot | Bug and Incident forms, and the creation contract, gain an optional `## Regression test` heading: a test identifier or path, or "none: <why>". Triage checks its shape only: a test identifier or path, or a line starting `none:` with a reason; a bare URL does not count. A repository makes it required through `readiness.require_form_fields`. The writer's Fix step body (row 21) puts the failed result's evidence under `## Failure evidence` and leaves `## Regression test` empty for the implementer; the Postmortem step lists a regression test among its follow-ups |
| Acceptance criteria | Criteria are a Markdown list. The summary JSON stores `criteria[]: {id: "AC<n>", text}`; IDs never renumber, and new items append. A test cites `<repo>#<issue>/AC<n>` |
| AI corrections | A correction of an agent is not an issue: it goes straight into #222's test library (PA, 2026-12-08). Triage has no path for it |
| Triage's own tests | Offline unit, replay and state-enumeration tests live in `tests/test_issue_triage_*.py` and run in `./dev ci`; the fast subset also runs in `./dev check`. Live checks run by hand against the disposable test repository, outside CI. Each scenario of the acceptance list gets a stable ID with its test, and `./dev check` fails on an ID without a test or a test that cites an unknown ID |
| Model quality | Writer and `apply` tests replay recorded plans, with no model. A model run over the classification fixtures happens only when the prompt, rubric or plan schema version changes; the owner starts it, and D16's counters report it |
| Test selection | `areas.paths` is already a path-to-component map; #222 reuses it for "run only relevant tests" or says why not |
| `/verify` | The recommendation (D3) follows #222's outcome; the core depends only on the evidence shape |

### Workarounds

| ID | Shapes | Upstream | Exit |
|---|---|---|---|
| W1 | D2, D9: no field suggestions; priority proposals in the headline; no field writes in `mode: propose` | [Reported](https://github.com/orgs/community/discussions/189141#discussioncomment-20232556) on community #189141 (PA, 2026-12-08) | A probe sees a held field suggestion. The implementation adds an entry and a probe to `docs/workaround-register.md` |

### Verify before relying on it

| # | Check | Result or fallback |
|---|---|---|
| V0 | v3 §14 probes | **Done** |
| V1 | A public user repository holds a `suggest: true` write | Text-only proposals in public repositories |
| V2 | A repository without approvals: held, refused or applied | D9's failure path |
| V3 | Suggestion outcomes | **Done**: `state`, `resolved_by`, `confidence`. Open: does a close invalidate suggestions? |
| V4 | A `GITHUB_TOKEN` suggestion is held like an App's | Text in Actions |
| V5 | Apps read and write fields | **Done** (Claude App). Open: `GITHUB_TOKEN`; fallback: reported, done locally |
| V6 | A field suggestion is held | **Done: no** (W1); re-checked at each harness review |
| V7 | The event for a changed field value (community: events may collapse) | Unattributable values are human-set |
| V8, V9 | Field definitions and visibility readable; per-field writes | **Done** |
| V10 | A form `type` on a user repository, with the author as actor | Triage proposes the type |
| V11 | The automatic statuses and the `status_changed` sender | **Documented.** Probe the sender per row; until then, no approval without attribution |
| V12 | Manual links and the Apps' PRs in `closedByPullRequestsReferences`; `state_reason` on merge | Manual links documented; fallback: timeline events |
| V13 | `createLinkedBranch` with the App tokens | The closing keyword |
| V14 | A `GITHUB_TOKEN` dispatch starts a run | **Documented** |
| V15 | The auto-close setting is on | `adopt-check` |
| V16 | The reader can list suggestions (triage access) | `queue owner` notes the gap |
| V17 | A close suggestion carries the duplicate target | Text in `mode: propose` |
| V19 | The automation level is readable | The owner confirms at provisioning |
| V20 | Adding an archived label: error or drop | Check `archived_at` first |
| V21 | `claude-code-action` runs with D16's flags from `$RUNNER_TEMP`, with no tools, in one turn | A pinned CLI |
| V22 | `queue: max` keeps every pending plan run | The reconcile count plus a margin |
| V23 | `GITHUB_TOKEN` with `contents: read` sets the type | Read-back failure; set locally |
| V24 | `typed`, `untyped` and `status_changed` fire for `GITHUB_TOKEN` and App writes | The sweep |
| V25 | Status descriptions and saved views can be set by API | The owner sets them in the UI; the guide gives the text |
| V26 | A Claude Code cloud session reads a repository variable through the official Claude App | Cloud loops stay off |

### How the sub-issues' findings were used

| Source | Finding | Where used |
|---|---|---|
| #177 Q1 | Approvals hold type, label, close and assignee writes | D9 (assignees as text: D3) |
| #177 Q1 | Intent fields on field input | Probed and dropped: W1 |
| #177 Q1 | GraphQL omits `confidence`; `has:suggestions` returns all | D9: the REST list |
| #177 Q1 | Public repositories excluded | Stale; V1 |
| #177 | Close may discard suggestions | V3 |
| #177 Q2–Q4, Q6 | gh-aw costs, incompatibilities, operations | D9 |
| #177 Q5, security notes | Injected `duplicate_of`; closing keyword in quoted text | D7, D5, D8, D9 |
| #177 / #183 | Extra App scopes | D14: `adopt-check` fails; PA trims them |
| #187 F1–F6, F8, F10, F13 | Apps cannot write or list user Projects | D12 |
| #187 Q2 | App user token not tested | Not needed |
| #187 Q3, F9 | Auto-add, close → Done | D12 |
| #187 Q4 | Form `projects:` | D12: write access needed |
| #187 F7 | One auto-add on Free | D12: saved views instead of a private Project |
| #187 F11 | Group by type, status, repository; slice by label | D12, D3 |
| #187 F12 | Restricted fields not in public Projects | D2, D12 |
| #187 constraints 5, 6 | No Type in a Project's fields; the organization route | D12 |
| #187 | Status sync direction | D12: two-way, documented |

## Positive consequences

- The owner acts in four places: a status, a sentence, the sidebar and a
  headline. GitHub tells them what to do.
- State, relationships and priority are native and visible.
- Multi-step work stays open until verified, with one scheduling act.
- Untrusted text cannot forge records, steer other issues, or start work.
- Most runs cost no model tokens. The rest make one small, isolated call on
  the cheapest suitable model.
- Consumers get a stable contract and normative tables in one place.

## Negative consequences and accepted trade-offs

- **Several public previews**: statuses, forms, approvals and boards.
- **Priority proposals are applied by hand** (W1).
- **Work waits for an approver** unless `schedule: auto`.
- **More issues for multi-step work**, and failed verifications add steps
  automatically.
- **Public fields expose priority** on public repositories.
- **Derived state**, so inconsistencies are reported, not prevented.
- **Attribution is partial locally.**
- **Claims rely on comment ordering.**
- **Local runs are less isolated than Actions, and not serialized with it.**
- **Replies wait** for a run or the sweep.
- **Forms drift per repository.**
- **More writes in `mode: propose`** than design v3 had: holds, Backlog,
  suggestions and notifications.
- **Engineering limits change only through a core release.**

## Pros and cons of the options

### Phase representation

- **Chosen:** native status, relationships and two holds. It is native, and
  it needs few labels.
- **Rejected:**
  - `state:` labels, which contradict the status;
  - mirrored labels, which make two sources of truth;
  - native-only holds, which hide the queue.

### Scheduling by approvers, with an opt-in `schedule: auto`

- **Pro:** control. The same act approves outsiders' issues.
- **Con:** work waits. `auto` adds one row (row 5) and never accepts a
  verification.

### One review state

- **Pro:** two fewer states. A new deliverable needs no new state, and the
  headline names what is reviewed.
- **Con:** `queue review` must group by deliverable.

### Six tunable variables, other limits in the core

- **Pro:** what the owner tunes stays tunable without a PR. Local runs read
  only the one variable an explicit operation needs.
- **Con:** engineering knobs change through a core release.

### Saved views for the owner's queue

- **Pro:** native, private, across repositories, no bot access needed.
- **Con:** set once by the owner. A private Project cannot fill itself on the
  Free plan.

### Pinned planner subagents and print mode

- **Pro:** the cheapest suitable model, isolated, and within the
  credential's intended use.
- **Con:** two launchers. Mitigation: one prompt and schema generate both.

### Native suggestions from the fixed writer

- **Pro:** one-click decisions.
- **Con:** two places to look, and an accepted suggestion bypasses the
  pre-write check.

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
combination of status, hold, blocker, sub-issues, claim, assignee, linked PR,
deliverable, triage and type mapping. Every finding is applied in place or
decided by PA (Appendix A).

## Appendix A. PA's decisions on #166

| # | Date | Decision |
|---|---|---|
| 1 | 2026-12-04 | Native statuses replace `state:` labels; native first unless there is a good reason |
| 1a | 2026-12-04 | Native status, native "blocked by", two hold labels |
| 2 | 2026-12-04 | Model triage for trusted authors only |
| 3 | 2026-12-04 | Reviewer acceptance suffices for a design |
| 4 | 2026-12-04 | The global relationship rule points to triage once it is adopted |
| 5 | 2026-12-04 | No guard tripwire in v1 |
| 6 | 2026-12-04 | Queues cover the current repository |
| 7 | 2026-12-04 | Stale timers 30, 14 and 14 days; flagged, never acted on |
| 8 | 2026-12-04 | A disposable test repository |
| 9 | 2026-12-04, confirmed 2026-12-05 | No reporter-reply trigger in v1 |
| 10 | 2026-12-04 | Retire `skill` and `memory-audit` |
| 11 | 2026-12-04 | Pilot exit: 20 issues or 4 weeks, no wrong closure, no overwritten value, at least 90 % agreement |
| 12 | 2026-12-05 | Native issue approvals, from the fixed writer, per repository once verified (kept in v1, 2026-12-07) |
| 13 | 2026-12-05 | No gh-aw |
| 14 | 2026-12-07 | Priority is the native field, with default options |
| 15 | 2026-12-07 | Managed fields are Public; Priority made Public |
| 16 | 2026-12-07 | Holds stay labels |
| 17 | 2026-12-07 | Effort and the dates are not managed |
| 18 | 2026-12-07 | Merged PRs close their issue, everywhere |
| 19 | 2026-12-07 | PR review goes to #218; tag protection to #219 |
| 20 | 2026-12-07 | Agent PRs link their issue; a design that changes files is a PR |
| 21 | 2026-12-07 | Fixed core, configured edges |
| 22 | 2026-12-07 | Types Bug, Feature, Task, plus a new Incident |
| 23 | 2026-12-07 | One ADR, edited in place until production |
| 24 | 2026-12-07 | Parent with sub-issues when needed |
| 25 | 2026-12-07 | The owner schedules; `schedule: auto` as an opt-in (kept in v1) |
| 26 | 2026-12-07 | "Fix #n now" runs every step |
| 27 | 2026-12-07 | Tunable limits are repository variables |
| 28 | 2026-12-07 | "Relates to"; retire means archive; no `pull_request` fan-out |
| 29 | 2026-12-07 | Field-suggestion defect reported upstream; workaround marked |
| 30 | 2026-12-07 | Cost discipline (D16) |
| 31 | 2026-12-07 | Issue forms: yes |
| 32 | 2026-12-07 | Local AI in subagents pinned by family name; tools per step |
| 33 | 2026-12-07 | Issue creation contract |
| 34 | 2026-12-07 | Lazy scope for the migrated backlog |
| 35 | 2026-12-07 | Only the owner and approvers schedule; unattributed scheduling is no approval |
| 36 | 2026-12-07 | `take` always prompts; the comment path after v1 |
| 37 | 2026-12-07 | Steps created as Todo; the parent closes when its steps are Done or Duplicate |
| 38 | 2026-12-07 | Trim the App scopes; the `folotp/.github` forms repository; owner token for owner operations |
| 39 | 2026-12-07 | Label-based priority removed from the design: always the native field |
| 40 | 2026-12-07 | Five tunable variables; the other limits are core constants |
| 41 | 2026-12-07 | A failed verification creates the Fix and Redeploy steps automatically |
| 42 | 2026-12-07 | An owner's edit keeps the issue scheduled; the owner is asked only if the split changed |
| 43 | 2026-12-07 | An outsider's issue: one move with a stub summary that explains it |
| 44 | 2026-12-07 | A smaller pilot for small repositories; the owner's queue as saved views (a private Project optional); a notification when it becomes the owner's move |
| 45 | 2026-12-08 | No new credentials: the `folotp-claude` App, the official Claude App (through Claude Code workflows, existing or new) and the per-run `GITHUB_TOKEN`; the owner token only in attended steps |
| 46 | 2026-12-08 | Recommend `/verify` for verification evidence, without a dependency |
| 47 | 2026-12-08 | Incident form and Postmortem step inspired by the `engineering` plugin's `incident-response`, without a dependency |
| 48 | 2026-12-08 | Keep room for autonomous approval and delivery of low-risk work later; Anthropic's PR tools go to #218 |
| 49 | 2026-12-08 | Actions writes stay `github-actions[bot]`: it shows who did what |
| 50 | 2026-12-08 | Approver capabilities split now (schedule, approve untrusted, accept design, accept verification); humans only in v1 |
| 51 | 2026-12-08 | `TRIAGE_MAX_VERIFY_FAILURES`, default 2, bounds 1–5: a sixth variable |
| 52 | 2026-12-08 | `schedule: auto` skips issues with a proposed split and agent-originated issues; the owner schedules those |
| 53 | 2026-12-08 | Autonomous loops later on the Mac and in cloud sessions; three stop levels (suspend the App, a pause variable, a configuration ceiling), fail closed |
| 54 | 2026-12-08 | D17 connection points with #218 and #222; #218's workflow may wake triage for the linked issue |
| 55 | 2026-12-08 | Unknown readiness shows the owner, "readiness unknown", with no hold |
| 56 | 2026-12-08 | `complete` requires evidence for pass and fail |
| 57 | 2026-12-08 | AI corrections go straight into #222's test library, not into issues |
| 58 | 2026-12-08 | A PR may close several issues, each scheduled, fully delivered, not claimed by another identity and not a parent with a split; partial work uses `Refs #n` |
| 59 | 2026-12-08 | CODEOWNERS for each repository is decided in #218 |
| 60 | 2026-12-08 | Native statuses, types and fields are required; nothing is built for repositories without them |
| 61 | 2026-12-08 | v1 supports user-owned repositories only; an organization-owned one fails `adopt-check` |

## Links

- [#166](https://github.com/folotp/pa-agent-kit/issues/166):
  [v3](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7420323289),
  [amendment after #177](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7442853943),
  [amendment 2](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7445063011),
  [§14 probes](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7427702190)
- [#177](https://github.com/folotp/pa-agent-kit/issues/177),
  [#187](https://github.com/folotp/pa-agent-kit/issues/187),
  [#189](https://github.com/folotp/pa-agent-kit/issues/189),
  [#218](https://github.com/folotp/pa-agent-kit/issues/218),
  [#219](https://github.com/folotp/pa-agent-kit/issues/219),
  [#220](https://github.com/folotp/pa-agent-kit/issues/220),
  [#222](https://github.com/folotp/pa-agent-kit/issues/222),
  [#224](https://github.com/folotp/pa-agent-kit/issues/224)
- [`harness/issue-triage.md`](../../issue-triage.md),
  [`harness/docs/issue-triage-acceptance.md`](../issue-triage-acceptance.md),
  [`harness/docs/issue-triage-implementation-plan.md`](../issue-triage-implementation-plan.md)
- GitHub documentation:
  - [issue statuses](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses)
  - [status webhooks](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/issue-status-webhooks-and-workflows)
  - [issue fields](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/managing-issue-fields)
  - [field values REST](https://docs.github.com/en/rest/issues/issue-field-values)
  - [approvals](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/about-automation-rationale-and-approvals)
  - [issue forms](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms)
  - [default community health files](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)
  - [workflow events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issues)
  - [variables](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-variables)
- Claude Code: [CLI reference](https://code.claude.com/docs/en/cli-reference),
  [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)
