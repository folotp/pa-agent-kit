"""Allowlisted GitHub reads shared by the MCP tool, publisher preflight and reconciliation."""
import json
import re
import subprocess
from urllib.parse import quote

from github_http import GitHub, Refusal, RequestFailed, node_id, number, repo_name

PAGE = "pageInfo { hasNextPage endCursor }"
CATEGORY = "id name slug description isAnswerable"
COMMENT = "id url body createdAt author { login } isAnswer replyTo { id }"
DISCUSSION = (
    "id number url title body createdAt locked author { login } "
    f"category {{ {CATEGORY} }} answer {{ {COMMENT} }}"
)
REPOSITORY = "id nameWithOwner isPrivate hasDiscussionsEnabled"

REST = {
    "repository": "",
    "issues": "/issues",
    "issue": "/issues/{number}",
    "issue-comments": "/issues/{number}/comments",
    "pulls": "/pulls",
    "pull": "/pulls/{number}",
    "pull-diff": "/pulls/{number}",
    "pull-files": "/pulls/{number}/files",
    "pull-reviews": "/pulls/{number}/reviews",
    "pull-review-comments": "/pulls/{number}/reviews/{review}/comments",
    "pull-comments": "/pulls/{number}/comments",
    "issue-types": "/issue-types",
    "file": "/contents/{path}",
}
REST_PAGED = {
    "issues", "issue-comments", "pulls", "pull-files", "pull-reviews",
    "pull-review-comments", "pull-comments", "issue-types", "search-issues",
}


def repo_query(declarations, selection):
    return (
        "query($owner:String!,$name:String!" + declarations + ") "
        "{ repository(owner:$owner,name:$name) { " + REPOSITORY + " " + selection + " } }"
    )


CATEGORIES = repo_query(",$after:String", f"discussionCategories(first:30,after:$after) {{ nodes {{ {CATEGORY} }} {PAGE} }}")
DISCUSSIONS = repo_query(
    ",$after:String,$category:ID",
    f"discussions(first:20,after:$after,categoryId:$category,orderBy:{{field:CREATED_AT,direction:DESC}}) "
    f"{{ nodes {{ {DISCUSSION} }} {PAGE} }}",
)
DISCUSSION_ITEM = repo_query(
    ",$number:Int!", f"discussion(number:$number) {{ {DISCUSSION} }}"
)
DISCUSSION_COMMENTS = repo_query(
    ",$number:Int!,$after:String",
    f"discussion(number:$number) {{ id number url comments(first:30,after:$after) "
    f"{{ nodes {{ {COMMENT} replies {{ totalCount }} }} {PAGE} }} }}",
)
COMMENT_REPO = f"discussion {{ id number url repository {{ {REPOSITORY} }} }}"
DISCUSSION_COMMENT = (
    f"query($id:ID!) {{ node(id:$id) {{ ... on DiscussionComment {{ {COMMENT} {COMMENT_REPO} deletedAt }} }} }}"
)
DISCUSSION_REPLIES = (
    f"query($id:ID!,$after:String) {{ node(id:$id) {{ ... on DiscussionComment {{ id {COMMENT_REPO} "
    f"replies(first:30,after:$after) {{ nodes {{ {COMMENT} }} {PAGE} }} }} }} }}"
)
DISCUSSION_SEARCH = (
    "query($text:String!,$after:String) { search(type:DISCUSSION,query:$text,first:20,after:$after) "
    f"{{ nodes {{ ... on Discussion {{ {DISCUSSION} repository {{ {REPOSITORY} }} }} }} {PAGE} }} }}"
)
GRAPHQL = {
    "categories": (CATEGORIES, ("repository", "discussionCategories")),
    "discussions": (DISCUSSIONS, ("repository", "discussions")),
    "discussion": (DISCUSSION_ITEM, ("repository", "discussion")),
    "discussion-comments": (DISCUSSION_COMMENTS, ("repository", "discussion", "comments")),
    "discussion-comment": (DISCUSSION_COMMENT, ("node",)),
    "discussion-replies": (DISCUSSION_REPLIES, ("node", "replies")),
    "search-discussions": (DISCUSSION_SEARCH, ("search",)),
}
GQL_PAGED = {"categories", "discussions", "discussion-comments", "discussion-replies", "search-discussions"}
WEB_PAGES = {"issue-chooser": "/issues/new/choose", "discussion-chooser": "/discussions/new/choose"}


