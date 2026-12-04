"""Fixed GitHub transport. Credentials travel only in TLS request headers."""
import http.client
import json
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


class Uncertain(Refusal):
    """A submission may have reached GitHub."""


class RequestFailed(Refusal):
    def __init__(self, status=None, headers=None):
        self.status, self.headers = status, headers or {}
        if status == 401:
            reason = "GitHub rejected authentication (HTTP 401). Check identity and renew the credential."
        elif status == 429 or (status == 403 and self.headers.get("x-ratelimit-remaining") == "0"):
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


def connection(host, timeout):
    return http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())


class GitHub:
    def __init__(self, connect=connection):
        self.connect = connect

    def request(self, path, *, token=None, data=None, accept="application/vnd.github+json",
                expected=200, web=False, parameters=None):
        host = WEB if web else API
        if not path.startswith("/") or path.startswith("//") or (web and (token or data is not None)):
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
            stream.request("GET" if body is None else "POST", path, body, headers)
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
