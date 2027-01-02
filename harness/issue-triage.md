# Issue triage: operator and extension guide

Issue triage prepares issues so that the repository owner only has to decide.
It classifies each issue (type, priority, areas), closes exact duplicates,
links related work, and says on every issue **who acts next and what to do**.
The owner schedules the work; agents implement it. **The assignee is the
owner's move:** an issue assigned to you is waiting for you, and your
assigned-issues list is your queue. Triage runs from a GitHub Action, and
agents reach the installed operations through the `issue-triage` command.
The [implementation plan](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/issue-triage-implementation-plan.md)
tracks the remaining rollout, including the Actions jobs.

## Cheat sheet

| I want to… | Do this |
|---|---|
| See what waits for me | Open your assigned issues (`assignee:@me`), or run `issue-triage queue owner` in one repository |
| Know why an issue is where it is | Read the first lines of its triage summary comment. If it is missing: `issue-triage preview <n>` |
| Schedule an issue | Move it to **Todo** (the status, or drag its board card). For a parent, agents then create its steps |
| Have it done right now | Tell a session "fix issue #n now" and confirm the client’s permission prompt |
| Refuse an issue | Close it as Not planned |
| Answer a question from triage | Reply in a comment. Triage unassigns you. Or unassign yourself to say "seen, leave it" |
| Stop scheduled work | Move it back to Backlog. Its steps follow |
| Apply a proposed priority or risk | Issue sidebar › Priority or Risk. The summary says "Proposed: Priority …" |
| Accept a design or a verification | Close the issue as Done |
| Ask for rework | Set the issue to In progress |
| Pause every machine at once | Set the repository variable `TRIAGE_AUTONOMY` to `off` (4.2) |
| Adopt in a new repository | `issue-triage adopt-check`, then follow its "next" line |

When something newly becomes your move, triage assigns you to the issue and
GitHub notifies you. There is no mention comment.

## 1. How it behaves

**One comment says everything.** Every triaged issue has a triage summary
comment, in English. Its first lines are always:

```
**YOUR MOVE: schedule it, or close it.**
Why: triaged and complete; nothing blocks it.
Do next: move it to Todo to schedule it. Close it to refuse.
Since: 2026-12-07
Proposed: Priority High (now Medium). To apply: issue sidebar › Priority.
```

Then a table (type, priority, risk, area, what the issue delivers, its steps,
what blocks it, possible duplicates, and who set each value), the scope, the
acceptance criteria, questions, a short history, and a collapsed "Details for
tools" block. The first lines use fixed phrases and cost no AI. The newest
summary wins; an older one is ignored.

**Where an issue is.** Triage derives one state from GitHub's own data. You
never set a state; you read its headline.

| State | Headline starts with | When | Who acts |
|---|---|---|---|
| `closed` | CLOSED | Closed | Nobody |
| `unmanaged` | Not triaged here | Its type is excluded in the configuration | Your own process |
| `waiting-pa` | YOUR MOVE | The summary records an open request to you, and you are assigned; the reason is in the headline | You |
| `needs-triage` | Triage is pending | New, edited, reopened, or inconsistent | Triage |
| `blocked` | Waiting for: #a, #b | Something it is "blocked by" is open, or its steps are | Whoever finishes those |
| `ready-to-schedule` | YOUR MOVE: schedule it, or close it | Triaged, status Backlog | You |
| `ready-for-implementation` | Scheduled: nobody has started | Todo, no active claim | Any implementer |
| `in-progress` | In progress | Todo or In progress, with an active claim (a branch linked to the issue, or a PR) | The implementer |
| `in-review` | YOUR REVIEW | Status In review, with a ready PR, a design or a passing result | You or a machine acceptor |

States are written with `-`. Precedence runs from the top of the table.

**Rules worth knowing** (everything else is in the headline):

- **Only you schedule.** Triage moves an issue to Todo only for "fix #n now"
  and when it returns already scheduled work to Todo. A Todo set by anyone
  else, a machine identity included, is undone, and you are asked. When you
  assign someone and GitHub moves the issue to Todo, that move is yours. If
  an issue's history is too long to read back to its newest status change,
  triage leaves the status alone and `preview` says the timeline is
  incomplete.
- **The assignee is your queue.** Triage assigns you when something needs your
  direct action (a question, an exception, your review) and unassigns you only
  where it assigned you. An issue ready to schedule is not assigned: it waits
  in the Backlog until you pull it. Assigning you also
  makes GitHub move a Backlog issue to Todo; triage restores the status in
  the same run and records it.
- **A question means that work cannot start without you.** The judge is told not
  to ask what the issue already answers, proposes as a default, covers either
  way or leaves to a later step; the newest comment wins over older text. To be
  asked before the work starts, write in the issue that you must decide first.
- **Multi-step work** is a parent issue with steps (sub-issues): design,
  implement, deploy, verify. Triage only proposes the split; an agent creates
  the steps through `issue-triage split`, as Todo, once you scheduled the
  parent. Each PR closes its own step. The parent closes when every step is
  Done or Duplicate; a step closed as Not planned comes to you.
- **A failed verification** makes the implementer create a Fix step and, if
  the repository needs one, a Redeploy step, then verify again. Triage never
  writes code. After the second failed result of one verification, you
  decide.
