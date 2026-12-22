# shellcheck shell=bash
# shellcheck disable=SC2034 # cleanup_* are the documented output variables read by callers.
# Shared cleanup policy. Callers own the GitHub side of the merged-PR proof or abandoned-tip
# approval; this module owns discovery, the local merge evidence (rebased commit matching and
# ancestry of origin/main), local eligibility, removal recovery and handoffs.
#
# A CHECKOUT names what a worktree has checked out: refs/heads/<branch>, or detached:<full commit
# ID>. The second form carries the commit, so comparing it also revalidates a detached tip.

# owner/name for the repository whose PRs the operator can act on.
github_origin() {
  local expression='s#^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+)/?$#\2#p'
  # Preserve the merged entry point's older standalone URL grammar. The bot
  # wrapper and abandoned/status paths retain their stricter origin contract.
  if [ "${1:-}" = merged ]; then
    expression='s#^.*github\.com[:/]([^/]+/[^/]+)$#\1#p'
  fi
  git remote get-url origin 2>/dev/null |
    sed -En "$expression" |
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

# Produce NUL-separated pairs of path and CHECKOUT (above) in Git's registry order. A bare
# repository has the label "bare".
worktree_records() {
  git -C "${1:-.}" worktree list --porcelain -z | {
    local field path="" ref="" head=""
    while IFS= read -r -d '' field; do
      case "$field" in
        worktree\ *) path=${field#worktree } ;;
        HEAD\ *) head=${field#HEAD } ;;
        branch\ *) ref=${field#branch } ;;
        bare) ref=$field ;;
        detached) ref=detached:$head ;;
        '') printf '%s\0%s\0' "$path" "$ref"; path=""; ref=""; head="" ;;
      esac
    done
  }
}

# Branch names cannot contain whitespace. Upstream/tracking fields can be empty.
local_branch_records() {
  local format='%(refname) %(upstream) %(upstream:track)'
  if [ "${1:-}" = --names ]; then format='%(refname)'; shift; fi
  LC_ALL=C git for-each-ref --format="$format" "${1:-refs/heads/}"
}

# True when BRANCH is an exact local branch name. On a case-insensitive disk Git also resolves
# another spelling of a loose ref, which no protected name or worktree registration would match.
is_local_branch() {
  local names
  names=$(local_branch_records --names) || return 1
  grep -Fxq -- "refs/heads/$1" < <(printf '%s\n' "$names")
}

is_protected_branch() {
  case " $1 " in *" $2 "*) return 0 ;; *) return 1 ;; esac
}

# On a case-insensitive disk `git worktree add <path> FEAT` checks out loose branch feat and registers
# refs/heads/FEAT: make this (sub)shell's [[ ]] comparisons of branch names see one branch there.
match_branches_like_disk() {
  [ "$(git config --type=bool core.ignorecase 2>/dev/null)" != true ] || shopt -s nocasematch
}

# Preserve trailing newlines in paths through command substitution with a sentinel.
# Duplicate registrations fail closed rather than choosing a worktree to delete. Several detached
# worktrees can share a commit, so a detached CHECKOUT ($1) is looked up with its path ($2).
registered_worktree() {
  worktree_records | {
    local path checked_out match=""
    match_branches_like_disk
    while IFS= read -r -d '' path && IFS= read -r -d '' checked_out; do
      [[ "$checked_out" = "$1" ]] || continue
      case "$1" in detached:*) [ "$path" = "${2:-}" ] || continue ;; esac
      [ -z "$match" ] || exit 1
      match=$path
    done
    printf '%s.' "$match"
  }
}

