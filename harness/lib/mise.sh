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
