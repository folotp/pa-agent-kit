# Architecture decision records

This directory is the root log: the architecture decision records (ADRs) about
this repository only, such as workshop CI, labels and the catalog process.
Each independently released component keeps its own log (see
[Logs](#logs)). An ADR records a significant decision and the
reasoning behind it, so that a later contributor, human or agent, can see why
the choice was made and not only what it was. The design history of individual
sessions stays in `docs/harness-core.md`; an ADR is for a decision that sets
policy or architecture for more than one change.

The format follows ha-config's ADRs, which use
[MADR](https://adr.github.io/madr/), so that PA's repositories read alike.

## Logs

This repository builds several products, so ADRs live in one log per
independently released component, plus this root log.

| Scope | Log | Copied to |
|---|---|---|
| This repository (workshop CI, labels, catalog process) | [`docs/adr/`](.) | nowhere |
| Harness core, including issue triage | [`harness/docs/adr/`](../../harness/docs/adr/README.md) | stays here; not listed in `harness/core.files` |
| One plugin | `plugins/<name>/docs/adr/`, created when its first ADR is written | the plugin cache, where it is never loaded into a session |

No plugin has a log yet. This README indexes every log, so a reader who starts
here finds all of them.

### Rules

1. Each log has its own number sequence. Cross-references use the path
   (`harness/docs/adr/0002-…`), never a bare "ADR-0002".
2. One template and one status workflow: [`0000-template.md`](0000-template.md)
   and this README stay authoritative; other logs link to them instead of
   copying them.
3. This README indexes every log.
4. A decision goes in the log of the component whose component label it would
   carry. A cross-component decision goes in the root log.
5. ADRs stay append-only, except a Proposed ADR and the owner's exception
   (see [Status workflow](#status-workflow)). Moving a file with `git mv` keeps
   its content and number; links to it are updated.

Docs inside `plugins/<name>/` ship in the plugin install but cost no session
tokens: Claude Code loads a plugin's skill, command and agent descriptions,
hooks and MCP servers, and reads skill bodies and referenced files on demand.
Co-locate a plugin's ADRs with the plugin, next to its nested `AGENTS.md`.

## Numbering and naming

Files are named `NNNN-kebab-case-title.md`, zero-padded to four digits. Numbers
are assigned in sequence within a log and never reused; a superseded ADR keeps
its number.

## Template

Start every ADR from [`0000-template.md`](0000-template.md).

## Status workflow

```text
Proposed → Accepted → Superseded
                    ↘ Deprecated
```

| Status | Meaning |
|---|---|
| Proposed | Under discussion; not adopted yet |
| Accepted | The decision is in effect, whether or not its implementation has shipped |
| Superseded | Replaced by a newer ADR, linked from the status line |
| Deprecated | No longer applies, with no direct successor |
| Retired | Merged into another record before its decisions shipped (owner's exception); the number is not reused |

## Append-only convention

An accepted ADR is not rewritten. A changed decision is a new ADR that
supersedes the old one, and the old one's status line links to it. When the new
ADR changes only some of the old one's decisions, it amends rather than
supersedes it: the new ADR names the amended decisions under **Amends**, and
the old one stays Accepted with a status line that names them and links to the
new ADR. Typos,
broken links and clarifications that do not change the decision may be fixed
in place.

A **Proposed** ADR is still under discussion, so it may be edited in place
until it is Accepted.

**Owner's exception.** The owner may merge Accepted records whose decisions
have not shipped into one Proposed record, edited in place until it ships. The
merged numbers are Retired: the index lists them, they are never reused, and
their text stays in git history, linked from the index. This was done once, on 2026-12-07, for the
issue-triage records of the harness log (#166).

## When to write one

Write an ADR before implementing a change that:

- sets a policy or contract shared by several repositories or clients (the
  harness core, its commands, its GitHub conventions);
- adopts or abandons a significant tool, protocol or GitHub feature;
- arbitrates between conflicting principles, or has trade-offs a later
  maintainer would otherwise have to rediscover.

Execution work for a decision already recorded goes in an issue, not a new ADR.

## Index

### Root log (`docs/adr/`)

| ADR | Title | Status |
|---|---|---|
| [0001](0001-protect-main-with-a-ruleset.md) | Protect main with a repository ruleset and no bypass | Accepted; amended by 0002 |
| [0002](0002-admin-pull-request-bypass-on-main.md) | Let the repository admin bypass main's ruleset in pull requests only | Accepted |
| [0003](0003-same-behavior-in-every-client-and-session-kind.md) | Same behavior in every client and session kind | Accepted; amended by 0004, 0005, 0006, 0007, 0008, 0009, 0010 and harness 0001 |
| [0004](0004-independent-review-with-codex-subagents.md) | Independent Normal-tier review with Codex subagents | Accepted |
| [0005](0005-github-access-exceptions.md) | GitHub access: gaps closed and exceptions left | Accepted; amended by 0006 |
| [0006](0006-antigravity-permission-rules-exception.md) | Antigravity has no committed permission rules: approved exception | Accepted |
| [0007](0007-release-skills-proven-on-first-real-release.md) | The release skills and the `stable` move are proven on the first real release: approved exception | Accepted |
| [0008](0008-pa-closes-other-authors-items-in-claude-cloud.md) | GitHub closures and Actions log text in cloud sessions | Accepted; amended by 0010 |
| [0009](0009-antigravity-reader-exception.md) | The fixed reader has no login in sandboxed Antigravity: approved exception | Accepted |
| [0010](0010-pas-yes-in-chat-closes-an-issue.md) | PA's yes in chat closes an issue where no prompt can reach PA | Accepted |

### Harness core log (`harness/docs/adr/`)

| ADR | Title | Status |
|---|---|---|
| [0001](../../harness/docs/adr/0001-issue-triage-and-state-machine.md) | Issue triage and the issue state machine in the harness core | Accepted (replaces the former 0001–0003); amended by 0009, 0011 and 0012 |
| 0002, 0003 | Retired: merged into 0001 on 2026-12-07, before implementation. Last accepted text: [former 0001](https://github.com/folotp/pa-agent-kit/blob/cd2393b26856771c01c590910efca9bbc1175805/harness/docs/adr/0001-issue-triage-on-native-github.md), [0002](https://github.com/folotp/pa-agent-kit/blob/cd2393b26856771c01c590910efca9bbc1175805/harness/docs/adr/0002-triage-proposals-as-native-issue-approvals.md), [0003](https://github.com/folotp/pa-agent-kit/blob/cd2393b26856771c01c590910efca9bbc1175805/harness/docs/adr/0003-triage-issue-forms-linked-prs-and-event-triggers.md) | Retired |
| [0004](../../harness/docs/adr/0004-branch-and-worktree-cleanup-without-pas-terminal.md) | Branch and worktree cleanup without PA's terminal | Accepted; amended by 0005 |
| [0005](../../harness/docs/adr/0005-chat-approval-before-an-unsandboxed-handoff.md) | PA's chat approval before an unsandboxed handoff | Accepted |
| [0006](../../harness/docs/adr/0006-cross-repository-issue-work-and-reads.md) | Cross-repository reads and issue work across PA's repositories | Proposed |
| [0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md) | GitHub access, identities and approvals in every client and session kind | Accepted |
| [0008](../../harness/docs/adr/0008-guard-plugin-where-repository-hooks-do-not-load.md) | A plugin runs the guard where Claude Code does not load the repository's hooks | Accepted |
| [0009](../../harness/docs/adr/0009-triage-started-on-request.md) | Triage started on request has its own daily limit | Accepted; amended by 0010 |
| [0010](../../harness/docs/adr/0010-triage-requested-by-criterion.md) | PA can name the issues to triage by a criterion | Accepted |
| [0011](../../harness/docs/adr/0011-the-judge-sees-earlier-comments.md) | The judge sees every trusted comment, also those before the last summary | Accepted |
| [0012](../../harness/docs/adr/0012-room-for-the-judge-to-finish-its-answer.md) | The judge gets room to finish its answer | Accepted |

### Plugin logs (`plugins/<name>/docs/adr/`)

None yet.
