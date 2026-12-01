# shellcheck shell=bash
# Source from a core or repository script to print the operator's three-line ending.
ending() {
  printf 'done: %s\nleft for PA: %s\nnext: %s\n' "$1" "$2" "$3"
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
