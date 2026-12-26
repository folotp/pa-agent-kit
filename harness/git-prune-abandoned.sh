#!/usr/bin/env bash
# Inspect one branch by default. Deletion requires PA's approval for the full tip shown
# in that preview, because the --delete mode removes commits that may exist nowhere else (review
# C3). In an attended Claude Code session the guard turns the agent's run of it into PA's permission
# prompt; elsewhere the guard refuses it to agents and PA runs it in a terminal. With a worktree it
# runs only outside the agent sandbox (issue #203). The listing modes supply
# input to commands next and preserve local branches and worktrees.
set -euo pipefail

here_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck disable=SC1091 # Installed beside the script in both core layouts.
source "$here_dir/lib/ending.sh"

stop() {
  printf 'git-prune-abandoned: %s\n' "$2" >&2
  ending "refused; nothing changed" "nothing" "/dev-delete-abandoned-branches <branch>" >&2
  exit "$1"
}
usage() { stop 2 "usage: $(basename "$0") BRANCH | --delete TIP BRANCH | --list | --outside-worktrees"; }

mode=preview
approved_tip=""
case "${1:-}" in
  --delete) [ "$#" = 3 ] || usage; mode=delete; approved_tip=$2; shift 2 ;;
  --list | --outside-worktrees) mode=$1; shift ;;
esac
case "$mode" in
  --*) [ "$#" = 0 ] || usage ;;
  *) [ "$#" = 1 ] && [[ "$1" != -* ]] || usage ;;
esac

top=$(git rev-parse --show-toplevel && printf '.') || stop 2 "not inside a Git worktree"
top=${top%$'\n.'}
slug=$(github_origin)

if [ "$mode" = --outside-worktrees ]; then
  # NUL-delimited porcelain preserves literal path bytes, including whitespace. The
  # primary checkout has its own location and is never reported as a rehearsal worktree.
  worktree_records | {
    IFS= read -r -d '' primary && IFS= read -r -d '' _ || exit 1
    home=$(cd "$HOME" && pwd -P) || exit 1
    repository=${slug:-$primary}
    allowed="$home/Developer/Worktrees/${repository##*/}"
    while IFS= read -r -d '' path && IFS= read -r -d '' ref; do
      case "$path/" in
        "$allowed/"*) ;;
        *) printf '%s\t%q\n' "${ref%%:*}" "$path" ;;
      esac
    done
  }
  exit
fi

protected=$(protected_branch_names "$here_dir" "$top") || stop 2 "harness.toml is refused (line above)"
[ -n "$slug" ] || stop 2 "origin is not a GitHub remote"
# shellcheck disable=SC2154 # Assigned in lib/ending.sh.
github_login >/dev/null || stop 2 "$no_github_login"

open_pr() {
  gh api -X GET "repos/$slug/pulls" -f state=open -f "head=${slug%%/*}:$1" -f per_page=1 --jq '.[0].number // empty'
}
has_upstream() { [ -n "$1" ] && [ "$2" != '[gone]' ]; }

# Refresh only origin's branch-tracking namespace. A ref deleted on GitHub should neither
# block preview nor hide local-only commits. A branch recreated on GitHub must block deletion.
refresh_origin() {
  git fetch --quiet --atomic --prune --no-tags --no-prune-tags --no-recurse-submodules \
    --no-auto-maintenance --no-write-fetch-head --refmap= origin \
    '+refs/heads/*:refs/remotes/origin/*'
}

