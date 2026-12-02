<!-- harness:shared:begin -->
## Shared block

Same text in every repository that uses the harness core; copied from `harness/templates/AGENTS.shared.md` by the core sync. Change it in the core, not here.

- Work on a named feature branch, in a separate worktree per editing agent under `~/Developer/Worktrees/<repo>/`. Never change another checkout. Remove the rehearsal worktrees your session made before ending it.
- Commit, push and open PRs as your own bot identity; a person merges. Never merge, force-push, push to `main` or release, and never bypass main protection. The guard hook refuses these early; it is a warning, not the boundary.
- In a repository with a Codex permission profile, start Codex without `-s` and omit `sandbox_mode` from loaded config so that the profile applies.
- Before GitHub access, use `gh auth status` to confirm PA has no personal login. Run every agent `gh` operation inside the repository's tracked token wrapper, `<core>/gh-token.sh <bot> -- …`. Use `--read-only` for inspection. Scripts that call `gh` inherit the wrapper's scope for the one operation.
- Local macOS Codex with per-command approvals: from the current repository root, first run `git ls-files -- .harness/gh-token.sh harness/gh-token.sh` in the sandbox. Use the single path it prints as the executable for this checkout, including any leading dot. If the result is empty or ambiguous, stop and report it.
- For the scope check, call `exec_command` with `cmd="<returned path> codex --read-only --info"`, `workdir` set to that repository root, `sandbox_permissions="require_escalated"` and a justification naming the operation. For a GitHub read use `<returned path> codex --read-only -- gh …`. Request escalation on the first wrapper call for each exact command without a prefix rule. For an explicitly authorized owner operation use the same fields with `owner -- CMD`. PA approves the separate Keychain prompt. If escalation is unavailable or refused, stop and report it.
- Run `./dev check` before committing and `./dev ci` before pushing. Do not run a bumper or deploy command against real files merely to test it.
- Never open secret files (`.env`, key, state or credential files, local settings); check for patterns only. Never print, log or store a token.
- Keep hostnames, addresses and personal details out of commits, PR text and docs.
- Flag a new dependency before adding it.
- Update code, related docs, examples and tests in the same PR. A reviewer must be able to understand and operate the change without this conversation.
- When PA must act, in a reply, a report or a PR body, end with what happened, what is left for PA and the one exact next step, by its `/dev-` command; `/dev-help` lists them, `.harness/README.md` explains the core; a PA step with no command is reported as a candidate.
- Commands for PA are skills named `dev-<subject>-<action>`; never reuse a core `dev-` name.
- A refusal by the guard, a hook or the gate is final: do not retry it another way; run the command its message names, or tell PA.
- Commit and PR titles follow Conventional Commits.

## Harness review guidelines

Flag these as P0 or P1 when the diff allows the failure in practice.

- A secret, credential or private infrastructure detail enters tracked content or tool output.
- A gate, guard or hook loses a protection, including a regression test that established a required refusal.
- A workflow widens write permissions, adds a privileged pull request trigger, or uses an action without a full commit SHA.
- A release, deployment or apply path can bypass its gate.

Read Codex's review before reporting a PR ready. An absent review is unverified.
<!-- harness:shared:end -->
