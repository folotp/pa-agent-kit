# shellcheck shell=bash
# All endings share the cleanup module's primary-checkout discovery.
# shellcheck disable=SC1091
source "$(dirname "${BASH_SOURCE[0]}")/branch-cleanup.sh"

# Source from a core or repository script to print the operator's three-line ending.
ending() {
  printf 'done: %s\nleft for PA: %s\nnext: %s\n' "$1" "$2" "$3"
}

# The account that GitHub sees for this session, whichever way `gh` holds its login; fails without one.
# `gh auth status` cannot tell: it calls the placeholder of a Claude Code cloud session invalid,
# although every request with it works.
github_login() {
  gh api user --jq .login 2>/dev/null
}
# shellcheck disable=SC2034 # Read by the scripts that source this file.
no_github_login="no GitHub login in this session (gh api user --jq .login): locally, sign gh in as the agent account with gh auth login; in a cloud session, connect the client's GitHub integration"
# The only account that agents act as on GitHub: the one that signs their commits.
agent_account() {
  git config -f "$(dirname "${BASH_SOURCE[0]}")/../agent-identity" user.name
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
  local checkout=$1 primary
  # Git lists the primary checkout first. Read NUL-delimited fields to preserve path bytes.
  # A bare primary has no working directory. Keep the supplied checkout in that case,
  # and when Git metadata is unavailable (for example, while reporting setup failures).
  if primary=$(primary_worktree "$1" 2>/dev/null); then checkout=${primary%.}; fi
  checkout_step "$checkout" "$2"
}

# True when the current worktree's own config (config.worktree) sets core.hooksPath to something
# other than EXPECTED. That scope wins over the shared .git/config, and `git worktree add` copies
# it into the new worktree (issue #476).
worktree_hooks_override() {
  local active
  active=$(git config --show-scope --get core.hooksPath 2>/dev/null) || return 1
  [[ "$active" == $'worktree\t'* && "$active" != $'worktree\t'"$1" ]]
}

# The `next:` command that runs `./dev setup` where it can correct core.hooksPath: in ROOT itself
# when its own worktree config overrides EXPECTED, else in the primary checkout.
hooks_setup_step() {
  if (cd "$1" && worktree_hooks_override "$2"); then
    checkout_step "$1" "./dev setup"
  else
    terminal_step "$1" "./dev setup"
  fi
}

# Print COMMAND, to be run in CHECKOUT, with the path quoted for a shell.
checkout_step() {
  local checkout=$1 prefix=""
  if [[ "$checkout" == "$HOME" || "$checkout" == "$HOME/"* ]]; then
    # shellcheck disable=SC2016 # HOME expands when the operator runs the command.
    prefix='$HOME'
    checkout=${checkout#"$HOME"}
  fi
  # Endings are parsed one physical line at a time by repository update. Encode
  # control characters rather than putting a literal newline inside next:.
  if [[ "$checkout" == *$'\n'* || "$checkout" == *$'\r'* || "$checkout" == *$'\t'* ]]; then
    if [ -n "$prefix" ]; then
      printf 'cd "%s"%q && %s' "$prefix" "$checkout" "$2"
    else
      printf 'cd %q && %s' "$checkout" "$2"
    fi
    return
  fi
  checkout=${checkout//\\/\\\\}
  checkout=${checkout//\"/\\\"}
  checkout=${checkout//\$/\\$}
  checkout=${checkout//\`/\\\`}
  printf 'cd "%s%s" && %s' "$prefix" "$checkout" "$2"
}
