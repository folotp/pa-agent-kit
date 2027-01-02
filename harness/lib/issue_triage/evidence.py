"""The evidence bundle of one issue: trust, provenance, the revision and the summary marker (ADR D3, D8, D10).

`gather` reads one issue through a reader (`github_read.Reader`, or a recording in tests) and `build`
turns those reads into the **bundle**: every item tagged with its provenance, the revision hash, the
newest valid summary, the spoofed markers, the duplicate candidates and, for an outsider's issue, the stub
summary. `build` is pure, so a recorded set of reads always gives the same bundle. Nothing here writes.

Invariants (the trust boundary; tests prove each):

- **Trust is by numeric ID** (D8). The owner is the repository's owning user; a machine identity is an
  configured bot or the configured agent account, resolved to its numeric ID. Everyone else,
  a collaborator with write access included, is an outsider. A missing or deleted account is an outsider.
- **An edit by an outsider** (D8) makes the text the outsider's. GitHub keeps the original author on an issue
  or a comment, so a collaborator could rewrite the owner's issue or a machine identity's summary and leave it
  reading as trusted. The REST objects carry no editor; two GraphQL reads (`issue-editor`,
  `issue-comment-editors`) do. A body or comment whose last editor is not trusted, or is unknown, gets the
  `outsider` provenance, and its entry records `edited_by`. A summary so edited is reported in `spoofed`.
  Trusted editors change nothing: the author's provenance stands.
- **The marker** (D10) is `<!-- harness-triage:summary v1 rev=N -->`, alone on the first line of a
  comment. A summary counts only from a machine identity. The newest valid one (highest comment ID) wins;
  older ones are ignored, never folded in. Any other text that claims the marker, in the issue body or a
  comment, is ignored and reported in `spoofed`.
- **Triaged** (D3) means a valid summary whose JSON records the current revision and is not a stub.
"""

import json
import os
import re
import subprocess

from github_http import PATH_REFUSED, Refusal, RequestFailed, repo_name
from github_read import Reader

from . import projection, scorer, text
from .config import AGENT_ACCOUNT
from .limits import CANDIDATE_ISSUES, CANDIDATE_PAGES, REFERENCE_READS
from .sanitize import stub_summary
from .vocabulary import MACHINE, MARKERS, OUTSIDER, OWNER

BUNDLE_SCHEMA = 1
GONE = (301, 410)  # how the reader reports an issue that was transferred to another repository, or deleted

# The vocabulary's marker with its `N` as a positive count (escaped first: `re.escape` leaves `N` alone).
SUMMARY_MARKER = re.compile(re.escape(MARKERS["summary"]).replace("N", "([1-9][0-9]{0,8})", 1))
# Anything that looks like it claims the marker. Over-reporting is harmless: validity is decided only by
# SUMMARY_MARKER on the first line and the author's identity, never by this pattern.
MARKER_CLAIM = re.compile(r"(?i)<!--\s*harness-triage|harness-triage\s*:\s*summary")
SUMMARY_JSON = re.compile(r"```json\n(.*?)\n```", re.S)


class EvidenceError(Exception):
    """The evidence cannot be built: the subject is not an issue, or GitHub's answer is not usable."""


GITHUB_REMOTE = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?")


def checkout_repository():
    """OWNER/NAME of the current checkout's `origin`, or a Refusal when it is not on GitHub."""
    origin = subprocess.run(["git", "remote", "get-url", "origin"], text=True, capture_output=True, check=False)
    match = GITHUB_REMOTE.fullmatch(origin.stdout.strip())
    if origin.returncode or not match:
        raise Refusal("this directory is not a checkout of a GitHub repository: name one with --repo OWNER/NAME")
    return repo_name(match[1])


