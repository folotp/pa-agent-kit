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
# shellcheck disable=SC1091
source "$here_dir/lib/branch-cleanup.sh"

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

worktree_status() {
  local worktree=$1
  shift
  git -C "$worktree" -c core.fsmonitor=false -c core.untrackedCache=false status \
    --porcelain --untracked-files=all --ignored=matching --ignore-submodules=none "$@"
}

top=$(git rev-parse --show-toplevel 2>/dev/null) || stop "not inside a git repository"

# Protected names: the two defaults plus the repository's own standing branches. A harness.toml
# that conf.awk refuses stops the run: a typo there must not unprotect a branch.
protected=$(protected_branch_names "$here_dir" "$top") ||
  stop "harness.toml is refused (line above)" "fix harness.toml, then /dev-delete-merged-branches"

# owner/name from the origin remote: https://github.com/o/n(.git) or git@github.com:o/n(.git)
origin_url=$(git remote get-url origin 2>/dev/null) || stop "no origin remote"
repo_slug=$(printf '%s\n' "$origin_url" | sed -E -n 's#^.*github\.com[:/]([^/]+/[^/]+)$#\1#p' | sed 's/\.git$//')
[ -n "$repo_slug" ] || stop "origin is not a GitHub remote: $origin_url"

# Prove a rewritten local history against an ordered prefix of the merged PR, comparing
# every commit so that a local-only change followed by a revert cannot pass.
rebased_pr_matches() (
  export GIT_NO_REPLACE_OBJECTS=1
  local number=$1 head=$2 local_tip=$3 commits first pr_parent pr_commit
  local local_parent local_commits local_commit local_change pr_change
  [[ "$number" =~ ^[0-9]+$ && "$head" =~ ^[0-9a-f]{40}$ ]] || return 1
  commits=$(gh api --paginate "repos/$repo_slug/pulls/$number/commits?per_page=100" \
    --jq '.[].sha') || return 1
  first=${commits%%$'\n'*}
  [[ "$first" =~ ^[0-9a-f]{40}$ ]] || return 1
  # GitHub's hidden PR ref survives branch deletion. Fetch objects without updating refs,
  # tags or FETCH_HEAD, then require the exact head reported for the merged PR.
  if ! git cat-file -e "$head^{commit}" 2>/dev/null; then
    git fetch --quiet --no-tags --no-prune --no-prune-tags --no-recurse-submodules --no-auto-maintenance \
      --no-write-fetch-head --refmap= origin "refs/pull/$number/head" || return 1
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
  names=$(git for-each-ref --format='%(refname:short)' refs/heads/) || stop "cannot enumerate branches"
  while IFS= read -r b; do
    [ -n "$b" ] || continue
    case " $protected " in *" $b "*) continue ;; esac
    branches+=("$b")
  done < <(printf '%s\n' "$names")
fi

# Reuse the repository-wide list for all branches in this run. The REST endpoint
# includes closed, unmerged PRs, so require a merge timestamp before trusting a head.
all_heads=""
all_heads_loaded=0
load_merged_heads() {
  if [ "$all_heads_loaded" = 0 ]; then
    all_heads=$(gh api --paginate "repos/$repo_slug/pulls?state=closed&sort=updated&per_page=100" \
      --jq '.[] | select(.merged_at != null) | "\(.number) \(.head.sha) \(.head.ref)"' 2>&1) || return 1
    all_heads_loaded=1
  fi
}

match_pr() {
  local candidates=$1 candidate_tip=$2 label=${3:-} number oid
  while read -r number oid; do
    if [ "$oid" = "$candidate_tip" ]; then
      printf 'PR #%s merged at %s%s\n' "$number" "${candidate_tip:0:7}" "$label"
      return 0
    fi
  done < <(printf '%s\n' "$candidates")
  while read -r number oid; do
    if rebased_pr_matches "$number" "$oid" "$candidate_tip" 2>/dev/null; then
      printf 'PR #%s merged%s; equivalent commit changes through local tip %s\n' "$number" "$label" "${candidate_tip:0:7}"
      return 0
    fi
  done < <(printf '%s\n' "$candidates")
  return 1
}

