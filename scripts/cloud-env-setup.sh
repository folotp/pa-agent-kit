#!/usr/bin/env bash
# Cloud environment setup script, for Claude Code cloud and Codex Cloud, in any repository.
#
# Purpose:   give every cloud session the same base tools. Started in a checkout of a repository
#            with the harness core, also install the locked tools CI uses, so that red CI is
#            caught before a push. A session that starts elsewhere, such as one on several
#            repositories, runs `./dev setup` in each checkout.
# Usage:     the environment's setup field holds one line that downloads this file and runs it
#            (docs/harness-core.md, 'The line to paste'). No repository is required: this file
#            reads nothing next to it. Run it again from a checkout that has `./dev` and
#            `mise.toml` to install that repository's locked tools too.
# Installs:  Node.js, uv, actionlint, the LSP servers and mise at the versions pinned below;
#            jq, gh, shellcheck and shfmt from the distribution where the image lacks them.
# Network:   nodejs.org, the npm registry, PyPI, the Go module proxy, the apt mirrors and GitHub
#            releases (mise, then the tools in mise.lock). The Organon gate environment also needs
#            a git dependency on GitHub and the tokenizer data host.
# Time:      an environment is cached only when its setup ends within about five minutes.
#
# Where the home folder is read-only (Codex Cloud), the environment sets CLOUD_TOOLS_DIR to a
# writable folder that the session keeps: everything is then installed there, and the script
# writes $CLOUD_TOOLS_DIR/env.sh, which the session sources before using the tools.
# What needs root is skipped where there is neither root nor a passwordless sudo; a missing jq or
# gh is then named as a failure.
#
# These tools are for the session's own use. The checks of a repository run its locked tools
# through ./dev, whatever this script installs. A person moves the pins (harness review). Keep
# MISE_VERSION and MISE_SHA256 in sync with .github/workflows/validate.yml, specs-bump.yml and
# mise-bump.yml (the mise-bump job only reports a newer release).
#
# It runs in every session of the environment, private repositories included, as root where the
# client runs setup as root. It reads no credential, each client connects GitHub itself, and
# nothing in it may name a private repository.
#
# Failures are reported but never abort the script: a missing tool only degrades a
# cloud session, whereas a failed setup script blocks the session from starting.

# The install_* functions run indirectly through step "$@", which ShellCheck
# cannot follow, so it reports them as never invoked.
# shellcheck disable=SC2329
set -uo pipefail

MISE_VERSION="v2026.11.12"
MISE_SHA256="9c12c24f5eac6b6357e5265e2629166cc3005459037f5d747680a99e375ff2ab"

NODE_VERSION="v24.24.0"
NODE_SHA256="e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17" # linux-x64.tar.xz
UV_VERSION="0.13.10"
ACTIONLINT_VERSION="1.7.12"

# Where tools go. BIN_DIR comes before the image's own Node.js and uv on the session PATH.
# Variables, so that the tests can point them at a temporary directory.
BIN_DIR="$HOME/.local/bin"
OPT_DIR=/opt
GO_DIR=/usr/local/go
PROFILE_DIR=/etc/profile.d

failures=()
skipped=()

