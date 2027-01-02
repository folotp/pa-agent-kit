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
| [0001](0001-issue-triage-and-state-machine.md) | Issue triage and the issue state machine in the harness core | Accepted (replaces the former 0001–0003); amended by 0009, 0011 and 0012 |
| 0002, 0003 | Retired: merged into 0001 on 2026-12-07, before implementation. Last accepted text: [former 0001](https://github.com/folotp/pa-agent-kit/blob/cd2393b26856771c01c590910efca9bbc1175805/harness/docs/adr/0001-issue-triage-on-native-github.md), [0002](https://github.com/folotp/pa-agent-kit/blob/cd2393b26856771c01c590910efca9bbc1175805/harness/docs/adr/0002-triage-proposals-as-native-issue-approvals.md), [0003](https://github.com/folotp/pa-agent-kit/blob/cd2393b26856771c01c590910efca9bbc1175805/harness/docs/adr/0003-triage-issue-forms-linked-prs-and-event-triggers.md) | Retired |
| [0004](0004-branch-and-worktree-cleanup-without-pas-terminal.md) | Branch and worktree cleanup without PA's terminal | Accepted; amended by 0005 |
| [0005](0005-chat-approval-before-an-unsandboxed-handoff.md) | PA's chat approval before an unsandboxed handoff | Accepted |
| [0006](0006-cross-repository-issue-work-and-reads.md) | Cross-repository reads and issue work across PA's repositories | Proposed |
| [0007](0007-github-access-identities-and-approvals.md) | GitHub access, identities and approvals in every client and session kind | Accepted |
| [0008](0008-guard-plugin-where-repository-hooks-do-not-load.md) | A plugin runs the guard where Claude Code does not load the repository's hooks | Accepted |
| [0009](0009-triage-started-on-request.md) | Triage started on request has its own daily limit | Accepted; amended by 0010 |
| [0010](0010-triage-requested-by-criterion.md) | PA can name the issues to triage by a criterion | Accepted |
| [0011](0011-the-judge-sees-earlier-comments.md) | The judge sees every trusted comment, also those before the last summary | Accepted |
| [0012](0012-room-for-the-judge-to-finish-its-answer.md) | The judge gets room to finish its answer | Accepted |