- **A claim is a branch.** `claim` creates the issue's linked branch;
  GitHub allows one winner. A claim silent for 14 days comes to you (the next
  event on the issue, `queue stale` or the weekly sweep finds it); it is never released on its own. "No activity" counts from the newest of the claim's record, the claimed branch's newest commit, its open pull request's last update and a comment by the claimant (the triage's own summaries excluded); when one of these cannot be read, the claim is reported as incomplete, never as idle.
- **A merged PR closes its issue.**
- **Outsiders' issues** are not read and no agent works on them. Their summary
  says "Close it, or file your own issue from it." An outsider is anyone but
  you and the configured machine identities, recognised by numeric account ID:
  a collaborator with write access is an outsider too. Only trusted text
  reaches a model, and only a machine identity's summary counts; anything else
  that imitates the summary's marker is ignored and reported.
- **Blockers are native.** An ADR that must come first is a decision issue
  that blocks; an upstream problem on GitHub is a cross-repository
  `blocked_by` link; one outside GitHub is a local tracking issue that
  blocks. There are no `needs-adr` or `blocked-upstream` labels.
- **Your edits are kept.** Triage never reverts what a person set, except
  undoing an unauthorized scheduling or closure, and closing a parent whose
  steps are all done. When you edit an issue you scheduled, it stays
  scheduled; you are asked only if the proposed split changed.
- **Proposals are text.** Where triage may not change something itself (a
  value a person set, or anything in `mode: "propose"`), it says so in the
  summary. It never writes a suggestion. Its writes reach only the issue and
  its links; the only assignee it ever writes is you.
- **Questions.** Triage asks you with a comment and your assignment. Reply by
  comment: it unassigns you, and the work resumes. When triage judges an issue
  again, it reads the whole discussion, the oldest comments only as far as they
  fit in its 16 KB input. So an answer you gave earlier still counts.
- **Risk.** A Low, Medium or High field that only you set. Triage proposes a
  value in the summary and never writes it. A machine identity can claim
  within the autonomy level (4.1, 4.2). Design and verification acceptance
  stays with you until the dedicated acceptor in #268 is available.

## 2. Commands

