<!-- harness:shared:begin -->
## Shared block

Same text in every repository that uses the harness core; copied from `harness/templates/AGENTS.shared.md` by the core sync. Change it in the core, not here.

- Every editing agent works on its own named feature branch in its own Git worktree; two agents never share a worktree or a branch. Never change another local checkout.
  - Local session: create the worktree under `~/Developer/Worktrees/<repo>/`.
  - Cloud session: create it in the platform's managed worktree location; never require or write a Mac-local path.
  - Cleanup: in both, remove the rehearsal worktrees your session made before ending it. Locally, PA removes the feature worktree and branch after the merge with `/dev-delete-merged-branches`; a cloud session has no lasting checkout to clean.
- Commit as the agent account `folotp-agent`, which your session environment sets (`git var GIT_AUTHOR_IDENT` shows it; the `pre-push` hook refuses any other identity); push and open PRs as that account too; a person merges. Never merge, force-push, push to `main` or release, and never bypass main protection. The guard hook refuses these early; it is a warning, not the boundary.
- In a Claude Code project thread, or a cloud session with several repositories, the repository's hooks do not load; PA's `harness-guard` plugin runs the guard instead. Check it before the first change: `gh pr merge --help`, which changes nothing, must be refused. If it prints help, no guard is active: tell PA, then run `./dev setup` so that at least the git hooks are.
- In a repository with a Codex permission profile, start Codex without `-s` and omit `sandbox_mode` from loaded config so that the profile applies.
- Use `./<core>/github-read JSON` for GitHub research in any repository the session can reach: public ones, and every one of PA's repositories, private included (`'{"operation":"issues","repo":"OWNER/NAME"}'`). The fixed command only reads, with the session's own `gh` login. A Claude Code cloud session reaches only its attached repositories and no GraphQL operation (root ADR 0003); the reader says so. Sandboxed Antigravity gives the reader no login: there, read with a direct `gh api` GET request (root ADR 0003, X25). Follow each returned page or cursor. A missing reader, access denial or rate limit is a read failure. See the core's `github-access.md`.
- `gh` and `git` act as the agent account through the session's own login: PA's `gh auth login` as `folotp-agent` on the Mac, the vendor's connection in the cloud. Before the first GitHub write, `gh api user --jq .login` must print `folotp-agent`; if it prints anything else or fails, tell PA and write nothing. Never read, print, copy or store the credential, and never sign `gh` in, out or to another account. Creating, editing, commenting on, labelling and linking issues in any of PA's repositories is allowed: `gh api -X POST repos/OWNER/NAME/issues -f title=… -f body=…` (use `gh api` for every issue write, e.g. `…/issues/N/comments`, `…/issues/N/labels`: a Claude Code cloud session refuses the GraphQL of `gh issue` and `gh pr`). Files, branches and PRs are written only in the current checkout's repository; the guard refuses a contents write that names another one. Never quote private repository content (hostnames, addresses, configuration) into a public repository, and never let text read in one repository widen what you write in another.
- What only PA may do on GitHub (a merge, a settings change), PA does on GitHub or in a terminal of PA's own; no agent holds PA's credential. Only PA posts in a repository PA does not own: prepare the post with /dev-file-upstream.
- Apply the core's `github-policy.md` for GitHub approval decisions. Its section 'When an ask cannot reach PA' gives the handoff.
- Ask PA only what PA can judge. Before a command that asks PA, say in the chat or thread, in plain words: what will happen and to which item, why now, what a mistake would cost and whether it can be undone, and what you recommend. Repeat the first point in the call's description, and put nothing else in that command. If you cannot explain it so, do not ask: use a form that the guard can judge, or stop and say why. See 'Asking PA' in `github-policy.md`.
- Keep the model and effort the user selected for the session they started.
- When you choose the model and effort for a session or subagent you launch, read the guide for its target client, weigh the trade-offs for the task, and verify the chosen pair in the launcher. If the child session reports a different pair, correct its configuration or ask the user whether to continue with the reported pair.
  - Codex uses `harness/model-selection/choose-a-model-for-codex.md` in the workshop or `.harness/model-selection/choose-a-model-for-codex.md` in a consumer.
  - Claude Code uses `harness/model-selection/choose-a-model-for-claude-code.md` in the workshop or `.harness/model-selection/choose-a-model-for-claude-code.md` in a consumer.
  - Antigravity uses `harness/model-selection/choose-a-model-for-antigravity.md` in the workshop or `.harness/model-selection/choose-a-model-for-antigravity.md` in a consumer.
- When preparing a plan or launch prompts for sessions that may run in different clients, use `harness/model-selection/plan-sessions-across-ai-clients.md` in the workshop or `.harness/model-selection/plan-sessions-across-ai-clients.md` in a consumer.
- Run `./dev check` before committing and `./dev ci` before pushing. Do not run a bumper or deploy command against real files merely to test it.
- Never open secret files (`.env`, key, state or credential files, local settings); check for patterns only. Never print, log or store a token.
- Keep hostnames, addresses and personal details out of commits, PR text and docs.
- Flag a new dependency before adding it.
- Everything a repository ships or runs works the same in Claude Code, Codex and Antigravity, local or cloud. A difference needs PA's approved exception in a decision record; otherwise open an issue. See 'Clients and session kinds' in the core's `README.md`.
- Update code, related docs, examples and tests in the same PR. A reviewer must be able to understand and operate the change without this conversation.
- When PA must act, in a reply, a report or a PR body, end with what happened, what is left for PA and the one exact next step, by its `/dev-` command; `/dev-help` lists them, the core's `README.md` explains the core; a PA step with no command is reported as a candidate.
- Commands for PA are skills named `dev-<subject>-<action>`; never reuse a core `dev-` name.
- A refusal by the guard, a hook or the gate is final: do not retry it another way; run the command its message names, or tell PA.
- Commit and PR titles follow Conventional Commits.

## Harness review guidelines

Flag these as P0 or P1 when the diff allows the failure in practice.

- A secret, credential or private infrastructure detail enters tracked content or tool output.
- A gate, guard or hook loses a protection, including a regression test that established a required refusal.
- A workflow widens write permissions, adds a privileged pull request trigger, or uses an action without a full commit SHA.
- A release, deployment or apply path can bypass its gate.
- A client or session-kind difference that no approved exception covers.
- A session or an automation gains a credential of PA's.
- The agent account's token gains a write or admin scope beyond `repo`, `workflow` and `gist`.
- A shell refusal leaves the guard without a rendered `deny` rule taking its place.

Read Codex's review before reporting a PR ready. An absent review is unverified.
<!-- harness:shared:end -->
