# shellcheck shell=bash
# Source from a core or repository script to print the operator's three-line ending.
ending() {
  printf 'done: %s\nleft for PA: %s\nnext: %s\n' "$1" "$2" "$3"
}

# Print a command for the main checkout, including when the caller is in a named worktree.
# REPO_ROOT is the checkout containing the core. COMMAND is operator-facing text.
terminal_step() {
  local repo
  case "$1" in
    "$HOME"/Developer/Worktrees/*/*)
      repo=${1#"$HOME"/Developer/Worktrees/}
      repo=${repo%%/*} ;;
    *) repo=${1##*/} ;;
  esac
  # Keep HOME expandable in the rendered command, but quote the repository component literally.
  repo=${repo//\\/\\\\}
  repo=${repo//\"/\\\"}
  repo=${repo//\$/\\$}
  repo=${repo//\`/\\\`}
  # shellcheck disable=SC2016 # HOME expands when PA runs the printed command.
  printf 'cd "$HOME/Developer/%s" && %s' "$repo" "$2"
}
