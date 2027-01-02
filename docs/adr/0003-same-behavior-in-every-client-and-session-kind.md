# 0003 — Same behavior in every client and session kind

- **Status:** Accepted; Normal-tier Codex review binding amended by [0004](0004-independent-review-with-codex-subagents.md);
  exceptions and tracked differences of GitHub access, and the cloud session kinds, amended by
  [0005](0005-github-access-exceptions.md) (rows X1, X2 and X3 removed, X16 to X20 added); row X18 approved by
  [0006](0006-antigravity-permission-rules-exception.md); row X22 added by
  [0007](0007-release-skills-proven-on-first-real-release.md); rows X23 and X24 added by
  [0008](0008-pa-closes-other-authors-items-in-claude-cloud.md); row X25 added by
  [0009](0009-antigravity-reader-exception.md); row X26 added by
  [harness 0001](../../harness/docs/adr/0001-issue-triage-and-state-machine.md); row X23 narrowed by
  [0010](0010-pas-yes-in-chat-closes-an-issue.md)
- **Date:** 2026-12-11
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record

## Context and problem statement

PA works in three agent clients (Claude Code, Codex, Antigravity) and in two
session kinds: a local session on PA's Mac, and a cloud session that runs in a
Linux container with no access to the Mac. The harness core, the plugins and
the repositories that use the core were built for the three clients, but that
requirement was never written down as a rule. Cloud sessions were never in
scope: the core learned about them one gap at a time (no mise, no LSP tool, no
Keychain), and several features silently work only on the Mac.

Instructions kept outside the repositories (`~/.claude/CLAUDE.md`) reach local
Claude Code sessions only. A rule meant for every session has to live in the
repositories.

## Decision drivers

- PA should be able to start any task from any client, local or cloud, and get
  the same result or the same documented refusal.
- A difference that nobody decided is a defect, and should be found in review
  rather than in use.
- Some differences are deliberate (PA's credentials and release approvals stay
  on the Mac). They need to be visible, justified and few.
- One authoritative statement, reaching every repository and every client.

## Considered options

1. **The rule in the shipped core.** One normative text in the core README,
   section 'Clients and session kinds'; a line in the shared block of
   `AGENTS.md` and a P1 item in its harness review guidelines; the plugin
   scaffold and the plugin quality reviewer check it.
   Pro: reaches every repository, client and session kind; enforced in review.
   Con: applies to a consumer only after a core release and sync.
2. **A line in PA's global `~/.claude/CLAUDE.md`.** Pro: immediate. Con: read
   by local Claude Code only, the one surface the rule is not about.
3. **An automated check only** (for example `harness/check-shell` refusing
   macOS-only commands). Pro: mechanical. Con: sees scripts only, not skills,
   agents, workflows or instructions, and has no place for approved
   exceptions.

## Decision outcome

**Chosen option: 1.**

1. **Rule.** The normative text is the core README section 'Clients and
   session kinds' (`harness/README.md`): everything a repository ships or runs
   works the same in every client and session kind; client adapters are how
   parity is reached; a difference is allowed only as an exception PA approved
   and a decision record lists; any other difference is a bug, reported as an
   issue. Every other place states it in one line and links there.
2. **Exceptions are decisions.** The workshop's, its plugins' included, are
   listed below. Adding one, or turning a tracked bug into an exception, needs
   PA's approval and a record that amends this one. A consumer repository
   records its own in its decision log.

### Consequences

- Each existing gap is either an approved exception below or an open issue.
- Every new feature needs a thought about cloud sessions and the two other
  clients before it merges.
- Review catches only what a diff shows. A scripted check of macOS-only
  commands, run by `./dev check` in every client, is left as a later
  improvement.

## Exceptions

PA decided each difference found on 2026-12-11.

### Approved exceptions

