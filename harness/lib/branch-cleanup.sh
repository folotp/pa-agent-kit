# shellcheck shell=bash

# owner/name for the repository whose PRs the operator can act on.
github_origin() {
  git remote get-url origin 2>/dev/null |
    sed -En 's#^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+)/?$#\2#p' |
    sed 's/\.git$//' || true
}

protected_branch_names() {
  local conf extra
  if [ -f "$2/harness.toml" ]; then
    conf=$(awk -f "$1/conf.awk" "$2/harness.toml") || return 1
    extra=$(awk -F'\t' '$1 == "conf" && $2 == "protected_branches" { print $3 }' < <(printf '%s\n' "$conf"))
  fi
  printf 'main master%s\n' "${extra:+ $extra}"
}

# Produce NUL-separated pairs of path and ref in Git's registry order. A detached or
# bare checkout has a label where a checked-out worktree has refs/heads/<branch>.
worktree_records() {
  git worktree list --porcelain -z | {
    local field path="" ref=""
    while IFS= read -r -d '' field; do
      case "$field" in
        worktree\ *) path=${field#worktree } ;;
        branch\ *) ref=${field#branch } ;;
        bare | detached) ref=$field ;;
        '') printf '%s\0%s\0' "$path" "$ref"; path=""; ref="" ;;
      esac
    done
  }
}