if [ "$mode" = --list ]; then
  refresh_origin || stop 2 "could not refresh origin's branch-tracking refs"
  rows=$(local_branch_records) ||
    stop 2 "cannot read local branches"
  incomplete=0
  while read -r ref upstream tracking; do
    [ -n "$ref" ] || continue
    branch=${ref#refs/heads/}
    if is_protected_branch "$protected" "$branch" || has_upstream "$upstream" "$tracking"; then continue; fi
    if pr=$(open_pr "$branch"); then
      [ -n "$pr" ] || printf '%s\n' "$branch"
    else
      incomplete=1
    fi
  done < <(printf '%s\n' "$rows")
  exit "$incomplete"
fi

branch=$1
ref="refs/heads/$branch"
git check-ref-format "$ref" || stop 2 "invalid branch name"
keep() {
  printf 'git-prune-abandoned: KEEP %s: %s\n' "$branch" "$1" >&2
  ending "kept $branch" "review the KEEP reason above" "/dev-status" >&2
  exit 1
}
is_protected_branch "$protected" "$branch" && keep "protected branch name"
tip=$(git rev-parse --verify -q "$ref^{commit}") || keep "no such local branch"
if [ "$mode" = delete ] && [ "$approved_tip" != "$tip" ]; then
  keep "tip differs from the approved tip; run a new preview"
fi
refresh_origin || keep "could not refresh origin's branch-tracking refs"
row=$(local_branch_records "$ref") ||
  keep "cannot read upstream"
read -r found upstream tracking < <(printf '%s\n' "$row")
[ "$found" = "$ref" ] || keep "local branch changed"
has_upstream "$upstream" "$tracking" && keep "upstream is still present"
pr=$(open_pr "$branch") || keep "could not verify open pull requests"
[ -z "$pr" ] || keep "open pull request #$pr"

wt=$(registered_worktree "$ref") || keep "cannot read worktree registrations"
wt=${wt%.}
printf 'Branch %s at %s\n' "$branch" "$tip"
printf 'Worktree: %q\n' "${wt:-none}"
printf 'Commits absent from remote-tracking refs (as of the last fetch):\n'
commits=$(git log --format='%h %s' "$tip" --not --remotes) || keep "cannot read commits"
printf '%s\n' "${commits:-  none}"

# shellcheck disable=SC2154 # Output variables assigned by the shared eligibility function.
check_cleanup_worktree "$here_dir" "$wt" "$ref" "$top" deny || keep "$cleanup_reason"
# shellcheck disable=SC2154
changes=$cleanup_changes artifacts=$cleanup_artifacts
[ -z "$artifacts" ] || printf 'Removable artifacts: %s\n' "$artifacts"

[ "$(git rev-parse --verify -q "$ref")" = "$tip" ] || keep "tip changed during verification"
delete_step=$(cleanup_command "$top" "$here_dir" git-prune-abandoned.sh --delete "$tip" "$branch")
if [ "$mode" = preview ]; then
  # In an attended Claude Code session the guard turns the agent's run of this command into PA's
  # permission prompt; everywhere else it denies the agent, and PA runs the command in a terminal.
  ending "previewed $branch" "decide whether to keep $branch or delete it at the displayed tip; the deletion runs only on PA's approval of the exact command (Claude Code's permission prompt, or PA's own terminal)" \
    "to delete: $delete_step"
  exit 0
fi
if [ -n "$wt" ]; then
  check_cleanup_worktree "$here_dir" "$wt" "$ref" "$top" deny "$changes" || keep "$cleanup_reason"
  [ "$(git rev-parse --verify -q "$ref")" = "$tip" ] || keep "tip changed during verification; run a new preview"
  # shellcheck disable=SC2154 # cleanup_recovery is assigned by the removal helper.
  if ! remove_cleanup_worktree "$wt" "$here_dir" "$ref" "$top"; then
    printf 'git-prune-abandoned: KEEP %s: %s\n' "$branch" "$cleanup_reason" >&2
    if [ "$cleanup_recovery" = inspect ]; then
      ending "kept $branch" "$(cleanup_handoff_note inspect)" "$(cleanup_inspection_step "$top" "$wt")" >&2
    else
      ending "kept $branch" "$(cleanup_handoff_note abandoned)" "to delete: $delete_step" >&2
    fi
    exit 1
  fi
fi
remaining=$(registered_worktree "$ref") || keep "cannot verify remaining worktrees"
[ "$remaining" = . ] || keep "branch is checked out"
git update-ref --no-deref -d "$ref" "$tip" || keep "could not delete verified tip"
ending "deleted $branch at $tip${wt:+ and removed its worktree}" "nothing" "/dev-status"
