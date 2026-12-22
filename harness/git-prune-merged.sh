#!/usr/bin/env bash
# git-prune-merged.sh: delete local branches whose pull request is merged, with their worktrees,
# after checking that nothing would be lost. Core file (24g row H1); the skill
# /dev-delete-merged-branches wraps it, and `./dev update-local-repo` runs it with --all.
#
# Why: every repository squash-merges, so git never sees a merged branch as merged; `git branch -d`
# refuses it and only a forced delete works. The core guard refuses a forced delete from agent
# sessions on purpose: it cannot tell a merged branch from unmerged work. This script is the narrow
# way through: it deletes a branch only when GitHub proves the work landed.
#
# Usage (from the main checkout, never from inside the worktree being removed):
#   .harness/gh-token.sh <bot> -- .harness/git-prune-merged.sh [--dry-run] BRANCH...
#   .harness/gh-token.sh <bot> -- .harness/git-prune-merged.sh [--dry-run] --all
# (in the workshop the paths are harness/…). --all considers every local branch: a branch
# with no matching merged PR is skipped quietly, while a refusal for a verified merge is reported
# as for a named branch.
#
# For each branch, every check must pass, or the branch is left alone:
#   1. the name is not protected: main, master, and the `protected_branches` array of the
#      repository's harness.toml (read through conf.awk; standing branches a repository keeps);
#   2. the local branch exists;
#   3. a pull request is merged on GitHub, and its head is the local tip or its history proves
#      that every local branch commit was included, even under another head branch name;
#   4. if a worktree has the branch checked out: it is not the current directory, and
#      Git reports no local changes except verified ignored Finder data, generated Python
#      environments, bytecode caches or any empty `.claude/.cc-writes` folder a Claude Code
#      session leaves. Git itself removes the verified worktree, including these artifacts.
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
  printf 'usage: %s [--dry-run] BRANCH... | [--dry-run] --all\n' "$self_name" >&2
  ending "refused; nothing changed" "nothing" "/dev-delete-merged-branches <branch>…, or --all" >&2
  exit 2
}

dry_run=0
all=0
branches=()
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=1 ;;
    --all) all=1 ;;
    -h | --help) usage ;;
    -*) say "unknown option $arg"; usage ;;
    *) branches+=("$arg") ;;
  esac
done
if [ "$all" = 1 ]; then
  [ "${#branches[@]}" -eq 0 ] || { say "--all takes no branch names"; usage; }
else
  [ "${#branches[@]}" -gt 0 ] || usage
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

