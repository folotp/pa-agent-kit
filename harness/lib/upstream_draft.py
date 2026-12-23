"""Check one reviewed upstream draft, build the link PA posts it from, and read PA's post back.

Only PA posts in a repository PA does not own (harness ADR 0007, decision 5). Nothing here writes to
GitHub or holds a credential of PA's: `preview` and `find` only read, with the session's own token.
"""
import hashlib
import ipaddress
from itertools import islice
import json
import os
import re
import stat
from urllib.parse import quote, urlencode

from github_http import Refusal, RequestFailed, number, repo_name
from github_read import GQL_PAGED

# PA's GitHub account: OWNER_ACCOUNT of gh-token.sh and pa_owner of the guard (tests/test_guard.py keeps them equal).
PA = "folotp"

ACTIONS = {
    "issue": {"title"},
    "issue-comment": {"number"},
    "discussion": {"title", "category"},
    "discussion-comment": {"number"},
    "discussion-reply": {"number", "parent_url"},
}
BASE = {"action", "repo", "body", "tracking"}
MAX_DRAFT = 128 * 1024
# A 3,000-character body opened with every field filled (ADR 0007, probe G10). Past this many bytes of
# link, the body is left for PA to paste, so that no browser, app or server cuts it.
MAX_LINK = 6000
# How many of the newest issues or discussions a search for PA's post looks at.
NEWEST = 150
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,99}", re.ASCII)
DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)
TEMPLATE = re.compile(r"[A-Za-z0-9_.-]{1,120}\.(?:md|yml|yaml)", re.ASCII)
FIELD = re.compile(r"[A-Za-z0-9_-]{1,100}", re.ASCII)
# Query parameters of the new-issue form that are not fields of an issue form.
RESERVED_FIELDS = {"title", "body", "template", "labels", "assignees", "milestone", "projects", "type"}
PRIVACY = {
    "home path": r"(?i)(?:/(?:Users|home)/|~[/\\]|[a-z]:[\\/]Users[\\/]|/(?:private/)?var/folders/)",
    "internal host": r"(?i)\b(?:localhost|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:local|localhost|internal|lan|home|corp|intranet|localdomain|test|onion|home\.arpa))\b",
    "email address": r"(?i)[a-z0-9.!#$%&'*+/=?^_{}|~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+",
}
IP = re.compile(r"(?<![\w:])(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F]*:[0-9a-fA-F:.]+|::)(?![\w:])")


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refusal("The draft contains a duplicate JSON field.")
        result[key] = value
    return result


def safe_text(value, limit, title=False):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Refusal("The draft title, body or form field has an invalid length.")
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
            raise Refusal("The reviewed digest differs from the draft. Preview it again.")
        draft = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_keys)
    except (OSError, ValueError, RecursionError) as exc:
        raise Refusal("The draft must be readable strict UTF-8 JSON.") from exc
    check(draft)
    return draft, computed


def check(draft):
    """Refuse a draft whose fields, target or text are not what its action allows."""
    action = draft.get("action") if isinstance(draft, dict) else None
    if not isinstance(action, str) or action not in ACTIONS:
        raise Refusal("Unknown draft action.")
    if not exact_dict(draft, BASE | ACTIONS[action], {"rehearsal", "form"} if action == "issue" else {"rehearsal"}):
        raise Refusal("Unexpected or missing fields for this draft action.")
    repo = repo_name(draft["repo"])
    track = draft["tracking"]
    if not exact_dict(track, {"repo", "number"}):
        raise Refusal("Use a local tracking repository and issue number.")
    if not of_pa(repo_name(track["repo"])):
        raise Refusal("The tracking issue must be in one of PA's repositories.")
    number(track["number"])
    if draft.get("rehearsal", False) not in (True, False):
        raise Refusal("Use true or false for rehearsal.")
    if of_pa(repo) != draft.get("rehearsal", False):
        raise Refusal("The contribution must target a public third-party namespace; "
                      "only a rehearsal targets one of PA's own repositories.")
    safe_text(draft["body"], 65536)
    if "title" in draft:
        safe_text(draft["title"], 256, title=True)
    if "number" in draft:
        number(draft["number"])
    if "category" in draft and (not isinstance(draft["category"], str) or not SLUG.fullmatch(draft["category"])):
        raise Refusal("Use the selected discussion category's slug.")
    if "parent_url" in draft and not permalink(draft["parent_url"], draft):
        raise Refusal("Use a permalink to the parent comment on this discussion.")
    if "form" in draft:
        check_form(draft["form"])


def of_pa(repo):
    return repo.split("/")[0].lower() == PA


