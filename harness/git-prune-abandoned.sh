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
# shellcheck disable=SC1091
source "$here_dir/lib/branch-cleanup.sh"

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

top=$(git rev-parse --show-toplevel) || stop 2 "not inside a Git worktree"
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
        *) printf '%s\t%q\n' "$ref" "$path" ;;
      esac
    done
  }
  exit
fi

protected=$(protected_branch_names "$here_dir" "$top") || stop 2 "harness.toml is refused (line above)"
[ -n "$slug" ] || stop 2 "origin is not a GitHub remote"
[ -n "${GH_TOKEN:-}" ] || stop 2 "run through the read-only bot wrapper to check open pull requests"

is_protected() { case " $protected " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }
open_pr() {
  gh pr list --repo "$slug" --state open --head "$1" --limit 1 --json number --jq '.[0].number // empty'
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
  rows=$(LC_ALL=C git for-each-ref --format='%(refname) %(upstream) %(upstream:track)' refs/heads/) ||
    stop 2 "cannot read local branches"
  incomplete=0
  while read -r ref upstream tracking; do
    [ -n "$ref" ] || continue
    branch=${ref#refs/heads/}
    if is_protected "$branch" || has_upstream "$upstream" "$tracking"; then continue; fi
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
is_protected "$branch" && keep "protected branch name"
tip=$(git rev-parse --verify -q "$ref^{commit}") || keep "no such local branch"
if [ "$mode" = delete ] && [ "$approved_tip" != "$tip" ]; then
  keep "tip differs from the approved tip; run a new preview"
fi
refresh_origin || keep "could not refresh origin's branch-tracking refs"
row=$(LC_ALL=C git for-each-ref --format='%(refname) %(upstream) %(upstream:track)' "$ref") ||
  keep "cannot read upstream"
read -r found upstream tracking < <(printf '%s\n' "$row")
[ "$found" = "$ref" ] || keep "local branch changed"
has_upstream "$upstream" "$tracking" && keep "upstream is still present"
pr=$(open_pr "$branch") || keep "could not verify open pull requests"
[ -z "$pr" ] || keep "open pull request #$pr"

# Read the registration again after git worktree remove before comparing and deleting the ref.
# A checked-out branch must never be deleted with update-ref.
registered_worktree() {
  worktree_records | {
    local path checked_out match=""
    while IFS= read -r -d '' path && IFS= read -r -d '' checked_out; do
      [ "$checked_out" = "$ref" ] || continue
      [ -z "$match" ] || exit 1
      match=$path
    done
    # The sentinel preserves a trailing newline in a registered path.
    printf '%s.' "$match"
  }
}

# Every local file counts, ignored ones included: git worktree remove discards ignored files.
worktree_status() {
  git -C "$wt" -c core.fsmonitor=false -c core.untrackedCache=false status \
    --porcelain --untracked-files=all --ignored --ignore-submodules=none
}

wt=$(registered_worktree) || keep "cannot read worktree registrations"
wt=${wt%.}
printf 'Branch %s at %s\n' "$branch" "$tip"
printf 'Worktree: %q\n' "${wt:-none}"
printf 'Commits absent from remote-tracking refs (as of the last fetch):\n'
commits=$(git log --format='%h %s' "$tip" --not --remotes) || keep "cannot read commits"
printf '%s\n' "${commits:-  none}"

if [ -n "$wt" ]; then
  [ "$top" != "$wt" ] || keep "run from another checkout; this worktree is in use"
  [ -d "$wt" ] || keep "registered worktree is missing"
  common=$(git rev-parse --path-format=absolute --git-common-dir) || keep "cannot read common Git directory"
  wt_common=$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir) ||
    keep "cannot verify the worktree's repository"
  [ "$common" = "$wt_common" ] || keep "worktree belongs to another repository"
  wt_git=$(git -C "$wt" rev-parse --absolute-git-dir) || keep "cannot read worktree Git directory"
  [ "$wt_git" != "$wt_common" ] || keep "the primary checkout must be preserved"
  [ ! -e "$wt_git/locked" ] || keep "worktree is locked"
  [ "$(git -C "$wt" symbolic-ref -q HEAD)" = "$ref" ] || keep "worktree branch changed"
  flags=$(git -C "$wt" ls-files -v) || keep "cannot read worktree index"
  if grep -Eq '^([a-z]|S) ' < <(printf '%s\n' "$flags"); then keep "index hides local changes"; fi
  changes=$(worktree_status) || keep "cannot read worktree status"
  [ -z "$changes" ] || keep "worktree has changes or local files, including ignored files"
fi

[ "$(git rev-parse --verify -q "$ref")" = "$tip" ] || keep "tip changed during verification"
if [ "$mode" = preview ]; then
  case "${HARNESS_BOT:-}" in
    claude | codex | antigravity) bot=$HARNESS_BOT ;;
    *) bot="<bot>" ;;
  esac
  core=${here_dir##*/}
  delete_step=$(terminal_step "$top" "$core/gh-token.sh $bot --read-only -- $core/git-prune-abandoned.sh --delete $tip $(printf '%q' "$branch")")
  # In an attended Claude Code session the guard turns the agent's run of this command into PA's
  # permission prompt; everywhere else it denies the agent, and PA runs the command in a terminal.
  ending "previewed $branch" "decide whether to keep $branch or delete it at the displayed tip; the deletion runs only on PA's approval of the exact command (Claude Code's permission prompt, or PA's own terminal)" \
    "to delete: $delete_step"
  exit 0
fi
if [ -n "$wt" ]; then
  # Issue #203: in the agent sandbox `git worktree remove` deletes tracked files before it stops at a
  # protected agent path. Refuse before anything changes; the same command runs with the sandbox off.
  sandbox=$(agent_sandbox)
  [ -z "$sandbox" ] || keep "removing worktree $wt must run outside $sandbox: run the same command with the sandbox off for that one call"
  [ "$(registered_worktree)" = "$wt." ] || keep "worktree registration changed"
  [ "$(git -C "$wt" symbolic-ref -q HEAD)" = "$ref" ] || keep "worktree branch changed"
  # Narrow the window between the check above and the removal: a file created since then stays.
  final_changes=$(worktree_status) || keep "cannot recheck worktree status before removal"
  [ -z "$final_changes" ] || keep "worktree gained local files during verification, including ignored files"
  git worktree remove "$wt" || keep "git worktree remove failed"
fi
remaining=$(registered_worktree) || keep "cannot verify remaining worktrees"
[ "$remaining" = . ] || keep "branch is checked out"
git update-ref --no-deref -d "$ref" "$tip" || keep "could not delete verified tip"
ending "deleted $branch at $tip${wt:+ and removed its worktree}" "nothing" "/dev-status"