# Print the Git directory of registered worktree $1. When its directory is missing (deleted, moved,
# or on a drive that is away) the record still holds its state: a lock, a paused rebase, its HEAD.
worktree_git_dir() {
  local common record target
  if [ -d "$1" ]; then git -C "$1" rev-parse --absolute-git-dir; return; fi
  common=$(git rev-parse --path-format=absolute --git-common-dir) || return 1
  for record in "$common"/worktrees/*; do
    if ! target=$(cat "$record/gitdir" 2>/dev/null); then continue; fi
    case "$target" in
      /*) ;;
      # worktree.useRelativePaths: relative to the record. The target is gone, so resolve the text.
      *) target=$(/usr/bin/python3 -I -S -B -c 'import os, sys; print(os.path.normpath(os.path.join(*sys.argv[1:])))' "$record" "$target") || continue ;;
    esac
    if [ "$target" = "$1/.git" ]; then printf '%s\n' "$record"; return 0; fi
  done
  return 1
}

# True when this clone keeps refs in Git's reftable format. It has no HEAD or reflog files, so the
# checks of age and history below cannot read them there.
reftable_refs() {
  case "$(git config extensions.refstorage 2>/dev/null)" in [Rr][Ee][Ff][Tt][Aa][Bb][Ll][Ee]*) return 0 ;; *) return 1 ;; esac
}

# Print the commits that only the given reflog files (arguments 2 and up) still reach, apart from
# the history of $1: work once done there, which goes when the worktree's record or the branch does.
# The caller may set cleanup_proven to tips it proved merged in this run, deleted or not.
unreferenced_history() (
  export GIT_NO_REPLACE_OBJECTS=1 # a local graft must not make a commit look referenced
  local tip=$1 log old new rest commit commits=()
  shift
  ! reftable_refs || return 1
  for log in "$@"; do
    [ -f "$log" ] || continue
    while read -r old new rest; do
      for commit in "$old" "$new"; do
        case "$commit" in *[!0]*) ;; *) continue ;; esac
        if git cat-file -e "$commit^{commit}" 2>/dev/null; then commits+=("$commit"); fi
      done
    done < "$log" || return 1
  done
  [ "${#commits[@]}" -gt 0 ] || return 0
  # shellcheck disable=SC2154 # cleanup_proven is the caller's optional input.
  # --all would also count refs/replace/, whose replacement commits can have such a commit as parent.
  git rev-list --abbrev-commit "${commits[@]}" --not --exclude='refs/replace/*' --all "$tip" \
    ${cleanup_proven[@]+"${cleanup_proven[@]}"}
)

# Print the CHECKOUT a worktree has now.
worktree_checkout() {
  local head
  if head=$(git -C "$1" symbolic-ref -q HEAD); then
    printf '%s' "$head"
  else
    head=$(git -C "$1" rev-parse --verify -q 'HEAD^{commit}') || return 1
    printf 'detached:%s' "$head"
  fi
}

# NUL-separated pairs of path and CHECKOUT for every linked detached worktree. The primary
# checkout, always Git's first record, is never a cleanup candidate.
detached_worktrees() {
  worktree_records | {
    local path checkout
    IFS= read -r -d '' path && IFS= read -r -d '' checkout || exit 1
    while IFS= read -r -d '' path && IFS= read -r -d '' checkout; do
      case "$checkout" in detached:*) printf '%s\0%s\0' "$path" "$checkout" ;; esac
    done
  }
}

# True when COMMIT is in GitHub's main as of the last fetch: nothing would be lost, with or
# without a pull request. A stale tracking ref can only miss a merge, never invent one; a local
# replace ref could, so it is ignored.
in_origin_main() {
  GIT_NO_REPLACE_OBJECTS=1 git merge-base --is-ancestor "$1" refs/remotes/origin/main 2>/dev/null
}

recent_note="created or moved in the last 24 hours, so a session may be using it"
# True when CHECKOUT, or its worktree WT ("" for none), was created or moved in the last 24 hours,
# or when that cannot be read. A branch just created for a session has no commits yet, so it is an
# ancestor of main exactly like a leftover one, and a rehearsal worktree is often detached. Bulk
# cleanup leaves these alone; naming one still cleans it. A worktree's age is that of its HEAD
# file: `git status` rewrites the index and `git gc` the reflog files.
recently_used() {
  local checkout=$1 wt=$2 common git_dir
  if reftable_refs; then return 0; fi
  case "$checkout" in
    refs/heads/*)
      common=$(git rev-parse --path-format=absolute --git-common-dir) || return 0
      if branch_recently_moved "$common" "$checkout"; then return 0; fi ;;
  esac
  [ -n "$wt" ] || return 1
  git_dir=$(worktree_git_dir "$wt") || return 0
  file_recently_changed "$git_dir/HEAD"
}

# The loose ref's own time. `git gc` packs refs and removes that file: then the last reflog entry,
# or, for a branch without a reflog, the time of the pack, which is never older than the ref.
branch_recently_moved() {
  local entry
  if [ -e "$1/$2" ]; then file_recently_changed "$1/$2"; return; fi
  entry=$(git reflog show --date=unix --format=%gd -1 "$2" -- 2>/dev/null | sed -n 's/.*@{\([0-9]*\)}$/\1/p') || entry=""
  if [ -n "$entry" ]; then
    [ "$(($(date +%s) - entry))" -lt 86400 ]
  else
    file_recently_changed "$1/packed-refs"
  fi
}

# A file that cannot be read counts as changed.
file_recently_changed() {
  [ -f "$1" ] || return 0
  [ -n "$(find "$1" -mmin -1440)" ]
}

# Replay-independent evidence that two commits are one commit before and after a rebase: the
# fallback when the rebase changed the text around the change, so that its patch no longer applies
# (#357). Arguments: PARENT COMMIT PARENT COMMIT. The rule is in the Python helper's docstring; the
# caller must pair every commit of both histories in order.
same_rebased_commit() {
  /usr/bin/python3 -I -S -B "${BASH_SOURCE[0]%/*}/rebased-commit.py" "$@"
}

# True when a paused rebase or bisect will return to branch REF, or when that cannot be read. Git
# lists such a worktree as detached, so the registry shows the branch as not checked out.
branch_in_operation() {
  local common git_dir file result fold=()
  [ "$(git config --type=bool core.ignorecase 2>/dev/null)" != true ] || fold=(-i)
  common=$(git rev-parse --path-format=absolute --git-common-dir) || return 0
  for git_dir in "$common" "$common"/worktrees/*; do
    for file in rebase-merge/head-name rebase-apply/head-name rebase-merge/update-refs BISECT_START; do
      [ -e "$git_dir/$file" ] || continue
      result=0
      grep -Fxq ${fold[@]+"${fold[@]}"} -e "$1" -e "${1#refs/heads/}" "$git_dir/$file" || result=$?
      [ "$result" = 1 ] || return 0
    done
  done
  return 1
}

primary_worktree() {
  worktree_records "${1:-.}" | {
    local path ref primary="" kind=""
    while IFS= read -r -d '' path && IFS= read -r -d '' ref; do
      if [ -z "$primary" ]; then primary=$path; kind=$ref; fi
    done
    [ -n "$primary" ] && [ "$kind" != bare ] || exit 1
    printf '%s.' "$primary"
  }
}

worktree_status() {
  local worktree=$1
  shift
  git -C "$worktree" -c core.fsmonitor=false -c core.untrackedCache=false status \
    --porcelain --untracked-files=all --ignored=matching --ignore-submodules=none "$@"
}

check_cleanup_index() {
  local flags
  flags=$(git -C "$1" ls-files -v) || { cleanup_reason="cannot read worktree index"; return 1; }
  if grep -Eq '^([a-z]|S) ' < <(printf '%s\n' "$flags"); then
    cleanup_reason="index hides local changes"; return 1
  fi
}

# A missing .git file must not let Git discover an enclosing checkout during
# recovery. Require the exact verified Git directory, CHECKOUT ($2) and registration.
check_cleanup_identity() {
  local wt=$1 ref=$2 expected=$3 actual registered physical
  [ -d "$wt" ] && [ ! -L "$wt" ] || { cleanup_reason="worktree directory changed"; return 1; }
  physical=$(cd -P "$wt" && printf '%s.' "$PWD") || { cleanup_reason="cannot resolve worktree directory"; return 1; }
  [ "$physical" = "$wt." ] || { cleanup_reason="worktree path is redirected"; return 1; }
  [ -f "$wt/.git" ] && [ ! -L "$wt/.git" ] || { cleanup_reason="cannot verify worktree Git file"; return 1; }
  actual=$(git -C "$wt" rev-parse --absolute-git-dir) || { cleanup_reason="cannot verify worktree Git directory"; return 1; }
  [ "$actual" = "$expected" ] || { cleanup_reason="worktree Git directory changed"; return 1; }
  registered=$(registered_worktree "$ref" "$wt") || { cleanup_reason="cannot read worktree registrations"; return 1; }
  [ "$registered" = "$wt." ] || { cleanup_reason="worktree registration changed"; return 1; }
  [ "$(worktree_checkout "$wt")" = "$ref" ] || { cleanup_reason="worktree branch changed"; return 1; }
}

# Name the paused Git operation in the Git directory $1, or print nothing.
paused_operation() {
  local operation
  for operation in rebase-merge rebase-apply sequencer BISECT_LOG MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD; do
    [ ! -e "$1/$operation" ] || { printf '%s' "$operation"; return 0; }
  done
}

# The part of the eligibility check that needs only the worktree's record, so that it also covers a
# missing directory. Sets cleanup_reason and cleanup_in_use as check_cleanup_worktree does.
check_cleanup_record() {
  local wt=$1 git_dir=$2 operation
  [ ! -e "$git_dir/locked" ] || { cleanup_in_use=1 cleanup_reason="worktree is locked"; return 1; }
  # A clean status does not show a paused rebase or bisect, which leaves the worktree detached.
  operation=$(paused_operation "$git_dir")
  [ -z "$operation" ] || {
    cleanup_in_use=1 cleanup_reason="a Git operation is in progress in worktree $wt ($operation)"; return 1
  }
}

# The last eligibility check: commits that go with the worktree's record or the branch's reflog. It
# covers a detached CHECKOUT, and a branch when the caller set cleanup_no_commits=1, because its only
# proof is that it has none: it may have been reset. The history of a branch with a merged PR is its
# amended and rebased versions, so it is not checked. For a detached CHECKOUT, when this check alone
# fails, cleanup_only_history is 1 and a caller may add removal_step.
check_history() {
  local wt=$1 checkout=$2 git_dir=$3 caller=$4 history common branch logs=()
  [ -z "$wt" ] || logs=("$git_dir/logs/HEAD")
  case "$checkout" in
    detached:*) ;;
    *)
      [ "${cleanup_no_commits:-0}" = 1 ] || return 0
      branch=${checkout#refs/heads/}
      common=$(git rev-parse --path-format=absolute --git-common-dir) || { cleanup_reason="cannot read common Git directory"; return 1; }
      history=$(unreferenced_history "$checkout" "$common/logs/$checkout" ${logs[@]+"${logs[@]}"}) || {
        cleanup_reason="cannot read the history of branch $branch"; return 1
      }
      [ -z "$history" ] || {
        history=$(printf '%s' "$history" | tr '\n' ' ')
        cleanup_in_use=1
        cleanup_reason="only the history (reflog) of this branch or its worktree still reaches earlier commits; review them: $(terminal_step "$caller" "git show -s --oneline ${history% }"); then, to delete it anyway: /dev-delete-abandoned-branches $branch"
        return 1
      }
      return 0 ;;
  esac
  history=$(unreferenced_history "${checkout#detached:}" "${logs[@]}") || {
    cleanup_reason="cannot read the HEAD history of worktree $wt"; return 1
  }
  [ -z "$history" ] || {
    history=$(printf '%s' "$history" | tr '\n' ' ')
    cleanup_in_use=1 cleanup_only_history=1
    cleanup_reason="only the HEAD history of worktree $wt still reaches earlier commits; review them: $(terminal_step "$caller" "git show -s --oneline ${history% }")"
    return 1
  }
}

# Sets cleanup_changes/artifacts, or on failure cleanup_reason and cleanup_in_use: 1 when someone
# may be working there or has work there (local files, a paused operation, a lock, the current
# directory, the primary checkout, commits only its history reaches), 0 when
# something could not be verified. Preview and execute
# use this same verifier; pass the initial status as argument 6 immediately before
# removal to keep files created during verification. The existing Python verifier
# is the sole artifact allowlist; never execute the worktree's Python.
# Only merged cleanup can repair a missing directory's stale registration. Argument 3 is the
# CHECKOUT the caller proved or PA approved.
check_cleanup_worktree() {
  local core=$1 wt=$2 ref=$3 caller=$4 missing=$5 common wt_common wt_git wt_real registered spelling
  cleanup_in_use=0; cleanup_only_history=0; cleanup_reason=""; cleanup_changes=""; cleanup_artifacts=""; cleanup_git_dir=""
  registered=$(registered_worktree "$ref" "$wt") || { cleanup_reason="cannot read worktree registrations"; return 1; }
  [ "$registered" = "$wt." ] || { cleanup_reason="worktree registration changed"; return 1; }
  case "$ref" in
    refs/heads/*)
      if branch_in_operation "$ref"; then
        cleanup_in_use=1 cleanup_reason="a rebase or bisect in progress will return to this branch"; return 1
      fi ;;
  esac
  [ -n "$wt" ] || { check_history "" "$ref" "" "$caller"; return; }
  wt_git=$(worktree_git_dir "$wt") || { cleanup_reason="cannot read worktree Git directory"; return 1; }
  case "$ref" in
    refs/heads/*)
      if spelling=$(git --git-dir="$wt_git" symbolic-ref -q HEAD) && [ "$spelling" != "$ref" ]; then
        cleanup_in_use=1 cleanup_reason="worktree $wt has it checked out as ${spelling#refs/heads/}"; return 1
      fi ;;
  esac
  check_cleanup_record "$wt" "$wt_git" || return 1
  if [ ! -d "$wt" ]; then
    [ "$missing" = allow ] || { cleanup_reason="registered worktree is missing"; return 1; }
    # The files are out of reach, but the record's index can hold staged work.
    git --git-dir="$wt_git" diff-index --cached --quiet HEAD -- 2>/dev/null || {
      cleanup_in_use=1 cleanup_reason="the directory of worktree $wt is missing, and its record holds staged changes or cannot be read"; return 1
    }
    check_history "$wt" "$ref" "$wt_git" "$caller"; return
  fi
  wt_real=$(cd -P "$wt" && printf '%s.' "$PWD") || { cleanup_reason="cannot resolve worktree"; return 1; }
  wt_real=${wt_real%.}
  case "$caller/" in
    "$wt_real"/*) cleanup_in_use=1 cleanup_reason="run from another checkout: the current directory is inside its worktree $wt"; return 1 ;;
  esac
  common=$(git rev-parse --path-format=absolute --git-common-dir) || { cleanup_reason="cannot read common Git directory"; return 1; }
  wt_common=$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir) || { cleanup_reason="cannot verify the worktree's repository"; return 1; }
  [ "$common" = "$wt_common" ] || { cleanup_reason="worktree belongs to another repository"; return 1; }
  cleanup_git_dir=$wt_git
  [ "$wt_git" != "$wt_common" ] || { cleanup_in_use=1 cleanup_reason="the primary checkout must be preserved"; return 1; }
  [ "$(worktree_checkout "$wt")" = "$ref" ] || { cleanup_reason="worktree branch changed"; return 1; }
  check_cleanup_index "$wt" || return 1
  cleanup_changes=$(worktree_status "$wt") || { cleanup_reason="cannot read worktree status"; return 1; }
  if [ "$#" -ge 6 ] && [ "$cleanup_changes" != "$6" ]; then
    cleanup_reason="worktree status changed (worktree gained local files during verification)"; return 1
  fi
  if [ -n "$cleanup_changes" ]; then
    cleanup_artifacts=$(worktree_status "$wt" -z |
      /usr/bin/python3 -I -S -B "$core/lib/worktree-artifacts.py" "$wt") || {
      cleanup_in_use=1 cleanup_reason="worktree $wt has uncommitted or untracked files (including unverified ignored files)$(local_settings_note "$wt")"; return 1
    }
    # A large environment scan can take time. Check for arrivals after it, then
    # verify contents again: an ignored directory can keep the same status line.
    if [ "$#" -ge 6 ]; then
      local after
      after=$(worktree_status "$wt") || { cleanup_reason="cannot recheck worktree status"; return 1; }
      [ "$after" = "$cleanup_changes" ] || { cleanup_reason="worktree status changed during artifact verification"; return 1; }
      worktree_status "$wt" -z |
        /usr/bin/python3 -I -S -B "$core/lib/worktree-artifacts.py" "$wt" >/dev/null || {
        cleanup_reason="worktree artifacts are no longer verified"; return 1
      }
      check_cleanup_index "$wt" || return 1
      after=$(worktree_status "$wt") || { cleanup_reason="cannot recheck worktree status"; return 1; }
      [ "$after" = "$cleanup_changes" ] || { cleanup_reason="worktree status changed during artifact verification"; return 1; }
    fi
  fi
  check_history "$wt" "$ref" "$wt_git" "$caller" || return 1
  # Approval belongs to this exact registration and symbolic HEAD, even if a
  # concurrent branch switch left the status and approved ref tip unchanged.
  check_cleanup_identity "$wt" "$ref" "$wt_git"
}

# .claude/settings.local.json is never an artifact (#357). Say so by name, without opening it, so
# that a leftover worktree kept only for this file does not look like unexplained local work.
local_settings_note() {
  local settings=.claude/settings.local.json
  [ -e "$1/$settings" ] || [ -L "$1/$settings" ] || return 0
  if git -C "$1" ls-files --error-unmatch -- "$settings" >/dev/null 2>&1; then return 0; fi
  printf '; %s is always kept because it can hold local permissions: review it, then delete that file yourself or keep the worktree' "$settings"
}

# Restore only tracked paths missing after a failed removal. Git can also refuse
# without removing anything because an editor made the worktree dirty; checking
# out the whole tree would overwrite the very edits Git protected.
restore_removed_tracked_files() {
  local wt=$1 ref=$2 expected=$3 deleted path parent failed=0
  check_cleanup_identity "$wt" "$ref" "$expected" || return 1
  deleted=$(git --git-dir="$expected" --work-tree="$wt" ls-files --deleted) || return 1
  [ -n "$deleted" ] || return 0
  # Parse NUL-delimited paths, and verify the producer again after restoration:
  # failure inside process substitution alone would not fail the caller.
  while IFS= read -r -d '' path; do
    [ ! -e "$wt/$path" ] && [ ! -L "$wt/$path" ] || continue
    parent=$path
    while [[ "$parent" == */* ]]; do
      parent=${parent%/*}
      if [ -L "$wt/$parent" ] || { [ -e "$wt/$parent" ] && [ ! -d "$wt/$parent" ]; }; then
        cleanup_reason="recovery blocked by non-directory or symlink ancestor $parent"; return 1
      fi
    done
    check_cleanup_identity "$wt" "$ref" "$expected" || return 1
    git --git-dir="$expected" --work-tree="$wt" --literal-pathspecs checkout -q -- "$path" || failed=1
  done < <(git --git-dir="$expected" --work-tree="$wt" ls-files --deleted -z)
  [ "$failed" = 0 ] || { cleanup_reason="could not restore missing tracked paths"; return 1; }
  deleted=$(git --git-dir="$expected" --work-tree="$wt" ls-files --deleted) || return 1
  [ -z "$deleted" ] || { cleanup_reason="tracked paths remain missing after recovery"; return 1; }
}

# Arguments: worktree, core, CHECKOUT and caller checkout. Call only after eligibility
# and tip revalidation. Refuse before sandboxed Git can partially remove a tree
# (#203). On failure restore missing tracked files, then recheck eligibility;
# existing edits or incomplete restoration require inspection rather than retry.
remove_cleanup_worktree() {
  local wt=$1 sandbox removal_output expected_git=$cleanup_git_dir
  cleanup_recovery=not-started
  sandbox=$(agent_sandbox)
  [ -z "$sandbox" ] || {
    cleanup_reason="removing worktree $wt must run outside $sandbox, which keeps its agent paths and git metadata read-only"; return 1
  }
  if ! removal_output=$(LC_ALL=C git worktree remove "$wt" 2>&1); then
    [ -z "$removal_output" ] || printf '%s\n' "$removal_output" >&2
    cleanup_recovery=inspect
    cleanup_reason="worktree directory is missing"
    if [ -d "$wt" ] && check_cleanup_identity "$wt" "$3" "$expected_git"; then
      if check_cleanup_worktree "$2" "$wt" "$3" "$4" deny; then
        cleanup_recovery=restored
      elif [[ "$removal_output" != *"contains modified or untracked files"* &&
              ( "$removal_output" == "error: failed to delete"* ||
                "$removal_output" == *$'\nerror: failed to delete'* ) ]] &&
          check_cleanup_identity "$wt" "$3" "$expected_git" &&
          restore_removed_tracked_files "$wt" "$3" "$expected_git" &&
          check_cleanup_worktree "$2" "$wt" "$3" "$4" deny; then
        # Git's removal error proves filesystem removal started. A dirty-worktree
        # refusal (or an unknown failure) must preserve deliberate tracked deletions.
        cleanup_recovery=restored
      fi
    fi
    local recovery_reason=$cleanup_reason
    cleanup_reason="git worktree remove failed for $wt"
    [ "$cleanup_recovery" != inspect ] || cleanup_reason="$cleanup_reason; recovery blocked: $recovery_reason"
    return 1
  fi
}

# Shared exact-command renderer; callers retain their distinct approval rules.
cleanup_command() {
  local top=$1 core=$2 script=$3 bot="<bot>" args="" arg read_only=""
  shift 3
  case "${HARNESS_BOT:-}" in claude | codex | antigravity) bot=$HARNESS_BOT ;; esac
  for arg in "$@"; do args="$args $(printf '%q' "$arg")"; done
  [ "$script" != git-prune-abandoned.sh ] || read_only=" --read-only"
  terminal_step "$top" "${core##*/}/gh-token.sh $bot$read_only -- ${core##*/}/$script$args"
}

