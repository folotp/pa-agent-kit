#!/usr/bin/env bash
# git-prune-merged.sh: delete local branches whose work is merged, with their worktrees, and
# detached worktrees of merged work, after checking that nothing would be lost. Core file (24g row H1); the skill
# /dev-delete-merged-branches wraps it, and `./dev update-local-repo` runs it with --all.
#
# Why: every repository squash-merges, so git never sees a merged branch as merged; `git branch -d`
# refuses it and only a forced delete works. The core guard refuses a forced delete from agent
# sessions on purpose: it cannot tell a merged branch from unmerged work. This script is the narrow
# way through: it deletes a branch only when a merged PR or GitHub's main proves the work landed.
#
# Usage (from the main checkout, never from inside the worktree being removed):
#   .harness/gh-token.sh <bot> -- .harness/git-prune-merged.sh [--dry-run] [BRANCH | --worktree PATH]...
#   .harness/gh-token.sh <bot> -- .harness/git-prune-merged.sh [--dry-run] --all
# (in the workshop the paths are harness/…). --all considers every local branch and every detached
# linked worktree. A branch with no merged work is skipped quietly, while a refusal for a verified
# merge is reported as for a named branch. A branch with no commits of its own, or a detached
# worktree, that was created or moved in the last 24 hours is skipped with one line, because a
# session may just have started in it; naming it cleans it. Two KEEP lines do not fail the run: a
# checkout with no commits of its own that is in use (the shared check's cleanup_in_use), and a detached worktree that nothing accounts for, whose line holds the
# exact commands for PA.
# --worktree PATH names one detached worktree.
#
# For each branch, every check must pass, or the branch is left alone:
#   1. the name is not protected: main, master, and the `protected_branches` array of the
#      repository's harness.toml (read through conf.awk; standing branches a repository keeps);
#   2. the local branch exists;
#   3. a pull request is merged on GitHub, and its head is the local tip or its history proves
#      that every local branch commit was included, even under another head branch name; or
#      the tip is an ancestor of origin/main and no pull request is open from the branch;
#   4. if a worktree has the branch checked out: it is not the current directory, and
#      Git reports no local changes except verified ignored Finder data, generated Python
#      environments, bytecode caches or any empty `.claude/.cc-writes` folder a Claude Code
#      session leaves. Git itself removes the verified worktree, including these artifacts.
#      A detached worktree passes checks 3 and 4 with its HEAD as the tip.
# Then the worktree is removed (`git worktree remove`, no --force) and the branch is deleted
# (forced, which is safe after check 3).
#
# Branches are handled one by one; one refusal does not stop the others. Exit 0 when nothing was
# refused (every named branch pruned, or would be with --dry-run), 1 when at least one branch was
# refused, 2 on a usage error or a repository it cannot read. The last three lines follow the
# core's output rule (done: / left for PA: / next:). Needs `gh` with a token in the environment:
# the gh-token.sh wrapper provides one.
#
# Local only: the branch on GitHub is never touched. GitHub deletes it at merge only when the
# repository setting "Automatically delete head branches" is on; otherwise it stays on GitHub
# until PA deletes it (the PR page's "Delete branch" button).
set -euo pipefail

here_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# The path PA or an agent types to run this script again: .harness/… in a consumer, harness/… here.
self_name="$(basename "$here_dir")/$(basename "${BASH_SOURCE[0]}")"

say() { printf 'git-prune-merged: %s\n' "$*"; }
refuse() { printf 'git-prune-merged: KEEP %s: %s\n' "$1" "$2" >&2; }

# The output rule's three lines, on stdout (or stderr for a usage error).
# shellcheck disable=SC1091 # Installed beside the script in both core layouts.
source "$here_dir/lib/ending.sh"

# Empty outside an agent sandbox; otherwise its name, and worktree removal is refused (issue #203).
sandbox=$(agent_sandbox)

# A usage error or an unreadable repository: nothing was looked at, nothing changed. Exit 2.
stop() {
  say "$1"
  ending "refused; nothing changed" "nothing" "${2:-/dev-delete-merged-branches <branch>…, or --all}" >&2
  exit 2
}

usage() {
  printf 'usage: %s [--dry-run] [BRANCH | --worktree PATH]... | [--dry-run] --all\n' "$self_name" >&2
  ending "refused; nothing changed" "nothing" "/dev-delete-merged-branches <branch>…, or --all" >&2
  exit 2
}

