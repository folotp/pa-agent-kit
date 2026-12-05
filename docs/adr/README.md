# Architecture decision records

This directory holds the architecture decision records (ADRs) of the workshop
and of the harness core it ships. An ADR records a significant decision and the
reasoning behind it, so that a later contributor, human or agent, can see why
the choice was made and not only what it was. The design history of individual
sessions stays in `docs/harness-core.md`; an ADR is for a decision that sets
policy or architecture for more than one change.

The format follows ha-config's ADRs, which use
[MADR](https://adr.github.io/madr/), so that PA's repositories read alike.

## Numbering and naming

Files are named `NNNN-kebab-case-title.md`, zero-padded to four digits. Numbers
are assigned in sequence and never reused; a superseded ADR keeps its number.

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

## Append-only convention

An accepted ADR is not rewritten. A changed decision is a new ADR that
supersedes the old one, and the old one's status line links to it. When the new
ADR changes only some of the old one's decisions, it amends rather than
supersedes it: the new ADR names the amended decisions under **Amends**, and
the old one stays Accepted with a status line that names them and links to the
new ADR. Typos,
broken links and clarifications that do not change the decision may be fixed
in place.

## When to write one

Write an ADR before implementing a change that:

- sets a policy or contract shared by several repositories or clients (the
  harness core, its commands, its GitHub conventions);
- adopts or abandons a significant tool, protocol or GitHub feature;
- arbitrates between conflicting principles, or has trade-offs a later
  maintainer would otherwise have to rediscover.

Execution work for a decision already recorded goes in an issue, not a new ADR.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-issue-triage-on-native-github.md) | Issue triage as a harness core policy built on native GitHub issue features | Accepted; amended by 0002 and 0003 |
| [0002](0002-triage-proposals-as-native-issue-approvals.md) | Triage proposals as native issue approvals, and no gh-aw planner | Accepted |
| [0003](0003-triage-issue-forms-linked-prs-and-event-triggers.md) | Triage inputs from issue forms, linked pull requests and issue events | Accepted |