| Command | What it does | Writes |
|---|---|---|
| `explain [topic]` | Prints the core's tables: transitions (default), states, reasons, phrases, limits, variables | Nothing |
| `validate [path]` | Checks a configuration file (the one at `path`, or `.github/issue-triage.json` as it is on the default branch); exits 0 when it is accepted or absent, 1 when it is refused | Nothing |
| `preview <n> [--json] [--repo OWNER/NAME] [--config PATH]` | "Why is #n here?": the derived state, the reconcile plan for the configured `mode` (what it would write and what it would only propose), the scheduling attribution, the contract check and the summary it would post. `--config` reads a local configuration for inspection | Nothing, in any mode |
| `queue [owner\|review\|implement\|triage\|stale] [--json] [--repo OWNER/NAME] [--config PATH]` | Open issues by who acts next, each with the state its newest summary records. `owner` (the default) is the `assignee:@me` list: what waits for you. It reads each issue's comments (every page) and stops at 40 issues, or when the listing was cut, saying so; busy threads can use much of the 250-read budget. `--cost` arrives with the Actions jobs (R8) | Nothing |
| `lint <n> [--repo OWNER/NAME] [--config PATH]` | Checks an issue against the creation contract (5.6) with no model: exit 0 when it conforms, 1 with each finding. A conforming issue by a machine identity needs no model; one a person wrote always gets the full pass | Nothing |
| `evidence <n> [--for-model] [--repo OWNER/NAME] [--config PATH]` | Prints the evidence bundle as JSON: every item tagged owner, machine or outsider, the revision, the newest valid summary and any spoofed marker, the duplicate candidates with their score, and an outsider's stub summary. `--for-model` prints the judgment projection instead, with its `input_hash` per task and why no model would run. It reads with the session's own `gh` login, or the job's token in Actions. `--config` reads a local configuration for inspection | Nothing |
| `apply <n> [--plan PATH] [--json] [--repo OWNER/NAME]` | The reconcile writer. Outside Actions it writes as the agent account, in PA's repositories only. It works out what happened to #n since its summary (a closure or reopen, an edit, a scheduling act, an unscheduling, a parent's steps, your answer), makes the writes of the configured `mode`, re-reading each value first and reading it back after, and updates the summary. `--plan` is the AI step's plan from the Actions job; without one, an issue whose triage needs judgment stays pending. A second run of the same state writes nothing. It writes as the agent account and refuses any other login; in Actions, the job's token writes. The configuration is always the default branch's (no `--config`). Exits 1 when a write failed | According to `mode` (4.1): your assignment for a request or a review, statuses, the type, the Priority field, area labels, relationships, a duplicate closure, the summary |
| `claim <n>`, `release <n>` | Take or give back a ready issue (R5) | The linked branch, the summary, status |
| `request-review <n> [--artifact <comment-url>]` | Send claimed work to review; finds the PR itself, or records a design comment (R5) | Status, summary |
| `complete <n> --result pass\|fail --evidence <url>…` | Finish a verification step; evidence is required (a CI run, PR, comment or committed `/verify` recipe); a failure creates the fix steps (R5) | Result, status, steps or PA's review assignment |
| `split <n>` | Creates the steps of a scheduled parent from the proposed split (R5) | New issues, links |
| `ask <n> --question TEXT` | Ask PA a question on a managed issue | A comment, PA's assignment and the request in the summary |
| `adopt-check [--repo OWNER/NAME] [--mapping PATH]` | Adoption report ending with the next step | No |
| `take <n> [--no-split] [--reset-claim] [--reopen]` | "Fix issue #n now": schedules the issue, creates its steps, claims the first one and prints a brief of at most 40 lines. The client asks you before it runs. `--reopen` reopens a closed issue; without it, a closed issue is refused | After your yes: status, new issues, links, the linked branch, the summary |
| `migrate <n>… --mapping PATH` | Convert an approved batch from a one-time mapping and verify the result. The client asks you before it runs | After your yes: types, fields, labels, links |
| `create --title TEXT --type TYPE --body-file PATH [--area …] [--priority …] [--parent M] [--blocked-by M] [--relates-to M]` | Create an issue that meets the creation contract, with its links | A new issue, its values and links |
| `edit <n>`, `comment <n>`, `relate <n>` | Change an agent's text or fill in a value that is not set; comment; add a parent, a blocker or a related issue. They never replace a person's text or a value that is already set | The issue, a comment, links |
| `close <n> --why TEXT`, `duplicate <n> --of M --why TEXT` | Close an agent's issue as not planned, or as an exact duplicate (D7's checks). It refuses what a person opened: you close it, or an agent does after your yes ([github-policy.md](github-policy.md#pas-yes-in-chat)) | The closure and a comment |
| `reopen <n> --why TEXT` | Reopen what a machine closed. A closure by you is yours to undo | The reopening and a comment |
| `run <n>… [--repo OWNER/NAME]` | Start the repository's triage workflow on the issues you asked a session to triage. Same run as after an issue event, with its own daily limit (section 6). Every number is checked first: a pull request or an unreadable issue stops it before anything starts | Nothing itself; the run writes as `apply` does |

If a passing `complete` moves the issue to In review but cannot save the final
summary, retry with the same evidence. The retry reuses the recorded result and
recovers the review assignment when the issue timeline confirms it.
When PA has returned the verification to In progress, record fresh evidence.
If GitHub's native status history cannot tell whether PA requested rework,
the command leaves the result pending.

**Retrying an interrupted transition** (ADR 0001, D6; #317). `release`,
`request-review`, `complete` and `ask` each reserve the claim's next
transition before their first write. The reservation is a ref,
`triage-reservations/issue-<n>-transition-<hash>`, at a commit that names
the run. A retry reads it and does one of these:

| What the retry finds | What it does |
|---|---|
| The run that holds it may still be running: no `-stopped` marker, and less than 10 minutes since the reservation | Stops with "… is an active transition by … since …; retry after …". Wait until that time, then run the same command again |
| The run stopped before sending any write. When a command stops, it prints "wrote nothing after reserving …" and leaves a `-stopped` marker | Takes over at once |
| The run stopped after a write, and 10 minutes have passed | Takes over and finishes from what the issue shows, never sending again a write whose effect is visible. A release that already moved the issue to Todo records the release. A failing `complete` whose move to Todo shows in the timeline creates its Fix step |
| A move the run cannot attribute (by PA or another identity, or with no reservation), a reservation by another identity, a reservation made before #317, or three takeovers that all stopped | Stops, with "ask PA". Inspect the issue and its `triage-reservations/` refs. Delete a ref only once you know its run stopped |

A takeover saves the summary first, with a history line naming the
reservation. The original run re-reads the summary before each of its later
writes, so that save stops it if it resumes. A
takeover costs at most 9 reads more than a fresh reservation: one read of
the reservation's refs, one more per lost race, and the summary save.

Run the work commands from the issue repository's checkout, with the session's
own GitHub login. To add a Redeploy operation after a failed verification,
include `--redeploy` with `complete`. Evidence can be a same-repository
Actions run, pull request, issue comment or a blob URL pinned to a commit.
A released branch stays available. A new claim after release uses a new
deterministic branch name so GitHub can decide who won its creation.
`take --reset-claim` recovers an issue whose run linked a branch before
it recorded its claimant. Check the active claim and any open linked PR
before approving that reset. Step creation reserves its split revision in
the same way, and a retry waits for a running holder in the same way. A
failing `complete` takes over its stopped Fix-step creation with the rest of
its result, and a stopped `split` is taken over the same way.

Steps are found without reading the whole repository (#318). The source's
summary records the steps that finished runs created (`generated`), and the
lookup reads those and the linked steps in one read. Whenever a step
reservation exists that the summary does not record as settled, it also
reads the newest issues, back to the start of the oldest such reservation.
A create whose response was lost is found there, and so is a second issue
with the same step marker, which stops the command. If two pages of 30 do
not reach back that far:

- when every step is already found, the command goes on and settles
  nothing, so the next lookup checks again;
- otherwise it stops: before its reservation without writing, after it
  with "wrote nothing after reserving", so that a retry takes over at once.

When newer issues keep that window longer than two pages, ask PA. PA checks
what the reservation's run created, then deletes that
`triage-reservations/` ref, and it no longer bounds the window.

A long-running claim keeps its reset and reopen evidence through a checkpoint
in the summary's claim (`checked`, #319). A run reads the timeline back only
to that checkpoint, so more than 300 events since the claim no longer stop a
command. The command still stops with incomplete evidence when more than six
pages of 50 events are newer than the checkpoint.

`create`, `edit`, `comment`, `relate`, `close`, `reopen` and `duplicate` accept
`--repo OWNER/NAME` for another repository of yours; the other writes work only in
the checkout's. In a Claude Code cloud session, where GitHub's GraphQL is
refused, `comment`, `relate`, `close` and `reopen` still work, and so do `create` and
`edit` without `--priority` and without a new text for an existing issue. Every other
write stops before it starts and says why. Such a session appends a “Generated by
Claude Code” footer to an issue body or comment sent without one. The read-back
of `create`, `comment` and the reason of `close` and `reopen` accepts that
footer, with or without a session link, and no other difference.

**Your approval.** `take` and `migrate` run only after your yes to the client's
prompt. The rendered rules ask for the usual spellings, and the guard stops every
other one. Where the prompt cannot reach you, the session queues the request
with `ask`: a comment and your assignment. In Antigravity both commands are
refused, and the session queues the request
([#404](https://github.com/folotp/pa-agent-kit/issues/404)).

The `github-issues` skill covers every issue action for agents (create,
edit, comment, relate, split, claim, release, ask you, complete, close,
reopen, duplicate, "what is waiting for me"). In a repository of yours it
reads that repository's configuration at runtime; for any other repository
it hands off to `dev-file-upstream`: the agent prepares the post and you submit it. A generated
PA Marketplace plugin, `github-issues`, carries both skills into chat clients. Do
not enable it for a harness repository, which already loads them from its core.

## 3. Prerequisites

| Feature | Needed for | If missing |
|---|---|---|
| Native issue statuses (public preview) | Everything | Required: `adopt-check` fails and triage does not run |
| Native issue types on the owner | Classification | Required |
| The owner's **Priority** and **Risk** issue fields | Priority and risk | Required; triage uses no priority labels |
| Priority and Risk visibility **Public** | Both fields in a public repository | `adopt-check` refuses |
| Sub-issues and dependencies | Steps and blocking | Required (all plans) |
| "Auto-close issues with merged linked pull requests" | Merge closes the issue | `adopt-check` reports it |
| Actions and the existing `CLAUDE_CODE_OAUTH_TOKEN` secret (the one the Claude Code workflows already use) | The two Actions jobs and their AI step | Without the secret, the AI step is skipped and only rule-based work runs |

**Statuses.** Triage matches a repository's statuses by id and category, never
by name. GitHub puts **In progress** and **In review** in one category
(`started`), so the adapter takes them in the order the repository lists them:
the first is In progress, the second In review. It refuses a repository whose
`started` category does not hold exactly two statuses, or whose pair is listed
In review first, and reports "unknown status" (the issue becomes your move)
instead of guessing. To remove the guess, name the In review status in the
configuration with `in_review_status_id` (section 4.1); `adopt-check` confirms
the id is one of the repository’s two `started` statuses.

Local commands follow the repository’s GitHub access instructions in
`AGENTS.md`. Each Actions job uses its own `GITHUB_TOKEN`. The
[GitHub access decision](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/adr/0007-github-access-identities-and-approvals.md)
defines identities and approvals.

In Claude Code cloud the proxy may refuse public account profiles (X19). Triage
can identify its configured agent account by numeric ID from the authenticated
`/user` response. The single-issue actions can still run on verified targets
when a bot's profile is refused. They treat that bot's authorship as unverified.
Use a local session for the queue, evidence, preview and reconciliation if a bot
profile is refused. Those operations need trusted summaries to report or change
state. Operations that need GraphQL also continue to require a local session.

Free and private repositories are supported. Triage uses no rulesets.

## 4. What a repository configures

### 4.1 The configuration file

`.github/issue-triage.json` holds the structural choices. It changes through
a reviewed PR and is read from the default branch. Unknown keys and an
unsupported `version` are refused. No file means triage is inactive.

`issue-triage validate` lists every refusal at once. The refusals are: an
unknown key at any level (the keys of earlier designs, such as
`legacy_labels`, `approvers`, `schedule`, `automatic_writer`, `readiness`,
`approvals`, `notify_owner`, `language` and `pilot`, included); a missing
required key; an unsupported `version`; `priority.labels` (priority is the
owner's field); a duplicate login or label, or two priority levels sharing
one field option; an `autonomy` outside `off`, `low`, `medium` and `high`; a
login with a leading, trailing or doubled hyphen; malformed JSON, duplicate
keys, a file over 64 KB, and anything but a regular file on the default
branch.

Without a path, `validate` finds the default branch from the clone's
`refs/remotes/origin/HEAD`, and refuses (it never guesses) when that is not
set; `git remote set-head origin -a` sets it. A checkout that records no
remote head, such as a shallow Actions checkout, needs it set first. Label
names are compared without case.

```json
{
  "version": 1,
  "mode": "propose",
  "autonomy": "off",
  "machine_identities": ["folotp-agent", "github-actions[bot]"],
  "types": {"Bug": "defect", "Incident": "defect", "Feature": "change", "Task": "work"},
  "priority": {"field": "Priority", "levels": {"Urgent": "Urgent", "High": "High", "Medium": "Medium", "Low": "Low"}},
  "areas": [
    {"label": "area: core", "paths": ["src/core/"], "description": "Core library"},
    {"label_pattern": "area: plugin/{name}", "from_directories": "plugins/*"}
  ]
}
```

| Key | Required | Values and default | Meaning |
|---|---|---|---|
| `version` | Yes | integer | Schema version; `adopt-check` prints the accepted ones |
| `mode` | No | `"propose"` (default), `"apply"` | `propose`: triage writes only its summary, your assignment, the initial Backlog, the undoing of unauthorized acts and two status corrections: In progress without a claim returns to Todo, and In review without its review evidence returns to In progress when the issue is claimed. `apply`: it writes its changes. The agent commands (`claim`, `release`, `request-review`, `complete`, `split`, `ask`) write in both |
| `autonomy` | No | `"off"` (default), `"low"`, `"medium"`, `"high"` | The ceiling: the highest Risk on which a machine identity may claim or accept on its own. `off` allows nothing. The variable `TRIAGE_AUTONOMY` can only lower it. **Owner review** |
| `machine_identities` | Yes | Bot logins and the agent account `folotp-agent` | Resolved to numeric IDs. Trusted with the owner; everyone else is an outsider. **Widens trust: owner review** |
| `types` | Yes | type → `defect`, `change`, `work`, `unmanaged` | An enabled type left out sends its issues to you ("unmapped type"); `adopt-check` warns |
| `priority` | Yes | `{"field": NAME, "levels": {LEVEL: OPTION}}` | Maps Urgent, High, Medium, Low to the field's options. An option outside the map is left alone and reported |
| `in_review_status_id` | No | status id; default none | The id of the In review status. Absent, triage takes the first `started` status as In progress and the second as In review, and refuses any other layout. A set id outside the two `started` statuses makes every issue's status "unknown" (your move); `adopt-check` reports it |
| `areas` | No | list | `label` with `paths` (path prefixes found in the issue, its PRs and forms) and `description`; or `label_pattern` with `{name}` for each directory directly under `from_directories` (`PATH/*`) on the default branch. Triage reads the directories at each run, and the judge sees one label per directory |

Cover the file with CODEOWNERS where the repository has them.

### 4.2 The pause: one repository variable

Set `TRIAGE_AUTONOMY` under Settings › Secrets and variables › Actions ›
Variables, at **repository** level. It changes without a PR.

| Variable | What it limits | Default | Bounds |
|---|---|---|---|
| `TRIAGE_AUTONOMY` | The highest Risk a machine identity may claim or accept on its own, at most the configuration's `autonomy` | `high` | `off`, `low`, `medium`, `high` |

- The level in force is the **lower** of the configuration's `autonomy` and
  the variable. The variable never raises the ceiling.
- Unset (or empty, as Actions reads an unset variable), it lowers nothing (`high`). A value outside the four levels is
  refused and the level becomes `off`: the pause fails closed. `adopt-check`
  prints the effective level and says why.
- A loop that cannot read the variable does not start, and a machine
  identity's `claim` is refused. The level is read again before each claim.
- Collaborators can write variables, so the variable can only lower
  autonomy.
- Everything else (reads and searches per run, AI turns, timeout, output
  size, the AI input size, the model families, the daily model cap and its
  retries, the claim stale timer and the failure cap) is a core constant, tuned by the backtest.
  `explain limits` prints them.

## 5. Recipes

### 5.1 Prepare the account and repository

PA applies these settings in GitHub. The agent prepares the exact destination
or value in the report:

1. Enable Bug, Feature and Task and create Incident in the account's issue
   type settings. Create two Public single-select fields in the account's
   issue field settings. Priority has Urgent, High, Medium and Low. Risk has
   Low, Medium and High. The [priority rubric](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/adr/0001-issue-triage-and-state-machine.md#d2-vocabulary-types-priority-and-areas)
   defines each value.
2. In the repository's General settings, enable Issues and **Auto-close
   issues with merged linked pull requests**.
3. In the repository's Settings → Secrets and variables → Actions →
   Variables, set the repository variable `TRIAGE_AUTONOMY` to `off` while
   adopting. A repository variable can only lower the configuration's ceiling.
4. Create the public `folotp/.github` repository through
   [GitHub's new repository page](https://github.com/new). The agent prepares
   `.github/ISSUE_TEMPLATE/` for it. ha-config adopts its forms in its own PR.
5. In the [issues dashboard](https://github.com/issues), save the view
   `is:issue is:open assignee:@me`. It spans your repositories.

### 5.2 Adopt triage in a repository

1. Sync the core with `/dev-harness-sync`. The agent opens a reviewed PR with
   `.github/issue-triage.json` based on `templates/issue-triage.json`. Start in
   `mode: "propose"`.
2. Run `issue-triage adopt-check` through the session's GitHub read access.
   Use `--repo OWNER/NAME` when the session has no default repository, and
   `--mapping PATH` to size a planned migration. The command reads the
   effective forms, native settings, default-branch configuration, workflow
   candidates, and migration inventory. It fails when a native prerequisite
   is missing, prints unavailable values, and ends with the exact next
   setting or link. GitHub's repository APIs do not expose the auto-close
   switch. Read it from the repository's General settings.
3. The agent prepares a migration batch for PA's approval. The one-time input
   maps `devex`, `infra`, and `chore` to Task, `automation`, `integration`, and
   `feature` to Feature, `bug` to Bug, and P1, P2, and P3 to High, Medium, and
   Low. It can also name a decision label, an upstream label and specific
   blocker actions. The client asks PA before `migrate` runs. The
   R7 workshop recipe is fixed to the disposable `folotp/test-repo`.
   - Convert the native type and priority and read them back before removing
     any corresponding label. When sources disagree, the batch lists the
     issue for PA and keeps both values. Once verified converted issues and
     pull requests have released a legacy label, retire that repository
     label as part of an approved batch.
   - Each open `needs-adr` issue gets a decision issue that blocks it. A
     GitHub upstream report, once filed, is linked by its issue reference.
     An upstream report outside GitHub gets a local tracking issue. Keep
     native links already present. In ha-config, prepare the upstream report
     for #138, a tracking issue for #140, and keep the link on #414.
   - Old unscheduled issues get rule-based classification and Backlog with
     “scope pending”. Scheduling triggers scope expansion. Resolve pending
     scope with PA before taking an issue.
4. The agent prepares the replacement forms as reviewed files and opens the
   workflow PR (5.6 and 5.7). The migration’s `--forms-output` prepares the
   replacement directory for the forms PR. Retire an overlapping workflow in
   the cutover PR.
5. Backtest in `mode: "propose"` over a sample of issues from ha-config and
   pa-agent-kit. The gate is zero incorrect closures, zero overwritten human
   values, acceptable precision by scorer band and acceptable cost. Past types
   and priorities are not scored. PA marks ten live decisions in pa-agent-kit
   and the proposals for 10 open ha-config issues right or wrong, then reviews
   the PR that sets `mode: "apply"`. The switch does not write proposals made
   before it: they stay in the summaries until the issue's content changes, so
   apply the ones you want from the issue sidebar.

Rollback uses a reviewed change to switch back to `mode: "propose"` or remove
the repository configuration. The summaries retain past triage writes.

### 5.3 Day to day

- **Morning:** your assigned issues, or the notifications.
- **Schedule:** move a "YOUR MOVE: schedule it" issue to Todo.
- **Answer a "YOUR MOVE":** do what the headline asks, which resolves it;
  reply by comment to a question; or unassign yourself to say "seen, leave
  it". Editing the issue alone does not count as an answer.
- **Fix it now:** tell a session "fix issue #n now". The client asks
  you before it runs `issue-triage take <n>`. In one run the command:
  - asks you in the chat what triage would have asked, and runs no model;
  - records your directive and schedules it;
  - creates the steps if needed and claims the first one;
  - prints a short brief.

  If something blocks it (another claim, an open blocker), it asks you what
  to do. It refuses an outsider's issue.
- **Triage it now:** on GitHub, open Actions → Issue triage → Run workflow and
  type the issue number. Or tell a session "triage #n", which runs
  `issue-triage run <n>`. You can also describe the issues ("triage all open
  issues about organon"), or type `/dev-issue-triage` with numbers or a
  description (`$dev-issue-triage` in Codex). The session says what it matched,
  and asks you first above 10. Neither way uses the day's 20 automated calls
  ([section 6](#6-cost)). An issue whose content has not changed since its last
  judgment is not judged again.
- **Stuck?** Read the headline: it names who is expected and since when. If
  it is missing or unclear, run `preview <n>`.
- **Unschedule:** move the issue back to Backlog.
- **Stop the machines:** set `TRIAGE_AUTONOMY` to `off`. To stop all agent
  writes, suspend the App installation.

### 5.4 Add an area

Add it to `areas` through a reviewed PR. The writer never adds a label that
does not exist; create the label first.

With a `label_pattern`, a new directory needs only its label. A label whose
directory is gone is no longer an area: triage neither adds nor shows it. A new
or removed directory changes the judge's input, as an edit of `areas` does, so
an open issue can be judged again at its next event.

### 5.5 Add an issue type

Map it in `types` (a category or `unmanaged`), enable it on the owner (5.1),
and optionally add a form (5.6). A repository cannot add a category.

### 5.6 Issue forms and the creation contract

The core’s [creation contract](templates/issue-creation-contract.md) and
starter forms in `templates/issue-forms/` cover Bug, Incident, Feature and
Task. Each form includes a Priority dropdown. For a repository with areas,
add an optional `Area` dropdown with its configured label names.

- **Owner-wide:** a public repository named `.github` owned by the account,
  holding `.github/ISSUE_TEMPLATE/`. Every repository of the owner without
  its own template folder uses them (PA: pa-agent-kit and network-config).
- **Per repository:** copy them to `.github/ISSUE_TEMPLATE/` through a
  reviewed PR (PA: ha-config).

Rules:

- A form sets the native type. Priority is the reporter’s opinion. A
  trusted author’s matching Priority or Area answer is applied according
  to the repository mode and existing values. An outsider’s answer remains text.
- The help text says: "A maintainer reviews every report. Nothing starts
  until then."
- **The headings are the creation contract:**

  | Form | Headings |
  |---|---|
  | Bug | What happened, Expected behaviour, Steps to reproduce, optional Regression test |
  | Incident | Affected system, Impact (who and what), Started (date and 24 h time), Detected how, Current state (ongoing, mitigated, resolved), Mitigation so far, optional Regression test |
  | Feature | Problem, Outcome wanted |
  | Task | Scope |
  | All | Optional Acceptance criteria and Deliverable |

- **Incidents:** severity is the Priority field. Incident response and the
  Postmortem step belong to #268.
- **Agents that create issues** write `## Scope`, `## Acceptance criteria`
  and `## Deliverable`, set the type, the priority when known, and the
  relationship links, and cite the duplicate candidates they checked. A
  conforming issue gets deterministic validation and no AI.
- **Issues written by people** always get the full AI pass, even with every
  dropdown filled. An issue written through your chat connector counts as
  created by the agent account.
- `config.yml` sets `blank_issues_enabled: false`. Free-text issues are
  still triaged.

### 5.7 Install the workflow

1. The agent opens a PR to copy R8’s `templates/issue-triage.yml` and
   `templates/issue-triage-retry.yml` to `.github/workflows/`. PA reviews and
   merges it.
2. PA adds the `CLAUDE_CODE_OAUTH_TOKEN` repository secret in Settings →
   Secrets and variables → Actions. Only the judge job reads it.
3. The agent includes retirement of any overlapping issue-triage workflow
   in the cutover PR.

`issue-triage.yml` has two jobs: `judge` (read-only, with the secret) and
`reconcile` (`issues: write`, no secrets). It runs on issue events and on
your own comments, and by hand, and a weekly sweep runs `reconcile` alone, with no AI: it catches
what an event missed and raises stale claims. GitHub disables scheduled workflows in a public
repository after 60 days without activity. R8 adds the eight-day sweep
warning to `adopt-check` and `queue owner`.

`issue-triage-retry.yml` runs each day at 00:23 UTC, with no AI and no secret.
It starts triage again on the issues that an earlier day's AI cap stopped
([section 6](#6-cost)). Its job has `actions: write`, only to start those runs.

## 6. Cost

Triage spends AI only on judgment: GitHub's native behaviour first, rule-based
code second (duplicate scoring, areas from paths, form and contract sections,
headlines), and AI last, in one small isolated call per issue: `haiku` to
classify, `sonnet` to judge. All AI runs in Actions; no local client calls a
model for triage. The workshop's one-time backtest replay is the only exception
(ADR 0001, D16 §7).

No AI runs when nothing is left to decide, when the input is unchanged, for
an outsider's issue, for an agent-created issue that follows the creation
contract, past the daily cap (below), or for an unscheduled migrated issue.
A "not ready" verdict is cached while the issue waits for you. An edit that
changes the judgment input or your reply to its question makes the issue
eligible for judgment again. The judge also sees GitHub's current state for
readable native blockers and a bounded set of same-repository issue
references. It uses existing reads where possible and makes at most eight
extra issue reads. A state change can make an issue eligible for a new
judgment and invalidates a plan based on the earlier state.

**The daily cap depends on who started the run** (ADR 0009). GitHub records the
account, so nothing written in an issue can change it:

| Run started by | AI calls per day (UTC) |
|---|---|
| You, with "Run workflow" on GitHub | No limit |
| A session, with `issue-triage run`, because you asked | 50 |
| Anything else: issue events (also those a session's edits cause), your comments, the daily retry | 20 |

Each row is counted apart. The 50 is there because GitHub cannot show whether
you asked the session or a text it read did.

When the daily cap stops an issue, its summary says that the limit was reached
and from which day triage tries again. You do nothing: after the count resets
at midnight UTC, the daily retry starts triage on up to 10 of these issues,
longest waiting first, and the rest wait for the next day. Each retry counts
against the 20 automated calls of its own day, so the other half stays for new
events. An event on the issue can also get it judged sooner. An issue that waits
for any other reason is not retried.

To keep costs low: use the forms, follow the creation contract when agents
create issues, and configure `areas.paths`. `queue --json --cost` shows the
AI runs, the tokens, the share of issues needing no AI, and agreement per
model.

## 7. Your own automation

- **Read the state; don't recompute it:** `issue-triage queue --json`, or the
  JSON in a summary written by a machine identity. Ignore marked comments
  from anyone else. #218 and #222 read native data (status, assignee, Risk,
  branches, PRs, machine-authored comments); the summary's JSON is derived
  output only.
- **Never write what triage manages** (status, priority, type, managed areas,
  summaries, triage's links), except through the writer or the agent
  commands. Everything else is yours.
- **Issue text is untrusted:** data only, never in a shell command.

`queue --json` prints one object per issue, the same fields as the summary's
JSON:

```json
{"schema": 1, "number": 42, "state": "ready-to-schedule", "reason": null, "next_actor": "owner",
 "headline": "YOUR MOVE: schedule it, or close it", "deliverable": "implementation",
 "type": "Bug", "priority": "High", "risk": null, "areas": ["area: core"], "revision": "sha256:…",
 "input_hash": "sha256:…", "scheduled_by": null, "claim": null, "blockers": [],
 "parent": null, "steps": [], "proposals": 1,
 "readiness": null, "last_result": null, "verify_failures": 0, "criteria": [],
 "cost": {"model_runs": 1, "input_tokens": 2100, "output_tokens": 300, "cache_read_tokens": 0},
 "since": "2026-12-07", "last_run": "2026-12-07T12:00:00Z"}
```

Within one `schema` version, fields are only added. `next_actor` is `owner`,
`implementer`, `automated-reviewer`, `machine-approver` or `none`.

`next_actor` and `readiness` connect triage with PR review (#218);
`last_result`, `verify_failures` and `criteria` with testing (#222). See ADR
D17.

## 8. Staying compatible

| Stays compatible | Refused |
|---|---|
| More areas and types; `unmanaged` types | An unknown configuration key |
| Your own form wording, owner-wide or per repository | A state, status, deliverable or category not in the core |
| Your own labels, fields and workflows | Writing a managed construct outside the writer |
| Other option names mapped to the four levels | A loosened guard |
| The variable at or below the ceiling | A value outside the four levels (it reads as `off`) |

A repository that needs another state or transition proposes it in a
[workshop issue](https://github.com/folotp/pa-agent-kit/issues). No command,
because filing a workshop issue is an ordinary GitHub action.

To upgrade, sync the core, then run `adopt-check`. A schema change adds a
migration note below. A sync that drops your `version` fails `./dev check` in
the sync PR.

### Actions workflow

After syncing the core, install `.harness/templates/issue-triage.yml` and
`.harness/templates/issue-triage-retry.yml` in `.github/workflows/`, under the
same names, through a PR. An older copy of `issue-triage.yml` cannot tell the
summary that the daily AI cap was reached, and ignores `issue-triage run`, so
replace it too. Set the repository Actions
variable `TRIAGE_AUTONOMY` to `off` during adoption. The default-branch
configuration must recognize `github-actions[bot]` for its summaries and
`folotp-agent` for the agent's issue authorship. Add the repository secret
`CLAUDE_CODE_OAUTH_TOKEN` when ready to exercise model judgment.

The workflow runs issue events one at a time per issue. Reconcile continues
if judge was skipped or failed. The Monday 04:17 UTC sweep runs reconcile
alone on up to 50 open issues. It takes the open issues in number order, in
groups of 50, and each week takes the next group, so a backlog of 120 issues is
covered in three weeks. If GitHub answers that a rate limit is reached, the sweep
stops, names the issue it was on and those it did not start, and fails; they
come back at their group's next turn. An issue can wait longer than that when
issues are opened or closed, because this moves the groups. `adopt-check` and
`queue owner` report an absent successful sweep within the past eight days.
For a missed issue event, dispatch the workflow from the default branch
with its issue number and open the reconcile log. To sum the recorded
model calls and token counters for a queue, run `issue-triage queue --json
--cost` and read `model_usage` by model family. The normal queue read limit
still applies.

If another update overtakes your Todo move before the workflow can verify its
sender, the summary asks you to move the issue to Backlog, then to Todo again.
Triage leaves its status alone and skips the judge while the move requires
fresh attribution.

GitHub moves a Backlog issue to Todo when someone is assigned. If you made the
assignment, the issue is scheduled. If anyone else did, an agent included,
triage moves it back to Backlog and tells you. The same applies to an issue
created with an assignee. GitHub starts several runs for one assignment. Those
that log "The run of the status change decides" write nothing, and the run of
the status change writes the result. If that run fails, or if the issue was
already in Todo and has no summary yet, the next other event or the weekly sweep
asks you to move the issue again.

Your own edit of a scheduled Todo issue keeps it scheduled. The workflow asks
for a new status change (Backlog, then Todo) instead when it cannot tie the
edit to the scheduled text: someone else edited in between, two edits arrived
before the first run read the issue, or the issue has a proposed split.

## 9. Migration notes

- **Version 1:** first release. The simplification of 2026-12-12 removed the
  keys `automatic_writer`, `schedule`, `approvers`, `legacy_labels`,
  `readiness`, `approvals`, `notify_owner`, `language` and `pilot`, and added
  `autonomy`, before any repository adopted the file.

## 10. Glossary

| Term | Meaning |
|---|---|
| Owner | The account owning the repository; written PA in the labels |
| Machine acceptor | A machine identity that may accept a design or a verification within the autonomy level, never for a step it claimed or produced evidence for |
| Schedule | Moving an issue to Todo: it enters the implementation queue |
| Step | A sub-issue of a parent, with one deliverable |
| Deliverable | What an issue produces: `design`, `implementation`, `operation` (a deployment or tag push you perform), `verification` |
| Assignee | You, when the move is yours. Triage unassigns only what it assigned |
| Risk | The owner's field (Low, Medium, High) that limits what machines may do on their own |
| Autonomy | The highest Risk on which a machine identity may act alone: the configuration's ceiling, lowered by `TRIAGE_AUTONOMY` |
| Summary | The triage comment; its first lines are the headline |
| Revision | A hash of the title and body, ignoring whitespace, checkbox ticks and HTML comments |
| Claim | The issue's linked branch, created by one winner |
| Writer | `issue-triage apply`, the only automated writer of what triage manages; it never creates issues |
| Reconcile | The rule-based pass that derives the state and fixes what needs no judgment |
| Trusted | The owner and the machine identities. Everyone else is an outsider |
| Core, workshop | The harness core synced into repositories, and pa-agent-kit, which builds it |

## 11. Where things are

- Decisions: [`harness/docs/adr/0001-issue-triage-and-state-machine.md`](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/adr/0001-issue-triage-and-state-machine.md) (workshop).
- Command: `issue-triage`. Skill: `skills/github-issues/`. Plugin for chat clients: `plugins/github-issues/`
  (workshop), whose skills `tools/workshop/issue_plugin.py --write` generates.
- Templates: `templates/issue-triage.json`, `templates/issue-triage.yml`,
  `templates/issue-forms/` (at implementation).