dry_run=0
all=0
branches=()
worktrees=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) dry_run=1 ;;
    --all) all=1 ;;
    --worktree)
      # An option here means the path was forgotten; swallowing --dry-run would delete for real.
      case "${2:-}" in "" | -*) say "--worktree needs a path (./-name for one that starts with a dash)"; usage ;; esac
      worktrees+=("$2"); shift ;;
    -h | --help) usage ;;
    -*) say "unknown option $1"; usage ;;
    *) branches+=("$1") ;;
  esac
  shift
done
if [ "$all" = 1 ]; then
  [ "$((${#branches[@]} + ${#worktrees[@]}))" -eq 0 ] || { say "--all takes no branch or worktree names"; usage; }
else
  [ "$((${#branches[@]} + ${#worktrees[@]}))" -gt 0 ] || usage
fi

top=$(git rev-parse --show-toplevel 2>/dev/null && printf '.') || stop "not inside a git repository"
top=${top%$'\n.'}

# Protected names: the two defaults plus the repository's own standing branches. A harness.toml
# that conf.awk refuses stops the run: a typo there must not unprotect a branch.
protected=$(protected_branch_names "$here_dir" "$top") ||
  stop "harness.toml is refused (line above)" "fix harness.toml, then /dev-delete-merged-branches"

# owner/name from the origin remote: https://github.com/o/n(.git) or git@github.com:o/n(.git)
origin_url=$(git remote get-url origin 2>/dev/null) || stop "no origin remote"
[ -n "$origin_url" ] || stop "no origin remote"
repo_slug=$(github_origin merged)
[ -n "$repo_slug" ] || stop "origin is not a GitHub remote"

commit_change() {
  git diff-tree --no-commit-id --raw --no-abbrev --no-renames --no-relative \
    --ignore-submodules=none -r "$1" "$2"
}

