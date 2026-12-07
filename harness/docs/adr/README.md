# Harness core decision records

This is the architecture decision log of the harness core, including issue
triage. It stays in the workshop: it is not listed in
[`harness/core.files`](../../core.files), so `./dev sync` never copies it to a
consumer repository.

The template, numbering, status workflow and append-only convention are those
of the root log. Follow [`docs/adr/README.md`](../../../docs/adr/README.md) and
start from [`docs/adr/0000-template.md`](../../../docs/adr/0000-template.md)
instead of copying them here. This log has its own number sequence; refer to its
records by path (`harness/docs/adr/0002-…`), never as a bare "ADR-0002".

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-issue-triage-on-native-github.md) | Issue triage as a harness core policy built on native GitHub issue features | Accepted; amended by 0002 and 0003 |
| [0002](0002-triage-proposals-as-native-issue-approvals.md) | Triage proposals as native issue approvals, and no gh-aw planner | Accepted |
| [0003](0003-triage-issue-forms-linked-prs-and-event-triggers.md) | Triage inputs from issue forms, linked pull requests and issue events | Accepted |
| [0004](0004-branch-and-worktree-cleanup-without-pas-terminal.md) | Branch and worktree cleanup without PA's terminal | Accepted; amended by 0005 |
| [0005](0005-chat-approval-before-an-unsandboxed-handoff.md) | PA's chat approval before an unsandboxed handoff | Accepted |
