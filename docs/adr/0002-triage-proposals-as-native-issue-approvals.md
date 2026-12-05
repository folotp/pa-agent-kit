# 0002 — Triage proposals as native issue approvals, and no gh-aw planner

- **Status:** Accepted
- **Date:** 2026-12-05
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of spike #177 and of this record
- **Amends:** [0001](0001-issue-triage-on-native-github.md), decisions 7 (human
  edits) and 8 (rollout: preview mode). Decision 4 (planner and writer) is
  confirmed, with the Actions planner narrowed.

## Context and problem statement

[ADR 0001](0001-issue-triage-on-native-github.md) records issue triage as a
harness core policy. Wherever triage would change something it may not change
on its own, it **proposes** the change instead:

- a value a human set (decision 7);
- every change, while a repository is in preview mode (decision 8);
- a duplicate match weaker than an exact one (decision 3).

ADR 0001 left the form of a proposal open. Design v3 on #166 puts proposals in
the triage summary comment, as text that PA reads and then applies by hand.

Spike [#177](https://github.com/folotp/pa-agent-kit/issues/177) tested two
GitHub features against that design, in the disposable repository
`folotp/test-repo` on 2026-12-05
([report](https://github.com/folotp/pa-agent-kit/issues/177#issuecomment-7442464720)):

- **Native issue approvals.** A write can carry `rationale`, `confidence` and
  `suggest`. The repository's automation level then either applies the change
  or holds it as a pending suggestion, which a person accepts or declines in
  the issue's approvals panel.
  - This worked through `updateIssue` with an App token, on a private
    user-owned repository on the Free plan, with no Copilot plan.
  - Held kinds: type, labels, closure (including duplicate closure),
    assignees and fields.
  - Not holdable: status, sub-issues, "blocked by" and comments.
- **GitHub Agentic Workflows (gh-aw) v1.2.2**, as the Actions planner and
  writer through its safe outputs, or as a planner whose output a custom job
  hands to the fixed writer (the hybrid).

The spike left these questions open, and they bound this decision:

- Approvals on **public** repositories are unverified. GitHub's automation
  documentation excludes public repositories for Copilot-run automations.
  This repository, where the pilot runs, is public.
- Closing an issue appeared to discard its pending suggestions.
- GraphQL reads return a suggestion's `rationale` but not its `confidence`.
  The REST endpoint that lists a repository's issue suggestions is documented
  to return `confidence`; the spike did not test it.
- The automation-level setting is "rolling out gradually".
- Routing of suggestions written with `GITHUB_TOKEN` in Actions is unverified.

## Decision drivers

- **Native first** (PA's rule, ADR 0001). A proposal PA accepts with one click
  in GitHub's interface beats a comment PA turns into edits by hand.
- **Human decisions survive.** Accepting or declining a proposal is a human
  decision, and triage must respect it afterwards.
- **One authoritative writer** (ADR 0001 decision 4). Nothing else writes to
  issues on triage's behalf.
- **Public repositories.** Untrusted issue text must not widen what is written.
- **Cost and plan.** PA's Claude plan, not a paid API account.
- **Harness compatibility and PA's operations.** The harness's symlinked
  skills, its actionlint gate, and a bot that cannot push workflow files.

## Considered options

1. **Comment-only proposals.** Keep design v3: proposals are text in the
   summary comment.
2. **Native approvals from the fixed writer.** The writer sends proposals for
   holdable kinds as native suggestions, with rationale and confidence, and
   keeps the other proposals in the summary.
3. **gh-aw planner and safe outputs.** gh-aw plans in Actions and its built-in
   safe-output jobs write, with `issue-intent: true`.
4. **Hybrid.** gh-aw plans, and a custom safe-output job runs the fixed writer
   on the plan.

## Decision outcome

**Chosen option: 2.** It uses the native approval mechanism without giving up
the single writer's checks. Options 3 and 4 are rejected (see their cons).

Decisions recorded with it:

1. **Proposals for holdable kinds are native suggestions.** When the writer
   proposes a change to the type, a managed label, the assignees or the
   closure of an issue, it sends the write with `rationale`, `confidence` and
   `suggest: true`, which holds the change for PA's approval. This applies to:
   - a human-set value (amends ADR 0001 decision 7, which said "proposed for
     change, never changed" without a form);
   - every holdable change in preview mode (amends decision 8);
   - an exact-duplicate closure in preview mode. Weaker duplicate matches stay
     suggestions in the summary text only (decision 3 unchanged), because an
     accepted closure bypasses the writer's pre-write check of the target.

   The writer sets `suggest` explicitly every time and never relies on the
   confidence level to hold a change.

   A native suggestion is used only when one supported suggestion action
   expresses the whole change: setting the type, adding a label, adding an
   assignee, or closing. GitHub's suggestion actions can add labels and
   assignees but cannot remove them. So a label or assignee change that needs a
   removal is proposed whole as summary text for PA to apply. Examples are
   replacing a priority, swapping an area, or replacing an assignee. It is not
   split into a suggested addition and a removal. That would either remove a
   value without approval or leave two conflicting values.
2. **The summary stays the durable record.** Status, sub-issue, "blocked by"
   and comment proposals have no suggestion kind and stay text in the summary.
   The summary also lists every native suggestion the writer sent, with its
   rationale and confidence. A suggestion can disappear when the issue closes,
   and GitHub's own record of it is not yet verified to survive that or to
   keep `confidence` (GraphQL omits it; REST is documented to return it).
3. **Direct writes carry their rationale too.** In apply mode, writes of
   holdable kinds include `rationale` and `confidence`. The repository's
   automation level, which PA sets in Settings › Planning, may still hold one.
   - The writer reads back each such write and reports one of three outcomes:
     applied, held (a successful proposal, reported as withheld), or failed.
   - The automation level is PA's native control over how much triage applies
     directly. It complements the configuration's `mode`; it does not replace
     it.
4. **Accepted and declined suggestions are human decisions.**
   - A value that PA accepted from a suggestion counts as human-set for
     decision 7 of ADR 0001: triage never changes it automatically afterwards.
   - A declined suggestion is not proposed again for the same issue revision.
   - Acceptance and decline are known only from a record of the suggestion's
     final state: the issue timeline, or the REST list of issue suggestions,
     whichever GitHub provides (see "Verify before relying on it").
   - A suggestion that is no longer pending and has no such record is
     **unknown**, not declined. Closing an issue can discard its suggestions,
     so a missing suggestion and an unchanged value prove nothing. An unknown
     suggestion may be proposed again, and the summary notes that the earlier
     one lapsed. Only a recorded decline triggers the no-retry rule.
5. **PA's queue includes pending suggestions.** `queue pa` lists the open
   issues that have pending suggestions, read through GraphQL
   `Issue.pendingSuggestions`, a new reader operation. The `has:suggestions`
   search qualifier is not used; the spike found it returns every issue.
6. **Approvals are enabled per repository, and only once verified.**
   - `adopt-check` reports whether the repository can hold suggestions.
     Provisioning records PA's confirmation in the configuration.
   - Until both have happened, the repository keeps comment-only proposals
     (option 1).
   - When the writer finds that a `suggest: true` write was applied instead of
     held, it:
     - does not restore the previous value: issues have no conditional write,
       so a human may have changed the field since, and a restore could
       overwrite that decision;
     - reports the write as failed and records the unintended change, with the
       previous value, in the summary;
     - adds `waiting:pa`, so that PA decides whether to keep or revert it;
     - refuses further suggestion writes in that repository until PA confirms
       again.
   - Public repositories, this one included, use comment-only proposals until
     a public disposable repository confirms the behaviour (see "Verify before
     relying on it").
7. **No gh-aw.** The Actions planner of ADR 0001 decision 4 stays a plain
   read-only plan job followed by the apply job that runs the fixed writer.
   - Its model credential is a later PA operation, as in design v3.
   - The paid API key found in the spike is a requirement of gh-aw, which
     does not accept `CLAUDE_CODE_OAUTH_TOKEN`. It is not a requirement of a
     plain plan job: this repository's Claude workflows already run on that
     token.
   - The local planner on PA's plan remains the primary path.

### Verify before relying on it

These follow ADR 0001's practice of checking GitHub behaviour in a disposable
repository first. Each has a fallback that this decision already accommodates.

| Check | Fallback |
|---|---|
| On a **public** user-owned repository: does Settings › Planning offer the automation level, and is a `suggest: true` write held, not applied? | Comment-only proposals in public repositories |
| On a repository where approvals are unavailable: is a `suggest: true` write held, refused or applied? | Report failure, hand the change to PA with `waiting:pa`, stop suggesting (decision 6) |
| Does the REST list of a repository's issue suggestions return `confidence`, and does it keep suggestions after the issue closes? | The summary's record of sent suggestions (decision 2) |
| Can the automation level, or the availability of approvals, be read through the API? | PA confirms it at provisioning; the configuration records it |
| Does a close suggestion carry the duplicate target and show it in the panel? | Exact-duplicate closures in preview mode stay summary text |
| Are accepting and declining recorded in the timeline or the REST list of issue suggestions, and with which actor? | Every lapsed suggestion is unknown: none is treated as declined, so the no-retry rule never applies (decision 4) |
| Can a suggestion remove a label or an assignee? | Removals and replacements stay summary text (decision 1) |
| Does closing an issue discard its pending suggestions? | None needed: the summary keeps the record (decision 2) |
| Is a suggestion written with `GITHUB_TOKEN` in Actions held like one written with an App token? | The Actions writer keeps comment-only proposals |

### Positive consequences

- PA accepts or declines a type, label, assignee or duplicate-closure proposal
  in GitHub's own panel, with the rationale beside it, instead of editing by
  hand.
- During the pilot, accepted and declined suggestions give a measurable record
  for the 90 % agreement criterion of ADR 0001 decision 8.
- The single writer keeps every check of ADR 0001: identifier resolution,
  transition table, trust tiers and read-back. A planner never writes.
- No paid API account, no gh-aw compile step, and no change to the harness's
  skill links or actionlint gate.

### Negative consequences and accepted trade-offs

- **Two places to look.** Holdable proposals are in the approvals panel and
  the others are in the summary. The summary lists both, so it stays complete.
- **An accepted suggestion bypasses the writer's pre-write check.** A
  suggestion PA accepts after the issue has changed applies a stale value.
  Triage treats the accepted value as PA's (decision 4) and does not revert
  it. This is why weaker duplicate matches are not sent as close suggestions.
- **The feature is new and partly undocumented.** The setting is rolling out
  gradually, some behaviour is observed rather than documented, and public
  repositories are unverified. Decision 6 keeps the design working without it.
- **More preview-mode writes.** In preview mode the writer now writes
  suggestions and the summary, where design v3 wrote nothing to the issue.
  Neither changes a field until PA accepts.

## Pros and cons of the options

### Option 1: comment-only proposals

- Pro: works on every repository and visibility; no preview feature.
- Con: PA applies every accepted proposal by hand, and agreement during the
  pilot is measured by reading comments.
- Con: ignores a native mechanism built for exactly this, against PA's rule.

### Option 2: native approvals from the fixed writer

- Pro: native proposals with rationale; one writer; no new tool or cost.
- Con: status, relationships and comments still need the summary; public
  repositories are unverified; the setting is still rolling out.

### Option 3: gh-aw planner and safe outputs

- Pro: hosted sandbox and firewall, SHA-pinned actions and containers, and
  intent support on some safe outputs.
- Con: **cost.** The Claude engine accepts only `ANTHROPIC_API_KEY`, so it
  cannot run on PA's plan.
- Con: **harness.** Activation fails on the symlinked `.agents/skills`, and
  the pinned actionlint rejects gh-aw lock syntax, which leaves the required
  check red.
- Con: **operations.** Every change is a recompile plus a PA push and merge,
  and issue events run workflows from `main` only.
- Con: **coverage.** No safe output for native status or "blocked by" on an
  existing issue, and none for the duplicate rules, human-edit attribution,
  trust tiers or read-back.
- Con: **safety.** In the live replay, an injected `duplicate_of` closed the
  triggering issue as a duplicate of the wrong issue. The `activation` and
  `conclusion` jobs hold `issues: write`, and `conclusion` filed issues on its
  own.

### Option 4: hybrid

- Pro: works technically; the fixed writer stays authoritative when the
  built-in outputs are off.
- Con: adds gh-aw's cost, harness incompatibilities and operations to what a
  plain plan job and apply job already provide.

### Reconsider gh-aw when

- the Claude engine accepts a subscription credential;
- the harness stops symlinking `.agents/skills`, or gh-aw can widen its
  checkout;
- actionlint understands gh-aw lock syntax;
- and a safe output can carry a plan to a custom job without the built-in
  writers.

## Links

- ADR [0001](0001-issue-triage-on-native-github.md), which this amends
- Issue [#166](https://github.com/folotp/pa-agent-kit/issues/166) and its
  [target design v3](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7420323289)
- Spike [#177](https://github.com/folotp/pa-agent-kit/issues/177) and its
  [report](https://github.com/folotp/pa-agent-kit/issues/177#issuecomment-7442464720)
- GitHub Docs: [Managing rationale, confidence, and approvals](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/use-copilot-agents/cloud-agent/manage-rationale-confidence-approvals),
  [About automations](https://docs.github.com/en/enterprise-cloud@latest/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/about-automations)
- gh-aw: [authentication](https://github.github.com/gh-aw/reference/auth/),
  [safe outputs](https://github.github.com/gh-aw/reference/safe-outputs/)