# Prove a rewritten local history against an ordered prefix of the merged PR, comparing
# every commit so that a local-only change followed by a revert cannot pass. Returns 2 when GitHub
# or its PR ref could not be read, 1 for any other lack of proof.
rebased_pr_matches() (
  export GIT_NO_REPLACE_OBJECTS=1
  local number=$1 head=$2 local_tip=$3 commits=$4 first pr_parent pr_commit
  local local_parent local_commits local_commit local_change pr_change
  [[ "$number" =~ ^[0-9]+$ && "$head" =~ ^[0-9a-f]{40}$ ]] || return 1
  if [ "$commits" = - ]; then # More commits than the batched read returns.
    commits=$(gh api --paginate "repos/$repo_slug/pulls/$number/commits?per_page=100" \
      --jq '.[].sha') || return 2
  else
    commits=${commits//,/$'\n'}
  fi
  first=${commits%%$'\n'*}
  [[ "$first" =~ ^[0-9a-f]{40}$ ]] || return 1
  # Require the exact head reported for the merged PR.
  if ! git cat-file -e "$head^{commit}" 2>/dev/null; then
    fetch_pr_objects "refs/pull/$number/head" || return 2
  fi
  pr_parent=$(git rev-parse --verify "$first^") || return 1
  local_parent=$(git merge-base "$local_tip" "$pr_parent") || return 1
  local_commits=$(git rev-list --reverse "$local_parent..$local_tip") || return 1
  [ -n "$local_commits" ] || return 1

  while IFS= read -r pr_commit; do
    [[ "$pr_commit" =~ ^[0-9a-f]{40}$ ]] || return 1
    # Check the complete PR chain, even after reaching the local tip. Missing pages,
    # merges or a head changed between requests cannot establish equivalence.
    [ "$(git rev-list --parents -n 1 "$pr_commit")" = "$pr_commit $pr_parent" ] || return 1
    if IFS= read -r local_commit <&3; then
      [ "$(git rev-list --parents -n 1 "$local_commit")" = "$local_commit $local_parent" ] || return 1
      if [ "$local_commit" != "$pr_commit" ]; then
        local_change=$(commit_change "$local_parent" "$local_commit") || return 1
        pr_change=$(commit_change "$pr_parent" "$pr_commit") || return 1
        [ -n "$local_change" ] && [ -n "$pr_change" ] || return 1
        if [ "$local_change" != "$pr_change" ]; then
          # A rebase may keep the same change on top of edits elsewhere in a file.
          # Matching paths alone is insufficient and a patch may apply at another
          # occurrence of the same context. Require both exact resulting trees.
          [ "$(cut -f 2- < <(printf '%s\n' "$local_change"))" = "$(cut -f 2- < <(printf '%s\n' "$pr_change"))" ] || return 1
          # A rebase over edits next to the change defeats the replay; the shared module then
          # looks for the same authored commit with the same changes in the same places (#357).
          changes_replay "$local_parent" "$local_commit" "$pr_parent" "$pr_commit" ||
            same_rebased_commit "$local_parent" "$local_commit" "$pr_parent" "$pr_commit" || return 1
        fi
      fi
      local_parent=$local_commit
    fi
    pr_parent=$pr_commit
  done < <(printf '%s\n' "$commits") 3< <(printf '%s\n' "$local_commits")
  [ "$local_parent" = "$local_tip" ] && [ "$pr_parent" = "$head" ]
)

# GitHub's hidden PR refs survive branch deletion. Fetch their objects without updating
# refs, tags or FETCH_HEAD.
fetch_pr_objects() {
  git fetch --quiet --no-tags --no-prune --no-prune-tags --no-recurse-submodules --no-auto-maintenance \
    --no-write-fetch-head --refmap= origin "$@"
}

# likely_prs TIP CANDIDATES: the candidates worth the full proof. The proof pairs the local
# tip with one commit of the PR: the same commit, or one that changes exactly the same paths.
# So a PR without such a commit cannot match, and one Git process tells for all of them.
# This only ever drops candidates, never proves one; when it cannot tell, it keeps them all.
likely_prs() {
  local tip=$1 candidates=$2 missing number paths
  local -a refs=()
  missing=$(cut -d ' ' -f 2 < <(printf '%s\n' "$candidates") | git cat-file --batch-check) || {
    printf '%s\n' "$candidates"; return
  }
  while read -r number; do
    [ -z "$number" ] || refs+=("refs/pull/$number/head")
  done < <(awk 'NR == FNR { if ($2 == "missing") missing[$1]; next } $2 in missing { print $1 }' \
    <(printf '%s\n' "$missing") <(printf '%s\n' "$candidates"))
  if [ "${#refs[@]}" -gt 0 ] && ! fetch_pr_objects "${refs[@]}" 2>/dev/null; then
    printf '%s\n' "$candidates"; return
  fi
  paths=$({ printf '%s\n' "$tip"; awk '$3 != "-" { gsub(",", "\n", $3); print $3 }' < <(printf '%s\n' "$candidates"); } |
    git diff-tree --stdin -r --name-only --no-renames --no-relative --ignore-submodules=none 2>/dev/null) || {
    printf '%s\n' "$candidates"; return
  }
  # diff-tree prints each commit's ID, then its paths. A commit listed twice counts once.
  awk -v tip="$tip" '
    NR == FNR {
      if (length($0) == 40 && $0 ~ /^[0-9a-f]+$/) { commit = ($0 in paths) ? "" : $0; if (commit) paths[commit] = "" }
      else if (commit) paths[commit] = paths[commit] "\n" $0
      next
    }
    $3 == "-" { print; next }
    {
      count = split($3, commits, ",")
      for (i = 1; i <= count; i++)
        if (commits[i] == tip || (paths[tip] != "" && paths[commits[i]] == paths[tip])) { print; next }
    }' <(printf '%s\n' "$paths") <(printf '%s\n' "$candidates")
}

# Apply each patch to the other commit's parent in a disposable index. Git apply
# preserves whitespace and refuses conflicts; the worktrees and real index stay untouched.
changes_replay() (
  local index_dir
  index_dir=$(mktemp -d "${TMPDIR:-/tmp}/git-prune-merged.XXXXXX") || return 1
  trap 'rm -f "$index_dir/index" "$index_dir/index.lock"; rmdir "$index_dir"' EXIT
  export GIT_INDEX_FILE="$index_dir/index"
  cd "$top" || return 1
  patch_replays "$1" "$2" "$3" "$4" && patch_replays "$3" "$4" "$1" "$2"
)

patch_replays() {
  local expected actual
  expected=$(git rev-parse --verify "$4^{tree}") || return 1
  git -c core.splitIndex=false read-tree --reset "$3" || return 1
  git diff --no-ext-diff --no-textconv --no-renames --no-relative --ignore-submodules=none \
    --binary --full-index --unified=3 --no-color --submodule=short \
    --src-prefix=a/ --dst-prefix=b/ "$1" "$2" |
    git -c core.splitIndex=false apply --cached --no-ignore-whitespace --whitespace=nowarn - || return 1
  actual=$(git -c core.splitIndex=false write-tree) || return 1
  [ "$actual" = "$expected" ]
}

if [ "$all" = 1 ]; then
  names=$(local_branch_records --names | awk '{ sub(/^refs\/heads\//, "", $1); print $1 }') || stop "cannot enumerate branches"
  while IFS= read -r b; do
    [ -n "$b" ] || continue
    is_protected_branch "$protected" "$b" && continue
    branches+=("$b")
  done < <(printf '%s\n' "$names")
fi

# other_prs TIP [BRANCH]: set other_heads to the match_pr candidates among every merged PR, except
# those of head branch BRANCH. Fails when the list cannot be read. Call it in this shell, not in a
# substitution: the pages read stay loaded for the next target.
other_heads=""
other_prs() {
  local authored since
  other_heads=""
  # A PR last updated before the tip was authored cannot contain it (one day allows for clock
  # skew). Work committed anew after its PR merged is therefore kept, never deleted.
  authored=$(git show -s --no-show-signature --format=%at "$1") && since=$((authored - 86400)) || return 1
  load_merged_prs "$repo_slug" "$since" || return 1
  # shellcheck disable=SC2154 # Assigned by load_merged_prs.
  other_heads=$(awk -v branch="${2:-}" -v since="$since" 'NF && $3 != branch && $5 >= since { print $1, $2, $4 }' < <(printf '%s\n' "$merged_prs"))
  [ -z "$other_heads" ] || other_heads=$(likely_prs "$1" "$other_heads")
}

# match_pr CANDIDATES TIP [LABEL]: CANDIDATES has "<number> <head oid> <commits>" lines. Print the
# proof that one of them contains the tip. Without one, returns 2 when a candidate could not be
# read, else 1.
match_pr() {
  local candidates=$1 candidate_tip=$2 label=${3:-} number oid commits result unread=1
  while read -r number oid _; do
    if [ "$oid" = "$candidate_tip" ]; then
      printf 'PR #%s merged at %s%s\n' "$number" "${candidate_tip:0:7}" "$label"
      return 0
    fi
  done < <(printf '%s\n' "$candidates")
  while read -r number oid commits; do
    result=0
    rebased_pr_matches "$number" "$oid" "$candidate_tip" "$commits" 2>/dev/null || result=$?
    [ "$result" != 2 ] || unread=2
    if [ "$result" = 0 ]; then
      printf 'PR #%s merged%s; equivalent commit changes through local tip %s\n' "$number" "$label" "${candidate_tip:0:7}"
      return 0
    fi
  done < <(printf '%s\n' "$candidates")
  return "$unread"
}

here=$(cd -P . && printf '%s.' "$PWD")
here=${here%.}
status=0
pruned=()
kept=()
# Arguments of the verified targets whose removal was refused up front in the agent sandbox (issue
# #203) or failed (`git worktree remove`, a stale record or the ref delete). The ending gives the
# exact command to run outside the sandbox: the agent runs it with the sandbox off for one call,
# or PA in a terminal.
blocked=()
blocked_count=0
inspection=()
inspection_step=""
open=0
recent=0
noted=0
# 1 when the current target has no commits to lose and --all chose it, so that someone still using
# it is information. A failed check is always a failure of the run.
lenient=0
# Inputs of the shared history check: whether a branch's only proof is that it has no commits beyond
# origin/main, and the tips this run proved. A deleted branch no longer reaches its commits, but a
# later target whose history holds them loses nothing, in the preview or the real run.
cleanup_no_commits=0
cleanup_proven=()

# Report a target that stays, and why. NAME is a branch, or `--worktree <quoted path>`.
keep() { refuse "$1" "$2"; status=1; kept+=("$1"); }
# The same, without failing the run.
note() { refuse "$1" "$2"; noted=$((noted + 1)); }

# keep() for a verified target whose removal can succeed outside the sandbox. The rest are the
# script arguments that name it.
block() {
  keep "$1" "$2"; shift 2
  blocked+=("$@"); blocked_count=$((blocked_count + 1))
}

# Leave a target alone in --all while a session may be starting in it.
skip_recent() {
  recent=$((recent + 1))
  # shellcheck disable=SC2154 # recent_note is the shared module's wording.
  say "skipped $1 ($2): $recent_note; to check and remove it now: $(cleanup_command "$top" "$here_dir" git-prune-merged.sh "${@:3}")"
}

# A detached CHECKOUT holds its commit, which check_cleanup_worktree compares itself.
tip_unchanged() {
  case "$1" in detached:*) return 0 ;; esac
  [ "$(git rev-parse --verify "$1")" = "$2" ]
}

