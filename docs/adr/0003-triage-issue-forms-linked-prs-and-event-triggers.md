# 0003 — Triage inputs from issue forms, linked pull requests and issue events

- **Status:** Accepted
- **Date:** 2026-12-05
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record and of the design amendment on #166
- **Amends:** [0001](0001-issue-triage-on-native-github.md), decisions 4
  (planner and writer: the Actions triggers) and 5 (claims: linked branches).
  PA's design decision 9 on #166 stands: no reporter-reply trigger in v1.

## Context and problem statement

[ADR 0001](0001-issue-triage-on-native-github.md) builds issue triage on
native GitHub features, and [ADR 0002](0002-triage-proposals-as-native-issue-approvals.md)
sends proposals as native issue approvals. After both, PA asked which other
native features the design should use, and chose three to integrate
([#166](https://github.com/folotp/pa-agent-kit/issues/166)):

- **Issue forms.** Design v3 only reports their absence in `adopt-check`.
  Without them, triage infers the type and looks for scope and acceptance
  criteria in free text.
- **Linked pull requests and branches.** Three states depend on a linked PR
  (`implementation-review`, the exit to Done, and the claim's evidence of
  work), but v3 does not say how a link is read. `request-review` takes the
  artifact as an argument, on trust.
- **Event triggers.** The v3 workflow runs on `issues.opened` and
  `issues.reopened` only. A reporter's reply, a human status change, an edit
  after readiness or a merged PR waits for the next on-demand run.

What GitHub documents (2026-12-05):

- Issue forms are in public preview. A form's top-level `type` key sets the
  issue type, and `labels` adds labels that already exist; a missing label is
  not created. With `blank_issues_enabled: false`, readers and triagers see
  only the forms, but users with write access still get a blank issue
  ("Maintainers only"), and the documentation is silent on API-created
  issues. So forms guide reporters; they guarantee nothing.
- Closing keywords link a PR to an issue only when the PR targets the default
  branch; merging it then closes the issue. GraphQL exposes the links as
  `Issue.closedByPullRequestsReferences` (with `includeClosedPrs` and
  `userLinkedOnly`) and `PullRequest.closingIssuesReferences`, and branches as
  `Issue.linkedBranches` and the `createLinkedBranch` mutation.
- The Actions `issues` event now has the activity types `typed`, `untyped`
  and `status_changed`, among others. `status_changed` also fires for status
  changes caused by creating, closing, reopening or assigning an issue, or by
  a linked PR. A workflow that lists no `types` runs for all of them.
  `sub_issues` and `issue_dependencies` are not Actions triggers.

PA also asked to research user-owned GitHub Projects as a cross-repository
view, and to add them only if they work with the agent GitHub Apps. The
documentation does not settle that (see "Out of scope"), so spike
[#187](https://github.com/folotp/pa-agent-kit/issues/187) tests it.

## Decision drivers

- **Native first** (PA's rule, ADR 0001).
- **Evidence over assertion.** A transition that depends on a PR should read
  the link GitHub records, not an argument a client passes.
- **A clear next actor, promptly.** A merge or a status change should move
  the issue without waiting for PA to run triage.
- **Public repositories.** Anyone can open an issue or comment here. More
  triggers must not mean unbounded paid model runs, and PR or comment text
  must not reach the writer as instructions.
- **One authoritative writer** (ADR 0001 decision 4).
- **Harness limits.** Core scripts use the Python 3.9 standard library, which
  has no YAML parser; bots cannot push workflow files.

## Considered options

1. **Keep design v3.** Forms reported only; artifact on trust; two triggers.
2. **Adopt all three.** Starter issue forms in the core, linked PRs and
   branches as the evidence of implementation, and event-driven
   reconciliation in Actions with a deterministic path separate from the
   model path.
3. **Forms and linked PRs only.** Keep the two triggers; reconcile everything
   else on demand.

## Decision outcome

**Chosen option: 2.** Each part replaces an inference or a wait with data
GitHub already records. Splitting the Actions run into a deterministic
reconcile path and a model plan path keeps the new triggers cheap and keeps
untrusted text away from the model.

Decisions recorded with it:

1. **Issue forms are a core starter, installed per repository.**
   - The core ships starter forms for the three native types, `bug.yml`,
     `feature.yml` and `task.yml`, and a `config.yml`, under
     `harness/templates/issue-forms/`. A repository installs copies in
     `.github/ISSUE_TEMPLATE/` through an ordinary reviewed PR and may extend
     them. They are not core-synced, because each repository adapts them.
   - Each form sets the native `type`. Forms never set priority, area, hold
     labels, assignees or projects: those stay triage decisions.
   - Required fields: Bug, what happened, expected behaviour and steps to
     reproduce; Feature, the problem and the outcome wanted; Task, the scope.
     Feature and Task forms have an optional "Acceptance criteria" field.
   - The fields arrive as `###` headings in the body. `issue-triage evidence`
     extracts them as named, untrusted fields (ADR 0001 decision 6). An
     acceptance-criteria field is evidence for readiness, never proof of it.
   - A type set by a form is the author's choice, a human-set value under
     ADR 0001 decision 7: triage may propose a change, never make it.
   - `config.yml` sets `blank_issues_enabled: false`. Triage never assumes a
     form: write users, the API and older issues bypass them.
   - `adopt-check` reports missing forms, forms whose `type` is not an
     enabled type, and forms whose `labels` are not provisioned.
2. **Linked pull requests and branches are the evidence of implementation.**
   - A PR is **linked** to an issue when GitHub records it, by a closing
     keyword or a manual Development link, and it targets the default branch
     of the same repository. A mention is not a link.
   - New reader operations: `linked-prs` (from
     `Issue.closedByPullRequestsReferences` with closed PRs included),
     `linked-branches` (`Issue.linkedBranches`) and `pr-closing-issues`
     (`PullRequest.closingIssuesReferences`).
   - `implementation-review` requires an open, non-draft linked PR.
     `request-review` checks the link instead of taking the artifact on trust,
     and refuses without one.
   - When a linked PR merges and GitHub closes the issue, the next run removes
     any hold and records the PR in the summary. When the only linked PR
     closes unmerged during review, the issue returns to `in-progress` while
     the claim is active, and otherwise to `waiting-pa`.
   - Claims (amends ADR 0001 decision 5): the claim record stays the
     mechanism. The winner then creates its branch with `createLinkedBranch`
     where its token can, so the branch shows on the issue; otherwise it
     relies on the PR's closing keyword. The claim record names the branch.
     A claim is stale after `stale_days.claim` with no activity on the claim,
     the linked branch or a linked PR.
   - A status change that GitHub makes because of a linked PR is attributed
     to GitHub, not to a human, when the timeline shows that cause. When it
     does not, the change is treated as a human input: reassessed, never
     reverted.
3. **Event-driven reconciliation in Actions** (amends ADR 0001 decision 4).
   The workflow always lists its activity types. Every write to an issue
   runs in that issue's concurrency group.
   - **Per-issue runs.** A run for one issue starts with a deterministic
     reconcile job: no model, state derived from live data, and only the
     transitions whose guards need no judgment (holds removed on close,
     review moved on PR events, a merge recorded, an untrusted author's issue
     given `waiting:pa`, inconsistencies and staleness flagged). When the
     derived state is then `needs-triage` and the author is trusted (ADR 0001
     decision 6), the plan and apply jobs follow. A run does not depend on
     what triggered it: it re-derives everything, so a later run covers an
     earlier one. Triggers:
     - `issues`: `opened`, `reopened`, `edited` (title or body changes only),
       `closed`, `status_changed`, `typed`, `untyped`. `opened` and
       `reopened` always reach the reconcile job, so a repository without
       native statuses, where no `status_changed` fires, still routes an
       untrusted author's issue to `waiting:pa`;
     - `workflow_dispatch` with one issue number: PA's reruns, and the
       fan-out below.
   - **Concurrency.** Every per-issue run uses one group,
     `issue-triage-<number>`, with no cancellation in progress. GitHub keeps
     at most one pending run per group and replaces an older pending run with
     a newer one; that is safe because every run re-derives the whole state.
     Two Actions runs never write to the same issue at once.
   - **Fan-out for events that are not about one issue.** These jobs only
     read, then dispatch one per-issue run (`workflow_dispatch`) for each
     affected issue, within the configured read limits. They write nothing to
     issues themselves:
     - `pull_request`: `opened`, `reopened`, `ready_for_review`,
       `converted_to_draft`, `closed`, for PRs from this repository only,
       dispatching a run for each issue the PR closes. It never uses
       `pull_request_target` and never checks out the PR's code; a fork PR's
       issues are reached by the sweep;
     - `schedule`: a daily sweep. It dispatches runs for issues whose derived
       state is inconsistent or whose blocker closed. It also flags stale
       holds and claims (PA's decision 7: flagged, never acted on), and lists
       holds whose question has a newer reply as "answered, reconcile"
       without removing them.

     A dispatch made with `GITHUB_TOKEN` starts a run (the documented
     exception to the no-trigger rule), so the fan-out job needs
     `actions: write` and nothing else.
   - **No comment trigger in v1** (PA's decision 9 stands). Replies by the
     reporter or by PA to a hold's question are reconciled on demand, as in
     design v3; the sweep lists them. An `issue_comment` trigger stays a
     future improvement, with its loop guard and its exposure to anyone who
     can comment on a public repository.
   - **Loops.** The writer's `GITHUB_TOKEN` writes start no runs. Writes by
     the agent Apps do, and are reconciled idempotently without a model
     unless the issue is `needs-triage`.
   - **Local writers are not serialized with Actions.** A local `claim`,
     `release` or `request-review` can still overlap an Actions run on the
     same issue, because issues have no conditional write (ADR 0001). This
     risk is not new: one automatic writer per repository (ADR 0001 decision
     8), the claim protocol and the writer's read-back bound it, and a
     conflicting result is reported, never silently kept.
   - PR and issue text reaches the writer only as data. Every job checks out
     the default branch only.

### Out of scope until spike #187 reports: user-owned Projects

A GitHub Project would give PA a cross-repository board. What the
documentation says:

- `GITHUB_TOKEN` cannot access projects.
- The documented App path is an organization App with the organization
  "Projects" permission; for user projects the documentation recommends a
  personal access token.
- No documented account-level permission lets an App installed on a personal
  account reach that account's projects.

ADR 0001 keeps PA's credentials out of automatic paths, so a personal token is
out of scope. Spike [#187](https://github.com/folotp/pa-agent-kit/issues/187)
tests the App tokens, the built-in project workflows (which need no token)
and the issue form `projects` key. Its decision rule:

- **The App tokens work:** a project may become a display layer maintained by
  the writer.
- **Only the built-in workflows work:** a project may become a no-token view.
- **Neither works:** Projects are recorded as out of scope.

In every case a project is never a source of triage state.

### Verify before relying on it

Each check has a fallback that this decision already accommodates. They join
the disposable-repository checks of design v3 §14 and ADR 0002.

| Check | Fallback |
|---|---|
| Does an issue form's `type` key set the type on a user-owned repository? (The docs describe types as organization-level; this repository has them.) | Forms set labels only where provisioned; triage sets the type |
| Does a form-set type appear in the timeline with the author as actor? | Treat a type present at creation as human-set |
| Which status does GitHub set when a linked PR opens, becomes ready, merges or closes unmerged, and does the timeline name the PR as the cause? | Treat each such change as a human input (decision 2) |
| Does a merge close the linked issue with `state_reason: completed`? | Read the closed status as reported; no inference from the reason |
| Can the agent Apps' tokens and `GITHUB_TOKEN` call `createLinkedBranch`? | Branch linked through the PR's closing keyword only |
| Do `typed`, `untyped` and `status_changed` fire for writes by `GITHUB_TOKEN`, and for writes by the agent Apps? | The daily sweep reconciles what events miss |
| Does `closedByPullRequestsReferences` return manually linked PRs and PRs by the agent Apps? | Also read the timeline's `connected` and `cross-referenced` events |
| Does a `workflow_dispatch` sent with `GITHUB_TOKEN` start a run, and does a newer pending run in the same group replace an older one as documented? | The fan-out jobs use an agent App token for the dispatch |

### Positive consequences

- Reporters supply the type and the evidence triage needs, in a fixed shape.
- `implementation-review` and the exit to Done rest on links GitHub shows on
  the issue, and `request-review` can no longer point at an unrelated PR.
- A merge or a human status change moves the issue within minutes, and the
  daily sweep catches what events miss.
- One of v3's "future improvements", human status changes, ships in v1.
  Reporter replies stay a future improvement.

### Negative consequences and accepted trade-offs

- **More workflow runs.** Most are short and deterministic, but each still
  starts a runner, and PR events and the sweep cost a fan-out run on top of
  the per-issue runs. The model runs only on the plan path.
- **Wider attack surface in Actions.** More events start runs. The reconcile
  path has no model, reads text as data, and writes only what its guards
  allow; fork PRs are skipped, and comments start nothing in v1.
- **Replies still wait.** A reporter's or PA's answer to a hold is applied
  only by an on-demand run, until the comment trigger ships.
- **Forms are a public preview** and guide only. Triage keeps working on
  free-text issues.
- **Starter forms drift per repository.** `adopt-check` reports drift from
  the type and label rules, not from the wording.
- **Linked branches may be unavailable to the Apps.** Then the link appears
  only once a PR exists.

## Pros and cons of the options

### Option 1: keep design v3

- Pro: smallest v1; fewer workflow runs.
- Con: `request-review` trusts its argument; merges and status changes wait
  for PA.
- Con: ignores native features built for this, against PA's rule.

### Option 2: adopt all three

- Pro: native evidence for type, scope and implementation; prompt
  transitions; the model path stays bounded.
- Con: more triggers to secure and test; depends on two public previews
  (forms and statuses).

### Option 3: forms and linked PRs only

- Pro: better evidence without new triggers.
- Con: linked-PR transitions still wait for an on-demand run, so the evidence
  is read late.

## Links

- Issue [#166](https://github.com/folotp/pa-agent-kit/issues/166):
  [target design v3](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7420323289),
  the v3 amendment after spike #177, and the amendment for this ADR
- Spike [#187](https://github.com/folotp/pa-agent-kit/issues/187): user-owned
  Projects with the agent Apps
- GitHub Docs: [Syntax for issue forms](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms),
  [Configuring issue templates](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/configuring-issue-templates-for-your-repository),
  [Linking a pull request to an issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue),
  [GraphQL issues reference](https://docs.github.com/en/graphql/reference/issues),
  [Events that trigger workflows](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows),
  [Automating projects using Actions](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/automating-projects-using-actions)