| ID | Difference | Affects | What an agent does there instead | Exit condition |
|---|---|---|---|---|
| X7 | Local checkout upkeep (`/dev-update-local-repo`, `./dev setup` writes in PA's terminal, merged-branch cleanup of local worktrees): a cloud container has no lasting checkout | Cloud | Nothing: the step does not apply | None |
| X9 | No LSP tool ([`docs/harness-core.md`](../harness-core.md), 'Cloud sessions') | Cloud | `shellcheck`, the validators and `./dev ci` | A Claude Code release note announces cloud LSP support |
| X10 | The harness review and its workaround probes drive the agent CLIs installed on macOS | Cloud | PA runs `/dev-harness-review` in a local session | The probes run without the installed clients |
| X12 | The Organon MCP server answers only while PA's Mac is on and Obsidian is open | Every session | Report the connector unavailable; never use another copy of the vault | The vault is reachable without the Mac |
| X13 | `/organon-memory-audit` audits Claude's memory stores, so it exists for Claude Code only | Codex, Antigravity | Nothing: the audit has no subject there | None. Its narrower cloud scope is a bug (#56); a name that says Claude is requested in #76 |
| X14 | The pa-toolkit Amazon, Apple and Rogers skills reach their sources (Apple Mail, a signed-in browser, the invoice folder) through PA's linked Mac | Every session without it | Detect the missing source, stop and report it | The sources, already in iCloud for mail and invoices, are reached without the Mac |
| X16 | GitHub operations that exist only in GraphQL are refused: Anthropic's proxy rejects every GraphQL request ([0005](0005-github-access-exceptions.md)) | Claude Code cloud | Use REST, which the harness does wherever it exists. For a GraphQL-only operation, stop with the message that names this exception and hand it to a local session | Anthropic's proxy allows GraphQL |
| X17 | `/steward` and `/ship` do not run in a repository that uses the core: they refuse a shell hook, and the guard is one ([0005](0005-github-access-exceptions.md), #254) | Claude Code local | Follow the PR in the session, or use the PR watch of a cloud session | `/steward` accepts a hook that only denies, or the guard needs no Claude Code shell matcher |
| X18 | Antigravity loads no permission rules from the repository, so the guard and the git hooks are the only protection, and the command runs if the hook crashes or times out ([0006](0006-antigravity-permission-rules-exception.md), #401) | Antigravity | A command that would ask PA is refused (`issue-triage take` and `migrate`: X26): queue it for PA ([When an ask cannot reach PA](../../harness/github-policy.md#when-an-ask-cannot-reach-pa)) | Antigravity loads `ask` and `deny` rules from a committed file |
| X19 | The proxy refuses two REST reads of `github-read`, `user` and `repo-variable` ([0005](0005-github-access-exceptions.md), #411) | Claude Code cloud | Stop with the reader's message and hand the read to a local session | Anthropic's proxy allows both reads |
| X20 | A session reaches only the repositories attached to it, not every repository of the agent account ([0005](0005-github-access-exceptions.md), #413) | Claude Code cloud | Ask PA to attach the repository | A session can reach every repository of the connected account |
| X22 | `/dev-plugin-release`, `/dev-harness-release` and the `stable` move have no GA12 evidence; they count as proven when they work on the first real release ([0007](0007-release-skills-proven-on-first-real-release.md), #473) | Every client and session kind | Rehearse the tag and publication scripts on `test-repo`; on a real release or `stable` move, run the skill as written and post the result on #298 | Both skills have released and `stable` has moved twice, for real, from any one client and session kind |
| X23 | The guard's prompt to close a PR that no agent opened, or to delete an issue, cannot reach PA ([0008](0008-pa-closes-other-authors-items-in-claude-cloud.md), narrowed by [0010](0010-pas-yes-in-chat-closes-an-issue.md), #493) | Claude Code cloud | The guard refuses, and PA does it on GitHub. An issue closes on PA's yes in chat, recorded on it | PA approves retiring X23 after a live one-repository test of the guard's prompt and its enforcement |
| X24 | Failed GitHub Actions log text is unavailable ([0008](0008-pa-closes-other-authors-items-in-claude-cloud.md), #497) | Codex Cloud | Read run and job results in Codex Cloud. Use a local session for the failed log text | Codex Cloud can download log text |
| X25 | `github-read` has no GitHub login inside the sandbox ([0009](0009-antigravity-reader-exception.md), #499) | Antigravity local, sandboxed | Read with a `gh api` GET request run directly | Antigravity gives the plugin's login to the reader |
| X26 | `issue-triage take` and `migrate` are refused, and the issue skill, "fix #n now" and the GitHub connector are not checked live ([harness 0001](../../harness/docs/adr/0001-issue-triage-and-state-machine.md#d11-execution), D11, #404) | Antigravity | Queue PA's request with a comment and the assignment; PA can say "fix #n now" in Claude Code or Codex. Every other subcommand is allowed, but inside the sandbox `issue-triage` has no GitHub login (X25): hand that work to Claude Code or Codex | #404 passes: an `ask` reaches PA in Antigravity, and the live checks are done |

### Tracked as issues

Not exceptions: each stays a defect until its issue removes it, or until a
later record approves it. The issues hold the current state.

| ID | Difference | Affects | Issue |
|---|---|---|---|
| X4 | The guard's unattended mode ([`docs/harness-core.md`](../harness-core.md), 'Guard') denies the release verbs, gate release and baseline recovery, though PA can answer prompts in an interactive cloud session | Cloud | #264 |
| X5 | Abandoned-branch deletion ([harness ADR 0004](../../harness/docs/adr/0004-branch-and-worktree-cleanup-without-pas-terminal.md)) is a prompt only in local Claude Code; whether it joins the follow-up queue is to be determined | Codex, Antigravity, cloud | #264 |
| X6 | Worktree rules are written for the Mac; cloud behavior is unspecified | Cloud | #227 |
| X8 | The cloud toolchain comes from a hand-pasted copy of the setup script, which drifts | Cloud | #259 |
| X11 | The workshop's three review agents exist for Claude Code only | Codex, Antigravity | #266 |
| X15 | Nothing in a repository's `.claude/settings.json` loads in a project's cloud threads, nor in a session with several repositories. The guard runs there through the `harness-guard` plugin and applies the Bash `ask` and `deny` rules and the forwarded hook scripts itself. Still absent: PA's prompt (an `ask` is refused), the permission rules of other tools, and a hook that `.agents/hooks/agent-guard.json` does not list ([harness ADR 0008](../../harness/docs/adr/0008-guard-plugin-where-repository-hooks-do-not-load.md)) | Claude Code cloud | #390 |
| X21 | The guard does not apply its shell policy to context-mode's code-running tools, which Antigravity calls through `call_mcp_tool` | Antigravity | #450 |
