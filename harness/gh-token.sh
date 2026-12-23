#!/bin/bash -p
# GitHub identities for agents on PA's Mac.
#
# Agents act on GitHub as their own GitHub App ("<slug>[bot]"), with a
# one-hour installation token limited to one repository. PA's own token is
# released only through a Keychain item that prompts on every read, for one
# command at a time. See harness/gh-token.md for setup and the routine.
#
# Usage: see usage() below (also printed by -h).
#
# Secrets: the App key and every token stay in shell variables and pipes.
# Nothing is written to disk, nothing is logged, and no error message
# includes a key or a token (only HTTP status and GitHub's own message).
# A token minted for --info or -- CMD is revoked by an exit trap set right
# after minting, so an error or Ctrl-C revokes it too. A --print token is
# the caller's, never revoked here: it expires within the hour.
# Owner mode (owner -- CMD) exports PA's token to CMD and everything CMD
# starts, for as long as they run; nothing here can narrow or revoke it.
set -euo pipefail

readonly API="https://api.github.com"
readonly KEY_SERVICE="github-app-key"     # Keychain: one item per App, account = <app>, base64 PEM
readonly OWNER_SERVICE="github-owner-token"  # Keychain: PA's token, created with -T "" (prompts on read)
readonly OWNER_ACCOUNT="folotp"               # PA's GitHub account, the owner of every repository

# Client IDs are public identifiers (shown on each App's settings page),
# used as the JWT issuer. They are not secrets.
app_client_id() {
  case "$1" in
    claude)      echo "Iv23li93JbcQEcW5fiFP" ;;
    codex)       echo "Iv23liyqCxYwVTXgMJgs" ;;
    antigravity) echo "Iv23liW8IXluzu06qaSm" ;;
    *)           return 1 ;;
  esac
}

# A refusal: the reason, then what happened, what is left for PA and the next step (24i's output
# rule), on stderr. Nothing was run by the script when it refuses.
die() {
  printf 'gh-token: %s\n' "$*" >&2
  # A failed revocation (revoke_minted) comes after the command ran: its own line says enough.
  [[ -z ${revoking:-} ]] || exit 1
  printf 'done: refused; the command did not run\nleft for PA: nothing, unless the line above names a Keychain item or an App setting (gh-token.md)\nnext: fix what the line above names, then re-run the same command\n' >&2
  exit 1
}

usage() {
  printf '%s\n' 'Usage:
  gh-token.sh <app> [--repo OWNER/NAME] [--read-only] -- CMD...  run CMD as the bot, then revoke
  gh-token.sh <app> [--repo OWNER/NAME] [--read-only] --info     print expiry and scope, no token
  gh-token.sh <app> --read-request JSON             fixed GitHub reader with a read-only App token
                                                    (for the request'\''s repository when PA owns it, else the current one)
  gh-token.sh <app> [--repo OWNER/NAME] [--read-only] --print    print a token on stdout (never revoked here)
  gh-token.sh owner -- CMD...                      run CMD with PA'\''s token (prompts)
  gh-token.sh upstream-preview DRAFT
  gh-token.sh upstream-publish DRAFT SHA256        submit exactly one reviewed contribution (prompts)
  gh-token.sh upstream-status DRAFT SHA256         read the local reservation without network access
  gh-token.sh upstream-reconcile DRAFT SHA256      reconcile through the dedicated reader
  gh-token.sh upstream-identity LOGIN              verify the upstream identity and scope (prompts)

<app> is one of: claude, codex, antigravity.
--repo defaults to the origin remote of the current directory.
--read-only narrows every permission of the token to read (the release gate'\''s reads).' >&2
  exit 2
}

# The token minted for --info or -- CMD, revoked by the exit trap (revoke_minted).
minted_token=""
revoke_minted() {
  [[ -n $minted_token ]] || return 0
  # In a subshell: a failed request (api dies) must not replace the command's exit status.
  (revoking=1; api DELETE /installation/token token "$minted_token" >/dev/null) ||
    printf 'gh-token: revoke failed; the token expires within the hour\n' >&2
  minted_token=""
}

b64url() { /usr/bin/openssl base64 -A | tr '+/' '-_' | tr -d '='; }