def accepted_keys(operation):
    keys = set()
    if operation in REST_PAGED:
        keys.add("page")
    if operation in GQL_PAGED:
        keys.add("cursor")
    if "{number}" in REST.get(operation, "") or operation in {"discussion", "discussion-comments"}:
        keys.add("number")
    if operation == "pull-review-comments":
        keys.add("review")
    if operation == "file":
        keys.add("path")
    if operation in {"search-issues", "search-discussions"}:
        keys.add("text")
    if operation == "discussions":
        keys.add("category")
    if operation in {"discussion-comment", "discussion-replies"}:
        keys.add("id")
    return keys


def bounded(value, maximum, label):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum or any(ord(c) < 32 for c in value):
        raise Refusal(f"Invalid {label}.")
    return value


def file_path(path):
    path = bounded(path, 512, "repository file path")
    if any(part in {"", ".", ".."} for part in path.split("/")) or "\\" in path:
        raise Refusal("Use a file path relative to the repository's default branch.")
    return quote(path, safe="/")


def search_text(repo, value):
    text = bounded(value, 256, "search terms")
    # Search is constrained to this repository. For issues, type, state and author qualifiers
    # are useful, but a second repository selector or boolean expression cannot widen scope.
    if re.search(r"(?i)(?:repo|org|user|involves):|[\\\"]|(?:^|\s)OR(?:\s|$)", text):
        raise Refusal("Search terms cannot select another repository or use boolean OR.")
    return f"repo:{repo} {text}"


def descend(data, path):
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    if data is None:
        raise Refusal("GitHub did not return the requested read object.")
    return data


