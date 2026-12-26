# shellcheck shell=bash
# Resolve the mise executable for credential-bearing commands. These callers use known install
# locations even if a different program named mise is earlier on PATH.
fixed_mise_path() {
  local candidate
  for candidate in /opt/homebrew/bin/mise /usr/local/bin/mise "$HOME/.local/bin/mise"; do
    if [ -x "$candidate" ]; then printf '%s\n' "$candidate"; return 0; fi
  done
  return 1
}

# The env.sh of an environment whose setup put its tools beside the checkout (CLOUD_TOOLS_DIR of
# the workshop's setup script), with mise in them. $1 is a work tree: the folder is looked for
# beside it and beside the repository's main checkout. For a message only: the file lies outside
# the repository, and nothing here reads it.
beside_tools_env() {
  local common checkout
  common="$(git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || common=""
  for checkout in "$1" "${common%/.git}"; do
    if [ -n "$checkout" ] && [ -x "$checkout-tools/bin/mise" ] && [ -f "$checkout-tools/env.sh" ]; then
      printf '%s\n' "$checkout-tools/env.sh"
      return 0
    fi
  done
  return 1
}