# Check and remove one proven target: its worktree WT ("" for none), then its branch if CHECKOUT
# (see lib/branch-cleanup.sh) is one. TIP is the proven commit and MATCH the proof, for the output.
# The remaining arguments name the target in a rerun. Every refusal is recorded; always returns 0.
clean_target() {
  local name=$1 checkout=$2 tip=$3 wt=$4 match=$5 changes artifacts remaining
  shift 5
  # shellcheck disable=SC2154 # Output variables assigned by the shared eligibility function.
  if ! check_cleanup_worktree "$here_dir" "$wt" "$checkout" "$here" allow; then
    # shellcheck disable=SC2154
    if [ "$cleanup_only_history" = 1 ]; then
      cleanup_reason="$cleanup_reason; $(removal_step "$here" "$tip" "$wt")"
      if [ "$all" = 1 ]; then lenient=1; fi # PA has the exact commands, as for an unmerged one
    fi
    # shellcheck disable=SC2154
    if [ "$lenient" = 1 ] && [ "$cleanup_in_use" = 1 ]; then note "$name" "$cleanup_reason"; else keep "$name" "$cleanup_reason"; fi
    return 0
  fi
  # shellcheck disable=SC2154
  changes=$cleanup_changes artifacts=$cleanup_artifacts
  cleanup_proven+=("$tip")
  if ! tip_unchanged "$checkout" "$tip"; then keep "$name" "tip changed during verification"; return 0; fi
  if [ "$dry_run" = 1 ]; then
    say "would prune $name ($match)${wt:+, removing worktree $wt}${artifacts:+ with $artifacts}${wt:+${sandbox:+ (outside $sandbox only)}}"
    pruned+=("$name"); return 0
  fi
  if [ -n "$wt" ] && [ -d "$wt" ]; then
    if ! check_cleanup_worktree "$here_dir" "$wt" "$checkout" "$here" allow "$changes"; then
      keep "$name" "$cleanup_reason"; return 0
    fi
    if ! tip_unchanged "$checkout" "$tip"; then keep "$name" "tip changed during verification"; return 0; fi
    # shellcheck disable=SC2154 # cleanup_recovery is assigned by the removal helper.
    if ! remove_cleanup_worktree "$wt" "$here_dir" "$checkout" "$here"; then
      if [ "$cleanup_recovery" = inspect ]; then
        keep "$name" "$cleanup_reason; $(cleanup_handoff_note inspect)"
        inspection+=("$name")
        [ -n "$inspection_step" ] || inspection_step=$(cleanup_inspection_step "$top" "$wt")
      else
        block "$name" "$cleanup_reason" "$@"
      fi
      return 0
    fi
  elif [ -n "$wt" ]; then
    # The directory is already gone; drop its stale record, and only that one: another missing
    # worktree's record can be the last reference to its commits. The agent sandbox keeps
    # .git/worktrees read-only, so the record is checked below.
    git worktree remove "$wt" || true
  fi
  remaining=$(registered_worktree "$checkout" "$wt") || {
    keep "$name" "cannot verify remaining worktrees"; return 0
  }
  if [ -n "$wt" ] && [ ! -d "$wt" ] && [ "$remaining" = "$wt." ]; then
    # A half-removed worktree, for example after `git worktree remove` deleted the directory in the
    # sandbox and then failed on the record: PA's terminal can drop the record and the branch.
    block "$name" "the record of removed worktree $wt could not be dropped" "$@"; return 0
  fi
  if [ "$remaining" != . ]; then keep "$name" "branch is checked out"; return 0; fi
  # Compare and delete in one ref transaction. A concurrent commit must survive.
  case "$checkout" in
    refs/heads/*)
      git update-ref --no-deref -d "$checkout" "$tip" || { block "$name" "could not delete verified tip" "$@"; return 0; } ;;
  esac
  say "pruned $name ($match)${wt:+, worktree $wt removed}${artifacts:+ with $artifacts}"
  pruned+=("$name")
}

# Detached worktrees: all linked ones, or those named, as path and CHECKOUT pairs. They come before
# the branches: a branch still reaches the commits its former worktree has in its HEAD history.
detached=()
# The loops below read Git through process substitution, which hides its failure.
if ! git worktree list --porcelain >/dev/null; then
  keep "detached worktrees" "cannot read worktree registrations"
elif [ "$all" = 1 ]; then
  while IFS= read -r -d '' wt && IFS= read -r -d '' checkout; do
    detached+=("$wt" "$checkout")
  done < <(detached_worktrees)
fi
for wt in ${worktrees[@]+"${worktrees[@]}"}; do
  # Git registers the physical path; a directory that is gone can only be named literally.
  if physical=$(cd -P -- "$wt" 2>/dev/null && printf '%s.' "$PWD"); then wt=${physical%.}; fi
  checkout=""
  while IFS= read -r -d '' path && IFS= read -r -d '' found; do
    if [ "$path" = "$wt" ]; then checkout=$found; fi
  done < <(detached_worktrees)
  if [ -n "$checkout" ]; then
    detached+=("$wt" "$checkout")
  else
    keep "--worktree $(printf '%q' "$wt")" "not a linked worktree with a detached HEAD; name its branch instead if it has one"
  fi
done

set -- ${detached[@]+"${detached[@]}"}
while [ "$#" -gt 0 ]; do
  wt=$1 checkout=$2
  shift 2
  lenient=0
  tip=${checkout#detached:}
  name="--worktree $(printf '%q' "$wt")"
  if in_origin_main "$tip"; then
    match="detached at ${tip:0:7}, no commits beyond origin/main"
    lenient=$all
  elif [ "$all" = 1 ] && recently_used "$checkout" "$wt"; then
    # Before the search below, which reads the merged pull requests.
    skip_recent "$name" "detached at ${tip:0:7}" --worktree "$wt"; continue
  elif ! other_prs "$tip"; then
    keep "$name" "could not list merged pull requests"; continue
  elif result=0; match=$(match_pr "$other_heads" "$tip") || result=$?; [ "$result" = 0 ]; then
    match="detached; $match"
  elif [ "$result" = 2 ]; then
    keep "$name" "detached at ${tip:0:7}: could not read every merged pull request to look for its commit"; continue
  else
    reason="detached at ${tip:0:7}: neither a merged pull request nor origin/main accounts for its commit; $(detached_review_step "$here" "$here_dir" "$wt" "$tip")"
    if [ "$all" = 1 ]; then note "$name" "$reason"; else keep "$name" "$reason"; fi
    continue
  fi
  if recently_used "$checkout" "$wt"; then
    if [ "$all" = 1 ]; then skip_recent "$name" "$match" --worktree "$wt"; continue; fi
    match="$match; $recent_note"
  fi
  clean_target "$name" "$checkout" "$tip" "$wt" "$match" --worktree "$wt"
done

# Every branch's own PRs, read once for the whole run (#355).
pr_records="" pr_error=""
if [ "${#branches[@]}" -gt 0 ]; then
  pr_records=$(branch_pr_records "$repo_slug" "${branches[@]}" 2>&1) || {
    pr_error=$(printf '%s' "$pr_records" | tr '\n' ' ' | cut -c 1-300)
    pr_error=${pr_error:-gh failed without a message} # A silent failure is not "no pull request".
  }
fi

for b in ${branches[@]+"${branches[@]}"}; do
  lenient=0 cleanup_no_commits=0
  if is_protected_branch "$protected" "$b"; then keep "$b" "protected branch name"; continue; fi

  if ! is_local_branch "$b" || ! tip=$(git rev-parse --verify -q "refs/heads/$b^{commit}"); then
    keep "$b" "no such local branch"; continue
  fi
  if target=$(git symbolic-ref -q "refs/heads/$b"); then
    if [ "$all" = 1 ]; then note "$b" "alias of $target"; else keep "$b" "alias of $target"; fi
    continue
  fi

  # Every merged PR whose head branch is this one; a reused name can have several.
  if [ -n "$pr_error" ]; then keep "$b" "could not ask GitHub ($pr_error)"; continue; fi
  heads=$(awk -v branch="$b" '$1 == "MERGED" && $2 == branch { print $3, $4, $5 }' < <(printf '%s\n' "$pr_records"))
  if ! match=$(match_pr "$heads" "$tip"); then
    # Preserve a local branch still in use by an open PR before looking at main or other names.
    active=$(awk -v branch="$b" '$1 == "OPEN" && $2 == branch { print $3; exit }' < <(printf '%s\n' "$pr_records"))
    if [ -n "$active" ]; then
      if [ "$all" = 1 ]; then open=$((open + 1)); continue; fi
      keep "$b" "open pull request #$active"; continue
    fi
    if in_origin_main "$tip"; then
      cleanup_no_commits=1 match="no commits beyond origin/main"
    else
      if ! other_prs "$tip" "$b"; then
        keep "$b" "could not list merged pull requests from other branches"; continue
      fi
      if ! match=$(match_pr "$other_heads" "$tip" " from another branch"); then
        if [ -z "$heads" ]; then
          if [ "$all" = 1 ]; then open=$((open + 1)); continue; fi
          keep "$b" "no merged pull request matches this branch"
        else
          keep "$b" "local tip ${tip:0:7} is not the last commit of any merged PR from it, and its full commit history could not be matched"
        fi
        continue
      fi
    fi
  fi
  wt=$(registered_worktree "refs/heads/$b") || { keep "$b" "cannot read unambiguous worktree registrations"; continue; }
  wt=${wt%.}
  if [ "$cleanup_no_commits" = 1 ]; then
    lenient=$all
    if recently_used "refs/heads/$b" "$wt"; then
      if [ "$all" = 1 ]; then skip_recent "$b" "$match" "$b"; continue; fi
      match="$match; $recent_note"
    fi
  fi
  clean_target "$b" "refs/heads/$b" "$tip" "$wt" "$match" "$b"
done

# Summary under the output rule. Names are joined with ", " for one readable line each.
join() { local IFS=,; printf '%s' "$*" | sed 's/,/, /g'; }
verb="pruned"; [ "$dry_run" = 0 ] || verb="would prune"
if [ "${#pruned[@]}" -gt 0 ]; then done_line="$verb ${#pruned[@]}: $(join "${pruned[@]}")"; else done_line="nothing pruned"; fi
[ "${#kept[@]}" -eq 0 ] || done_line="$done_line; kept ${#kept[@]}: $(join "${kept[@]}")"
[ "$open" -eq 0 ] || done_line="$done_line; $open without a merged pull request, left alone"
[ "$recent" -eq 0 ] || done_line="$done_line; $recent changed in the last 24 hours, left alone"
[ "$noted" -eq 0 ] || done_line="$done_line; $noted left alone with a KEEP line"
if [ "${#inspection[@]}" -gt 0 ]; then
  left="$(cleanup_handoff_note inspect): $(join "${inspection[@]}")"
  next=$inspection_step
elif [ "$blocked_count" -gt 0 ]; then
  # The exact command to run outside the agent sandbox (the agent runs it with the sandbox off, or
  # PA in a terminal), from the main checkout, as the agent's bot when known.
  left=$(cleanup_handoff_note)
  [ "$((${#kept[@]} + noted))" -eq "$blocked_count" ] || left="$left; decide each other KEEP line above"
  next=$(cleanup_command "$top" "$here_dir" git-prune-merged.sh "${blocked[@]}")
elif [ "${#kept[@]}" -gt 0 ]; then
  left="decide each KEEP line above (commit or discard the work, or keep the branch)"
  next="fix what a KEEP line names, then /dev-delete-merged-branches <branch>"
elif [ "$dry_run" = 1 ] && [ "${#pruned[@]}" -gt 0 ]; then
  left="nothing"
  next="/dev-delete-merged-branches $(printf '%s ' "${pruned[@]}" | sed 's/ $//') (without --dry-run)"
else
  left="nothing"
  next="/dev-status"
fi
if [ "$left" = nothing ] && [ "$noted" -gt 0 ]; then left="decide each KEEP line above"; fi
ending "$done_line" "$left" "$next"
exit "$status"