def run_reader(repo=None, environ=None, api=None):
    """`(reader, repo)` for one evidence run: one reader, so one read budget (ADR D11).

    The reads carry the session's own credential. The repository is `repo`, else the workflow's
    (GITHUB_REPOSITORY), else the current checkout's. The run may read other repositories only when they are
    public (`Reader.home`), because what it finds goes into this repository's issues.
    """
    environ = os.environ if environ is None else environ
    repo = repo_name(repo or environ.get("GITHUB_REPOSITORY") or checkout_repository())
    return Reader(api, home=repo), repo


def is_machine_account(user):
    """Accept GitHub bots and the designated agent User, before checking the resolved numeric ID."""
    return user.get("type") == "Bot" or (
        user.get("type") == "User" and str(user.get("login", "")).casefold() == AGENT_ACCOUNT
    )


class Trust:
    """Who is trusted in one repository (D8): the owner and the resolved machine identities, by numeric ID."""

    def __init__(self, owner_id, machine_ids):
        self.owner_id = owner_id
        self.machine_ids = frozenset(machine_ids)

    def of(self, user):
        """The provenance of a GitHub user object: `owner`, `machine` or `outsider`."""
        if not isinstance(user, dict) or type(user.get("id")) is not int:
            return OUTSIDER
        if user["id"] == self.owner_id and user.get("type") == "User":
            return OWNER
        if user["id"] in self.machine_ids and is_machine_account(user):
            return MACHINE
        return OUTSIDER


def graph_account(actor):
    """Normalize a GraphQL author or editor to the REST account fields used by Trust."""
    if not isinstance(actor, dict):
        return None
    return {"login": actor.get("login"), "id": actor.get("databaseId"), "type": actor.get("__typename")}


def editor_of(node):
    """`{"at", "editor"}` of a GraphQL `lastEditedAt` and `editor` pair, or None for text never edited.

    `editor` is a user object in the shape `Trust.of` reads (`login`, numeric `id`, `type`), or None when
    GitHub names no one (a deleted account): an edit by no one is still an edit, and it stays untrusted.
    """
    if not isinstance(node, dict) or not node.get("lastEditedAt"):
        return None
    return {"at": node["lastEditedAt"], "editor": graph_account(node.get("editor"))}


def person(user, trust, edit=None):
    """The identity of an author, as the bundle records it.

    With `edit` (from `editor_of`), an editor who is not trusted turns the provenance into `outsider`, and the
    result records who edited. A trusted editor leaves the author's provenance as it was.
    """
    user = user if isinstance(user, dict) else {}
    identity = {"login": user.get("login"), "id": user.get("id"), "type": user.get("type"),
                "provenance": trust.of(user)}
    if edit:
        identity["edited_by"] = dict(person(edit["editor"], trust), at=edit["at"])
        if identity["edited_by"]["provenance"] == OUTSIDER:
            identity["provenance"] = OUTSIDER
    return identity


def owner_of(repository):
    """The numeric ID of the repository's owning user, or None for an organization (D3: unsupported)."""
    owner = repository.get("owner") or {}
    return owner.get("id") if owner.get("type") == "User" and type(owner.get("id")) is int else None


