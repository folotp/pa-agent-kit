"""Fixed GitHub transport: one request, one checked answer.

API requests go through `gh api`, so they carry the session's own credential: `gh`'s login on a local
machine, the vendor's connection in a cloud session, the job's token in Actions. This code never reads, prints
or stores that credential. The signed-out pages of github.com are fetched directly, without one.
"""
import base64
import http.client
import io
import json
import os
import re
import ssl
import subprocess
from pathlib import Path
import urllib.parse

API = "api.github.com"
WEB = "github.com"
MAX_RESPONSE = 8 * 1024 * 1024
REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}", re.ASCII)
NODE = re.compile(r"[A-Za-z0-9_+/=-]{1,200}", re.ASCII)


class Refusal(Exception):
    """An operation could not proceed."""


NO_LOGIN = ("GitHub has no credential in this session. Locally, PA signs gh in as the agent account "
            "(`gh auth login`); in a cloud session, PA connects the vendor's GitHub integration.")
# Claude Code's proxy answers GraphQL with 403 whatever the credential (harness ADR 0007, G1).
NO_GRAPHQL = ("This operation needs GitHub's GraphQL API, which a Claude Code cloud session cannot use: the approved "
              "GraphQL exception of pa-agent-kit's root ADR 0003. Run it in a local session.")
# Its proxy also refuses paths outside a repository (/users/…) and most of Actions, attached or not.
PATH_REFUSED = ("A Claude Code cloud session cannot read this: its GitHub proxy refuses the API path (HTTP 403). Run it "
                "in a local session.")
NOT_ATTACHED = ("This cloud session has no access to that repository (HTTP 403). Attach the repository to the "
                "session, then retry.")


class RequestFailed(Refusal):
    """GitHub did not answer as expected. `reason` replaces the sentence derived from the status."""

    def __init__(self, status=None, headers=None, unreachable=False, reason=None, secondary=False):
        self.status, self.headers = status, headers or {}
        # A secondary limit answers 403 with `retry-after` while quota is left.
        # One can also carry neither header: `secondary` says that the answer's body names it.
        self.rate_limited = status == 429 or (status == 403 and (
            secondary or self.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in self.headers))
        if reason:
            pass
        elif unreachable:
            # Name the layer, never the address: proxy URLs can carry credentials.
            reason = ("GitHub could not be reached: a network, DNS or https_proxy failure. "
                      "In an agent sandbox, check that https_proxy is set and allows the GitHub host.")
        elif status == 401:
            reason = "GitHub rejected authentication (HTTP 401). Check identity and renew the credential."
        elif self.rate_limited:
            reason = "GitHub rate limited this read. Wait for the rate limit to reset."
        elif status in (403, 404):
            reason = f"GitHub refused access or the resource is unavailable (HTTP {status})."
        elif status in (301, 302, 307, 308):
            reason = "GitHub redirected the request. Resolve the canonical destination and review it again."
        elif status:
            reason = f"GitHub returned HTTP {status}."
        else:
            reason = "GitHub's response was unavailable or unreadable."
        # An answer that says "not for this account", which GitHub also gives for what does not exist.
        self.hidden = status in (403, 404) and not self.rate_limited
        super().__init__(reason)


MAX_LOGIN_LENGTH = 39  # GitHub's limit, not counting a bot's "[bot]"
# Alphanumeric runs joined by single hyphens: no leading, trailing or doubled hyphen. Used with fullmatch.
LOGIN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*(?:\[bot\])?")


def is_login(value):
    """Whether `value` is a GitHub login (a bot's ends in `[bot]`), within GitHub's length limit."""
    return (isinstance(value, str) and LOGIN.fullmatch(value) is not None
            and len(value[:-len("[bot]")] if value.endswith("[bot]") else value) <= MAX_LOGIN_LENGTH)


def repo_name(value):
    if not isinstance(value, str) or not REPO.fullmatch(value) or value.split("/")[1] in {".", ".."}:
        raise Refusal("Use a GitHub repository in OWNER/NAME form.")
    return value


def node_id(value):
    if not isinstance(value, str) or not NODE.fullmatch(value):
        raise Refusal("Use an opaque GitHub node ID.")
    return value


def number(value):
    if type(value) is not int or not 1 <= value <= 2**31 - 1:
        raise Refusal("Use a positive GitHub number.")
    return value


