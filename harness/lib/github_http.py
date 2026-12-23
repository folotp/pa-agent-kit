"""Fixed GitHub transport. Credentials travel only in TLS request headers."""
import base64
import http.client
import json
import os
import re
import ssl
import urllib.parse

API = "api.github.com"
WEB = "github.com"
MAX_RESPONSE = 8 * 1024 * 1024
REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}", re.ASCII)
NODE = re.compile(r"[A-Za-z0-9_+/=-]{1,200}", re.ASCII)


class Refusal(Exception):
    """An operation could not proceed."""


class RequestFailed(Refusal):
    def __init__(self, status=None, headers=None, unreachable=False):
        self.status, self.headers = status, headers or {}
        # A secondary limit answers 403 with `retry-after` while quota is left.
        self.rate_limited = status == 429 or (status == 403 and (
            self.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in self.headers))
        if unreachable:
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
    sees, while the GitHub credential travels inside the end-to-end TLS session to `host`.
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


class GitHub:
    def __init__(self, connect=connection):
        self.connect = connect

    def request(self, path, *, token=None, data=None, accept="application/vnd.github+json",
                expected=200, web=False, parameters=None, method=None):
        """One request. The method is GET without `data` and POST with it, unless `method` names PATCH or
        DELETE (the issue writer's update and removal endpoints). PUT is never sent: it replaces a whole set,
        and the issue writer only adds and removes (ADR 0001, D2, D9)."""
        host = WEB if web else API
        if not path.startswith("/") or path.startswith("//") or (web and (token or data is not None or method)):
            raise Refusal("Invalid GitHub transport operation.")
        if method not in (None, "PATCH", "DELETE"):
            raise Refusal("Invalid GitHub transport operation.")
        if parameters:
            path += "?" + urllib.parse.urlencode(parameters)
        headers = {"User-Agent": "pa-harness", "Accept": accept}
        if not web:
            headers["X-GitHub-Api-Version"] = "2022-11-28"
        if token:
            headers["Authorization"] = "Bearer " + token
        if data is not None:
            headers["Content-Type"] = "application/json"
        stream = self.connect(host, 15)
        try:
            body = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
            try:
                stream.connect()
            except OSError as exc:
                raise RequestFailed(unreachable=True) from exc
            stream.request(method or ("GET" if body is None else "POST"), path, body, headers)
            response = stream.getresponse()
            response_headers = {k.lower(): v for k, v in response.getheaders()}
            if response.status != expected:
                raise RequestFailed(response.status, response_headers)
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise RequestFailed()
            if accept in {"application/vnd.github.diff", "text/html"}:
                return raw.decode("utf-8"), response_headers
            return json.loads(raw), response_headers
        except (OSError, ValueError, http.client.HTTPException, RecursionError) as exc:
            raise RequestFailed() from exc
        finally:
            stream.close()
