# 0001 — Issue triage as a harness core policy built on native GitHub issue features

- **Status:** Accepted; decisions 7 and 8 amended by
  [0002](0002-triage-proposals-as-native-issue-approvals.md) (proposals as
  native issue approvals); decisions 4 and 5 amended by
  [0003](0003-triage-issue-forms-linked-prs-and-event-triggers.md) (Actions
  triggers, linked branches)
- **Date:** 2026-12-04
- **Deciders:** PA (repository owner)
- **Consulted:** Codex, author of the first design; Claude, independent reviewer and author of the revised designs

## Context and problem statement

PA wants one issue-triage capability for every repository that uses the
harness core ([#166](https://github.com/folotp/pa-agent-kit/issues/166)). It
must be usable from Claude Code, Codex and Antigravity, and optionally from a
GitHub Action on `issues.opened` and `issues.reopened`. It has to:

- validate or assign the native issue type, priority and areas;
- close exact duplicates;
- record parent, sub-issue and dependency relationships;
- keep a state machine that separates what waits for PA from what an agent
  can implement.

The repositories share one convention, and each can extend it.

Three facts shaped the decision:

- **The core contract excluded it.** `docs/harness-core.md` ("Core or
  workshop") said that issue workflows stay with their repositories.
- **GitHub now has native features for most of the need.** Issue types,
  sub-issues, "blocked by" dependencies, duplicate closure with
  `duplicate_issue_id`, pinned comments, and issue statuses. Statuses have been
  in public preview since November 2026: Backlog, Todo, In progress and In
  review for open issues; Done, Not planned and Duplicate for closed ones.
  They already appear on this repository's issues.
- **Labels carried the earlier conventions.** These were type aliases (`bug`,
  `enhancement`), `priority:low|medium|high`, `area: …`, and ad hoc labels.
  90 of this repository's 92 issues had no native type.

Two designs were posted on #166 and reviewed (20 findings: six P1, fourteen P2
or P3). PA then answered the open questions. The full target design is
[v3 on #166](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7420323289).
This ADR records the decisions in it that set policy or architecture.

## Decision drivers

- **Native first.** PA's rule is to prefer native GitHub functionality unless
  there is a good reason not to.
- **One shared vocabulary.** The same states, priorities and types in every
  repository, so that queues mean the same thing everywhere.
- **A clear next actor.** What waits for PA, for the reporter, for a reviewer
  or for any implementer must be distinguishable.
- **Human decisions survive.** Automation never overwrites a human-set value.
- **Public repositories.** Issue text is untrusted input. It must not widen the
  writer's authority or become an implementer's instructions, and it must not
  trigger unbounded paid model runs.
- **GitHub's limits.**
  - Issues have no conditional (compare-and-swap) write.
  - Relationship and duplicate writes take global issue IDs.
  - Writes without push access are silently dropped.
  - Bots cannot push workflow files.
  - Anonymous REST reads are limited to 60 an hour.
- **Harness limits.**
  - Core scripts run on the system Python 3.9 standard library, which has no
    TOML parser.
  - `harness.toml` accepts only a fixed subset.
  - Codex needs one approval for each wrapped command.

## Considered options

The decisive choice was how to represent an issue's state.

1. **Custom labels.** Eight `state:` labels, one per state, managed by triage
   (the first design).
2. **Labels mirrored to native statuses.** The `state:` labels stay
   authoritative and the native status is updated to match where available
   (the second design).
3. **Native status, native dependencies and two hold labels.** The native
   status is the phase, a native "blocked by" link marks blocking, and two
   labels, `waiting:pa` and `waiting:reporter`, mark the holds that GitHub
   cannot express (the third design).
4. **Native only.** Holds live only in the triage summary comment.

## Decision outcome

**Chosen option: 3.** It uses a native construct wherever one exists. The two
remaining labels cover the only distinctions the four open statuses cannot
make, and they keep PA's queue searchable.

The eight states of the first design remain the vocabulary of queues and
transitions, derived from native data:

| State | Derived from |
|---|---|
| `needs-triage` | Open, no hold, not triaged for the current revision, or reopened since the last triage |
| `waiting-reporter` | `waiting:reporter`, status Backlog |
| `waiting-pa` | `waiting:pa`, any status (the status is the phase to return to) |
| `design-review` | Status In review, deliverable `design` |
| `ready-for-implementation` | Status Todo, no hold, no open "blocked by" issue |
| `in-progress` | Status In progress with an active claim |
| `blocked` | An open "blocked by" issue, any status (the phase to return to) |
| `implementation-review` | Status In review, deliverable `implementation`, PR linked |

Decisions recorded with it:

1. **Placement.** The policy, the skill `/dev-issue-triage`, a fixed command
   and the workflow starter are core, shipped through `harness/core.files`.
   Each repository owns a versioned JSON configuration
   (`.github/issue-triage.json`), its areas and its installed workflow. The
   "Core or workshop" table of `docs/harness-core.md` changes accordingly in
   the implementation PR, and `docs/protected-main.md` points to the
   configuration for the area list.
2. **Types and priorities.** Native issue types (Bug, Feature, Task). Legacy
   type labels are migrated to them, then removed. Priority stays a label
   scale, `priority:P0` to `priority:P3`, with a shared rubric. Native issue
   fields belong to organizations, and PA's repositories are user-owned.
   Legacy priority labels are renamed in place. The labels `skill` and
   `memory-audit` are retired.
3. **Duplicates and relationships.** Auto-close only an exact duplicate of one
   older, open issue in the same repository, using native duplicate closure.
   Every weaker match becomes a suggestion. Plans name issues by number; the
   writer resolves IDs itself and refuses IDs from a plan. A human reopen of a
   bot's duplicate closure suppresses any further closure of that pair.
4. **Planner and writer.** A model (the local agent, or a hosted model in
   Actions) only proposes a plan. One fixed writer command validates it
   against live state, applies it and verifies every write. Locally it runs as
   one wrapped command, which Codex approves once. In Actions, a read-only plan
   job and a separate apply job use `GITHUB_TOKEN`, with per-issue concurrency
   and no cancellation in progress.
5. **Claims.** Agents claim with a write-once record comment. The lowest
   unreleased comment ID wins. Assignment is extra and is used only where the
   identity can be assigned.
6. **Trust.** Model triage runs only for trusted authors: owner, member,
   collaborator or a configured machine identity. An untrusted author's issue
   waits for PA (`waiting:pa`) and never becomes ready without PA's approval.
   Implementers work from the bot summary's scope, pinned to a revision hash.
7. **Human edits.** The last actor of each managed field comes from the issue
   timeline. A human-set value is proposed for change, never changed.
8. **Rollout.**
   - Installing the core changes nothing. A read-only adoption check comes
     first.
   - Provisioning and migration are explicit operations that PA approves.
   - The pilot runs in preview mode until 20 issues or 4 weeks pass with no
     wrong closure, no overwritten human value and at least 90 % agreement.
   - Each repository has one automatic writer at a time.
   - Queues are per repository in v1.

### Positive consequences

- Status, blocking and duplicate closure show natively in GitHub's interface,
  project boards and other GitHub-aware tools. They are not hidden in labels.
- Only two managed state labels exist. The hold does not overwrite the phase,
  so no separate return-phase field is needed.
- A reopen resets the status to Backlog, which lines up with re-triage.
- The writer's checks bound the harm untrusted text can do, and the trust
  tiers keep it from reaching implementers.

### Negative consequences and accepted trade-offs

- **Native statuses are a public preview** and "subject to change". The status
  calls sit behind one adapter. A repository where they are unavailable stays
  in preview mode.
- **State is derived, not stored.** Queues read and combine several fields,
  and an inconsistent combination left by a human edit is reported for
  re-triage instead of being prevented.
- **Local runs are not isolated like Actions runs.** A local agent can still
  write to issues directly with its bot token. v1 documents this risk and adds
  no guard rule.
- **Claims and the summary rely on comment ordering and re-reads**, because
  there is no conditional write. Some GitHub behaviours must be verified in a
  disposable repository before the implementation relies on them.
- **External prerequisites need a tracking issue** for blocking to stay
  native.

## Pros and cons of the options

### Option 1: custom labels

- Pro: one field per issue; works without the status preview; one label
  search spans repositories.
- Con: duplicates and contradicts the native status that GitHub already shows,
  and reopening resets the status behind the labels' back.
- Con: goes against PA's native-first rule.

### Option 2: labels mirrored to native statuses

- Pro: native status stays truthful for viewers; labels stay complete.
- Con: two sources of truth, and the projection rules and conflicts are extra
  machinery.
- Con: still label-first, against PA's rule.

### Option 3: native status, native dependencies and two hold labels

- Pro: native wherever GitHub can express the state; minimal labels; PA's
  queue stays searchable.
- Con: depends on a preview API; states must be derived.

### Option 4: native only

- Pro: no managed labels at all.
- Con: "waiting for PA" and "waiting for the reporter" are visible only by
  reading every summary comment. Queues get slower and cannot be searched on
  GitHub.

## Links

- Issue [#166](https://github.com/folotp/pa-agent-kit/issues/166):
  [first design](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7419229757),
  [review](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7419650358),
  [second design](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7419690080),
  [target design v3 with PA's decisions](https://github.com/folotp/pa-agent-kit/issues/166#issuecomment-7420323289)
- GitHub Docs: [About issue statuses](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses),
  [Planning statuses](https://docs.github.com/en/rest/repos/planning-statuses),
  [Issues](https://docs.github.com/en/rest/issues/issues),
  [Sub-issues](https://docs.github.com/en/rest/issues/sub-issues),
  [Issue dependencies](https://docs.github.com/en/rest/issues/issue-dependencies),
  [Assignees](https://docs.github.com/en/rest/issues/assignees)
- Harness core contract: [docs/harness-core.md](../../../docs/harness-core.md);
  component labels: [docs/protected-main.md](../../../docs/protected-main.md#component-labels)
