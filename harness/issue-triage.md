# Issue triage: operator and extension guide

> **Status: design, not implemented yet**
> ([#166](https://github.com/folotp/pa-agent-kit/issues/166)). This guide is
> the contract the implementation must satisfy. It is not in `core.files`
> yet, so it does not sync. The implementation PR lists it and replaces this
> notice. From then on, this guide is normative for its synced core version:
> the cheat sheet, the commands, the configuration keys and sub-keys, and the
> variables. The reasons behind it are in the workshop's decision record,
> [`harness/docs/adr/0001-issue-triage-and-state-machine.md`](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/adr/0001-issue-triage-and-state-machine.md).

Issue triage prepares issues so that the repository owner only has to decide.
It classifies each issue (type, priority, areas), closes exact duplicates,
links related work, and says on every issue **who acts next and what to do**.
The owner schedules the work; agents implement it. It runs on demand through
`/dev-issue-triage` (Claude Code, Codex, Antigravity) and from a GitHub
Action.

## Cheat sheet

| I want to… | Do this |
|---|---|
| See what waits for me | Open the three saved views: **Your move**, **To schedule**, **In review** (5.1). Or run `/dev-issue-triage queue owner` in one repository |
| Know why an issue is where it is | Read the first lines of its triage summary comment. If it is missing: `/dev-issue-triage preview <n>` |
| Schedule an issue | Move it to **Todo** (the status, or drag its board card). For a parent, this creates its steps |
| Have it done right now | Tell a session "fix issue #n now". Confirm the one permission prompt |
| Refuse an issue | Close it as Not planned |
| Approve an outsider's issue | Move it to Todo. Its summary says so |
| Stop scheduled work | Move it back to Backlog. Its steps follow |
| Apply a proposed priority | Issue sidebar › Priority. The summary says "Proposed: Priority …" |
| Accept a design or a verification | Close the issue as Done |
| Ask for rework | Set the issue to In progress |
| Change a limit | Repository variables (4.2); only six exist |
| Adopt in a new repository | `/dev-issue-triage adopt-check`, then follow its "next" line |

Notifications: when something newly becomes your move, the bot posts one
short comment that mentions you (`notify_owner`, on by default).

## 1. How it behaves

**One comment says everything.** Every triaged issue has a triage summary
comment. Its first lines are always:

```
**YOUR MOVE: schedule it, or close it.**
Why: triaged and complete; nothing blocks it.
Do next: move it to Todo to schedule it (for a parent, this creates its steps). Close it to refuse.
Since: 2026-12-07 · flagged as stale after 14 days
Proposed: Priority High (now Medium). To apply: issue sidebar › Priority.
```

Then a table (type, priority, area, what the issue delivers, its steps, what
blocks it, possible duplicates, and who set each value), the scope, the
acceptance criteria, questions, a short history, and a collapsed "Details for
tools" block. The first lines use fixed phrases and cost no AI. Set
`"language": "fr"` for French phrases.

**Where an issue is.** Triage derives one state from GitHub's own data. You
never set a state; you read its headline.

| State | Headline starts with | When | Who acts |
|---|---|---|---|
| `waiting-pa` | YOUR MOVE | The `waiting:pa` label is on; the reason is in the headline | You |
| `ready-to-schedule` | YOUR MOVE: schedule it, or close it | Triaged, status Backlog | You |
| `in-review` | YOUR REVIEW | Status In review, with a ready PR, a design or a passing result | You or an approver |
| `needs-triage` | Triage is pending | New, edited, reopened, or inconsistent | Triage |
| `waiting-reporter` | Waiting for the reporter | The `waiting:reporter` label is on | The reporter |
| `blocked` | Waiting for: #a, #b | Something it is "blocked by" is open, or its steps are | Whoever finishes those |
| `ready-for-implementation` | Scheduled: nobody has started | Todo, unclaimed | Any implementer |
| `in-progress` | In progress | Claimed, assigned, or a PR is open | The implementer |
| `unmanaged` | Not triaged here | Its type is excluded in the configuration | Your own process |
| `closed` | CLOSED | Closed | Nobody |

States are written with `-` (derived); labels with `:` (stored).

**Rules worth knowing** (everything else is in the headline):

- **Only you and your approvers schedule.** Triage moves an issue to Todo
  only for "fix #n now", for steps of a parent you scheduled, when it returns
  already scheduled work to Todo, or under `schedule: "auto"`. A Todo set by
  anyone else is undone, and you are asked.
- **Multi-step work** is a parent issue with steps (sub-issues): design,
  implement, deploy, verify. The steps are created as Todo when you schedule
  the parent and start on their own as each one is unblocked. Each PR closes
  its own step. The parent closes when every step is Done or Duplicate; a
  step closed as Not planned comes to you.
- **A failed verification** creates a Fix step and, if the repository needs
  one, a Redeploy step, then verifies again. Triage never writes code: the
  fix is done by whoever takes the Fix step.
- **A merged PR closes its issue.**
- **Outsiders' issues** get no AI until you approve them (move to Todo).
  Their summary says what that move means. An outsider's later edit undoes
  the approval.
- **Your edits are kept.** Triage never reverts what a person set, except:
  removing a hold once it is answered, undoing an unauthorized scheduling,
  revoking an outsider's approval after their edit, and closing a parent
  whose steps are all done. When you edit an issue you scheduled, it stays
  scheduled; you are asked only if the proposed steps changed.
- **Proposals.** When triage may not change something itself (a value a
  person set, or anything in `mode: "propose"`), it proposes it: in the
  issue's native approvals panel for the type, labels and closure (where the
  repository has approvals on), and in the summary for everything else.
  Priority proposals are always in the summary, because GitHub silently
  drops field suggestions.
- **Replies** start no run on their own; the next run or the daily sweep
  picks them up.
- **Public repositories:** a scheduled workflow stops after 60 days without
  activity. `adopt-check` and `queue owner` say when it has.

## 2. Commands

| Command | What it does | Writes |
|---|---|---|
| `preview <n>` | Shows the plan and the state with evidence: "why is #n here?" | Nothing |
| `apply <n>` | Triages one issue | According to `mode` (4.1) |
| `queue [owner\|review\|implement\|triage\|stale] [--json] [--cost]` | Open issues by who acts next, with reasons | Nothing |
| `take <n>` | "Fix issue #n now" (5.3) | Yes, after a permission prompt |
| `claim <n>`, `release <n>` | Take or give back a ready issue | Claim record, status |
| `request-review <n> [--artifact <comment-url>]` | Send claimed work to review; finds the PR itself, or records a design comment | Status, summary |
| `complete <n> --result pass\|fail --evidence <url>…` | Finish a verification step; evidence is required (a CI run, PR, comment or committed `/verify` recipe); a failure creates the fix steps. Claude Code's built-in `/verify` is the recommended way to get the evidence where there is something to run | Result, status, steps |
| `adopt-check` | Adoption report, ending with the next step | Nothing |
| `provision`, `migrate` | Owner-approved setup and migration | Yes, after a permission prompt |
| `evidence <n> [--for-model]`, `validate [path]`, `explain` | Building blocks; `explain` prints the full transition table; `validate` checks a configuration file (the one at `path`, or `.github/issue-triage.json` as it is on the default branch) and exits 0 when it is accepted or absent, 1 when it is refused | Nothing |

## 3. Prerequisites

| Feature | Needed for | If missing |
|---|---|---|
| Native issue statuses (public preview) | Everything | Required: `adopt-check` fails and triage does not run |
| Native issue types on the owner | Classification | Required |
| The owner's **Priority** issue field | Priority | Required; triage uses no priority labels |
| Priority visibility **Public** | Priority in a public repository | `adopt-check` refuses |
| Sub-issues and dependencies | Steps and blocking | Required (all plans) |
| "Auto-close issues with merged linked pull requests" | Merge closes the issue | `adopt-check` reports it |
| Agent Apps (claude, codex, antigravity) at the [App permission baseline](gh-token.md#app-permission-baseline) (Contents, Pull requests, Issues write; listed reads; each App's reviewed additions) and nothing more | Writes | `adopt-check` **fails** on any scope or level above an App's baseline (Workflows, Administration write, Secrets, Variables write, Actions write, Pages, Projects, any other write; Administration read for any App but claude) and names it. The vendor Apps (official Claude App, ChatGPT Codex Connector) are reported as not checked |
| Actions and the existing `CLAUDE_CODE_OAUTH_TOKEN` secret (the one the Claude Code workflows already use) | The automatic writer and its AI step | Without the secret, the AI step is skipped and only rule-based work runs. Without Actions, run locally (`automatic_writer: "none"`) |
| The owner token (`/dev-run-with-owner-token`) | Owner operations by API, attended, one prompt each | Done by hand in GitHub's settings |

No new credential is needed. Triage uses the existing `folotp-claude` App locally; the official Claude App through Claude Code workflows, existing or new, with the existing secret; and the `GITHUB_TOKEN` that GitHub gives each Actions job, with which the triage workflow's rule-based jobs write. The owner token is never used by anything automated.

Free and private repositories are supported. Triage uses no rulesets.

## 4. What a repository configures

### 4.1 The configuration file

`.github/issue-triage.json` holds the structural choices. It changes through
a reviewed PR and is read from the default branch. Unknown keys, an
unsupported `version`, and labels outside the managed and legacy sets are
refused. No file means triage is inactive.

`issue-triage validate` lists every refusal at once. The refusals are: an unknown key at any
level; a missing required key; an unsupported `version`; `automatic_writer: "local"` (a local run
is attended, so it is never the automatic writer); `priority.labels` (priority is the owner's
field); a hold label or a declared area label named as a legacy label; a legacy label, area or
readiness entry that names a type or area label this file does not declare; a machine
identity (a login ending in `[bot]`, or one listed in `machine_identities`) among the
approvers; a duplicate login or label, or two priority levels sharing one field option; an area `label_pattern` that can produce a hold label; a login with a leading, trailing or doubled hyphen; malformed JSON, duplicate keys, a file over 64 KB, and
anything but a regular file on the default branch.

Without a path, `validate` finds the default branch from the clone's `refs/remotes/origin/HEAD`, and refuses
(it never guesses) when that is not set; `git remote set-head origin -a` sets it. A checkout that records no
remote head, such as a shallow Actions checkout, needs it set first. Label names are compared without case.

```json
{
  "version": 1,
  "mode": "propose",
  "automatic_writer": "none",
  "schedule": "manual",
  "machine_identities": ["<owner>-claude[bot]", "<owner>-codex[bot]"],
  "approvers": [],
  "types": {"Bug": "defect", "Incident": "defect", "Feature": "change", "Task": "work"},
  "priority": {"field": "Priority", "levels": {"Urgent": "Urgent", "High": "High", "Medium": "Medium", "Low": "Low"}},
  "areas": [
    {"label": "area: core", "paths": ["src/core/"], "description": "Core library"},
    {"label_pattern": "area: plugin/{name}", "from_directories": "plugins/*"}
  ],
  "legacy_labels": {
    "bug": {"type": "Bug", "remove": true},
    "priority:high": {"priority": "High", "remove": true},
    "old-area": {"area": "area: core", "remove": true},
    "obsolete": {"retire": true}
  },
  "readiness": {
    "design_required": {"types": ["Feature"], "areas": ["area: core"]},
    "require_form_fields": {"Bug": ["Steps to reproduce"]},
    "require_priority": true
  },
  "approvals": {"enabled": false},
  "notify_owner": true,
  "language": "en",
  "pilot": {"min_issues": 20}
}
```

| Key | Required | Values and default | Meaning |
|---|---|---|---|
| `version` | Yes | integer | Schema version; `adopt-check` prints the accepted ones |
| `mode` | No | `"propose"` (default), `"apply"` | `propose`: triage writes only its summary, native suggestions where approvals are on, holds, the initial Backlog and the undoing of unauthorized scheduling. `apply`: it writes its changes. `take`, `claim`, `release`, `request-review`, `complete`, `provision`, `migrate` and step creation after scheduling write in both |
| `automatic_writer` | No | `"none"` (default), `"actions"` | The single automatic writer. `github-actions[bot]` is trusted only under `actions` |
| `schedule` | No | `"manual"` (default), `"auto"` | `auto`: triage schedules trusted, unheld, triaged issues itself. Never an outsider's, never one an agent created, never one with a proposed split (you schedule those), and a verification is still accepted by an approver |
| `machine_identities` | Yes | bot logins | Resolved to numeric IDs. **Widens trust: owner review** |
| `approvers` | No | logins, or `{"schedule": [...], "approve_untrusted": [...], "accept_design": [...], "accept_verification": [...]}` | A plain list gives each login all four capabilities; the object gives each one separately. Resolved to numeric IDs. The owner always holds all four; a machine identity is refused in v1. Nobody but you accepts a step they claimed or produced evidence for. **Owner review** |
| `types` | Yes | type → `defect`, `change`, `work`, `unmanaged` | An enabled type left out sends its issues to you (`waiting:pa`, "unmapped type"); `adopt-check` warns |
| `priority` | Yes | `{"field": NAME, "levels": {LEVEL: OPTION}}` | Maps Urgent, High, Medium, Low to the field's options. An option outside the map is left alone and reported |
| `areas` | No | list | `label` with `paths` (path prefixes found in the issue, its PRs and forms) and `description`; or `label_pattern` with `{name}` for each directory matching `from_directories` |
| `legacy_labels` | No | label → `type`, `priority` or `area`, or `retire: true`; with `remove` (default true) | Converted on every run and by `migrate`. `remove: false` keeps the label for your own automation. `retire` archives it |
| `readiness` | No | `design_required` (`types`, `areas`), `require_form_fields` (type → headings), `require_priority` (bool) | Stricter guards only |
| `approvals` | No | `{"enabled": bool}`, default false | Native suggestions. Written by `provision` through a PR after it checks that GitHub holds them |
| `notify_owner` | No | bool, default true | One mention comment when something newly becomes your move |
| `language` | No | `"en"` (default), `"fr"` | Language of the summary's fixed phrases |
| `pilot` | No | `{"min_issues": 1–20}`, default 20 | A smaller pilot gate for small repositories (5.2) |

Cover the file with CODEOWNERS where the repository has them.

### 4.2 Limits: six repository variables

Set them under Settings › Secrets and variables › Actions › Variables, at
**repository** level, or with the owner token through
`/dev-run-with-owner-token`. They change without a PR. Actions reads
them. Local runs use the defaults, with two exceptions: a local triage
makes no model call when `TRIAGE_MODEL_RUNS_PER_DAY` is 0, and `complete` reads
`TRIAGE_MAX_VERIFY_FAILURES` where the bot can read variables.

| Variable | What it limits | Default | Bounds |
|---|---|---|---|
| `TRIAGE_MODEL_RUNS_PER_DAY` | Triage's own AI runs (never implementation work) | 20 | 0–200 |
| `TRIAGE_SWEEP_DISPATCHES_PER_DAY` | Runs the daily sweep starts | 20 | 0–200 |
| `TRIAGE_MODEL_CLASSIFY` | AI family for simple classification | `haiku` | `haiku`, `sonnet` |
| `TRIAGE_MODEL_JUDGE` | AI family for duplicates, splits and conflicts | `sonnet` | `haiku`, `sonnet` |
| `TRIAGE_STALE_PA_DAYS` | When an unanswered "your move" is flagged | 14 | 1–365 |
| `TRIAGE_MAX_VERIFY_FAILURES` | Failed results of one verification before it comes to you instead of creating more Fix steps | 2 | 1–5 |

- A value out of bounds is clamped to the nearest bound; an unset one uses
  the default. `adopt-check` prints the effective value of each.
- Collaborators can write variables, so the bounds are the protection.
- Models are family names, never versions: each run uses the family's
  current model.
- A value that is not a whole number, or a model variable that is not `haiku` or `sonnet`
  (`opus`, `fable` and versioned IDs such as `claude-sonnet-5-5` included), is refused and the
  default applies. `adopt-check` says which.
- Everything else (reads and searches per run, AI turns, timeout, output
  size, the AI input size, the reporter and claim stale timers) is a core
  constant, tuned after the pilot.

## 5. Recipes

### 5.1 Set up the owner (once per account or organization)

The bots have no account permission. Each step runs with the owner token
through `/dev-run-with-owner-token`, one prompt per action; where no API
exists, do it in Settings › Planning.

1. **Issue types:** enable the types the repositories map (PA: Bug,
   Incident, Feature, Task).
2. **Priority:** keep GitHub's default Priority field. Put the rubric in its
   option descriptions:

   | Option | Description |
   |---|---|
   | Urgent | Interrupt current work: immediate material harm, or an essential function unavailable without a workable alternative |
   | High | Ahead of ordinary work: substantial impact, a material blocker, or a deadline with a concrete consequence |
   | Medium | The normal course of work: value established |
   | Low | When capacity permits: limited impact, flexible timing, or a good workaround |

3. **Visibility:** Public, when any triaged repository is public.
4. **Status descriptions:** Backlog "Not scheduled. The owner decides.";
   Todo "Scheduled."; In review "Waiting for a review or a decision."
5. **Default forms** (optional, 5.6): a public `.github` repository.
6. **Saved views** on GitHub's issues dashboard, one per line:
   - **Your move:** `is:issue is:open user:<owner> label:waiting:pa`
   - **To schedule:** `is:issue is:open user:<owner> status:Backlog -label:waiting:reporter -label:waiting:pa`
   - **In review:** `is:issue is:open user:<owner> status:"In review"`


   They span all your repositories and are private to you. These qualifiers
   work on the web, not in the REST API.

   **Optional private "Your queue" Project.** A user Project can show the same
   issues grouped by repository. Limits: the bots cannot read or write it,
   and on the Free plan a Project has one auto-add workflow, which watches one
   repository. Add the issues from the other repositories yourself, or use
   the saved views instead. No command, because the bots cannot write user
   Projects.

### 5.2 Adopt triage in a repository

1. **Sync the core** with `/dev-harness-sync`.
2. **Add the configuration** from `templates/issue-triage.json` through a
   reviewed PR. No command, because it is an ordinary reviewed edit.
3. **Check:** `/dev-issue-triage adopt-check`. Fix what it reports; it ends
   with the next step.
4. **Provision:** approve `/dev-issue-triage provision`. It creates
   `waiting:pa` and `waiting:reporter` with their descriptions, archives the
   `retire` labels, and prepares the owner-token steps (variables, workflow,
   forms).
5. **Migrate:** approve each batch of `/dev-issue-triage migrate`.
   - Legacy type and priority labels become the type and the field. When the
     field and the label disagree, both are kept and listed for you; the field
     is never overwritten.
   - Old issues get a rule-based classification and wait in Backlog with
     "scope pending". Their scope is written only when you schedule or take
     one.
6. **Forms and workflow:** 5.6 and 5.8. Disable other automation that writes
   the migrated labels, or keep those labels with `remove: false`.
7. **Pilot** in `mode: "propose"` until:
   - at least `pilot.min_issues` new or reopened issues (default 20) or 4
     weeks;
   - no wrong closure and no overwritten human value;
   - for the default gate, at least 90 % agreement with your values and your
     accepted or dismissed suggestions, and an acceptable cost
     (`queue --json --cost`);
   - for a smaller gate, your explicit "go" after 4 weeks.

   Then set `mode: "apply"` in a reviewed PR. No command, because it is an
   ordinary reviewed edit.

**Rollback:** set `mode: "propose"`, or remove the file. Every past write is
recorded in the summaries.

### 5.3 Day to day

- **Morning:** the three saved views, or the notifications.
- **Schedule:** move a "YOUR MOVE: schedule it" issue to Todo.
- **Answer a "YOUR MOVE":** do what the headline asks, which resolves it;
  or remove the `waiting:pa` label to say "seen, leave it". A comment
  alone does not count as an answer.
- **Fix it now:** tell a session "fix issue #n now". It runs
  `/dev-issue-triage take <n>` and you confirm once. In one run it:
  - triages the issue, asking you in the chat instead of adding holds;
  - records your directive and schedules it;
  - creates the steps if needed and claims the first one;
  - prints a short brief.

  If something blocks it (another claim, an open blocker), it asks you what
  to do.
- **Stuck?** Read the headline: it names who is expected and since when. If
  it is missing or unclear, run `preview <n>`.
- **Unschedule:** move the issue back to Backlog.

### 5.4 Add an area

Add it to `areas`, then run `provision`. The writer never adds a label that
does not exist.

### 5.5 Add an issue type

Map it in `types` (a category or `unmanaged`), enable it on the owner (5.1),
and optionally add a form (5.6). A repository cannot add a category.

### 5.6 Issue forms and the creation contract

The core's starter forms are in `templates/issue-forms/`: `bug.yml`,
`incident.yml`, `feature.yml`, `task.yml` and `config.yml`.

- **Owner-wide:** a public repository named `.github` owned by the account,
  holding `.github/ISSUE_TEMPLATE/`. Every repository of the owner without
  its own template folder uses them (PA: pa-agent-kit and network-config).
- **Per repository:** copy them to `.github/ISSUE_TEMPLATE/` through a
  reviewed PR (PA: ha-config).

Rules:

- A form sets the native type. It cannot set the Priority field, so a
  priority question is only the reporter's opinion.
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

- **Incidents:** severity is the Priority field. Triage proposes a last
  **Postmortem** step (timeline, root cause, follow-up issues); remove it
  from the split before scheduling if it is not worth it.
- **Agents that create issues** write `## Scope`, `## Acceptance criteria`
  and `## Deliverable`, set the type, the priority when known, and the
  relationship links. A conforming issue needs no AI.
- `config.yml` sets `blank_issues_enabled: false`. Free-text issues are
  still triaged.

### 5.7 Make readiness stricter

Use `readiness`. An unmet condition keeps the issue in triage, or puts a
hold, with the reason in the headline. Nothing can loosen a core guard.

### 5.8 Install the workflow

1. Copy `templates/issue-triage.yml` to `.github/workflows/` with the owner
   token (`/dev-run-with-owner-token`): bots cannot push workflow files.
2. In the same change, set `automatic_writer: "actions"` and disable any
   other issue-triage workflow.
3. Add the `CLAUDE_CODE_OAUTH_TOKEN` repository secret. Only the AI job
   reads it.

## 6. Cost

Triage spends AI only on judgment: GitHub's native behaviour first, rule-based
code second (duplicate scoring, areas from paths, form and contract sections,
legacy labels, headlines), and AI last, in one small isolated call per issue:
`haiku` to classify, `sonnet` to judge.

No AI runs when nothing is left to decide, when the input is unchanged, for
an unapproved outsider's issue, past the daily cap, or for an unscheduled
migrated issue. Local sessions hand the AI step to a small helper agent
pinned by family name, with only the tools it needs; the session sees only
result lines.

To keep costs low: use the forms, follow the creation contract when agents
create issues, configure `areas.paths`, and keep `TRIAGE_MODEL_RUNS_PER_DAY`
modest on public repositories. `queue --json --cost` shows the AI runs, the
tokens, the share of issues needing no AI, and agreement per model.

## 7. Your own automation

- **Read the state; don't recompute it:** `/dev-issue-triage queue --json`,
  or the JSON in a summary written by a machine identity. Ignore marked
  comments from anyone else.
- **Never write what triage manages** (status, hold labels, priority, type,
  managed areas, summaries, triage's links), except through the writer.
  Everything else is yours.
- **Issue text is untrusted:** data only, never in a shell command.

`queue --json` prints one object per issue, the same fields as the summary's
JSON:

```json
{"schema": 1, "number": 42, "state": "ready-to-schedule", "reason": null, "next_actor": "owner",
 "headline": "YOUR MOVE: schedule it, or close it", "deliverable": "implementation",
 "type": "Bug", "priority": "High", "areas": ["area: core"], "revision": "sha256:…",
 "input_hash": "sha256:…", "scheduled_by": null, "claim": null, "holds": [], "blockers": [],
 "parent": null, "steps": [], "proposals": 1,
 "readiness": null, "risk": null, "last_result": null, "verify_failures": 0, "criteria": [],
 "cost": {"model_runs": 1, "input_tokens": 2100, "output_tokens": 300, "cache_read_tokens": 0},
 "since": "2026-12-07", "last_run": "2026-12-07T12:00:00Z"}
```

Within one `schema` version, fields are only added.

`next_actor`, `readiness` and `risk` connect triage with PR review (#218);
`last_result`, `verify_failures` and `criteria` with testing (#222). See ADR
D17. `risk` stays null in v1.

## 8. Staying compatible

| Stays compatible | Refused |
|---|---|
| More areas, types and approvers; `unmanaged` types | An unknown configuration key |
| Stricter `readiness` | A state, status, hold, deliverable or category not in the core |
| Your own form wording, owner-wide or per repository | Writing a managed construct outside the writer |
| Your own labels, fields and workflows | A second automatic writer |
| Other option names mapped to the four levels | A loosened guard |
| Variables within their bounds | A model outside `haiku` and `sonnet` |

A repository that needs another state or transition proposes it in a
[workshop issue](https://github.com/folotp/pa-agent-kit/issues). No command,
because filing a workshop issue is an ordinary GitHub action.

To upgrade, sync the core, then run `adopt-check`. A schema change adds a
migration note below. A sync that drops your `version` fails `./dev check` in
the sync PR.

## 9. Migration notes

- **Version 1:** first release.

## 10. Glossary

| Term | Meaning |
|---|---|
| Owner | The account or organization owning the repository; in labels, `pa` |
| Approver | The owner, or a login in `approvers` |
| Schedule | Moving an issue to Todo: it enters the implementation queue |
| Step | A sub-issue of a parent, with one deliverable |
| Deliverable | What an issue produces: `design`, `implementation`, `operation` (a deployment or tag push you perform), `verification` |
| Hold | `waiting:pa` or `waiting:reporter`: a person must act |
| Summary | The triage comment; its first lines are the headline |
| Revision | A hash of the title and body, ignoring whitespace, checkbox ticks and HTML comments |
| Claim | A marked comment by which an implementer takes an issue |
| Writer | `issue-triage apply`, the only automated writer of what triage manages |
| Reconcile | The rule-based pass that derives the state and fixes what needs no judgment |
| Sweep | The daily run that catches what events missed |
| Trusted | The owner, members and collaborators with write access, and machine identities. Everyone else is an outsider |
| Core, workshop | The harness core synced into repositories, and pa-agent-kit, which builds it |

## 11. Where things are

- Decisions: [`harness/docs/adr/0001-issue-triage-and-state-machine.md`](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/adr/0001-issue-triage-and-state-machine.md) (workshop).
- Command, skill and planner subagents: `issue-triage`, `/dev-issue-triage`
  (at implementation).
- Templates: `templates/issue-triage.json`, `templates/issue-triage.yml`,
  `templates/issue-forms/` (at implementation).
