# 0003 — Same behavior in every client and session kind

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record

## Context and problem statement

PA works in three agent clients (Claude Code, Codex, Antigravity) and in two
session kinds: a local session on PA's Mac, and a cloud session (Claude Code on
the web, a cloud agent) that runs in a Linux container with no access to the
Mac. The harness core, the plugins and every repository that uses the core were
built for the three clients, but that requirement was never written down as a
rule: it appeared only as descriptions (the opening of `AGENTS.md`, the guard's
three bindings, a plugin's list of supported targets). Cloud sessions were never
in scope. The core learned about them one gap at a time (no mise, no LSP tool,
no Keychain), and several features silently work only on the Mac.

Instructions that PA keeps outside the repositories (`~/.claude/CLAUDE.md`)
reach local Claude Code sessions only: cloud sessions do not load them, and
neither do Codex nor Antigravity. A rule meant for every session has to live in
the repositories.

## Decision drivers

- PA should be able to start any task from any client, local or cloud, and get
  the same result or the same documented refusal.
- A difference that nobody decided is a defect, and should be found in review
  rather than in use.
- Some differences are deliberate: PA's credentials and release approvals stay
  on PA's Mac. These need to be visible, justified and few.
- One authoritative statement, reaching every repository and every client.

## Considered options

1. A rule in the core's shared block, a P1 item in the harness review
   guidelines, this record with its list of approved exceptions, and the rule in
   the plugin authoring path.
2. A line in PA's global `~/.claude/CLAUDE.md`.
3. An automated check only (for example refusing macOS-only commands in
   scripts).

## Decision outcome

**Chosen option: 1**, because the shared block is copied word for word into
every repository that uses the core and is read by all three clients in both
session kinds, the review guideline turns the rule into a finding before merge,
and this record holds the exceptions in one place.

1. **Rule.** Everything a repository ships or runs (harness, plugins, skills,
   commands, hooks, agents, MCP configuration, workflows, scripts, and the
   instructions that tell an agent how to use them) works the same in Claude
   Code, Codex and Antigravity, and in local and cloud sessions. "The same"
   means the same result, or the same documented refusal with the same `next:`
   step.
2. **Adapters are not exceptions.** A client binding, a `CLAUDE.md` note, a
   cloud setup script or a twin MCP tool prefix is how parity is reached, as
   long as the policy it adapts keeps one implementation.
3. **Exceptions.** A difference is allowed only when PA approves it explicitly.
   The approval is recorded in a decision record that names the difference, its
   reason, the clients or session kinds it affects and what an agent does there
   instead. The workshop's exceptions are listed below; a consumer repository
   records its own in its decision log. A temporary workaround with an exit
   condition may instead go in `docs/workaround-register.md`.
4. **Anything else is a bug.** An agent that finds an unrecorded difference
   opens an issue with the component label instead of working around it
   silently.
5. **Where the rule lives.**
   - The shared block of `AGENTS.md` (`harness/templates/AGENTS.shared.md`),
     and one P1 item in its harness review guidelines.
   - The core README, section 'Clients and session kinds', which ships to every
     consumer.
   - The plugin authoring path: `/dev-plugin-create` and the
     `new-plugin-quality-reviewer` agent check it, and each plugin's nested
     `AGENTS.md` states it.
6. **Not in `~/.claude/CLAUDE.md`.** A pointer there may remind local Claude
   Code sessions, but it is not where the rule is enforced.

### Positive consequences

- The rule reaches every consumer with the next core sync, in every client.
- Codex review flags a new local-only or client-only feature as P1.
- Each existing gap is either an approved exception here or an open issue.

### Negative consequences and accepted trade-offs

- Every new feature needs a thought about cloud sessions and the two other
  clients before it merges, even when PA uses only one of them today.
- Review cannot prove parity; it catches what the diff shows. An automated check
  (for example `harness/check-shell` refusing macOS-only commands without a
  recorded exception) is left as a later improvement.

## Exceptions

PA decided each difference found while writing this record on 2026-12-11.

### Approved exceptions

| ID | Difference | Affects | Reason | What an agent does there instead | Exit condition |
|---|---|---|---|---|---|
| X7 | Local checkout upkeep (`/dev-update-local-repo`, `./dev setup` writes in PA's terminal, merged-branch cleanup of local worktrees) | Cloud | A cloud container has no lasting checkout to maintain | Nothing: the step does not apply there | None |
| X9 | No LSP tool | Cloud | Claude Code does not start plugin language servers in cloud sessions | `shellcheck`, the repository's validators and `./dev ci` | A Claude Code release note announces cloud LSP support (see `docs/harness-core.md`, 'Cloud sessions') |
| X10 | The harness review and its workaround probes need macOS with the agent CLIs installed | Cloud | The probes drive the installed clients | PA runs `/dev-harness-review` in a local session | The probes run without the installed clients |
| X12 | The Organon MCP server answers only while PA's Mac is on and Obsidian is open | Every client and session kind | The vault lives on the Mac | Report the connector unavailable; never fall back to another copy of the vault | The vault is reachable without the Mac |
| X13 | `/organon-memory-audit` audits Claude's memory and exists for Claude Code only | Codex, Antigravity | It reads Claude's memory stores by design | Nothing: the audit has no subject there | None. The narrower scope in cloud sessions is a bug, tracked in #56; a name that says Claude is requested in #76 |
| X14 | The pa-toolkit Amazon, Apple and Rogers skills need PA's linked Mac (Apple Mail receipts, a signed-in browser, the invoice folder) | Every session without the linked Mac | The current data sources are reached through the Mac | Detect the missing source, stop and report it | The sources are reached without the Mac (mail and the invoice folder are in iCloud); PA expects this to improve |

### Differences that are bugs or still open

These are not exceptions: each stays a defect until its issue removes it, or until a later record approves it.

| ID | Difference | Affects | Decision | Issue |
|---|---|---|---|---|
| X1 | Bot identities (`gh-token.sh <bot>`) and `github-read` need the App keys in the macOS Keychain, so a cloud session cannot act on GitHub as its bot | Cloud | Design flaw | #262 |
| X2 | Owner-token operations (`/dev-run-with-owner-token`, and the owner steps of `/dev-plugin-release`, `/dev-harness-release`, `/dev-repo-create`, `/dev-github-settings-fix-drift`) need PA's Keychain prompt | Cloud | Look for a solution first; formalize only if none is found | #262 |
| X3 | Upstream publication (`upstream-publish`, `upstream-identity`) is refused | Cloud | Bug | #265 |
| X4 | The guard denies release verbs, gate release and baseline recovery, though PA can answer prompts in an interactive cloud session; unattended sessions have no way to ask PA later | Cloud | Bug: interactive cloud prompts and asynchronous approvals | #264 |
| X5 | Abandoned-branch deletion is a prompt only in local Claude Code; PA runs it in a terminal elsewhere | Codex, Antigravity, cloud | To be determined with the follow-up queue | #264 |
| X6 | Worktree rules name `~/Developer/Worktrees/<repo>/` and the macOS sandbox steps; cloud behavior is unspecified | Cloud | Bug | #227 |
| X8 | The cloud toolchain comes from a hand-pasted copy of the setup script, which drifts from `scripts/cloud-env-setup.sh` | Cloud | Bug | #259 |
| X11 | The workshop's three review agents exist for Claude Code only | Codex, Antigravity | Bug | #266 |

A new exception, or a row moved from the second table to the first, is a
decision: it needs PA's approval and a record that amends this one.

## Pros and cons of the options

### Option 1

- Pro: reaches every repository, client and session kind; enforced in review;
  exceptions visible in one place.
- Con: needs a core release and a sync per consumer before it applies there.

### Option 2

- Pro: one line, immediate.
- Con: read by local Claude Code only, which is the one surface the rule is not
  about.

### Option 3

- Pro: mechanical.
- Con: sees only scripts, not skills, agents, workflows or instructions; no
  place for justified exceptions.

## Links

- `harness/templates/AGENTS.shared.md` (shared block and review guidelines)
- `harness/README.md`, section 'Clients and session kinds'
- `docs/harness-core.md`, section 'Cloud sessions'
- `docs/workaround-register.md`
