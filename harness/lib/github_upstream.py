"""Validate, send, and reconcile one reviewed GitHub contribution."""
import datetime as dt
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from urllib.parse import urlencode

from github_credentials import upstream_token
from github_http import GitHub, Refusal, RequestFailed, Uncertain, node_id, number, repo_name
from github_read import COMMENT, DISCUSSION, Reader

ACTIONS = {
    "issue": {"title"},
    "issue-comment": {"number", "target_id"},
    "discussion": {"title", "category_id", "category_slug"},
    "discussion-comment": {"number", "target_id"},
    "discussion-reply": {"number", "target_id", "parent_id", "parent_url"},
}
BASE = {"action", "repo", "repo_id", "body", "tracking", "author"}
MAX_DRAFT = 128 * 1024
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", re.ASCII)
DEFINITIVE_REJECTION = {400, 401, 403, 404, 410, 422, 429}
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,99}", re.ASCII)
DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)
TEMPLATE = re.compile(r"[A-Za-z0-9_.-]{1,120}\.(?:md|yml|yaml)", re.ASCII)
PRIVACY = {
    "home path": r"(?i)(?:/(?:Users|home)/|~[/\\]|[a-z]:[\\/]Users[\\/]|/(?:private/)?var/folders/)",
    "internal host": r"(?i)\b(?:localhost|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:local|localhost|internal|lan|home|corp|intranet|localdomain|test|onion|home\.arpa))\b",
    "email address": r"(?i)[a-z0-9.!#$%&'*+/=?^_{}|~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+",
}
IP = re.compile(r"(?<![\w:])(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F]*:[0-9a-fA-F:.]+|::)(?![\w:])")
CREATE_DISCUSSION = (
    f"mutation($input:CreateDiscussionInput!) {{ createDiscussion(input:$input) {{ discussion {{ {DISCUSSION} }} }} }}"
)
ADD_COMMENT = (
    f"mutation($input:AddDiscussionCommentInput!) {{ addDiscussionComment(input:$input) "
    f"{{ comment {{ {COMMENT} discussion {{ id number url }} }} }} }}"
)


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refusal("The draft contains a duplicate JSON field.")
        result[key] = value
    return result


def safe_text(value, limit, title=False):
    if not isinstance(value, str) or not value.strip() or not 1 <= len(value) <= limit:
        raise Refusal("The draft title or body has an invalid length.")
    if any((ord(c) < 32 and (title or c not in "\t\n")) or
           (127 <= ord(c) <= 159) or (0xD800 <= ord(c) <= 0xDFFF) or
           c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
           for c in value):
        raise Refusal("The draft contains disallowed control characters.")
    for line_number, line in enumerate(value.splitlines(), 1):
        for label, pattern in PRIVACY.items():
            if re.search(pattern, line):
                raise Refusal(f"Privacy check: {label} on line {line_number}.")
        for candidate in IP.findall(line):
            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                continue
            if not address.is_global or address.is_multicast:
                raise Refusal(f"Privacy check: private address on line {line_number}.")
    return value


def exact_dict(value, required, optional=()):
    return isinstance(value, dict) and required <= value.keys() <= required.union(optional)