class Reader:
    def __init__(self, api=None, credential=lambda _owner: None):
        self.api = api or GitHub()
        self.credential = credential

    def rest(self, path, repo, **kwargs):
        try:
            return self.api.request(path, **kwargs)
        except RequestFailed as exc:
            if exc.status not in {403, 404} or exc.headers.get("x-ratelimit-remaining") == "0":
                raise
            token = self.credential(repo.partition("/")[0])
            if not token:
                raise
            return self.api.request(path, token=token, **kwargs)

    def graphql(self, query, variables, repo):
        token = self.credential(repo.partition("/")[0])
        if not token:
            raise Refusal("GitHub GraphQL needs the existing scoped read-only App token.")
        payload, _ = self.api.request("/graphql", token=token, data={"query": query, "variables": variables})
        if not isinstance(payload, dict) or payload.get("errors"):
            raise Refusal("GitHub refused the GraphQL read. Check the reader's access and rate limit.")
        return descend(payload, ("data",))

    def read(self, operation, repo, **options):
        repo = repo_name(repo)
        if not isinstance(operation, str) or operation not in OPERATIONS or options.keys() - accepted_keys(operation):
            raise Refusal("Unknown read operation or unexpected argument.")
        for key in accepted_keys(operation) - {"page", "cursor", "category"}:
            if key not in options:
                raise Refusal(f"Missing read argument: {key}.")
        if operation in WEB_PAGES:
            page, _ = self.api.request("/" + repo + WEB_PAGES[operation], web=True, accept="text/html")
            # Return form links and button/label text in preference to the entire signed-out page.
            from html.parser import HTMLParser

            class Chooser(HTMLParser):
                rows = []
                link = None

                def handle_starttag(self, tag, attrs):
                    href = dict(attrs).get("href", "")
                    if tag == "a" and href and ("template=" in href or "/discussions/new" in href
                                                  or "/issues/new" in href or "contact" in href):
                        self.link = [href, []]

                def handle_data(self, data):
                    if self.link is not None:
                        self.link[1].append(data.strip())

                def handle_endtag(self, tag):
                    if tag == "a" and self.link is not None:
                        self.rows.append({"link": self.link[0], "text": " ".join(filter(None, self.link[1]))[:500]})
                        self.link = None

            parsed = Chooser()
            parsed.feed(page)
            return {"items": parsed.rows, "next": None}
        if operation in GRAPHQL:
            return self.read_graphql(operation, repo, options)
        return self.read_rest(operation, repo, options)

    def read_rest(self, operation, repo, options):
        page = number(options.get("page", 1))
        parameters = {"page": page, "per_page": 30} if operation in REST_PAGED else {}
        accept = "application/vnd.github+json"
        if operation == "search-issues":
            path = "/search/issues"
            parameters["q"] = search_text(repo, options["text"])
        else:
            values = {"number": number(options["number"])} if "number" in options else {}
            if "review" in options:
                review = options["review"]
                if type(review) is not int or not 1 <= review < 2**53:
                    raise Refusal("Use a positive GitHub review ID.")
                values["review"] = review
            if operation == "file":
                values["path"] = file_path(options["path"])
            path = "/repos/" + repo + REST[operation].format(**values)
            if operation == "pull-diff":
                accept = "application/vnd.github.diff"
            if operation in {"issues", "pulls"}:
                parameters.update(state="all", sort="created", direction="desc")
        result, headers = self.rest(path, repo, parameters=parameters, accept=accept)
        more = bool(re.search(r';\s*rel="next"', headers.get("link", "")))
        return {"items": result, "next": page + 1 if more else None}

    def read_graphql(self, operation, repo, options):
        owner, name = repo.split("/")
        query, path = GRAPHQL[operation]
        variables = {"owner": owner, "name": name} if query.startswith("query($owner:") else {}
        if operation in GQL_PAGED:
            variables["after"] = bounded(options["cursor"], 512, "cursor") if "cursor" in options else None
        if "number" in options:
            variables["number"] = number(options["number"])
        if "id" in options:
            variables["id"] = node_id(options["id"])
        if operation == "discussions":
            variables["category"] = node_id(options["category"]) if "category" in options else None
        if operation == "search-discussions":
            variables["text"] = search_text(repo, options["text"])
        result = self.graphql(query, variables, repo)
        if path[0] == "repository":
            repository = descend(result, ("repository",))
        elif path[0] == "node":
            repository = descend(result, ("node", "discussion", "repository"))
        else:
            repository = None
        if repository and repository["nameWithOwner"].lower() != repo.lower():
            raise Refusal("GitHub returned a different repository. Review the canonical destination.")
        data = descend(result, path)
        if operation not in GQL_PAGED:
            return {"items": data, "next": None}
        items = descend(data, ("nodes",))
        cursor = descend(data, ("pageInfo", "endCursor")) if descend(data, ("pageInfo", "hasNextPage")) else None
        if operation == "search-discussions":
            if any(descend(item, ("repository", "nameWithOwner")).lower() != repo.lower() for item in items):
                raise Refusal("GitHub search returned a discussion outside the requested repository.")
        return {"items": items, "next": cursor}


OPERATIONS = tuple(sorted(REST.keys() | GRAPHQL.keys() | WEB_PAGES.keys() | {"search-issues"}))


class LocalReader:
    """Use the current checkout App's narrowed token without exporting it to a command."""

    def __init__(self, core, actor):
        if actor not in {"codex", "claude", "antigravity"}:
            raise Refusal("Specify your own harness bot: codex, claude or antigravity.")
        self.core, self.actor = core, actor

    def read(self, operation, repo, **options):
        repo_name(repo)
        request = json.dumps(dict(operation=operation, repo=repo, **options))
        try:
            result = subprocess.run([str(self.core / "gh-token.sh"), self.actor, "--read-request", request],
                                    capture_output=True, text=True, check=False, timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Refusal("The read-only App wrapper could not complete this read.") from exc
        if result.returncode:
            raise Refusal(result.stderr.strip() or "The read-only App wrapper refused this read.")
        return json.loads(result.stdout)