cleanup_handoff_note() {
  if [ "${1:-merged}" = inspect ]; then
    printf 'inspect incomplete worktree recovery before approving another deletion'
  elif [ "${1:-merged}" = abandoned ]; then
    printf "PA's per-branch approval is still required: in attended Claude Code approve the exact preview command; elsewhere PA runs it in a terminal"
  else
    handoff_note "the cleanup" "the agent sandbox keeps worktree agent paths and .git/worktrees read-only; any other failure is in the KEEP lines above"
  fi
}

# PA's removal command for detached worktree $3 at commit $2, from checkout $1; or, while a session
# may be using it, that instead. Only for a worktree that passed every check but its history.
removal_step() {
  if recently_used "detached:$2" "$3"; then
    printf 'it was %s' "$recent_note"
  else
    printf 'then, to remove it, PA runs: %s' "$(terminal_step "$1" "git worktree remove $(printf '%q' "$3")")"
  fi
}

# Exact commands for a detached worktree (path $3) whose commit $4 no merge accounts for, with the
# core directory $2 and the caller's checkout $1. Its
# commits may exist nowhere else, so PA reads them first and removes it in a terminal; no cleanup
# script does. The commit is named by its ID, because the worktree's directory can be missing. The
# removal is withheld, with the reason, while the eligibility check refuses the worktree: Git itself
# would delete ignored files, and a clean worktree in the middle of a rebase.
detached_review_step() {
  printf 'review its commits: %s; ' "$(terminal_step "$1" "git log --oneline $4 --not --remotes=origin")"
  if ! check_cleanup_worktree "$2" "$3" "detached:$4" "$1" allow; then
    if [ "$cleanup_only_history" = 0 ]; then printf 'no removal command, because: %s' "$cleanup_reason"; return; fi
    printf '%s; ' "$cleanup_reason"
  fi
  removal_step "$1" "$4" "$3"
}

