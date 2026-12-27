# shellcheck shell=bash
# A scratch directory exercises create/remove under the current process policy.
# Missing parents are created by the operation, only after preflight succeeds.
probe_directory() {
  local purpose=$1 directory=$2 parent=$2 scratch
  while [ ! -d "$parent" ]; do
    if [ -e "$parent" ] || [ -L "$parent" ]; then
      echo "blocked: $purpose: $parent is not a directory" >&2
      return 1
    fi
    parent=$(dirname "$parent")
  done
  scratch=$(mktemp -d "$parent/.harness-probe.XXXXXX") && rmdir "$scratch" || {
    echo "blocked: $purpose requires writes at $directory" >&2
    return 1
  }
}

preflight_worktree() {
  local destination=$1 branch=$2 common
  common=$(git rev-parse --path-format=absolute --git-common-dir) || return 1
  git check-ref-format --branch "$branch" >/dev/null || return 1
  if [ -e "$destination" ] || [ -L "$destination" ]; then
    echo "blocked: worktree destination already exists: $destination" >&2
    return 1
  fi
  if git show-ref --verify --quiet "refs/heads/$branch"; then
    echo "blocked: branch already exists: $branch" >&2
    echo "  A refused 'git worktree add -b' leaves its branch behind. If this one is that leftover at the base you meant, attach it with 'git worktree add DEST $branch' (no -b)." >&2
    return 1
  fi
  if ! probe_directory "worktree metadata" "$common/worktrees"; then
    echo "  The agent sandbox keeps git's worktree metadata read-only, except for the worktree the session has entered. Create the worktree outside the sandbox, then enter it (Claude Code: EnterWorktree with its path); see 'Worktrees in the agent sandbox' in the core README." >&2
    return 1
  fi
  probe_directory "branch metadata" "$(dirname "$common/refs/heads/$branch")" &&
    probe_directory "worktree destination" "$(dirname "$destination")"
}

# Refuse before setup writes a Git configuration file that this process cannot write. FILE is
# inside DIRECTORY.
probe_git_config() {
  local directory=$1 file=$2
  if [ -e "$directory/$file.lock" ]; then
    echo "blocked: existing Git config lock: $directory/$file.lock" >&2
    return 1
  fi
  probe_directory "setup Git configuration" "$directory"
}

# Probes only what setup will write: the shared config, this worktree's own, or both.
preflight_setup() {
  local expected=$1 common own
  [ "$(git config --get core.hooksPath || true)" != "$expected" ] || return 0
  if [ "$(git config --local --get core.hooksPath || true)" != "$expected" ]; then
    common=$(git rev-parse --path-format=absolute --git-common-dir) || return 1
    probe_git_config "$common" config || return 1
  fi
  if worktree_hooks_override "$expected"; then
    own=$(git rev-parse --absolute-git-dir) || return 1
    probe_git_config "$own" config.worktree || return 1
  fi
}

check_endpoint() {
  # Endpoint declarations are public HTTPS discovery URLs. Disable curl startup
  # files, redirects and credentials; never log response bodies.
  curl -q --proto '=https' --connect-timeout 3 --max-time 6 --fail --silent \
    --show-error --output /dev/null -- "$1"
}

probe_endpoints() {
  local kind name endpoint
  while IFS="$(printf '\t')" read -r kind name endpoint; do
    if [ "$kind" = endpoint ]; then
      check_endpoint "$endpoint" || { echo "blocked: $name needs $endpoint" >&2; return 1; }
    fi
  done
}

# The tagged workshop engine also calls this before altering a consumer branch.
# Read only the declared dependencies; never run a consumer check with a token.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -euo pipefail
  core=$(cd "$(dirname "$0")/.." && pwd)
  branch=$1
  common=$(git rev-parse --path-format=absolute --git-common-dir)
  probe_directory "branch metadata" "$(dirname "$common/refs/heads/$branch")"
  if [ -f harness.toml ]; then
    /usr/bin/awk -f "$core/conf.awk" harness.toml | probe_endpoints
  fi
  if [ -f mise.toml ]; then
    # shellcheck disable=SC1091
    source "$core/lib/mise.sh"
    mise_bin=$(command -v mise || fixed_mise_path)
    "$mise_bin" exec --locked -- true || { echo "blocked: consumer locked mise configuration" >&2; exit 1; }
  fi
fi