def check_form(form):
    if (not exact_dict(form, {"template"}, {"fields"}) or not isinstance(form["template"], str)
            or not TEMPLATE.fullmatch(form["template"])):
        raise Refusal("Supply the selected issue template's filename.")
    fields = form.get("fields", {})
    if not isinstance(fields, dict) or (fields and form["template"].endswith(".md")):
        raise Refusal("Only a YAML issue form has fields: an object of field id and text.")
    for name, value in fields.items():
        if not FIELD.fullmatch(name) or name in RESERVED_FIELDS:
            raise Refusal("Use the field ids of the selected issue form.")
        safe_text(value, 65536)


def permalink(url, draft):
    """Whether `url` is where a post of this draft's action lives.

    An organization's discussions live under /orgs/OWNER/discussions, whichever repository holds them (#220).
    """
    owner, action = draft["repo"].split("/")[0], draft["action"]
    root = f"https://github.com/{re.escape(draft['repo'])}"
    item = str(draft.get("number", r"[1-9][0-9]*"))
    if action.startswith("issue"):
        path = f"{root}/issues/{item}"
        anchor = "#issuecomment-"
    else:
        path = f"(?:{root}|https://github.com/orgs/{re.escape(owner)})/discussions/{item}"
        anchor = "#discussioncomment-"
    ending = "" if "title" in draft else anchor + "[1-9][0-9]*"
    return isinstance(url, str) and bool(re.fullmatch(path + ending, url, re.IGNORECASE))


def pages(reader, operation, repo, **options):
    """Every item of a list, page after page. The reader's own read budget bounds it."""
    key = "cursor" if operation in GQL_PAGED else "page"
    while True:
        page = reader.read(operation, repo, **options)
        yield from page["items"]
        if page["next"] is None:
            return
        options[key] = page["next"]


def out_of_reach(exc):
    """GitHub access that this session does not have, as opposed to a missing repository or a rate limit.

    A Claude Code cloud session answers 403 for a repository that is not attached to it, and for GraphQL,
    which discussions need (ADR 0007, G1). PA can still post from the link, so this is reported, not refused.
    """
    return exc.status == 403 and not exc.rate_limited


def check_destination(reader, draft):
    """Refuse a destination that cannot take the post."""
    repo, action = draft["repo"], draft["action"]
    meta = reader.read("repository", repo)["items"]
    if meta.get("full_name") != repo or meta.get("archived") is not False or meta.get("disabled") is not False:
        raise Refusal("The destination is renamed, archived or disabled.")
    if not draft.get("rehearsal") and (meta.get("private") is not False or meta.get("visibility") != "public"):
        raise Refusal("The destination is not a public repository.")
    issue = action.startswith("issue")
    if meta.get("has_issues" if issue else "has_discussions") is not True:
        raise Refusal("The destination does not have this feature enabled.")
    if action == "discussion":
        if not any(entry.get("slug") == draft["category"] for entry in pages(reader, "categories", repo)):
            raise Refusal("The destination has no discussion category with this slug.")
    if "number" in draft:
        item = reader.read("issue" if issue else "discussion", repo, number=draft["number"])["items"]
        if item.get("pull_request") or item.get("locked") is not False:
            raise Refusal("The target is locked or is a pull request.")
    if action == "discussion-reply":
        parent = parent_comment(reader, draft)
        if parent.get("replyTo"):
            raise Refusal("The parent is a reply: use its top-level comment.")


def parent_comment(reader, draft):
    for comment in pages(reader, "discussion-comments", draft["repo"], number=draft["number"]):
        if same_post(comment.get("url"), draft["parent_url"]):
            return comment
    raise Refusal("The parent is not a top-level comment on this discussion.")


def same_post(left, right):
    """Whether two permalinks of one draft name one post: the item's number and the comment's anchor.

    `permalink` has checked the rest, and GitHub serves one discussion under both of its URL forms.
    """
    return isinstance(left, str) and left.casefold().rsplit("/", 1)[-1] == right.casefold().rsplit("/", 1)[-1]


def same_text(left, right):
    """GitHub's web forms send CRLF line endings, and the edges of a pasted text carry no meaning."""
    return (left or "").replace("\r\n", "\n").strip() == (right or "").replace("\r\n", "\n").strip()


