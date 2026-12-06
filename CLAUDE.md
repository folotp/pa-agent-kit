@AGENTS.md

## Claude Code only

- Edit hook `.claude/hooks/validate-json.sh` (PostToolUse) runs `scripts/validate-marketplace.py` automatically after manifest edits.
- Read-only agents, use them instead of ad-hoc checks: `marketplace-consistency-checker`, `new-plugin-quality-reviewer`, `release-notes-drafter` (`.claude/agents/`).
- Run `/dev-help` to list the core and workshop commands.
- Skills load from `.claude/skills`, a committed symlink to `../.agents/skills`.
- After creating your worktree outside the sandbox, enter it with `EnterWorktree` and `path` (never `name`): the sandbox then lets git write that worktree's metadata. While you are in it the main checkout is read-only: leave with `ExitWorktree` and `keep` before `/dev-update-local-repo`. See "Worktrees in the agent sandbox" in `harness/README.md`.