# Prove a rewritten local history against an ordered prefix of the merged PR, comparing
# every commit so that a local-only change followed by a revert cannot pass.
rebased_pr_matches() (
  export GIT_NO_REPLACE_OBJECTS=1
  local number=$1 head=$2 local_tip=$3 commits=$4 first pr_parent pr_commit
  local local_parent local_commits local_commit local_change pr_change
  [[ "$number" =~ ^[0-9]+$ && "$head" =~ ^[0-9a-f]{40}$ ]] || return 1
  if [ "$commits" = - ]; then # More commits than the batched read returns.
    commits=$(gh api --paginate "repos/$repo_slug/pulls/$number/commits?per_page=100" \
      --jq '.[].sha') || return 1
  else
    commits=${commits//,/$'\n'}
  fi
  first=${commits%%$'\n'*}
  [[ "$first" =~ ^[0-9a-f]{40}$ ]] || return 1
  # Require the exact head reported for the merged PR.
  if ! git cat-file -e "$head^{commit}" 2>/dev/null; then
    fetch_pr_objects "refs/pull/$number/head" || return 1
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
          changes_replay "$local_parent" "$local_commit" "$pr_parent" "$pr_commit" || return 1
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

commit_change() {
  git diff-tree --no-commit-id --raw --no-abbrev --no-renames --no-relative \
    --ignore-submodules=none -r "$1" "$2"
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

# match_pr CANDIDATES TIP [LABEL]: CANDIDATES has "<number> <head oid> <commits>" lines.
match_pr() {
  local candidates=$1 candidate_tip=$2 label=${3:-} number oid commits
  while read -r number oid _; do
    if [ "$oid" = "$candidate_tip" ]; then
      printf 'PR #%s merged at %s%s\n' "$number" "${candidate_tip:0:7}" "$label"
      return 0
    fi
  done < <(printf '%s\n' "$candidates")
  while read -r number oid commits; do
    if rebased_pr_matches "$number" "$oid" "$candidate_tip" "$commits" 2>/dev/null; then
      printf 'PR #%s merged%s; equivalent commit changes through local tip %s\n' "$number" "$label" "${candidate_tip:0:7}"
      return 0
    fi
  done < <(printf '%s\n' "$candidates")
  return 1
}

here=$(cd -P . && printf '%s.' "$PWD")
here=${here%.}
status=0
pruned=()
kept=()
# Verified branches whose removal was refused up front in the agent sandbox (issue #203) or failed
# (`git worktree remove`, a stale record or the ref delete). The ending gives the exact command to
# run outside the sandbox: the agent runs it with the sandbox off for one call, or PA in a terminal.
blocked=()
inspection=()
inspection_step=""
open=0

# Every branch's own PRs, read once for the whole run (#355).
pr_records="" pr_error=""
if [ "${#branches[@]}" -gt 0 ]; then
  pr_records=$(branch_pr_records "$repo_slug" "${branches[@]}" 2>&1) || {
    pr_error=$(printf '%s' "$pr_records" | tr '\n' ' ' | cut -c 1-300)
    pr_error=${pr_error:-gh failed without a message} # A silent failure is not "no pull request".
  }
fi

for b in ${branches[@]+"${branches[@]}"}; do
  if is_protected_branch "$protected" "$b"; then
    refuse "$b" "protected branch name"; status=1; kept+=("$b"); continue
  fi

  tip=$(git rev-parse --verify -q "refs/heads/$b^{commit}") || {
    refuse "$b" "no such local branch"; status=1; kept+=("$b"); continue
  }

  # Every merged PR whose head branch is this one; a reused name can have several.
  if [ -n "$pr_error" ]; then
    refuse "$b" "could not ask GitHub ($pr_error)"; status=1; kept+=("$b"); continue
  fi
  heads=$(awk -v branch="$b" '$1 == "MERGED" && $2 == branch { print $3, $4, $5 }' < <(printf '%s\n' "$pr_records"))
  if ! match=$(match_pr "$heads" "$tip"); then
    # Preserve a local branch still in use by an open PR before looking under other names.
    active=$(awk -v branch="$b" '$1 == "OPEN" && $2 == branch { print $3; exit }' < <(printf '%s\n' "$pr_records"))
    if [ -n "$active" ]; then
      if [ "$all" = 1 ]; then open=$((open + 1)); continue; fi
      refuse "$b" "open pull request #$active"; status=1; kept+=("$b"); continue
    fi
    # A tip already in origin/main has no commit of its own for another branch's PR to account for.
    other_heads=""
    if ! git merge-base --is-ancestor "$tip" refs/remotes/origin/main 2>/dev/null; then
      # A PR last updated before the tip was authored cannot contain it (one day allows for clock
      # skew). Work committed anew after its PR merged is therefore kept, never deleted.
      if ! authored=$(git show -s --format=%at "$tip") || ! since=$((authored - 86400)) ||
        ! load_merged_prs "$repo_slug" "$since"; then
        refuse "$b" "could not list merged pull requests from other branches"; status=1; kept+=("$b"); continue
      fi
      # shellcheck disable=SC2154 # Assigned by load_merged_prs.
      other_heads=$(awk -v branch="$b" -v since="$since" 'NF && $3 != branch && $5 >= since { print $1, $2, $4 }' < <(printf '%s\n' "$merged_prs"))
      [ -z "$other_heads" ] || other_heads=$(likely_prs "$tip" "$other_heads")
    fi
    if ! match=$(match_pr "$other_heads" "$tip" " from another branch"); then
      if [ -z "$heads" ]; then
        if [ "$all" = 1 ]; then open=$((open + 1)); continue; fi
        refuse "$b" "no merged pull request matches this branch"
      else
        refuse "$b" "local tip ${tip:0:7} is not the last commit of any merged PR from it, and its full commit history could not be matched"
      fi
      status=1; kept+=("$b"); continue
    fi
  fi

  wt=$(registered_worktree "refs/heads/$b") || {
    refuse "$b" "cannot read unambiguous worktree registrations"; status=1; kept+=("$b"); continue
  }
  wt=${wt%.}
  # shellcheck disable=SC2154 # Output variables assigned by the shared eligibility function.
  if ! check_cleanup_worktree "$here_dir" "$wt" "refs/heads/$b" "$here" allow; then
    refuse "$b" "$cleanup_reason"; status=1; kept+=("$b"); continue
  fi
  # shellcheck disable=SC2154
  changes=$cleanup_changes artifacts=$cleanup_artifacts

  if [ "$(git rev-parse --verify "refs/heads/$b")" != "$tip" ]; then
    refuse "$b" "tip changed during verification"; status=1; kept+=("$b"); continue
  fi
  if [ "$dry_run" = 1 ]; then
    say "would prune $b ($match)${wt:+, removing worktree $wt}${artifacts:+ with $artifacts}${wt:+${sandbox:+ (outside $sandbox only)}}"
    pruned+=("$b")
    continue
  fi
  if [ -n "$wt" ] && [ -d "$wt" ]; then
    if ! check_cleanup_worktree "$here_dir" "$wt" "refs/heads/$b" "$here" allow "$changes"; then
      refuse "$b" "$cleanup_reason"; status=1; kept+=("$b"); continue
    fi
    if [ "$(git rev-parse --verify "refs/heads/$b")" != "$tip" ]; then
      refuse "$b" "tip changed during verification"; status=1; kept+=("$b"); continue
    fi
    # shellcheck disable=SC2154 # cleanup_recovery is assigned by the removal helper.
    if ! remove_cleanup_worktree "$wt" "$here_dir" "refs/heads/$b" "$here"; then
      status=1; kept+=("$b")
      if [ "$cleanup_recovery" = inspect ]; then
        refuse "$b" "$cleanup_reason; $(cleanup_handoff_note inspect)"
        inspection+=("$b")
        [ -n "$inspection_step" ] || inspection_step=$(cleanup_inspection_step "$top" "$wt")
      else
        refuse "$b" "$cleanup_reason"; blocked+=("$b")
      fi
      continue
    fi
  elif [ -n "$wt" ]; then
    # The directory is already gone; drop its stale record. Git reports nothing when it cannot
    # (the agent sandbox keeps .git/worktrees read-only), so the record is checked below.
    git worktree prune || true
  fi
  # Compare and delete in one ref transaction. A concurrent commit must survive.
  remaining=$(registered_worktree "refs/heads/$b") || {
    refuse "$b" "cannot verify remaining worktrees"; status=1; kept+=("$b"); continue
  }
  if [ -n "$wt" ] && [ ! -d "$wt" ] && [ "$remaining" = "$wt." ]; then
    # A half-removed worktree, for example after `git worktree remove` deleted the directory in the
    # sandbox and then failed on the record: PA's terminal can drop the record and the branch.
    refuse "$b" "the record of removed worktree $wt could not be dropped"
    status=1; kept+=("$b"); blocked+=("$b"); continue
  fi
  if [ "$remaining" != . ]; then
    refuse "$b" "branch is checked out"; status=1; kept+=("$b"); continue
  fi
  git update-ref -d "refs/heads/$b" "$tip" || {
    refuse "$b" "could not delete verified tip"; status=1; kept+=("$b"); blocked+=("$b"); continue
  }
  say "pruned $b ($match)${wt:+, worktree $wt removed}${artifacts:+ with $artifacts}"
  pruned+=("$b")
done

# Summary under the output rule. Names are joined with ", " for one readable line each.
join() { local IFS=,; printf '%s' "$*" | sed 's/,/, /g'; }
verb="pruned"; [ "$dry_run" = 0 ] || verb="would prune"
if [ "${#pruned[@]}" -gt 0 ]; then done_line="$verb ${#pruned[@]}: $(join "${pruned[@]}")"; else done_line="nothing pruned"; fi
[ "${#kept[@]}" -eq 0 ] || done_line="$done_line; kept ${#kept[@]}: $(join "${kept[@]}")"
[ "$open" -eq 0 ] || done_line="$done_line; $open without a merged pull request, left alone"
if [ "${#inspection[@]}" -gt 0 ]; then
  left="$(cleanup_handoff_note inspect): $(join "${inspection[@]}")"
  next=$inspection_step
elif [ "${#blocked[@]}" -gt 0 ]; then
  # The exact command to run outside the agent sandbox (the agent runs it with the sandbox off, or
  # PA in a terminal), from the main checkout, as the agent's bot when known.
  left=$(cleanup_handoff_note)
  [ "${#kept[@]}" -eq "${#blocked[@]}" ] || left="$left; decide each other KEEP line above"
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
ending "$done_line" "$left" "$next"
exit "$status"