cleanup_inspection_step() {
  if [ -d "$2" ] && [ -f "$2/.git" ] && [ ! -L "$2/.git" ]; then
    terminal_step "$1" "git -C $(printf '%q' "$2") status --short --ignored=matching --untracked-files=all"
  else
    terminal_step "$1" "git worktree list --porcelain"
  fi
}

# --- Batched pull request reads (#355)
#
# One request per branch and one per merged PR made cleanup cost branches x merged PRs.
# These readers return the same facts in a few GraphQL requests. They decide nothing:
# the caller owns the proof. Any failed request is a failure of the whole read. They run on the
# token already in GH_TOKEN; the fixed reader (lib/github_read.py) mints its own per request.

# jq: a PR's commits, oldest first, comma-joined; "-" when one page does not hold them all.
pr_commits_graphql='commits(first:100){totalCount nodes{commit{oid}}}'
pr_commits_jq='def commits: .commits | if .totalCount > 0 and .totalCount == (.nodes | length)
  then [.nodes[].commit.oid] | join(",") else "-" end;'

# branch_pr_records OWNER/NAME BRANCH...: every branch's PRs, one line each:
# "MERGED|OPEN <branch> <number> <head oid> <commits>" (up to 50 merged, 1 open per branch).
# Branch names travel as GraphQL variables, never spliced into the document.
branch_pr_records() {
  local slug=$1 index declarations selections fields
  local -a values
  shift
  fields='nodes{state headRefName number headRefOid '"$pr_commits_graphql}"
  while [ "$#" -gt 0 ]; do
    index=0 declarations="" selections=""
    values=()
    while [ "$#" -gt 0 ] && [ "$index" -lt 20 ]; do
      declarations="$declarations,\$b$index:String!"
      selections="$selections m$index:pullRequests(headRefName:\$b$index,states:MERGED,first:50,orderBy:{field:CREATED_AT,direction:DESC}){$fields}"
      selections="$selections o$index:pullRequests(headRefName:\$b$index,states:OPEN,first:1){$fields}"
      values+=(-f "b$index=$1")
      index=$((index + 1))
      shift
    done
    gh api graphql -f owner="${slug%%/*}" -f name="${slug#*/}" "${values[@]}" \
      -f query="query(\$owner:String!,\$name:String!$declarations){repository(owner:\$owner,name:\$name){$selections}}" \
      --jq "$pr_commits_jq"' .data.repository[].nodes[] | "\(.state) \(.headRefName) \(.number) \(.headRefOid) \(commits)"' || return 1
  done
}

