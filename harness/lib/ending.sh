# shellcheck shell=bash
# Source from a core or repository script to print the operator's three-line ending.
ending() {
  printf 'done: %s\nleft for PA: %s\nnext: %s\n' "$1" "$2" "$3"
}

# Name the agent sandbox this process runs in, for a message; print nothing outside one. Claude
# Code sets SANDBOX_RUNTIME=1 inside its Bash sandbox and Codex sets CODEX_SANDBOX inside its own;
# neither is set in a call that runs with the sandbox off (probed 2026-12-07 in Claude Code on
# macOS, issue #203). Scripts use it to refuse, before changing anything, a write the sandbox
# would refuse part-way through.
agent_sandbox() {
  if [ "${SANDBOX_RUNTIME:-}" = 1 ]; then
    printf "Claude Code's sandbox"
  elif [ -n "${CODEX_SANDBOX:-}" ]; then
    printf "Codex's sandbox"
  fi
}

# The `left for PA:` text for a step whose `next:` command is complete but needs writes the agent
# sandbox refuses. WHAT names the step ("the cleanup"), WHY the refused write. In an agent sandbox,
# the agent first asks PA in the chat, then runs the command itself, unchanged, as one call with
# the sandbox off (Claude Code: dangerouslyDisableSandbox; Codex: sandbox_permissions
# require_escalated). A permission prompt alone is not PA's approval (harness ADR 0005); PA's
# terminal stays the fallback. Outside a sandbox the step is for PA's terminal. See 'Worktrees in
# the agent sandbox' in the core README.
handoff_note() {
  if [ -n "$(agent_sandbox)" ]; then
    printf 'approve the agent running %s outside its sandbox (%s): the agent runs the next: command itself, unchanged, with the sandbox off for that one call; or run it in your own terminal' "$1" "$2"
  else
    printf 'run %s in your own terminal (%s)' "$1" "$2"
  fi
}

# Print a command for the main checkout, including when the caller is in a named worktree.
# REPO_ROOT is the checkout containing the core. COMMAND is operator-facing text.
terminal_step() {
  local checkout=$1 record attribute prefix=""
  # Git lists the primary checkout first. Read NUL-delimited fields to preserve path bytes.
  # A bare primary has no working directory. Keep the supplied checkout in that case,
  # and when Git metadata is unavailable (for example, while reporting setup failures).
  if { IFS= read -r -d '' record && IFS= read -r -d '' attribute; } < <(
    git -C "$1" worktree list --porcelain -z 2>/dev/null
  ) && [[ "$record" == "worktree /"* && "$attribute" != bare ]]; then
    checkout=${record#worktree }
  fi
  if [[ "$checkout" == "$HOME" || "$checkout" == "$HOME/"* ]]; then
    # shellcheck disable=SC2016 # HOME expands when the operator runs the command.
    prefix='$HOME'
    checkout=${checkout#"$HOME"}
  fi
  checkout=${checkout//\\/\\\\}
  checkout=${checkout//\"/\\\"}
  checkout=${checkout//\$/\\$}
  checkout=${checkout//\`/\\\`}
  printf 'cd "%s%s" && %s' "$prefix" "$checkout" "$2"
}