# Writes $CLOUD_TOOLS_DIR/env.sh, then reads it: the session finds what this run installed, and
# mise, uv and the Organon gates write under that folder instead of the home folder.
use_tools_dir() {
  local dir="$CLOUD_TOOLS_DIR" entry value
  case "$dir" in
    /*) ;;
    *)
      printf 'CLOUD_TOOLS_DIR is not an absolute path\n' >&2
      return 1
      ;;
  esac
  BIN_DIR="$dir/bin"
  OPT_DIR="$dir/opt"
  mkdir -p "$BIN_DIR" "$OPT_DIR" || return 1
  {
    # shellcheck disable=SC2016 # $PATH is for the shell that sources the file to expand.
    printf 'export PATH=%q:"$PATH"\n' "$BIN_DIR"
    for entry in MISE_DATA_DIR:mise/data MISE_CACHE_DIR:mise/cache MISE_STATE_DIR:mise/state \
      MISE_CONFIG_DIR:mise/config ORGANON_DEV_ENV_DIR:organon UV_CACHE_DIR:uv/cache \
      UV_PYTHON_INSTALL_DIR:uv/python UV_PYTHON_BIN_DIR:bin UV_TOOL_DIR:uv/tools UV_TOOL_BIN_DIR:bin \
      XDG_CACHE_HOME:cache XDG_STATE_HOME:state PYTHONUSERBASE:. npm_config_cache:cache/npm \
      GOPATH:go GOBIN:bin; do
      value="$dir/${entry#*:}"
      printf 'export %s=%q\n' "${entry%%:*}" "${value%/.}"
    done
  } >"$dir/env.sh" || return 1
  # shellcheck source=/dev/null
  . "$dir/env.sh"
}

# Runs one named step. A failure is recorded and returned, and the script goes on.
step() {
  local name="$1"
  shift
  printf '==> %s\n' "$name"
  if ! "$@"; then
    printf '!! %s failed (continuing)\n' "$name"
    failures+=("$name")
    return 1
  fi
}

# True for root, or with a sudo that asks no password.
has_root() {
  [ "$(id -u)" -eq 0 ] || sudo -n true >/dev/null 2>&1
}

# skip <reason> <name>...: leaves steps out, for what the environment does not offer. Not a failure.
skip() {
  local reason="$1"
  shift
  printf '%s, skipped: %s\n' "$reason" "$*"
  skipped+=("$@")
}

# sudo is absent when the environment already runs as root.
as_root() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  else
    sudo "$@"
  fi
}

is_linux_x64() {
  [ "$(uname -s)" = Linux ] && [ "$(uname -m)" = x86_64 ] && return 0
  printf 'this download expects a Linux x64 cloud session\n' >&2
  return 1
}

# download_verified <url> <sha256> <file>: fails, leaving nothing to run, unless the content matches.
download_verified() {
  curl -fsSL --retry 3 -o "$3" "$1" && printf '%s  %s\n' "$2" "$3" | sha256sum -c --quiet - && return 0
  rm -f "$3"
  return 1
}

# install_apt_tools <name>...: installs each package whose command, of the same name, is missing.
# One step per package, so that one the distribution lacks does not stop the others.
install_apt_tools() {
  local name missing=()
  for name in "$@"; do
    command -v "$name" >/dev/null 2>&1 || missing+=("$name")
  done
  [ "${#missing[@]}" -eq 0 ] && return 0
  if ! has_root; then
    for name in "${missing[@]}"; do
      case "$name" in
        # The guard refuses what it cannot parse without jq, and GitHub work goes through gh.
        jq | gh) step "$name" false ;;
        *) skip "no root and no sudo" "$name" ;;
      esac
    done
    return 0
  fi
  step "apt package lists" as_root apt-get update -qq
  for name in "${missing[@]}"; do
    step "$name" as_root env DEBIAN_FRONTEND=noninteractive \
      apt-get install -y -qq --no-install-recommends "$name"
  done
}

write_login_path() {
  # Login shells read profile.d in alphabetical order, and the image's nodejs.sh puts its own
  # Node.js first there: this file must sort after it. Its $PATH is for the login shell to expand.
  # shellcheck disable=SC2016
  printf 'export PATH="%s:$PATH"\n' "$BIN_DIR" |
    as_root tee "$PROFILE_DIR/zz-cloud-env.sh" >/dev/null
}

install_node() {
  # The image's own Node.js stays in place; links in BIN_DIR put this one first.
  local dest="$OPT_DIR/node-$NODE_VERSION" tmp tool rc run=command
  [ -w "$OPT_DIR" ] || run=as_root
  if [ ! -x "$dest/bin/node" ]; then
    is_linux_x64 || return 1
    tmp="$(mktemp -d)" || return 1
    # Unpack beside the target and rename, so that an interrupted run leaves no half-built Node.js.
    download_verified "https://nodejs.org/dist/$NODE_VERSION/node-$NODE_VERSION-linux-x64.tar.xz" \
      "$NODE_SHA256" "$tmp/node.tar.xz" &&
      "$run" rm -rf "$dest.partial" "$dest" &&
      "$run" mkdir -p "$dest.partial" &&
      "$run" tar -xJf "$tmp/node.tar.xz" -C "$dest.partial" --strip-components=1 --no-same-owner &&
      "$run" mv "$dest.partial" "$dest"
    rc=$?
    rm -rf "$tmp"
    [ "$rc" -eq 0 ] || return "$rc"
  fi
  for tool in node npm npx corepack; do
    ln -sfn "$dest/bin/$tool" "$BIN_DIR/$tool" || return 1
  done
  # A session's own `npm install -g` must land on its PATH, which has BIN_DIR but not $dest/bin.
  # This is npm's built-in configuration file: the image's npm does not read it.
  printf 'prefix=%s\n' "${BIN_DIR%/bin}" |
    "$run" tee "$dest/lib/node_modules/npm/npmrc" >/dev/null || return 1
  hash -r
  "$BIN_DIR/node" --version
}

install_uv() {
  # The image's own uv can be older than the Organon plugin accepts, hence the pin and the link. It
  # can also sit where `uv.find_uv_bin()` looks first, ahead of the one pip has just installed for
  # this user: take the binary from the installed package's own list of files.
  local installed version
  python3 -m pip install -q --disable-pip-version-check --break-system-packages "uv==$UV_VERSION" || return 1
  installed="$(python3 -c 'import os
from importlib.metadata import files
print(next(os.path.normpath(f.locate()) for f in files("uv") if f.name == "uv" and f.parent.name == "bin"))')" || return 1
  # With a tools folder, pip installs straight into BIN_DIR: a link to itself would destroy it.
  [ "$installed" -ef "$BIN_DIR/uv" ] || ln -sfn "$installed" "$BIN_DIR/uv" || return 1
  version="$("$BIN_DIR/uv" --version)" || return 1
  printf '%s\n' "$version"
  case "$version " in
    "uv $UV_VERSION "*) return 0 ;;
  esac
  printf 'expected uv %s\n' "$UV_VERSION" >&2
  return 1
}

# Another program may be called `go`: take one that answers as the Go toolchain does.
find_go() {
  local candidate
  for candidate in "$(command -v go)" "$GO_DIR/bin/go"; do
    [ -x "$candidate" ] || continue
    case "$("$candidate" version 2>/dev/null)" in
      "go version "*)
        printf '%s\n' "$candidate"
        return 0
        ;;
    esac
  done
  return 1
}

install_actionlint() {
  # Built from the Go module proxy, whose checksum database verifies the source.
  local go
  if ! go="$(find_go)"; then
    skip "no Go toolchain (./dev runs the locked actionlint)" actionlint
    return 0
  fi
  GOBIN="$BIN_DIR" "$go" install "github.com/rhysd/actionlint/cmd/actionlint@v$ACTIONLINT_VERSION" &&
    "$BIN_DIR/actionlint" -version
}

install_mise() {
  is_linux_x64 || return 1
  # A second run, from a checkout, keeps the binary the first one verified.
  printf '%s  %s\n' "$MISE_SHA256" "$BIN_DIR/mise" | sha256sum -c --status - 2>/dev/null && return 0
  local tmp rc
  tmp="$(mktemp -d)" || return 1
  download_verified "https://github.com/jdx/mise/releases/download/${MISE_VERSION}/mise-${MISE_VERSION}-linux-x64" \
    "$MISE_SHA256" "$tmp/mise" &&
    install -m 0755 "$tmp/mise" "$BIN_DIR/mise" &&
    "$BIN_DIR/mise" --version
  rc=$?
  rm -rf "$tmp"
  return "$rc"
}

# Language servers for the LSP plugins (pyright-lsp, bash-lsp, json-lsp, yaml-lsp), which come
# from the user's claude.ai account, not from this repository. Cloud sessions do not start
# plugin language servers yet (docs/harness-core.md, Cloud sessions); the servers are installed
# now so that they are ready when that changes. A plugin starts its server by command name, so
# these are npm packages linked into BIN_DIR and not mise tools, whose directories stay off the
# session PATH on purpose. A person moves the pins.
LSP_NPM_PACKAGES=(
  pyright@1.1.414
  bash-language-server@5.8.1
  yaml-language-server@2.0.0
  vscode-langservers-extracted@4.10.0 # provides vscode-json-language-server
)

# The command each plugin starts its server by.
LSP_COMMANDS=(pyright-langserver bash-language-server yaml-language-server vscode-json-language-server)

install_lsp_servers() {
  local prefix="${BIN_DIR%/bin}/share/lsp-servers" name
  if ! command -v npm >/dev/null 2>&1; then
    printf 'npm not found: the cloud image needs Node.js for the LSP servers\n' >&2
    return 1
  fi
  # A directory of their own: the packages also carry a `pyright` command, which the image has in
  # BIN_DIR already, and npm installs nothing at all rather than replace it.
  npm install -g --prefix "$prefix" --no-fund --no-audit "${LSP_NPM_PACKAGES[@]}" || return 1
  for name in "${LSP_COMMANDS[@]}"; do
    [ -x "$prefix/bin/$name" ] || return 1
    ln -sfn "$prefix/bin/$name" "$BIN_DIR/$name" || return 1
  done
}

report_agent_identity() {
  # Reports names only, never values. A setup script cannot set variables for the session that
  # follows it: they belong in the environment's own settings (docs/harness-core.md, 'Cloud
  # environment of each client'). Without them the pre-push hook refuses the session's commits.
  # Not a failure: Claude Code runs the setup script before it sets the environment's variables.
  local name missing=()
  for name in GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL; do
    [ -n "${!name:-}" ] || missing+=("$name")
  done
  [ "${#missing[@]}" -eq 0 ] && return 0
  printf 'Not set in this shell: %s. Expected while the environment is being built; in a session, add them to its settings.\n' "${missing[*]}"
}

report_outcome() {
  if [ "${#skipped[@]}" -gt 0 ]; then
    printf '\nSkipped: %s\n' "${skipped[*]}"
  fi
  if [ "${#failures[@]}" -gt 0 ]; then
    printf '\nSetup finished with %d failed step(s): %s\n' "${#failures[@]}" "${failures[*]}"
  else
    printf '\nSetup finished.\n'
  fi
}

prepare_organon_gates() {
  # Cloud sessions run the Organon spec and token gates offline: the network works here, in
  # setup, and not necessarily later. Build the locked environment and tokenizer data now.
  # `./dev x` puts the mise-pinned uv on PATH; scripts/dev prepare is the plugin's contract.
  [ -x plugins/organon/scripts/dev ] || return 0
  ./dev x plugins/organon/scripts/dev prepare
}

# Locked tools of the repository in the current directory, when it uses the harness core.
setup_repository() {
  step "trust repository mise config" "$BIN_DIR/mise" trust mise.toml &&
    step "locked repository tools" ./dev setup &&
    step "Organon gate environment" prepare_organon_gates
}

main() {
  if [ -n "${CLOUD_TOOLS_DIR:-}" ]; then
    # Nothing below can be installed without it: stop here, still without failing the session.
    step "tools folder" use_tools_dir || { report_outcome; return 0; }
  fi
  mkdir -p "$BIN_DIR"
  export PATH="$BIN_DIR:$PATH"

  if has_root; then
    step "login shell PATH" write_login_path
  else
    skip "no root and no sudo" "login shell PATH"
  fi
  # The guard parses hook input with jq before a repository command can run under mise. Every
  # GitHub operation of the harness goes through gh. bash-language-server runs shellcheck.
  install_apt_tools jq gh shellcheck shfmt
  step "Node.js $NODE_VERSION" install_node
  step "uv $UV_VERSION" install_uv
  step "actionlint $ACTIONLINT_VERSION" install_actionlint
  step "LSP servers" install_lsp_servers
  if step "mise $MISE_VERSION" install_mise && [ -x ./dev ] && [ -f mise.toml ]; then
    setup_repository
  else
    printf '\nNo repository tools installed: run ./dev setup in a checkout that uses the harness core.\n'
  fi
  report_agent_identity
  report_outcome
  return 0
}

# Everything above only defines names: a truncated download runs nothing, and the tests can
# source this file.
if [ "${BASH_SOURCE[0]:-$0}" = "$0" ]; then
  main "$@"
fi