# load_merged_prs OWNER/NAME SINCE: extend merged_prs, one "<number> <head oid> <head branch>
# <commits> <updated epoch>" line per merged PR, most recently updated first, back to the epoch
# SINCE at least. Pages already read in this run are kept, so several branches share them; a caller
# with its own limit must therefore apply it to the last field.
merged_prs="" merged_cursor="" merged_oldest="" merged_more=true
load_merged_prs() {
  local slug=$1 since=$2 page header
  local -a after
  while [ "$merged_more" = true ] && { [ -z "$merged_oldest" ] || [ "$merged_oldest" -ge "$since" ]; }; do
    after=()
    [ -z "$merged_cursor" ] || after=(-f "after=$merged_cursor")
    # shellcheck disable=SC2016 # GraphQL variables, not shell ones.
    page=$(gh api graphql -f owner="${slug%%/*}" -f name="${slug#*/}" ${after[@]+"${after[@]}"} \
      -f query='query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){pullRequests(states:MERGED,first:100,after:$after,orderBy:{field:UPDATED_AT,direction:DESC}){pageInfo{hasNextPage endCursor} nodes{number headRefOid headRefName updatedAt '"$pr_commits_graphql}}}}" \
      --jq "$pr_commits_jq"' .data.repository.pullRequests |
        "\(.pageInfo.hasNextPage) \(.pageInfo.endCursor // "-") \(if .nodes == [] then 0 else .nodes[-1].updatedAt | fromdateiso8601 end)",
        (.nodes[] | "\(.number) \(.headRefOid) \(.headRefName) \(commits) \(.updatedAt | fromdateiso8601)")') || return 1
    header=${page%%$'\n'*}
    [[ "$header" =~ ^(true|false)\ [^\ ]+\ [0-9]+$ ]] || return 1
    read -r merged_more merged_cursor merged_oldest < <(printf '%s\n' "$header")
    [ "$page" = "$header" ] || merged_prs="$merged_prs${page#*$'\n'}"$'\n'
  done
}