here=$(pwd -P)
status=0
pruned=()
kept=()
# Verified branches whose removal was refused up front in the agent sandbox (issue #203) or failed
# (`git worktree remove`, a stale record or the ref delete). The ending gives the exact command to
# run outside the sandbox: the agent runs it with the sandbox off for one call, or PA in a terminal.
blocked=()
open=0

for b in ${branches[@]+"${branches[@]}"}; do
  case " $protected " in
    *" $b "*) refuse "$b" "protected branch name"; status=1; kept+=("$b"); continue ;;
  esac

  tip=$(git rev-parse --verify -q "refs/heads/$b^{commit}") || {
    refuse "$b" "no such local branch"; status=1; kept+=("$b"); continue
  }

  # Every merged PR whose head branch is this one; a reused name can have several.
  if ! heads=$(gh pr list --repo "$repo_slug" --state merged --head "$b" --limit 50 \
      --json number,headRefOid --jq '.[] | "\(.number) \(.headRefOid)"' 2>&1); then
    refuse "$b" "could not ask GitHub ($(printf '%s' "$heads" | tr '\n' ' '))"; status=1; kept+=("$b"); continue
  fi
  if ! match=$(match_pr "$heads" "$tip"); then
    # Preserve a local branch still in use by an open PR before looking under other names.
    if ! active=$(gh pr list --repo "$repo_slug" --state open --head "$b" --limit 1 \
        --json number --jq '.[0].number // empty' 2>&1); then
      refuse "$b" "could not check for an open pull request"; status=1; kept+=("$b"); continue
    fi
    if [ -n "$active" ]; then
      if [ "$all" = 1 ]; then open=$((open + 1)); continue; fi
      refuse "$b" "open pull request #$active"; status=1; kept+=("$b"); continue
    fi
    if ! load_merged_heads; then
      refuse "$b" "could not list merged pull requests from other branches"; status=1; kept+=("$b"); continue
    fi
    other_heads=$(awk -v branch="$b" '$3 != branch { print $1, $2 }' < <(printf '%s\n' "$all_heads"))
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

  wt=$(git worktree list --porcelain \
    | awk -v ref="branch refs/heads/$b" '/^worktree /{w=substr($0,10)} $0==ref{print w; exit}')
  artifacts=""
  if [ -n "$wt" ]; then
    wt_real=$(cd "$wt" 2>/dev/null && pwd -P) || wt_real=$wt
    case "$here/" in
      "$wt_real"/*) refuse "$b" "run from another checkout: the current directory is inside its worktree $wt"; status=1; kept+=("$b"); continue ;;
    esac
    if [ -d "$wt" ]; then
      flags=$(git -C "$wt" ls-files -v) || {
        refuse "$b" "cannot read worktree index"; status=1; kept+=("$b"); continue
      }
      if grep -Eq '^([a-z]|S) ' < <(printf '%s\n' "$flags"); then
        refuse "$b" "index hides local changes"; status=1; kept+=("$b"); continue
      fi
      changes=$(worktree_status "$wt") || {
        refuse "$b" "cannot read worktree status"; status=1; kept+=("$b"); continue
      }
    else
      changes=""
    fi
    if [ -n "$changes" ]; then
      if ! artifacts=$(worktree_status "$wt" -z |
          /usr/bin/python3 -I -S -B "$here_dir/lib/worktree-artifacts.py" "$wt"); then
        refuse "$b" "worktree $wt has uncommitted or untracked files (including unverified ignored files)"
        status=1; kept+=("$b"); continue
      fi
    fi
  fi

  if [ "$(git rev-parse --verify "refs/heads/$b")" != "$tip" ]; then
    refuse "$b" "tip changed during verification"; status=1; kept+=("$b"); continue
  fi
  if [ "$dry_run" = 1 ]; then
    say "would prune $b ($match)${wt:+, removing worktree $wt}${artifacts:+ with $artifacts}${wt:+${sandbox:+ (outside $sandbox only)}}"
    pruned+=("$b")
    continue
  fi
  if [ -n "$wt" ] && [ -d "$wt" ]; then
    if [ "$(git -C "$wt" symbolic-ref -q HEAD)" != "refs/heads/$b" ]; then
      refuse "$b" "worktree branch changed"; status=1; kept+=("$b"); continue
    fi
    # Git's removal can discard ignored files, so check the verified set again before removing.
    if ! final_changes=$(worktree_status "$wt") || [ "$final_changes" != "$changes" ]; then
      refuse "$b" "worktree status changed or could not be rechecked before removal"
      status=1; kept+=("$b"); continue
    fi
    if [ -n "$final_changes" ] && ! worktree_status "$wt" -z |
        /usr/bin/python3 -I -S -B "$here_dir/lib/worktree-artifacts.py" "$wt" >/dev/null; then
      refuse "$b" "worktree artifacts are no longer verified"
      status=1; kept+=("$b"); continue
    fi
    # Issue #203: in the agent sandbox `git worktree remove` deletes tracked files as it walks the
    # tree, then stops at the first protected agent path (.claude/settings.json, .git/worktrees/…)
    # and leaves the worktree half-deleted. Refuse there before anything is deleted; the ending
    # hands the agent the same command to run outside the sandbox.
    if [ -n "$sandbox" ]; then
      refuse "$b" "removing worktree $wt must run outside $sandbox, which keeps its agent paths and git metadata read-only"
      status=1; kept+=("$b"); blocked+=("$b"); continue
    fi
    git worktree remove "$wt" || {
      # A removal that failed part-way outside the sandbox can still have deleted tracked files.
      # Every local change was verified as a disposable artifact above, so restoring the tracked
      # files undoes only what the failed removal did.
      if [ -d "$wt" ]; then git -C "$wt" checkout -q -- . 2>/dev/null || true; fi
      refuse "$b" "git worktree remove failed for $wt"; status=1; kept+=("$b"); blocked+=("$b"); continue
    }
  elif [ -n "$wt" ]; then
    # The directory is already gone; drop its stale record. Git reports nothing when it cannot
    # (the agent sandbox keeps .git/worktrees read-only), so the record is checked below.
    git worktree prune || true
  fi
  # Compare and delete in one ref transaction. A concurrent commit must survive.
  remaining=$(git worktree list --porcelain) || stop "cannot verify remaining worktrees"
  if [ -n "$wt" ] && [ ! -d "$wt" ] && grep -Fxq "worktree $wt" < <(printf '%s\n' "$remaining"); then
    # A half-removed worktree, for example after `git worktree remove` deleted the directory in the
    # sandbox and then failed on the record: PA's terminal can drop the record and the branch.
    refuse "$b" "the record of removed worktree $wt could not be dropped"
    status=1; kept+=("$b"); blocked+=("$b"); continue
  fi
  if grep -Fxq "branch refs/heads/$b" < <(printf '%s\n' "$remaining"); then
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
if [ "${#blocked[@]}" -gt 0 ]; then
  # The exact command to run outside the agent sandbox (the agent runs it with the sandbox off, or
  # PA in a terminal), from the main checkout, as the agent's bot when known.
  bot="<bot>"
  case "${HARNESS_BOT:-}" in claude | codex | antigravity) bot=$HARNESS_BOT ;; esac
  left=$(handoff_note "the cleanup" "the agent sandbox keeps worktree agent paths and .git/worktrees read-only; any other failure is in the KEEP lines above")
  [ "${#kept[@]}" -eq "${#blocked[@]}" ] || left="$left; decide each other KEEP line above"
  next=$(terminal_step "$top" "$(dirname "$self_name")/gh-token.sh $bot -- $self_name ${blocked[*]}")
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