def snapshot(path, digest=None):
    """Open one regular file once. The digest covers its complete, strict UTF-8 JSON bytes."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise Refusal("Use a regular temporary draft file.")
            raw = stream.read(MAX_DRAFT + 1)
        if len(raw) > MAX_DRAFT:
            raise Refusal("The draft exceeds 128 KiB.")
        computed = hashlib.sha256(raw).hexdigest()
        if digest is not None and (not DIGEST.fullmatch(digest) or digest != computed):
            raise Refusal("The reviewed digest differs from the draft. Get fresh review.")
        draft = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_keys)
    except (OSError, ValueError, RecursionError) as exc:
        raise Refusal("The draft must be readable strict UTF-8 JSON.") from exc
    action = draft.get("action") if isinstance(draft, dict) else None
    if not isinstance(action, str) or action not in ACTIONS:
        raise Refusal("Unknown draft action.")
    form_allowed = {"native_form"} if action in {"issue", "discussion"} else set()
    if not exact_dict(draft, BASE | ACTIONS[action], form_allowed):
        raise Refusal("Unexpected or missing fields for this draft action.")
    repo = repo_name(draft["repo"])
    author = draft["author"]
    if not isinstance(author, str) or not LOGIN.fullmatch(author):
        raise Refusal("Use the verified GitHub login for the posting identity.")
    node_id(draft["repo_id"])
    track = draft["tracking"]
    if not exact_dict(track, {"repo", "number", "id"}):
        raise Refusal("Use a local tracking repository, issue number and issue node ID.")
    repo_name(track["repo"])
    number(track["number"])
    node_id(track["id"])
    if repo.split("/")[0].lower() in {track["repo"].split("/")[0].lower(), author.lower()}:
        raise Refusal("The contribution must target a public third-party namespace.")
    safe_text(draft["body"], 65536)
    if "title" in draft:
        safe_text(draft["title"], 256, title=True)
    if "number" in draft:
        number(draft["number"])
        node_id(draft["target_id"])
    if "category_id" in draft:
        node_id(draft["category_id"])
        if not isinstance(draft["category_slug"], str) or not SLUG.fullmatch(draft["category_slug"]):
            raise Refusal("Use the selected category's canonical slug.")
    if "parent_id" in draft:
        node_id(draft["parent_id"])
        if not permalink(draft["parent_url"], repo, "discussion-reply", draft["number"]):
            raise Refusal("Use a permalink to the approved parent discussion comment.")
    if "native_form" in draft:
        form = draft["native_form"]
        if not exact_dict(form, {"template", "reason"}) or not isinstance(form["template"], str) or not TEMPLATE.fullmatch(form["template"]):
            raise Refusal("Supply the selected native form filename and the metadata limitation.")
        safe_text(form["reason"], 500, title=True)
    return draft, computed


def permalink(url, repo, action, target=None):
    root = re.escape(f"https://github.com/{repo}")
    item = str(target) if target else r"[1-9][0-9]*"
    resource = "/issues/" if action.startswith("issue") else "/discussions/"
    ending = {"issue-comment": r"#issuecomment-[1-9][0-9]*",
              "discussion-comment": r"#discussioncomment-[1-9][0-9]*",
              "discussion-reply": r"#discussioncomment-[1-9][0-9]*"}.get(action, "")
    return isinstance(url, str) and bool(re.fullmatch(root + resource + item + ending, url))


def lookup(reader, operation, repo, **options):
    return reader.read(operation, repo, **options)["items"]


def pages(reader, operation, repo, *, cursor=False, **options):
    seen = set()
    while True:
        page = reader.read(operation, repo, **options)
        yield from page["items"]
        value = page["next"]
        if value is None:
            return
        if value in seen:
            raise Refusal("GitHub repeated a pagination token.")
        seen.add(value)
        options["cursor" if cursor else "page"] = value


def local_issue(reader, track):
    issue = lookup(reader, "issue", track["repo"], number=track["number"])
    if issue.get("pull_request") or issue.get("node_id") != track["id"] or issue.get("locked") is not False:
        raise Refusal("The local tracking issue is not the reviewed unlocked issue.")
    return issue


def destination(reader, draft, local=True, posting=True):
    """Re-resolve identity and eligibility without the upstream writing credential."""
    repo, action = draft["repo"], draft["action"]
    meta = lookup(reader, "repository", repo)
    if (meta.get("full_name") != repo or meta.get("node_id") != draft["repo_id"]
            or meta.get("private") is not False or meta.get("visibility") != "public"
            or meta.get("archived") is not False or meta.get("disabled") is not False):
        raise Refusal("The destination is private, renamed, replaced, archived or disabled.")
    if (meta.get("owner") or {}).get("login") != repo.split("/")[0]:
        raise Refusal("The destination owner changed.")
    if local:
        local_issue(reader, draft["tracking"])
    issue = action.startswith("issue")
    if posting and meta.get("has_issues" if issue else "has_discussions") is not True:
        raise Refusal("The destination feature is disabled.")
    if action == "discussion":
        category = next((entry for entry in pages(reader, "categories", repo, cursor=True)
                         if entry.get("id") == draft["category_id"]), None)
        if not category or category.get("slug") != draft["category_slug"]:
            raise Refusal("The reviewed discussion category has changed.")
        # GitHub's documented API exposes answerability but does not distinguish open-ended
        # categories from announcements. Let the native UI enforce permissions when uncertain.
        if posting and category.get("isAnswerable") is not True:
            return {"category": category, "native": True}
        return {"category": category}
    if "number" not in draft:
        return {}
    item = lookup(reader, "issue" if issue else "discussion", repo, number=draft["number"])
    if (item.get("node_id" if issue else "id") != draft["target_id"] or item.get("pull_request")
            or (posting and item.get("locked") is not False)):
        raise Refusal("The target is locked, replaced, or is a pull request.")
    url = item.get("html_url" if issue else "url")
    if not permalink(url, repo, "issue" if issue else "discussion", draft["number"]):
        raise Refusal("The reviewed target no longer belongs to this repository.")
    if action == "discussion-reply":
        parent = lookup(reader, "discussion-comment", repo, id=draft["parent_id"])
        if (parent.get("id") != draft["parent_id"] or parent.get("url") != draft["parent_url"]
                or (parent.get("discussion") or {}).get("id") != draft["target_id"]
                or (posting and (parent.get("deletedAt") or parent.get("replyTo")))):
            raise Refusal("The reviewed parent is unavailable or is not a top-level comment on this discussion.")
    return {"target": url}


def preview(reader, draft, digest):
    details = destination(reader, draft)
    result = {"sha256": digest, **draft, **details,
              "backlink": f"https://github.com/{draft['tracking']['repo']}/issues/{draft['tracking']['number']}"}
    form = draft.get("native_form")
    if form and draft["action"] == "issue":
        result["native_url"] = f"https://github.com/{draft['repo']}/issues/new?" + urlencode({"template": form["template"]})
    elif form or details.get("native"):
        result["native_url"] = (
            f"https://github.com/{draft['repo']}/discussions/new?"
            + urlencode({"category": draft["category_slug"]})
        )
        if details.get("native"):
            result["limitation"] = "GitHub's native form verifies category creation permissions."
    return result


STATE_UNWRITABLE = ("The local publication state directory is not writable; nothing was sent. "
                     "In Claude Code, run this one fixed command outside the sandbox (see /dev-file-upstream).")


class Receipt:
    """One durable send reservation per digest, shared across worktrees on this account."""

    def __init__(self, state, digest):
        if state.is_symlink() or (state.exists() and state.stat().st_mode & 0o077):
            raise Refusal("The GitHub publication state directory must be private and regular.")
        self.directory = state / digest

    def require_writable(self):
        """Refuse, before any credential read or network call, if reservations cannot be written.

        An agent sandbox that keeps the state directory read-only (#208) otherwise fails at the
        first mkdir with an OSError, which the entry point reports as a possibly sent post.
        The probe is a throwaway subdirectory: creating and removing it proves both operations
        that reserve() and the backlink lock need, without touching any digest's reservation.
        """
        state = self.directory.parent
        try:
            state.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.rmdir(tempfile.mkdtemp(prefix=".probe-", dir=state))
        except OSError as exc:
            raise Refusal(STATE_UNWRITABLE) from exc

    def reserve(self):
        self.require_writable()
        try:
            self.directory.mkdir(mode=0o700)
        except FileExistsError as exc:
            raise Refusal("This digest already has a send reservation. Reconcile through reads before any further submission.") from exc
        except OSError as exc:
            raise Refusal(STATE_UNWRITABLE) from exc
        self.record("attempt", {"sent_after": dt.datetime.now(dt.timezone.utc).isoformat()})
        self.sync_directory(self.directory.parent)

    @staticmethod
    def sync_directory(path):
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def record(self, name, payload):
        temporary = self.directory / (name + ".tmp-" + os.urandom(8).hex())
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(payload, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.directory / name)
        self.sync_directory(self.directory)

    def read(self, name):
        try:
            return json.loads((self.directory / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None


def authenticated(api, account, credential):
    token = credential(account)
    user, headers = api.request("/user", token=token)
    scopes = {scope.strip() for scope in headers.get("x-oauth-scopes", "").split(",")}
    if not isinstance(user, dict) or user.get("login") != account or scopes != {"public_repo"}:
        raise Refusal("Upstream identity or scope differs from the reviewed login and exact public_repo scope.")
    return token


def submit(api, draft, token):
    repo, action = draft["repo"], draft["action"]
    number_ = draft.get("number")
    body = {"body": draft["body"]}
    if action.startswith("issue"):
        endpoint = f"/repos/{repo}/issues"
        if action == "issue":
            body["title"] = draft["title"]
        else:
            endpoint += f"/{number_}/comments"
        item, _ = api.request(endpoint, data=body, token=token, expected=201)
        if action == "issue" and not isinstance(item, dict):
            raise Uncertain("GitHub returned an unusable issue response.")
        url = item.get("html_url") if isinstance(item, dict) and item.get("id") else None
    else:
        if action == "discussion":
            query, field, obj = CREATE_DISCUSSION, "createDiscussion", "discussion"
            body.update(title=draft["title"], repositoryId=draft["repo_id"], categoryId=draft["category_id"])
        else:
            query, field, obj = ADD_COMMENT, "addDiscussionComment", "comment"
            body["discussionId"] = draft["target_id"]
            if action == "discussion-reply":
                body["replyToId"] = draft["parent_id"]
        data, _ = api.request("/graphql", data={"query": query, "variables": {"input": body}}, token=token)
        if not isinstance(data, dict) or data.get("errors"):
            raise Uncertain("GitHub returned a GraphQL error or unusable response after submission.")
        item = (((data.get("data") or {}).get(field) or {}).get(obj) or {})
        url = item.get("url") if item.get("id") else None
        if action == "discussion" and (item.get("category") or {}).get("id") != draft["category_id"]:
            raise Uncertain("GitHub did not confirm the reviewed discussion category.")
        if action != "discussion" and (
            (item.get("discussion") or {}).get("id") != draft["target_id"]
            or (item.get("replyTo") or {}).get("id") != draft.get("parent_id")
        ):
            raise Uncertain("GitHub did not confirm the reviewed discussion or parent.")
    if not permalink(url, repo, action, number_):
        raise Uncertain("GitHub did not confirm a permalink at the reviewed destination.")
    return url


def publish(reader, api, draft, digest, receipt, credential=upstream_token):
    if receipt.directory.exists():
        raise Refusal("This digest already has a send reservation. Reconcile it first.")
    if "native_url" in preview(reader, draft, digest):
        raise Refusal("Use the approved native form. Preview shows its link and metadata limitation.")
    receipt.require_writable()  # Before the Keychain prompt: a doomed reservation must not cost PA one.
    token = authenticated(api, draft["author"], credential)
    receipt.reserve()
    try:
        url = submit(api, draft, token)
        receipt.record("published", {"url": url})
    except RequestFailed as exc:
        if exc.status in DEFINITIVE_REJECTION:
            receipt.record("rejected", {"status": exc.status})
            raise Refusal(f"Publication rejected. {exc}") from exc
        raise Uncertain("GitHub may have received the contribution. Reconcile before any further submission.") from exc
    except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise Uncertain("GitHub's outcome could not be recorded. Reconcile before any further submission.") from exc
    return url


def reconcile(reader, draft, receipt):
    result = receipt.read("published")
    if result:
        if not permalink(result.get("url"), draft["repo"], draft["action"], draft.get("number")):
            raise Uncertain("The publication receipt does not contain a matching permalink.")
        return result["url"]
    attempt = receipt.read("attempt")
    if not attempt or receipt.read("rejected"):
        raise Refusal("There is no uncertain submission for this digest.")
    destination(reader, draft, local=False, posting=False)
    sent_after = dt.datetime.fromisoformat(attempt["sent_after"])
    created_after = sent_after - dt.timedelta(seconds=10)
    created_before = sent_after + dt.timedelta(minutes=5)
    action, repo = draft["action"], draft["repo"]
    operation = {"issue": "issues", "issue-comment": "issue-comments",
                 "discussion": "discussions", "discussion-comment": "discussion-comments",
                 "discussion-reply": "discussion-replies"}[action]
    options = {}
    if action == "discussion-reply":
        options["id"] = draft["parent_id"]
    elif action == "discussion":
        options["category"] = draft["category_id"]
    elif "number" in draft:
        options["number"] = draft["number"]
    graphql = action.startswith("discussion")
    matches = []
    for item in pages(reader, operation, repo, cursor=graphql, **options):
        timestamp = item.get("createdAt" if graphql else "created_at")
        if not timestamp:
            continue
        created = dt.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if created < created_after:
            if action in {"issue", "discussion"}:
                break  # Both creation lists are newest first.
            continue
        author = (item.get("author" if graphql else "user") or {}).get("login")
        url = item.get("url" if graphql else "html_url")
        parent = (item.get("replyTo") or {}).get("id")
        if (created <= created_before and not item.get("pull_request") and author == draft["author"]
                and item.get("body") == draft["body"] and item.get("title") == draft.get("title")
                and parent == draft.get("parent_id")
                and (action != "discussion" or (item.get("category") or {}).get("id") == draft["category_id"])
                and permalink(url, repo, action, draft.get("number"))):
            matches.append(url)
            if len(matches) > 1:
                break
    if len(matches) != 1:
        raise Uncertain("No unambiguous public match. Leave this submission for PA to resolve.")
    receipt.record("published", {"url": matches[0]})
    return matches[0]


def backlink(reader, api, draft, receipt, token, local_repo):
    track = draft["tracking"]
    if not token or local_repo != track["repo"]:
        raise Refusal("Run the backlink with the local repository's scoped bot wrapper.")
    result = receipt.read("published")
    if not result or not permalink(result.get("url"), draft["repo"], draft["action"], draft.get("number")):
        raise Refusal("Confirm the upstream publication before adding its backlink.")
    local_issue(reader, track)
    # The body and URL are fixed. Reconcile an ambiguous local result without reposting it.
    link = result["url"]
    body = f"Filed upstream: {link}"
    lock = receipt.directory / "backlink.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise Refusal("Another backlink operation has the lock. Check the tracking issue before recovering it.") from exc
    except OSError as exc:
        raise Refusal(STATE_UNWRITABLE) from exc
    try:
        exact_url = re.compile(re.escape(link) + r"(?=$|[\s>)\]\x22',.;])")
        comments = pages(reader, "issue-comments", local_repo, number=track["number"])
        if any(exact_url.search(item.get("body") or "") for item in comments):
            return link
        prior = receipt.read("backlink")
        if prior and prior["outcome"] == "confirmed":
            return link
        if prior and prior["outcome"] == "uncertain":
            raise Uncertain("The local backlink is still unconfirmed. Check the tracking issue before posting another.")
        receipt.record("backlink", {"outcome": "uncertain"})
        try:
            api.request(f"/repos/{local_repo}/issues/{track['number']}/comments", token=token, data={"body": body}, expected=201)
            receipt.record("backlink", {"outcome": "confirmed"})
        except RequestFailed as exc:
            if exc.status in DEFINITIVE_REJECTION:
                receipt.record("backlink", {"outcome": "rejected"})
                raise
            raise Uncertain("The local backlink may have been posted. Check the tracking issue before retrying.") from exc
    finally:
        lock.rmdir()
    return link