def proxy_for(host, environ=None):
    """Return (proxy_host, proxy_port, tunnel_headers) for `host`, or None to connect directly.

    Agent sandboxes (Claude Code's included) refuse direct DNS and egress, and announce their
    filtering proxy in https_proxy, as curl and git expect. The proxy is an http:// CONNECT
    proxy; its optional user:password becomes a Proxy-Authorization header that only the proxy
    sees.
    no_proxy entries ("*", a host, or a domain suffix with or without a leading dot) exempt a
    host. Any other proxy scheme is refused rather than silently bypassed.
    """
    environ = os.environ if environ is None else environ
    raw = environ.get("https_proxy") or environ.get("HTTPS_PROXY") or ""
    if not raw:
        return None
    for entry in (environ.get("no_proxy") or environ.get("NO_PROXY") or "").split(","):
        entry = entry.strip().lower().lstrip(".")
        if entry == "*" or (entry and (host == entry or host.endswith("." + entry))):
            return None
    try:
        proxy = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
        port = proxy.port or 1080  # curl's default proxy port, for parity with the git path.
    except ValueError as exc:
        raise Refusal("The https_proxy setting is not a usable proxy URL.") from exc
    if proxy.scheme != "http" or not proxy.hostname:
        raise Refusal("Only an http:// CONNECT proxy is supported in https_proxy.")
    headers = {}
    if proxy.username is not None:
        user = urllib.parse.unquote(proxy.username)
        password = urllib.parse.unquote(proxy.password or "")
        headers["Proxy-Authorization"] = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
    return proxy.hostname, port, headers


def connection(host, timeout):
    """Open a verified TLS connection to `host`, tunnelled through https_proxy when one is set."""
    context = ssl.create_default_context()
    proxy = proxy_for(host)
    if proxy is None:
        return http.client.HTTPSConnection(host, timeout=timeout, context=context)
    proxy_host, proxy_port, headers = proxy
    # With a tunnel, http.client verifies the certificate against `host`, not the proxy.
    stream = http.client.HTTPSConnection(proxy_host, proxy_port, timeout=timeout, context=context)
    stream.set_tunnel(host, 443, headers=headers)
    return stream