def posting_link(draft):
    """`(url, fields the link fills, fields PA pastes)` for the page where PA posts.

    GitHub documents pre-filling for a new issue only, so every other action hands the text over (ADR 0007).
    """
    action, root = draft["action"], f"https://github.com/{draft['repo']}"
    if action == "discussion":
        return f"{root}/discussions/new?" + urlencode({"category": draft["category"]}), [], ["title", "body"]
    if action == "discussion-reply":
        return draft["parent_url"], [], ["body"]
    if action != "issue":
        return f"{root}/{'issues' if action == 'issue-comment' else 'discussions'}/{draft['number']}", [], ["body"]
    form = draft.get("form", {})
    query = {"template": form["template"]} if form else {}
    query["title"] = draft["title"]
    text = form.get("fields", {})
    if not form or form["template"].endswith(".md"):
        text = {"body": draft["body"]}
    # A YAML form has no body: without its field ids, PA copies the answers from the draft's body.
    paste = [] if text else ["body"]
    link = f"{root}/issues/new?" + urlencode({**query, **text}, quote_via=quote)
    if len(link) > MAX_LINK:
        paste, text = list(text), {}
        link = f"{root}/issues/new?" + urlencode(query, quote_via=quote)
    return link, ["title", *text], paste


def matching_posts(reader, draft, url=None):
    """PA's posts at the draft's destination: the one at `url`, or each that carries its text or title."""
    action, repo = draft["action"], draft["repo"]
    if action in ("issue", "discussion"):
        if url:
            items = [reader.read(action, repo, number=int(url.rsplit("/", 1)[1]))["items"]]
        else:
            items = islice(pages(reader, action + "s", repo), NEWEST)
    elif action == "discussion-reply":
        items = pages(reader, "discussion-replies", repo, id=parent_comment(reader, draft)["id"])
    else:
        items = pages(reader, action + "s", repo, number=draft["number"])
    posts = []
    for item in items:
        author = (item.get("user") or item.get("author") or {}).get("login") or ""
        link = item.get("html_url") or item.get("url")
        if item.get("pull_request") or author.lower() != PA or not permalink(link, draft):
            continue
        titled = "title" in draft and same_text(item.get("title"), draft["title"])
        exact = same_text(item.get("body"), draft["body"]) and (titled or "title" not in draft)
        if same_post(link, url) if url else exact or titled:
            posts.append({"url": link, "matches_draft": exact})
    return posts


def check_tracker(reader, draft):
    """Refuse a tracking issue that cannot take the backlink."""
    track = draft["tracking"]
    issue = reader.read("issue", track["repo"], number=track["number"])["items"]
    if issue.get("pull_request") or issue.get("locked") is not False:
        raise Refusal("The tracking item is a pull request or a locked issue.")


def preview(reader, draft, digest):
    """What PA reviews, and the link PA posts from. `verified` is false when this session cannot read the destination."""
    check_tracker(reader, draft)
    checked = {"verified": True}
    try:
        check_destination(reader, draft)
        posted = [post["url"] for post in matching_posts(reader, draft) if post["matches_draft"]]
        if posted:
            checked["already_posted"] = posted
    except RequestFailed as exc:
        if not out_of_reach(exc):
            raise
        checked = {"verified": False,
                   "limitation": "This session cannot read the destination: PA checks it on the page before posting."}
    link, filled, paste = posting_link(draft)
    track = draft["tracking"]
    return {"sha256": digest, **checked, "post_url": link, "link_fills": filled, "paste": paste,
            "backlink_on": f"https://github.com/{track['repo']}/issues/{track['number']}", "draft": draft}


def find(reader, draft, url=None):
    """PA's post and the backlink for the tracker. `read_back` is false when only PA's own link names the post."""
    if url is not None and not permalink(url, draft):
        raise Refusal("The permalink is not a post of this draft at its destination.")
    check_tracker(reader, draft)
    try:
        posts = matching_posts(reader, draft, url)
        posts = [post for post in posts if post["matches_draft"]] or posts
        if len(posts) != 1:
            found = "No post" if not posts else "More than one post"
            raise Refusal(f"{found} by {PA} matches this draft. Ask PA for the permalink and pass it.")
        result = {**posts[0], "read_back": True}
    except RequestFailed as exc:
        if not out_of_reach(exc):
            raise
        if url is None:
            raise Refusal("This session cannot read the destination. Ask PA for the permalink and pass it.") from exc
        result = {"url": url, "read_back": False}
    link = re.compile(re.escape(result["url"]) + r"(?![0-9A-Za-z_-])", re.IGNORECASE)
    track = draft["tracking"]
    comments = pages(reader, "issue-comments", track["repo"], number=track["number"])
    return {**result, "backlink": f"Filed upstream: {result['url']}",
            "backlink_posted": any(link.search(comment.get("body") or "") for comment in comments)}
