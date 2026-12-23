#!/usr/bin/env bash
# Cloud environment setup script, for Claude Code cloud and Codex Cloud.
#
# Purpose:   give cloud sessions the tool versions CI uses, so a
#            cloud session can catch red CI before pushing instead of after.
# Usage:     run `bash scripts/cloud-env-setup.sh` once the repository is checked
#            out. A pasted setup script can run the mise bootstrap before checkout:
#            the repository step is then deferred until `./dev` and `mise.toml` exist.
# Network:   downloads use GitHub releases (mise, then the tools in mise.lock). The Organon
#            gate environment also needs PyPI, GitHub (a git dependency) and the tokenizer
#            data host, so the environment's network access must allow them during setup.
#            The LSP servers come from the npm registry, and shellcheck from the apt mirrors.
#
# Repository tools come from mise.lock via ./dev. Keep MISE_VERSION and MISE_SHA256
# below in sync with .github/workflows/validate.yml, specs-bump.yml and mise-bump.yml
# (a person moves them, the mise-bump job only reports a newer release).
#
# It reads no credential: each client connects GitHub itself.
#
# Failures are reported but never abort the script: a missing tool only degrades a
# cloud session, whereas a failed setup script blocks the session from starting.

# The install_* functions run indirectly through step "$@", which ShellCheck
# cannot follow, so it reports them as never invoked.
# shellcheck disable=SC2329
set -uo pipefail

MISE_VERSION="v2026.11.12"
MISE_SHA256="9c12c24f5eac6b6357e5265e2629166cc3005459037f5d747680a99e375ff2ab"

failures=()

step() {
  local name="$1"
  shift
  printf '==> %s\n' "$name"
  if ! "$@"; then
    printf '!! %s failed (continuing)\n' "$name"
    failures+=("$name")
  fi
}

# sudo is absent when the environment already runs as root.
as_root() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  else
    sudo "$@"
  fi
}

install_apt_packages() {
  command -v apt-get >/dev/null 2>&1 || return 1
  as_root apt-get update -qq &&
    as_root env DEBIAN_FRONTEND=noninteractive \
      apt-get install -y -qq --no-install-recommends "$@"
}

install_guard_jq() {
  # The guard parses hook input before a repository command can run under mise.
  command -v jq >/dev/null 2>&1 && return 0
  install_apt_packages jq
}

install_mise() {
  if [ "$(uname -s)" != Linux ] || [ "$(uname -m)" != x86_64 ]; then
    printf 'mise bootstrap expects a Linux x64 cloud session\n' >&2
    return 1
  fi
  local tmp rc
  tmp="$(mktemp -d)" || return 1
  curl -fsSL -o "$tmp/mise" "https://github.com/jdx/mise/releases/download/${MISE_VERSION}/mise-${MISE_VERSION}-linux-x64" &&
    (cd "$tmp" && printf '%s  mise\n' "$MISE_SHA256" | sha256sum -c -) &&
    mkdir -p "$HOME/.local/bin" &&
    install -m 0755 "$tmp/mise" "$HOME/.local/bin/mise" &&
    "$HOME/.local/bin/mise" --version
  rc=$?
  rm -rf "$tmp"
  return "$rc"
}

# Language servers for the LSP plugins (pyright-lsp, bash-lsp, json-lsp, yaml-lsp), which come
# from the user's claude.ai account, not from this repository. Cloud sessions do not start
# plugin language servers yet (docs/harness-core.md, Cloud sessions); the servers are installed
# now so that they are ready when that changes. A plugin starts its server by command name, so
# these are npm globals on the session PATH and not mise tools, whose directories stay off the
# outer PATH on purpose (see run_dev). A person moves the pins.
LSP_NPM_PACKAGES=(
  pyright@1.1.414
  bash-language-server@5.8.1
  yaml-language-server@2.0.0
  vscode-langservers-extracted@4.10.0 # provides vscode-json-language-server
)

install_lsp_servers() {
  if ! command -v npm >/dev/null 2>&1; then
    printf 'npm not found: the cloud image needs Node.js for the LSP servers\n' >&2
    return 1
  fi
  as_root env "PATH=$PATH" npm install -g --no-fund --no-audit "${LSP_NPM_PACKAGES[@]}" || return 1
  # bash-language-server runs shellcheck for diagnostics. The distribution build is enough
  # for editor feedback; the pinned one under mise still gates ./dev check and ./dev ci.
  command -v shellcheck >/dev/null 2>&1 && return 0
  install_apt_packages shellcheck
}

run_dev() {
  # Scope the mise location to ./dev; no activation or shim directory on the outer PATH.
  PATH="$HOME/.local/bin:$PATH" ./dev "$@"
}

check_agent_identity() {
  # Reports names only, never values. A setup script cannot set variables for the session that
  # follows it: they belong in the environment's own settings (docs/harness-core.md, 'Cloud
  # environment of each client'). Without them the pre-push hook refuses the session's commits.
  local name missing=()
  for name in GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL; do
    [ -n "${!name:-}" ] || missing+=("$name")
  done
  [ "${#missing[@]}" -eq 0 ] && return 0
  printf 'not set in this environment: %s\n' "${missing[*]}" >&2
  return 1
}

install_gh() {
  # Every GitHub operation of the harness goes through gh, with the session's own credential.
  command -v gh >/dev/null 2>&1 && return 0
  install_apt_packages gh
}

prepare_organon_gates() {
  # Cloud sessions run the Organon spec and token gates offline: the network works here, in
  # setup, and not necessarily later. Build the locked environment and tokenizer data now.
  # `./dev x` puts the mise-pinned uv on PATH; scripts/dev prepare is the plugin's contract.
  [ -x plugins/organon/scripts/dev ] || return 0
  run_dev x plugins/organon/scripts/dev prepare
}
step "mise ${MISE_VERSION}" install_mise
if [ ! -x ./dev ] || [ ! -f mise.toml ]; then
  printf '\nRepository setup deferred until checkout.\n'
else
  if [ -z "${failures[*]:-}" ]; then
    step "trust repository mise config" "$HOME/.local/bin/mise" trust mise.toml
  fi
  if [ -z "${failures[*]:-}" ]; then
    step "locked repository tools" run_dev setup
    if [ -z "${failures[*]:-}" ]; then
      step "Organon gate environment" prepare_organon_gates
    fi
  else
    printf 'Repository setup skipped after a bootstrap failure.\n'
  fi
fi
# The guard needs jq even when repository setup is deferred.
step "guard jq" install_guard_jq
step "GitHub CLI" install_gh
step "LSP servers" install_lsp_servers
step "agent commit identity" check_agent_identity

if [ -n "${failures[*]:-}" ]; then
  printf '\nSetup finished with %d failed step(s): %s\n' \
    "${#failures[@]}" "${failures[*]}"
elif [ -x ./dev ] && [ -f mise.toml ]; then
  printf '\nSetup finished: locked tools ready; run ./dev ci.\n'
else
  printf '\nSetup finished: cloud prerequisites ready, repository setup deferred.\n'
fi
exit 0