class GhApi:
    """One API request sent by `gh api`, behind the http.client methods that `GitHub` calls.

    `gh` finds the credential itself, and the proxy too. A request that got no HTTP answer raises in `connect`'s
    terms: OSError, or a Refusal when `gh` has no login.
    """

    # Settings that make gh print more than the plain answer: a trace of the request, or terminal colors.
    NOISE = ("GH_DEBUG", "DEBUG", "GH_FORCE_TTY", "CLICOLOR_FORCE")

    def __init__(self, timeout):
        self.timeout, self.output = timeout, b""

    def connect(self):
        """Nothing to open: gh connects when the request is sent."""

    def request(self, method, path, body, headers):
        command = ["gh", "api", "--hostname", WEB, "--include", "--method", method, path]
        for name, value in headers.items():
            command += ["--header", f"{name}: {value}"]
        # Without --input, gh would wait for nothing and send no body; with it, the body goes as it is.
        given = {"stdin": subprocess.DEVNULL} if body is None else {"input": body}
        if body is not None:
            command += ["--input", "-"]
        environ = {key: value for key, value in os.environ.items() if key not in self.NOISE}
        # gh reports its usage to another host than GitHub's API, which the Codex network rule blocks.
        environ.update(GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", GH_TELEMETRY="false")
        try:
            done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environ,
                                  timeout=self.timeout, check=False, **given)
        except FileNotFoundError as exc:
            raise Refusal("gh, the GitHub CLI, is not on PATH. Run `./dev setup`.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ConnectionError("gh timed out") from exc
        # gh exits 1 for an HTTP error status too, so the printed status line decides, not the exit status.
        if not done.stdout.startswith(b"HTTP/"):
            if done.returncode == 4:  # gh's documented status for "authentication required"
                raise Refusal(NO_LOGIN)
            raise ConnectionError("gh got no answer")  # its message can name a proxy address: never repeat it
        self.output = done.stdout

    def getresponse(self):
        return GhResponse(self.output)

    def close(self):
        """Nothing to close: gh has exited."""


class GhResponse(io.BytesIO):
    """The status line, headers and body that `gh api --include` printed."""

    def __init__(self, output):
        head, _, body = output.partition(b"\r\n\r\n")
        super().__init__(body)
        status, *lines = head.decode("latin-1").splitlines()
        self.status = int(status.split()[1])
        self.headers = [tuple(line.split(": ", 1)) for line in lines if ": " in line]

    def getheaders(self):
        return self.headers


def open_stream(host, timeout):
    """The way to `host`: gh for the API, a direct signed-out connection for github.com's pages."""
    return GhApi(timeout * 2) if host == API else connection(host, timeout)


# These endpoints list issues that may live in another repository.
CROSS_REPOSITORY = re.compile(r"/issues/\d+/(?:parent|sub_issues|dependencies/(?:blocked_by|blocking)|relates_to)")


def answered_elsewhere(path, result):
    """Whether GitHub answered a repository path from another repository.

    gh follows redirects without saying so, and a renamed repository or a transferred issue redirects. The
    `url` of the returned object names the repository that really answered.
    """
    asked = re.match(r"/repos/([^/]+/[^/?]+)([^?]*)", path)
    found = result[0] if isinstance(result, list) and result else result
    url = found.get("url") if isinstance(found, dict) else None
    if not asked or not isinstance(url, str) or CROSS_REPOSITORY.fullmatch(asked[2]):
        return False
    answered = re.match(r"https://api\.github\.com/repos/([^/]+/[^/?]+)", url)
    return bool(answered) and answered[1].lower() != asked[1].lower()


def refusal_of(path, response, headers):
    """The RequestFailed for an unexpected status, with the answers that only a cloud session gets."""
    reason, secondary = None, False
    if response.status == 403:
        cloud = os.environ.get("CLAUDE_CODE_REMOTE") == "true"
        if cloud and path == "/graphql":
            reason = NO_GRAPHQL
        else:
            answer = response.read(MAX_RESPONSE)
            secondary = b"secondary rate limit" in answer
            if not cloud:
                pass
            elif b"not enabled for this session" in answer:
                reason = NOT_ATTACHED
            elif b"API path is not available" in answer or b"not permitted through this proxy" in answer:
                reason = PATH_REFUSED
    return RequestFailed(response.status, headers, reason=reason, secondary=secondary)


class GitHub:
    def __init__(self, connect=open_stream):
        self.connect = connect

    def request(self, path, *, data=None, accept="application/vnd.github+json",
                expected=200, web=False, parameters=None, method=None):
        """One request with the session's credential, or signed out with `web`. The method is GET without `data`
        and POST with it, unless `method` names PATCH or DELETE (the issue writer's update and removal
        endpoints). PUT is never sent: it replaces a whole set, and the issue writer only adds and removes
        (ADR 0001, D2, D9)."""
        host = WEB if web else API
        if not path.startswith("/") or path.startswith("//") or (web and (data is not None or method)):
            raise Refusal("Invalid GitHub transport operation.")
        if method not in (None, "PATCH", "DELETE"):
            raise Refusal("Invalid GitHub transport operation.")
        address = path + ("?" + urllib.parse.urlencode(parameters) if parameters else "")
        headers = {"Accept": accept}
        if web:
            headers["User-Agent"] = "pa-harness"
        else:
            headers["X-GitHub-Api-Version"] = "2022-11-28"
        if data is not None:
            headers["Content-Type"] = "application/json"
        stream = self.connect(host, 15)
        try:
            body = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
            try:
                stream.connect()
                stream.request(method or ("GET" if body is None else "POST"), address, body, headers)
            except OSError as exc:
                raise RequestFailed(unreachable=True) from exc
            response = stream.getresponse()
            response_headers = {k.lower(): v for k, v in response.getheaders()}
            if response.status != expected:
                raise refusal_of(path, response, response_headers)
            if response.status == 204:  # a deletion answers without a body
                return None, response_headers
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise RequestFailed()
            if accept in {"application/vnd.github.diff", "text/html"}:
                return raw.decode("utf-8"), response_headers
            result = json.loads(raw)
            if answered_elsewhere(path, result):
                raise RequestFailed(301)
            return result, response_headers
        except (OSError, ValueError, IndexError, http.client.HTTPException, RecursionError) as exc:
            raise RequestFailed() from exc
        finally:
            stream.close()


# Options that make one git command use gh's login: no other credential helper (osxkeychain can hold PA's), and
# HTTPS for an SSH remote, whose key can be PA's too.
GIT_LOGIN = ("-c", "credential.helper=", "-c", "credential.https://github.com.helper=!gh auth git-credential",
             "-c", "url.https://github.com/.insteadOf=git@github.com:",
             "-c", "url.https://github.com/.insteadOf=ssh://git@github.com/")

# PA's GitHub account: also pa_owner of the guard (tests/test_guard.py keeps them equal).
PA = "folotp"

# The account that agents act as, from the core's one copy of its name.
AGENT_ACCOUNT = re.search(r"^\s*name\s*=\s*(\S+)", (Path(__file__).resolve().parents[1] / "agent-identity").read_text(),
                          re.MULTILINE)[1]


def session_login(api=None):
    """The login of the account this session acts as."""
    login = (api or GitHub()).request("/user")[0].get("login")
    if not is_login(login):
        raise Refusal("GitHub did not name the account of this session.")
    return login


def require_agent_account(does):
    """The session's login, refused unless it is the agent account's. `does` completes "only the agent account …"."""
    login = session_login()
    if login.casefold() != AGENT_ACCOUNT.casefold():
        raise Refusal(f"gh acts as {login}, and only the agent account {AGENT_ACCOUNT} {does}: PA signs it in with "
                      "`gh auth login`.")
    return login
