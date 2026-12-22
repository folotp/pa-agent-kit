# shellcheck shell=bash
# shellcheck disable=SC2034 # cleanup_* are the documented output variables read by callers.
# Shared cleanup policy. Callers own merged-PR proof or abandoned-tip approval;
# this module owns discovery, local eligibility, removal recovery and handoffs.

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

# Produce NUL-separated pairs of path and ref in Git's registry order. A detached or
# bare checkout has a label where a checked-out worktree has refs/heads/<branch>.
worktree_records() {
  git -C "${1:-.}" worktree list --porcelain -z | {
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

# Branch names cannot contain whitespace. Upstream/tracking fields can be empty.
local_branch_records() {
  local format='%(refname) %(upstream) %(upstream:track)'
  if [ "${1:-}" = --names ]; then format='%(refname)'; shift; fi
  LC_ALL=C git for-each-ref --format="$format" "${1:-refs/heads/}"
}

is_protected_branch() {
  case " $1 " in *" $2 "*) return 0 ;; *) return 1 ;; esac
}

# Preserve trailing newlines in paths through command substitution with a sentinel.
# Duplicate registrations fail closed rather than choosing a worktree to delete.
registered_worktree() {
  worktree_records | {
    local path checked_out match=""
    while IFS= read -r -d '' path && IFS= read -r -d '' checked_out; do
      [ "$checked_out" = "$1" ] || continue
      [ -z "$match" ] || exit 1
      match=$path
    done
    printf '%s.' "$match"
  }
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
# recovery. Require the exact verified Git directory, branch and registration.
check_cleanup_identity() {
  local wt=$1 ref=$2 expected=$3 actual registered physical
  [ -d "$wt" ] && [ ! -L "$wt" ] || { cleanup_reason="worktree directory changed"; return 1; }
  physical=$(cd -P "$wt" && printf '%s.' "$PWD") || { cleanup_reason="cannot resolve worktree directory"; return 1; }
  [ "$physical" = "$wt." ] || { cleanup_reason="worktree path is redirected"; return 1; }
  [ -f "$wt/.git" ] && [ ! -L "$wt/.git" ] || { cleanup_reason="cannot verify worktree Git file"; return 1; }
  actual=$(git -C "$wt" rev-parse --absolute-git-dir) || { cleanup_reason="cannot verify worktree Git directory"; return 1; }
  [ "$actual" = "$expected" ] || { cleanup_reason="worktree Git directory changed"; return 1; }
  registered=$(registered_worktree "$ref") || { cleanup_reason="cannot read worktree registrations"; return 1; }
  [ "$registered" = "$wt." ] || { cleanup_reason="worktree registration changed"; return 1; }
  [ "$(git -C "$wt" symbolic-ref -q HEAD)" = "$ref" ] || { cleanup_reason="worktree branch changed"; return 1; }
}

# Sets cleanup_changes/artifacts or cleanup_reason on failure. Preview and execute
# use this same verifier; pass the initial status as argument 6 immediately before
# removal to keep files created during verification. The existing Python verifier
# is the sole artifact allowlist; never execute the worktree's Python.
# Only merged cleanup can repair a missing directory's stale registration.
check_cleanup_worktree() {
  local core=$1 wt=$2 ref=$3 caller=$4 missing=$5 common wt_common wt_git wt_real registered
  cleanup_reason=""; cleanup_changes=""; cleanup_artifacts=""; cleanup_git_dir=""
  registered=$(registered_worktree "$ref") || { cleanup_reason="cannot read worktree registrations"; return 1; }
  [ "$registered" = "$wt." ] || { cleanup_reason="worktree registration changed"; return 1; }
  [ -n "$wt" ] || return 0
  if [ ! -d "$wt" ]; then
    [ "$missing" = allow ] && return 0
    cleanup_reason="registered worktree is missing"; return 1
  fi
  wt_real=$(cd -P "$wt" && printf '%s.' "$PWD") || { cleanup_reason="cannot resolve worktree"; return 1; }
  wt_real=${wt_real%.}
  case "$caller/" in
    "$wt_real"/*) cleanup_reason="run from another checkout: the current directory is inside its worktree $wt"; return 1 ;;
  esac
  common=$(git rev-parse --path-format=absolute --git-common-dir) || { cleanup_reason="cannot read common Git directory"; return 1; }
  wt_common=$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir) || { cleanup_reason="cannot verify the worktree's repository"; return 1; }
  [ "$common" = "$wt_common" ] || { cleanup_reason="worktree belongs to another repository"; return 1; }
  wt_git=$(git -C "$wt" rev-parse --absolute-git-dir) || { cleanup_reason="cannot read worktree Git directory"; return 1; }
  cleanup_git_dir=$wt_git
  [ "$wt_git" != "$wt_common" ] || { cleanup_reason="the primary checkout must be preserved"; return 1; }
  [ ! -e "$wt_git/locked" ] || { cleanup_reason="worktree is locked"; return 1; }
  [ "$(git -C "$wt" symbolic-ref -q HEAD)" = "$ref" ] || { cleanup_reason="worktree branch changed"; return 1; }
  check_cleanup_index "$wt" || return 1
  cleanup_changes=$(worktree_status "$wt") || { cleanup_reason="cannot read worktree status"; return 1; }
  if [ "$#" -ge 6 ] && [ "$cleanup_changes" != "$6" ]; then
    cleanup_reason="worktree status changed (worktree gained local files during verification)"; return 1
  fi
  if [ -n "$cleanup_changes" ]; then
    cleanup_artifacts=$(worktree_status "$wt" -z |
      /usr/bin/python3 -I -S -B "$core/lib/worktree-artifacts.py" "$wt") || {
      cleanup_reason="worktree $wt has uncommitted or untracked files (including unverified ignored files)"; return 1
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
  # Approval belongs to this exact registration and symbolic HEAD, even if a
  # concurrent branch switch left the status and approved ref tip unchanged.
  check_cleanup_identity "$wt" "$ref" "$wt_git"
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

# Arguments: worktree, core, ref and caller checkout. Call only after eligibility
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