def summary_data(body):
    """The JSON of a summary's "Details for tools" block: a dict, or None when absent or unreadable."""
    blocks = SUMMARY_JSON.findall(body)
    if not blocks:
        return None
    try:
        data = json.loads(blocks[-1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def classify_comment(comment, provenance, edited_by_outsider=False):
    """`("summary", rev)`, `("spoof", reason)` or `("comment", None)` for one comment (D10's marker rule)."""
    body = comment.get("body") or ""
    first = body.replace("\r\n", "\n").split("\n", 1)[0]
    marker = SUMMARY_MARKER.fullmatch(first)
    if marker and provenance == MACHINE:
        return "summary", int(marker.group(1))
    if marker:
        return "spoof", "last edited by an outsider" if edited_by_outsider else "not from a machine identity"
    if MARKER_CLAIM.search(body):
        return "spoof", "the marker is not alone on the first line" if SUMMARY_MARKER.search(body) \
            else "a malformed marker"
    return "comment", None


def resolve_identities(reader, repo, logins, *, allow_unreadable_bots=False):
    """`({login: id}, [unresolved logins])` for the configuration's machine identities.

    A login must match the returned account (case aside). The agent login must resolve to a User.
    Other configured logins must resolve to Bots. A 404 or mismatch leaves the identity untrusted.
    When Claude Code cloud's proxy refuses a public profile, use the supported /user endpoint for
    the configured agent account. Single-issue actions may leave an unreadable bot untrusted because
    they check whether the caller and target author can be verified. State-dependent operations need
    all configured profile reads to succeed or explicitly return 404, so they cannot mistake an
    unreadable bot's summary for missing state. Other read failures still propagate.
    """
    resolved, unresolved = {}, []
    for login in logins:
        is_agent = login.casefold() == AGENT_ACCOUNT
        used_session_account = False
        try:
            user = reader.read("user", repo, login=login)["items"]
        except RequestFailed as exc:
            if exc.status == 403 and not exc.rate_limited and str(exc) == PATH_REFUSED:
                if is_agent:
                    user = reader.rest("/user", repo)[0]
                    used_session_account = True
                elif allow_unreadable_bots:
                    user = None
                else:
                    raise
            elif exc.status == 404:
                user = None
            else:
                raise
        expected_type = "User" if is_agent else "Bot"
        if (isinstance(user, dict) and user.get("type") == expected_type and type(user.get("id")) is int
                and str(user.get("login", "")).casefold() == login.casefold()):
            resolved[login] = user["id"]
        elif used_session_account:
            raise Refusal("GitHub did not verify the configured agent identity through /user. "
                          "Check the connected account or run triage in a local session.")
        else:
            unresolved.append(login)
    return resolved, unresolved


def read_pages(reader, operation, repo, limit=None, enough=None, by_cursor=False, **options):
    """Every item of a paged read, in order; `(items, complete)`.

    A REST read pages by number (`page=1, 2, …`); with `by_cursor` a GraphQL read pages by the cursor of its
    previous result. Reading stops after `limit` pages, or once `enough(items)` is true. `complete` is False
    only when the page limit stopped it with more pages left, so the caller can say the result was cut.
    A cursor that repeats would never end, so it is EvidenceError.
    """
    items, page, pages, seen = [], None if by_cursor else 1, 0, set()
    while (pages == 0 or page is not None) and not (enough and enough(items)):
        if limit is not None and pages == limit:
            return items, False
        paging = {} if by_cursor and page is None else {"cursor" if by_cursor else "page": page}
        result = reader.read(operation, repo, **paging, **options)
        if not isinstance(result.get("items"), list):
            raise EvidenceError("GitHub did not return a list for %s" % operation)
        items.extend(result["items"])
        page, pages = result.get("next"), pages + 1
        if by_cursor and page in seen:
            raise EvidenceError("GitHub repeated a page cursor for %s" % operation)
        seen.add(page)
    return items, True


def latest_machine_summary(reader, repo, number, trust):
    """Read the newest valid summary when a work mutation needs to verify its input or output."""
    nodes, _ = read_pages(reader, "issue-comment-editors", repo, by_cursor=True, number=number)
    return select_machine_summary(nodes, trust)


def select_machine_summary(nodes, trust):
    """Use the same machine-provenance and newest-comment rules as the evidence bundle."""
    candidates = []
    for node in nodes:
        comment = {"id": node.get("databaseId"), "body": node.get("body") or "",
                   "created_at": node.get("createdAt"), "updated_at": node.get("updatedAt")}
        author = person(graph_account(node.get("author")), trust, editor_of(node))
        role, _ = classify_comment(comment, author["provenance"])
        if type(comment["id"]) is int and role == "summary":
            candidates.append(comment)
    return max(candidates, key=lambda comment: comment["id"], default={})


def is_issue(item):
    """An issue of the `issues` listing, which also holds pull requests."""
    return isinstance(item, dict) and not item.get("pull_request")


def candidate_listing(reader, repo):
    """`(items, complete)`: the issues and pull requests that the duplicate scan scores."""
    return read_pages(reader, "issues", repo, limit=CANDIDATE_PAGES,
                      enough=lambda items: sum(map(is_issue, items)) >= CANDIDATE_ISSUES)


def reference_states(reader, bundle, listing):
    """Reuse live issue and blocker metadata, then resolve up to eight remaining references.

    A target that is hidden, transferred or deleted has an unknown state: text that mentions it, perhaps years
    ago, must not stop the judgment. A rate limit or an outage still propagates.
    """
    repo = bundle["repo"]
    blockers = projection.blocker_states(bundle)
    listed = {item["number"]: item for item in listing}
    states, reads_left = {}, REFERENCE_READS
    for number in projection.reference_numbers(bundle):
        blocker_state = blockers.get("%s#%d" % (repo.casefold(), number))
        if blocker_state:
            states[number] = blocker_state
            continue
        target = listed.get(number)
        if target is None:
            if not reads_left:
                continue
            reads_left -= 1
            try:
                target = reader.read("issue", repo, number=number)["items"]
            except RequestFailed as exc:
                if not (exc.hidden or exc.status in GONE):
                    raise
                continue
        if is_issue(target) and target.get("number") == number and target.get("state") in ("open", "closed"):
            states[number] = target["state"]
    return states


def gather(reader, repo, number, configuration, *, scan_duplicates=True, identities=None, listing=None,
           include_reference_states=False):
    """Read everything the bundle needs for issue `number` of `repo`, through `reader`, and build it.

    The author's provenance is settled first. For an outsider's issue (D8) only what versions its stub is
    read: the comments, for the newest machine summary; neither its relationships nor the duplicate scan.
    The judge and its writer-side recheck opt into resolving references from judged text.
    Each read spends the reader's budget (ADR D11); a refusal propagates to the caller.
    """
    reads = {
        "repository": reader.read("repository", repo)["items"],
        "issue": reader.read("issue", repo, number=number)["items"],
    }
    if identities is None:
        identities = resolve_identities(reader, repo, configuration["machine_identities"])
    reads["identities"], reads["unresolved"] = identities
    trust = Trust(owner_of(reads["repository"]), reads["identities"].values())
    reads["issue_edit"] = editor_of(reader.read("issue-editor", repo, number=number)["items"])
    reads["comments"], _ = read_pages(reader, "issue-comments", repo, number=number)
    editors = read_pages(reader, "issue-comment-editors", repo, by_cursor=True, number=number)[0] \
        if reads["comments"] else []  # no comment, nothing to ask GitHub about
    edits = ((node.get("databaseId"), editor_of(node)) for node in editors)
    reads["comment_edits"] = {comment_id: edit for comment_id, edit in edits if edit}
    if person((reads["issue"] or {}).get("user"), trust, reads["issue_edit"])["provenance"] == OUTSIDER:
        reads["relationships"], reads["issues"], reads["scan_complete"] = None, [], True
    else:
        reads["relationships"] = reader.read("issue-relationships", repo, number=number)["items"]
        reads["issues"], reads["scan_complete"] = [], True
        if scan_duplicates:
            reads["issues"], reads["scan_complete"] = listing or candidate_listing(reader, repo)
    bundle = build(repo, number, reads)
    if (include_reference_states and bundle["issue"]["state"] == "open"
            and bundle["issue"]["author"]["provenance"] != OUTSIDER):
        bundle["reference_states"] = reference_states(reader, bundle, reads["issues"])
    return bundle


def build(repo, number, reads):
    """The bundle of issue `number` from the reads `gather` made. Pure: the same reads give the same bundle."""
    issue = reads["issue"]
    if not isinstance(issue, dict) or issue.get("number") != number:
        raise EvidenceError("GitHub did not return issue #%d" % number)
    if issue.get("pull_request"):
        raise EvidenceError("#%d is a pull request, not an issue" % number)
    trust = Trust(owner_of(reads["repository"]), reads["identities"].values())
    title, body = issue.get("title") or "", issue.get("body") or ""
    revision = text.revision(title, body)
    author = person(issue.get("user"), trust, reads.get("issue_edit"))

    comments, summaries, spoofed = [], [], []
    comment_edits = reads.get("comment_edits") or {}
    if MARKER_CLAIM.search(body):
        spoofed.append({"where": "body", "comment_id": None, "author": author,
                        "reason": "an issue body never holds the summary"})
    outsiders_issue = author["provenance"] == OUTSIDER
    for raw in reads["comments"]:
        entry = {"id": raw["id"], "author": person(raw.get("user"), trust, comment_edits.get(raw["id"])),
                 "created_at": raw.get("created_at"),
                 "updated_at": raw.get("updated_at"), "body": raw.get("body") or ""}
        edited_by_outsider = (entry["author"].get("edited_by") or {}).get("provenance") == OUTSIDER
        role, detail = classify_comment(entry, entry["author"]["provenance"], edited_by_outsider)
        entry["role"] = role
        if outsiders_issue and entry["author"]["provenance"] == OUTSIDER:
            entry["body"] = None  # an outsider's issue: its untrusted comments are classified, never kept
        comments.append(entry)
        if role == "summary":
            summaries.append(dict(entry, rev=detail))
        elif role == "spoof":
            spoofed.append({"where": "comment", "comment_id": entry["id"], "author": entry["author"],
                            "reason": detail})

    summary = None
    if summaries:
        newest = max(summaries, key=lambda entry: entry["id"])
        summary = {"comment_id": newest["id"], "author": newest["author"], "rev": newest["rev"],
                   "created_at": newest["created_at"], "updated_at": newest["updated_at"],
                   "data": summary_data(newest["body"]),
                   "ignored": sorted(entry["id"] for entry in summaries if entry is not newest)}
    data = (summary or {}).get("data") or {}
    triaged = bool(summary and data.get("revision") == revision and data.get("stub") is not True)

    pool = [{"number": i["number"], "title": i.get("title") or "", "body": i.get("body") or "",
             "state": i.get("state"), "provenance": trust.of(i.get("user"))}
            for i in filter(is_issue, reads["issues"])][:CANDIDATE_ISSUES]
    candidates = scorer.rank({"number": number, "title": title, "body": body}, pool)

    incomplete = []
    if not reads["scan_complete"]:
        incomplete.append("duplicate candidates: %d pages held fewer than %d issues; only those were scored"
                          % (CANDIDATE_PAGES, CANDIDATE_ISSUES))
    return {
        "schema": BUNDLE_SCHEMA,
        "repo": repo,
        "issue": {"number": number, "title": title, "body": body, "state": issue.get("state"),
                  "state_reason": issue.get("state_reason"), "author": author,
                  "created_at": issue.get("created_at"), "updated_at": issue.get("updated_at"),
                  "labels": sorted(label.get("name") for label in issue.get("labels") or []
                                   if isinstance(label, dict)),
                  "assignees": sorted(a.get("login") for a in issue.get("assignees") or [] if isinstance(a, dict)),
                  "type": (issue.get("type") or {}).get("name"),
                  "sections": text.sections(body, names=text.CONTRACT_SECTIONS + text.FORM_SECTIONS)},
        "revision": revision,
        "trust": {"owner_id": trust.owner_id, "machine_identities": reads["identities"],
                  "unresolved_identities": reads["unresolved"]},
        "comments": comments,
        "summary": summary,
        "triaged": triaged,
        "spoofed": spoofed,
        "relationships": reads["relationships"],
        "candidates": candidates,
        "stub_summary": (stub_summary(revision, (issue.get("created_at") or "")[:10], (summary or {}).get("rev", 0) + 1)
                         if author["provenance"] == OUTSIDER else None),
        "incomplete": incomplete,
    }