# api METHOD PATH AUTH_SCHEME CREDENTIAL [JSON_BODY]
# The Authorization header goes to curl on stdin, never on its command line.
# On failure, prints only the HTTP status and GitHub's "message" field.
api() {
  local method=$1 path=$2 scheme=$3 cred=$4 body=${5:-} out status
  # --max-time: a request that hangs ends in a refusal, not a stuck command (Codex C23).
  local -a args=(-q -sS --max-time 30 -X "$method" -H @- -H "Accept: application/vnd.github+json"
                 -H "X-GitHub-Api-Version: 2022-11-28" -w '\n%{http_code}')
  [[ -n $body ]] && args+=(-H "Content-Type: application/json" --data "$body")
  out=$(printf 'Authorization: %s %s\n' "$scheme" "$cred" | curl "${args[@]}" "$API$path") \
    || die "request failed: $method $path (curl error)"
  status=${out##*$'\n'}
  out=${out%$'\n'*}
  if [[ $status != 2* ]]; then
    die "$method $path: HTTP $status: $(printf '%s' "$out" | jq -r '.message // "no message"' 2>/dev/null || echo 'unreadable body')"
  fi
  printf '%s' "$out"
}

# Resolve OWNER/NAME from --repo or from the origin remote (https or ssh form).
resolve_repo() {
  local repo=$1 url
  if [[ -z $repo ]]; then
    url=$(git remote get-url origin 2>/dev/null) || die "no --repo given and no origin remote here"
    case "$url" in
      https://github.com/*) repo=${url#https://github.com/} ;;
      git@github.com:*) repo=${url#git@github.com:} ;;
      ssh://git@github.com/*) repo=${url#ssh://git@github.com/} ;;
      *) die "origin is not a GitHub repository URL" ;;
    esac
    repo=${repo%.git}
  fi
  [[ $repo =~ ^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$ && ${repo#*/} != . && ${repo#*/} != .. ]] || die "not an OWNER/NAME repository"
  printf '%s' "$repo"
}

# reader_repo REQUEST_JSON: the repository the reader's read-only token is minted for. A request for
# a repository owned by PA (OWNER_ACCOUNT) mints for that repository, so a session reads every one of
# PA's repositories (issue #267) with the same read-only installation token, narrowed to that one
# repository. Any other request, and a request this function cannot read, prints nothing: the caller
# then falls back to the current checkout's repository, and a third party's public repository stays
# readable (anonymously, or through that token for GraphQL). No new credential or token kind.
reader_repo() {
  local repo
  repo=$(printf '%s' "$1" | jq -er '.repo | strings' 2>/dev/null) || return 0
  [[ $repo =~ ^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$ && ${repo#*/} != . && ${repo#*/} != .. && $repo != *.git ]] || return 0
  [[ $(printf '%s' "${repo%%/*}" | tr '[:upper:]' '[:lower:]') == "$OWNER_ACCOUNT" ]] || return 0
  printf '%s' "$repo"
}

# Sign a 9-minute App JWT. The PEM reaches openssl through a pipe, not a file.
app_jwt() {
  local client_id=$1 pem=$2 now header payload signature
  now=$(date +%s)
  header=$(printf '{"alg":"RS256","typ":"JWT"}' | b64url)
  payload=$(printf '{"iat":%d,"exp":%d,"iss":"%s"}' $((now - 60)) $((now + 540)) "$client_id" | b64url)
  signature=$(printf '%s.%s' "$header" "$payload" \
    | /usr/bin/openssl dgst -sha256 -binary -sign <(printf '%s\n' "$pem") 2>/dev/null | b64url) \
    || die "could not sign the JWT (is the stored key a valid PEM?)"
  [[ -n $signature ]] || die "could not sign the JWT (is the stored key a valid PEM?)"
  printf '%s.%s.%s' "$header" "$payload" "$signature"
}

# Git and gh read the token from GH_TOKEN. The credential helper list is
# reset first for every URL (credential.helper empty, not only github.com's),
# then only the bot helper is added, for https://github.com. So no other helper,
# such as the system osxkeychain, ever runs: not to read a stored credential and
# not to store one, including a sandbox proxy's credential for its own
# http://127.0.0.1:<port> URL (issue #160). ssh remotes on github.com are
# rewritten to https for the same reason.
# Every Git setting the caller passed through the environment is discarded first (review C1):
# GIT_CONFIG_PARAMETERS and every GIT_CONFIG_* variable, at any index and past the count, so that
# no helper or setting the caller chose (a sandbox's proxy credential helper included) runs with
# the token, and the gate can compare the entries exactly. Only http.proxyAuthMethod survives, as
# git's own GIT_HTTP_PROXY_AUTHMETHOD and only as one of git's fixed keywords: a sandbox proxy that
# carries its credentials in https_proxy needs it (Claude Code: basic), and it runs nothing.
export_git_auth() {
  local var method=""
  local -a caller=()
  for var in $(compgen -e); do
    case $var in GIT_CONFIG_*) caller+=("$var=${!var}") ;; esac
  done
  if [[ ${#caller[@]} -gt 0 ]]; then
    method=$(env -i PATH=/usr/bin:/bin GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null "${caller[@]}" \
      /usr/bin/git -C / config --no-includes --get http.proxyAuthMethod 2>/dev/null) || method=""
    for var in $(compgen -e); do
      case $var in GIT_CONFIG_*) unset "$var" ;; esac
    done
  fi
  case $method in
    anyauth | basic | digest | negotiate | ntlm) export GIT_HTTP_PROXY_AUTHMETHOD=$method ;;
  esac
  export GH_TOKEN=$1
  unset GITHUB_TOKEN
  export GIT_CONFIG_COUNT=3
  export GIT_CONFIG_KEY_0="credential.helper" GIT_CONFIG_VALUE_0=""
  # shellcheck disable=SC2016  # expanded by git's shell at use, not here
  export GIT_CONFIG_KEY_1="credential.https://github.com.helper" \
         GIT_CONFIG_VALUE_1='!f() { test "$1" = get && printf "username=x-access-token\npassword=%s\n" "$GH_TOKEN"; }; f'
  export GIT_CONFIG_KEY_2="url.https://github.com/.insteadOf" GIT_CONFIG_VALUE_2="git@github.com:"
}

# token_request NAME INSTALLATION_JSON READ_ONLY: the body of the token request. The token is
# always limited to the one repository NAME; with READ_ONLY non-empty, every permission the
# installation holds is requested at level read (GitHub accepts a subset of the installation's
# permissions, and refuses the request rather than widen one).
token_request() {
  printf '%s' "$2" | jq -ces --arg repo "$1" --arg ro "$3" '
    select(length == 1) | .[0] |
    select((.id | type == "number" and . > 0 and floor == .) and
           (.permissions | type == "object" and length > 0 and
            all(.[]; . == "read" or . == "write" or . == "admin"))) |
    {repositories: [$repo], permissions: (.permissions | if $ro == "" then . else map_values("read") end)}'
}

# Report only the service/account and shell exit codes. Metadata describes visibility
# to this process. A failed search cannot establish that an item needs creating.
keychain_refusal() {
  local service=$1 account=$2 metadata_rc=$3 value_rc=$4 reason next
  if [[ $metadata_rc == 0 ]]; then
    reason="Keychain item $service/$account was visible, but its value was not released"
    next="review access to this item for the invoking process"
  else
    reason="this process could not locate Keychain item $service/$account"
    next="compare the same metadata lookup in Terminal: /usr/bin/security find-generic-password -s $service -a $account >/dev/null"
  fi
  printf 'gh-token: %s (metadata exit %s, value lookup %s)\n' "$reason" "$metadata_rc" "$value_rc" >&2
  if [[ $metadata_rc != 0 && ( $account == codex || $service == "$OWNER_SERVICE" ) ]]; then
    printf '%s\n' 'Local Codex: if this ran in the default sandbox, request require_escalated once for the exact authorized wrapper command. If already escalated, report the lookup statuses.' >&2
  fi
  printf 'done: no token minted or wrapped command run\nleft for PA: check item visibility or access if the authorized invocation still fails (gh-token.md)\nnext: %s\n' "$next" >&2
  exit 1
}

run_as_owner() {
  local token
  [[ $# -gt 0 ]] || die "owner needs a command after --"
  # Check visibility first so that an unavailable item never triggers a value request.
  security find-generic-password -s "$OWNER_SERVICE" -a "$OWNER_ACCOUNT" >/dev/null 2>&1 ||
    keychain_refusal "$OWNER_SERVICE" "$OWNER_ACCOUNT" "$?" "not attempted"
  printf 'gh-token: releasing the owner token for one command: %s\n' "$*" >&2
  token=$(security find-generic-password -s "$OWNER_SERVICE" -a "$OWNER_ACCOUNT" -w 2>/dev/null) ||
    keychain_refusal "$OWNER_SERVICE" "$OWNER_ACCOUNT" 0 "exit $?"
  export_git_auth "$token"
  unset token
  PATH="${caller_path:-$PATH}" exec "$@"
}

main() {
  [[ $# -ge 1 ]] || usage
  local app=$1; shift
  local repo="" mode="" read_only=""
  case $app in
    -h|--help) usage ;;
    upstream-preview | upstream-publish | upstream-reconcile | upstream-status | upstream-identity)
      local core_dir
      core_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
      if [[ ${CLAUDE_CODE_REMOTE:-} == true && ( $app == upstream-publish || $app == upstream-identity ) ]]; then
        die "upstream publishing credentials require an attended local session; use /dev-file-upstream"
      fi
      if [[ $app != upstream-identity ]]; then
        HARNESS_TRACKING_REPO=$(resolve_repo "")
        export HARNESS_TRACKING_REPO
      fi
      # Exec preserves the publisher's outcome code, including uncertain (3), without bot retry text.
      exec /usr/bin/python3 -IB "$core_dir/github-upstream" "${app#upstream-}" "$@"
      ;;
  esac

  # Renamed in session 24h (24g C6), with no alias: one line names the new mode.
  if [[ $app == pa ]]; then
    printf 'gh-token: the pa mode is now owner: run gh-token.sh owner -- CMD (Keychain item %s, see gh-token.md)\n' "$OWNER_SERVICE" >&2
    exit 1
  fi
  if [[ $app == owner ]]; then
    [[ ${1:-} == -- ]] || die "usage: gh-token.sh owner -- CMD..."
    shift
    run_as_owner "$@"
  fi

  if [[ ${1:-} == --read-request ]]; then
    [[ $# == 2 ]] || usage
    mode="reader"
    read_only=1
    repo=$(reader_repo "$2")
    shift
  fi

  while [[ $mode != reader && $# -gt 0 ]]; do
    case $1 in
      --repo) repo=${2:?--repo needs OWNER/NAME}; shift 2 ;;
      --info) [[ -z $mode ]] || usage; mode="info"; shift ;;
      --print) [[ -z $mode ]] || usage; mode="print"; shift ;;
      --read-only) read_only=1; shift ;;
      --) [[ -z $mode ]] || usage; mode="exec"; shift; break ;;
      *) usage ;;
    esac
  done
  # Printing a token is never the default: it needs --print (finding K24).
  [[ -n $mode ]] || usage
  [[ $mode != exec || $# -gt 0 ]] || die "no command after --"

  local client_id key_b64 pem jwt install_json install_id token_json token slug
  client_id=$(app_client_id "$app") || die "unknown app: $app (claude, codex, antigravity)"
  [[ -n $client_id ]] || die "no Client ID recorded for $app in this script"
  [[ -x /usr/bin/openssl ]] || die "App authentication needs /usr/bin/openssl"
  repo=$(resolve_repo "$repo")

  local value_rc metadata_rc=0
  key_b64=$(security find-generic-password -s "$KEY_SERVICE" -a "$app" -w 2>/dev/null) || {
    value_rc=$?
    security find-generic-password -s "$KEY_SERVICE" -a "$app" >/dev/null 2>&1 || metadata_rc=$?
    keychain_refusal "$KEY_SERVICE" "$app" "$metadata_rc" "exit $value_rc"
  }
  pem=$(printf '%s' "$key_b64" | tr -d ' \n' | /usr/bin/openssl base64 -d -A 2>/dev/null) || true
  unset key_b64
  [[ $pem == -----BEGIN* ]] || die "Keychain item $KEY_SERVICE/$app is not a base64-encoded PEM"

  jwt=$(app_jwt "$client_id" "$pem")
  unset pem
  # A PA repository the App is not installed on falls back to the current checkout, as a read did before #267.
  if [[ $mode == reader && -n $repo && $repo != "$(resolve_repo "")" ]]; then
    install_json=$(api GET "/repos/$repo/installation" Bearer "$jwt" 2>/dev/null) || {
      repo=$(resolve_repo "")
      install_json=$(api GET "/repos/$repo/installation" Bearer "$jwt")
    }
  else
    install_json=$(api GET "/repos/$repo/installation" Bearer "$jwt")
  fi
  local request
  request=$(token_request "${repo#*/}" "$install_json" "$read_only") ||
    die "invalid installation or permissions; no token requested"
  install_id=$(printf '%s' "$install_json" | jq -er '.id | numbers | select(. > 0 and floor == .)') ||
    die "missing installation id"
  # Validate the serialized body separately. An empty body requests installation defaults.
  printf '%s' "$request" | jq -es --arg repo "${repo#*/}" --arg ro "$read_only" --argjson installation "$install_json" '
    length == 1 and (.[0] | keys == ["permissions","repositories"] and .repositories == [$repo]
      and (.permissions | type == "object" and length > 0)
      and .permissions == ($installation.permissions | if $ro == "" then . else map_values("read") end))' >/dev/null ||
    die "invalid authorization request; no token requested"
  token_json=$(api POST "/app/installations/$install_id/access_tokens" Bearer "$jwt" "$request")
  token=$(printf '%s' "$token_json" | jq -er '.token | strings | select(test("^[A-Za-z0-9_.-]+$"))') ||
    die "GitHub returned no usable token"
  minted_token=$token
  trap revoke_minted EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  printf '%s' "$token_json" | jq -es --arg repo "$repo" --argjson req "$request" '
    length == 1 and (.[0] | .repository_selection == "selected" and
      ([.repositories[].full_name | ascii_downcase] == [($repo | ascii_downcase)]) and
      .permissions == $req.permissions and (.expires_at | fromdateiso8601 > now))' >/dev/null ||
    die "GitHub returned unusable expiry or scope; refusing token"
  if [[ $mode == print ]]; then
    minted_token=""
    printf '%s\n' "$token"
    return 0
  fi

  if [[ $mode == info ]]; then
    # Scope and expiry only: the token itself is never printed.
    printf '%s' "$token_json" | jq --arg app "$app" --arg repo "$repo" \
      '{app: $app, repo: $repo, expires_at, permissions, repository_selection}'
    return 0
  fi
  unset token_json

  if [[ $mode == reader ]]; then
    local dir
    dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
    printf '%s\n' "$token" | /usr/bin/python3 -IB "$dir/github-read" --token-pipe "$1"
    return
  fi

  # exec: run the command with the bot's token, revoke the token afterwards. The bot opens the PRs and
  # comments; commits are the agent account's in every client (harness ADR 0007, Identity).
  slug=$(api GET /app Bearer "$jwt" | jq -er '.slug | strings | select(test("^[a-zA-Z0-9-]+$"))') || die "missing App identity"
  unset jwt
  local name email identity
  identity="$(dirname "${BASH_SOURCE[0]}")/agent-identity"
  name=$(sed -n 's/^name=//p' "$identity") || die "missing agent identity"
  email=$(sed -n 's/^email=//p' "$identity") || die "missing agent identity"
  [[ -n $name && -n $email ]] || die "missing agent identity"
  export HARNESS_BOT="$app"  # Used to render the next terminal command.
  export HARNESS_BOT_REPO="$repo"  # Binds the fixed upstream backlink to the actual bot scope.
  export HARNESS_BOT_LOGIN="${slug}[bot]"  # Who the token acts as on GitHub, never who commits.
  export GIT_AUTHOR_NAME="$name" GIT_AUTHOR_EMAIL="$email"
  export GIT_COMMITTER_NAME="$name" GIT_COMMITTER_EMAIL="$email"
  export_git_auth "$token"
  printf 'gh-token: running as %s[bot] on %s\n' "$slug" "$repo" >&2

  local rc=0
  PATH="${caller_path:-$PATH}" "$@" || rc=$?
  revoke_minted
  unset token GH_TOKEN
  return "$rc"
}

# Run only when executed, so tests can source the functions.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  caller_path=$PATH
  export PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin
  main "$@"
fi
