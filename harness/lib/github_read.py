"""Allowlisted GitHub reads shared by the reader command, issue triage and the upstream draft check."""
import re
from urllib.parse import quote

from github_http import GitHub, Refusal, RequestFailed, is_login, node_id, number, repo_name

PAGE = "pageInfo { hasNextPage endCursor }"
PAGE_BACKWARD = "pageInfo { hasPreviousPage startCursor }"
CATEGORY = "id name slug description isAnswerable"
COMMENT = "id url body createdAt author { login } isAnswer replyTo { id }"
DISCUSSION = (
    "id number url title body createdAt locked author { login } "
    f"category {{ {CATEGORY} }} answer {{ {COMMENT} }}"
)
REPOSITORY = "id nameWithOwner isPrivate hasDiscussionsEnabled"

REST = {
    "repo-variable": "/actions/variables/{name}",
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
    "labels": "/labels",
    "file": "/contents/{path}",
    # Not under the repository: one account's public profile, for the numeric ID and type of a machine
    # identity that a triage configuration names by login (ADR 0001, D8).
    "user": "/users/{login}",
}
REST_PAGED = {
    "issues", "issue-comments", "pulls", "pull-files", "pull-reviews",
    "pull-review-comments", "pull-comments", "issue-types", "labels", "search-issues",
}
# One run may spend this many requests (ADR 0001, "engineering limits"); a search also counts as a read.
READS_PER_RUN = 250
SEARCHES_PER_RUN = 10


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

# Issue triage reads (ADR 0001, D11). Shapes are normalized below, after the queries.
ISSUE_REF = "number state repository { nameWithOwner isPrivate }"
# `__typename` lets the reader restore the `[bot]` suffix GraphQL drops from an App's bot (#290).
ACTOR = "createdAt actor { __typename login }"
ASSIGNEE = "assignee { __typename ... on User { login } ... on Bot { login } }"
# No Projects event: GitHub gives its fields only to a token with a `project` scope, which the agent account does
# not hold, and refuses the whole query otherwise (#459). It would add nothing: a native status leaves none (#289).
TIMELINE_EVENTS = (
    "LABELED_EVENT", "UNLABELED_EVENT", "ISSUE_TYPE_ADDED_EVENT", "ISSUE_TYPE_CHANGED_EVENT",
    "ISSUE_TYPE_REMOVED_EVENT", "ISSUE_FIELD_ADDED_EVENT", "ISSUE_FIELD_CHANGED_EVENT",
    "ISSUE_FIELD_REMOVED_EVENT", "ASSIGNED_EVENT",
    "UNASSIGNED_EVENT", "CLOSED_EVENT", "REOPENED_EVENT", "CROSS_REFERENCED_EVENT",
)
FIELD_NAME = "issueField { ... on IssueFieldCommon { name } }"
OPTION_NAMES = "{ name }"
# Read from the end (#277): the newest events come first, so a long timeline cut by a page limit loses its
# oldest events, never the newest status change or reopen. Each page is `last:50` before the cursor.
TIMELINE_PAGE = 50  # events per `issue-timeline` page
TIMELINE = repo_query(
    ",$number:Int!,$before:String",
    "issue(number:$number) { timelineItems(last:" + str(TIMELINE_PAGE) + ",before:$before,itemTypes:[" + ",".join(TIMELINE_EVENTS) + "]) "
    "{ nodes { __typename "
    f"... on LabeledEvent {{ {ACTOR} label {{ name }} }} "
    f"... on UnlabeledEvent {{ {ACTOR} label {{ name }} }} "
    f"... on IssueTypeAddedEvent {{ {ACTOR} issueType {{ name }} }} "
    f"... on IssueTypeChangedEvent {{ {ACTOR} issueType {{ name }} prevIssueType {{ name }} }} "
    f"... on IssueTypeRemovedEvent {{ {ACTOR} }} "
    f"... on IssueFieldAddedEvent {{ {ACTOR} {FIELD_NAME} value options {OPTION_NAMES} }} "
    f"... on IssueFieldChangedEvent {{ {ACTOR} {FIELD_NAME} previousValue newValue "
    f"previousOptions {OPTION_NAMES} newOptions {OPTION_NAMES} }} "
    f"... on IssueFieldRemovedEvent {{ {ACTOR} {FIELD_NAME} options {OPTION_NAMES} }} "
    f"... on AssignedEvent {{ {ACTOR} {ASSIGNEE} }} "
    f"... on UnassignedEvent {{ {ACTOR} {ASSIGNEE} }} "
    f"... on ClosedEvent {{ {ACTOR} stateReason }} "
    f"... on ReopenedEvent {{ {ACTOR} stateReason }} "
    f"... on CrossReferencedEvent {{ {ACTOR} isCrossRepository willCloseTarget "
    f"source {{ __typename ... on Issue {{ {ISSUE_REF} }} ... on PullRequest {{ {ISSUE_REF} }} }} }} "
    f"}} {PAGE_BACKWARD} }} }}",
)
LINKS = "nodes { " + ISSUE_REF + " } " + PAGE
DEVELOPMENT = repo_query(
    ",$number:Int!",
    "issueOrPullRequest(number:$number) { __typename "
    f"... on Issue {{ {ISSUE_REF} linkedBranches(first:50) {{ nodes {{ ref {{ name target {{ oid ... on Commit {{ committedDate }} }} }} }} {PAGE} }} "
    "closedByPullRequestsReferences(first:50,includeClosedPrs:true) "
    f"{{ nodes {{ {ISSUE_REF} merged isDraft headRefName }} {PAGE} }} }} "
    f"... on PullRequest {{ {ISSUE_REF} merged isDraft headRefName "
    f"closingIssuesReferences(first:50) {{ {LINKS} }} }} }}",
)
FIELD_DEFINITIONS = (
    "issueFields(first:100) { nodes { __typename ... on IssueFieldCommon { name dataType description visibility } "
    "... on IssueFieldSingleSelect { id options { id name description color } } "
    f"... on IssueFieldMultiSelect {{ options {{ name description color }} }} }} {PAGE} }}"
)
FIELD_VALUES = (
    "issue(number:$number) { issueFieldValues(first:50) { nodes { __typename "
    "... on IssueFieldValueCommon { field { ... on IssueFieldCommon { name } } } "
    "... on IssueFieldTextValue { text: value } ... on IssueFieldNumberValue { number: value } "
    "... on IssueFieldDateValue { date: value } ... on IssueFieldSingleSelectValue { name } "
    f"... on IssueFieldMultiSelectValue {{ options {{ name }} }} }} {PAGE} }} }}"
)
ISSUE_FIELDS = repo_query("", FIELD_DEFINITIONS)
ISSUE_FIELDS_OF_ISSUE = repo_query(",$number:Int!", FIELD_DEFINITIONS + " " + FIELD_VALUES)
STATUS = "id name category { key name state stateReason }"
PLANNING_DEFINITIONS = f"planningStatuses(first:100) {{ nodes {{ {STATUS} }} {PAGE} }}"
PLANNING_STATUSES = repo_query("", PLANNING_DEFINITIONS)
PLANNING_STATUSES_OF_ISSUE = repo_query(
    ",$number:Int!", PLANNING_DEFINITIONS + f" issue(number:$number) {{ status {{ {STATUS} }} }}")
# Who last edited a body (#272): REST objects carry no editor, GraphQL does. A trusted author's text that an
# outsider last edited is the outsider's (ADR 0001, D8). `databaseId` is the numeric ID that trust is decided on.
COMMENT_ACTOR = "__typename login ... on User { databaseId } ... on Bot { databaseId }"
EDITOR = f"editor {{ {COMMENT_ACTOR} }}"
ISSUE_EDITOR = repo_query(",$number:Int!", f"issue(number:$number) {{ number lastEditedAt {EDITOR} }}")
COMMENT_EDITORS = repo_query(
    ",$number:Int!,$after:String",
    f"issue(number:$number) {{ comments(first:100,after:$after) "
    f"{{ nodes {{ databaseId body createdAt updatedAt author {{ {COMMENT_ACTOR} }} lastEditedAt {EDITOR} }} {PAGE} }} }}",
)
UNREADABLE = {"ref": None, "state": None, "readable": False}


def link_ref(node):
    """An issue reference the reader could see: `owner/repo#number`, state and `readable: true`."""
    if not node or node.get("readable") is False:  # nulled out by GitHub, or marked by `hide_private`
        return dict(UNREADABLE)
    return {"ref": f"{node['repository']['nameWithOwner']}#{node['number']}", "state": node["state"], "readable": True}


def rest_login(account):
    """Name an account as REST does: GraphQL omits the `[bot]` suffix that REST gives an App's bot (#290)."""
    if isinstance(account, dict) and account.get("__typename") == "Bot":
        login = account.get("login")
        if isinstance(login, str) and not login.endswith("[bot]"):
            account["login"] = login + "[bot]"
    return account


def spell_timeline_logins(events):
    for event in events:
        for key in ("actor", "assignee"):
            rest_login(event.get(key))
    return events


def shape_development(subject):
    shaped = {"kind": subject["__typename"], "ref": link_ref(subject)["ref"], "state": subject["state"]}
    if subject["__typename"] == "PullRequest":
        shaped.update(merged=subject["merged"], draft=subject["isDraft"], head=subject["headRefName"],
                      closing_issues=[link_ref(node) for node in subject["closingIssuesReferences"]["nodes"]],
                      truncated=subject["closingIssuesReferences"]["pageInfo"]["hasNextPage"])
        return shaped
    branches, pulls = subject["linkedBranches"], subject["closedByPullRequestsReferences"]
    # `committed_at` is the branch tip's commit time, the newest commit of the branch (a claim's activity, D6)
    shaped["linked_branches"] = [{"name": node["ref"]["name"], "oid": node["ref"]["target"]["oid"],
                                  "committed_at": node["ref"]["target"].get("committedDate")}
                                 for node in branches["nodes"] if node["ref"]]
    shaped["pull_requests"] = [{**link_ref(node), "merged": node["merged"], "draft": node["isDraft"],
                                "head": node["headRefName"]} if link_ref(node)["readable"] else link_ref(node)
                               for node in pulls["nodes"]]
    shaped["truncated"] = branches["pageInfo"]["hasNextPage"] or pulls["pageInfo"]["hasNextPage"]
    return shaped


VALUE_KEYS = {"IssueFieldTextValue": "text", "IssueFieldNumberValue": "number", "IssueFieldDateValue": "date",
              "IssueFieldSingleSelectValue": "name"}


def field_value(node):
    if node["__typename"] == "IssueFieldMultiSelectValue":
        return [option["name"] for option in node["options"]]
    return node[VALUE_KEYS[node["__typename"]]]


def shape_issue_fields(repository):
    definitions = repository["issueFields"]
    shaped = {"definitions": definitions["nodes"], "values": None, "truncated": definitions["pageInfo"]["hasNextPage"]}
    if "issue" in repository:
        values = descend(repository, ("issue", "issueFieldValues"))
        shaped["values"] = [{"field": node["field"]["name"], "type": node["__typename"], "value": field_value(node)}
                            for node in values["nodes"]]
        shaped["truncated"] = shaped["truncated"] or values["pageInfo"]["hasNextPage"]
    return shaped


def shape_planning_statuses(repository):
    definitions = repository["planningStatuses"]
    shaped = {"definitions": definitions["nodes"], "truncated": definitions["pageInfo"]["hasNextPage"]}
    if "issue" in repository:
        shaped["status"] = descend(repository, ("issue",)).get("status")
    return shaped


def hide_private(data, repo):
    """Replace every issue or pull request of another private repository with an `UNREADABLE` entry.

    The agent account can read all of PA's repositories, and what a read prints can end up in a public issue. So
    a private repository shows up only in a read that names it.
    """
    if isinstance(data, list):
        return [hide_private(item, repo) for item in data]
    if not isinstance(data, dict):
        return data
    home = data.get("repository")
    if "number" in data and isinstance(home, dict) and home.get("isPrivate") is not False \
            and str(home.get("nameWithOwner")).lower() != repo.lower():
        return dict(UNREADABLE)
    return {key: hide_private(value, repo) for key, value in data.items()}


def error_types(errors):
    """GitHub's own error types as ` (A, B)`, or "" when it gave none.

    Only a type that looks like a constant is repeated, never a message: a message can quote private content.
    """
    types = [error.get("type") for error in errors if isinstance(error, dict)]
    named = sorted({kind for kind in types if isinstance(kind, str) and re.fullmatch(r"[A-Z][A-Z_]{0,49}", kind)})
    return f" ({', '.join(named)})" if named else ""


def mark_unreadable(data, errors):
    """Put an `UNREADABLE` entry where GitHub nulled out a target it hid, so a hidden one never reads as absent.

    A `NOT_FOUND` or `FORBIDDEN` error carries the path of the node it hid: one entry of a list, or the source
    of a cross-reference. An error without a path leaves the data as sent.
    """
    for error in errors:
        path = error.get("path") or []
        node = data
        for key in path[:-1]:
            try:
                node = node[key]
            except (KeyError, IndexError, TypeError):
                break
        else:
            try:
                if path and node[path[-1]] is None:
                    node[path[-1]] = dict(UNREADABLE)
            except (KeyError, IndexError, TypeError):
                pass


# The operations whose result is rebuilt into a documented shape, rather than returned as GitHub sent it.
SHAPES = {
    "issue-development": shape_development,
    "issue-fields": shape_issue_fields,
    "planning-statuses": shape_planning_statuses,
}
# Operations that take an optional `number` and then add that issue's own values to the repository's.
GRAPHQL_OF_ISSUE = {"issue-fields": ISSUE_FIELDS_OF_ISSUE, "planning-statuses": PLANNING_STATUSES_OF_ISSUE}
# A target in a repository the token cannot read makes GitHub answer with an error beside the data.
PARTIAL_OK = {"issue-development", "issue-timeline"}
# What REST does not give, or not in full: field and status changes in a timeline, who last edited a text, linked
# branches and closing pull requests, field definitions, the node IDs of planning statuses, and discussions.
GRAPHQL = {
    "issue-timeline": (TIMELINE, ("repository", "issue", "timelineItems")),
    "issue-editor": (ISSUE_EDITOR, ("repository", "issue")),
    "issue-comment-editors": (COMMENT_EDITORS, ("repository", "issue", "comments")),
    "issue-development": (DEVELOPMENT, ("repository", "issueOrPullRequest")),
    "issue-fields": (ISSUE_FIELDS, ("repository",)),
    "planning-statuses": (PLANNING_STATUSES, ("repository",)),
    "categories": (CATEGORIES, ("repository", "discussionCategories")),
    "discussions": (DISCUSSIONS, ("repository", "discussions")),
    "discussion": (DISCUSSION_ITEM, ("repository", "discussion")),
    "discussion-comments": (DISCUSSION_COMMENTS, ("repository", "discussion", "comments")),
    "discussion-comment": (DISCUSSION_COMMENT, ("node",)),
    "discussion-replies": (DISCUSSION_REPLIES, ("node", "replies")),
    "search-discussions": (DISCUSSION_SEARCH, ("search",)),
}
GQL_PAGED = {"categories", "discussions", "discussion-comments", "discussion-replies", "search-discussions",
             "issue-timeline", "issue-comment-editors"}
# How each GraphQL list pages: the cursor variable and the `pageInfo` fields that say whether another page
# exists and where it starts. A list paged from the end returns `items` newest first, and `next` is the
# cursor of the page of older items.
FORWARD = ("after", "hasNextPage", "endCursor")
BACKWARD = {"issue-timeline": ("before", "hasPreviousPage", "startCursor")}
ISSUE_OPERATIONS = {"issue-timeline", "issue-relationships", "issue-development", "issue-editor",
                    "issue-comment-editors"}
# One issue's edges, each a REST list under the issue, with the total that the issue itself carries.
RELATIONSHIPS = {
    "sub_issues": ("/sub_issues", lambda issue: issue["sub_issues_summary"]["total"]),
    "blocked_by": ("/dependencies/blocked_by", lambda issue: issue["issue_dependencies_summary"]["total_blocked_by"]),
    "blocking": ("/dependencies/blocking", lambda issue: issue["issue_dependencies_summary"]["total_blocking"]),
    # The issue carries no total of these, so one that GitHub hides cannot be told from one that is not there.
    "relates_to": ("/relates_to", lambda issue: None),
}
WEB_PAGES = {"issue-chooser": "/issues/new/choose", "discussion-chooser": "/discussions/new/choose"}


def required_keys(operation):
    """The accepted arguments an operation cannot run without."""
    optional = {"page", "cursor", "category"} | ({"number"} if operation in GRAPHQL_OF_ISSUE else set())
    return accepted_keys(operation) - optional


def accepted_keys(operation):
    keys = set()
    if operation in REST_PAGED:
        keys.add("page")
    if operation in GQL_PAGED:
        keys.add("cursor")
    if ("{number}" in REST.get(operation, "") or operation in {"discussion", "discussion-comments"}
            or operation in ISSUE_OPERATIONS | GRAPHQL_OF_ISSUE.keys()):
        keys.add("number")
    if operation == "repo-variable":
        keys.add("name")
    if operation == "pull-review-comments":
        keys.add("review")
    if operation == "file":
        keys.add("path")
    if operation == "user":
        keys.add("login")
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


def variable_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", value):
        raise Refusal("Use an Actions variable name: letters, digits and underscores.")
    return value


def file_path(path):
    path = bounded(path, 512, "repository file path")
    if any(part in {"", ".", ".."} for part in path.split("/")) or "\\" in path:
        raise Refusal("Use a file path relative to the repository's default branch.")
    return quote(path, safe="/")


def login_name(value):
    if not is_login(value):
        raise Refusal("Use a GitHub login: letters, digits and single hyphens, with an optional [bot].")
    return quote(value, safe="")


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


def has_next_page(headers):
    return bool(re.search(r';\s*rel="next"', headers.get("link", "")))


class Budget:
    """The requests one run may still make: `READS_PER_RUN` reads, of which `SEARCHES_PER_RUN` may be searches."""

    def __init__(self, reads=READS_PER_RUN, searches=SEARCHES_PER_RUN):
        self.reads, self.searches = reads, searches

    def spend(self, search=False):
        if self.reads < 1 or (search and self.searches < 1):
            raise Refusal("The read budget of this run is spent. Stop reading and report the evidence as incomplete.")
        self.reads -= 1
        self.searches -= search


class Metered:
    """The transport of one run: every request it sends, a retry included, spends the run's budget."""

    def __init__(self, api, budget):
        self.api, self.budget = api, budget

    def request(self, path, **kwargs):
        query = (kwargs.get("data") or {}).get("query", "")
        self.budget.spend(search=path.startswith("/search/") or "search(" in query)
        return self.api.request(path, **kwargs)


class Reader:
    """One reading run with the session's credential, bounded by its `budget`.

    With `home`, a run works for that one repository (issue triage) and what it reads can end up in that
    repository's issues: any other repository is then readable only when it is public, whatever the session's
    account could see.
    """

    def __init__(self, api=None, budget=None, home=None):
        self.budget = budget or Budget()
        self.api = Metered(api or GitHub(), self.budget)
        self.home = home
        self.public = {}  # repository (lower case) -> whether it is public, one read each

    def is_public(self, repo):
        key = repo.lower()
        if key not in self.public:
            try:
                self.public[key] = self.api.request("/repos/" + repo)[0].get("private") is False
            except RequestFailed as exc:
                if exc.status != 404:  # a 403 says nothing about the repository: a cloud session gets it for one not attached
                    raise
                self.public[key] = False
        return self.public[key]

    def check_home(self, repo):
        """Refuse a private repository that is not the run's own, as GitHub answers for one the account cannot see."""
        if self.home and repo.lower() != self.home.lower() and not self.is_public(repo):
            raise RequestFailed(404)

    def rest(self, path, repo, **kwargs):
        self.check_home(repo)
        return self.api.request(path, **kwargs)

    def graphql(self, query, variables, repo, partial_ok=False):
        self.check_home(repo)
        payload, _ = self.api.request("/graphql", data={"query": query, "variables": variables})
        errors = payload.get("errors") or [] if isinstance(payload, dict) else [None]
        # An unreadable target comes back as NOT_FOUND or FORBIDDEN beside the readable data.
        hidden_only = partial_ok and payload.get("data") and all(
            isinstance(error, dict) and error.get("type") in {"NOT_FOUND", "FORBIDDEN"} for error in errors)
        if errors and not hidden_only:
            raise Refusal(f"GitHub refused the GraphQL read{error_types(errors)}. Check the reader's access and rate limit.")
        data = descend(payload, ("data",))
        if errors:
            mark_unreadable(data, errors)
        return hide_private(data, repo)

    def read(self, operation, repo, **options):
        repo = repo_name(repo)
        if not isinstance(operation, str) or operation not in OPERATIONS or options.keys() - accepted_keys(operation):
            raise Refusal("Unknown read operation or unexpected argument.")
        for key in required_keys(operation):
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
        if operation == "issue-relationships":
            return {"items": self.relationships(repo, number(options["number"])), "next": None}
        return self.read_rest(operation, repo, options)

    def relationships(self, repo, subject):
        """Every edge of one issue, with an explicit unreadable entry for each target that is hidden.

        GitHub leaves an issue that the account cannot read out of a list, while the issue's own total still
        counts it. A list is read to its first 100 targets; a longer one is named in `truncated`.
        """
        path = f"/repos/{repo}/issues/{subject}"
        issue = self.rest(path, repo)[0]
        shaped = {"number": issue["number"], "state": issue["state"].upper(), "parent": None, "truncated": []}
        for name, (rest, total_of) in RELATIONSHIPS.items():
            total = total_of(issue)
            nodes, headers = ([], {}) if total == 0 else self.rest(path + rest, repo, parameters={"per_page": 100})
            shaped[name] = [self.target(node, repo) for node in nodes]
            if has_next_page(headers):
                shaped["truncated"].append(name)
            else:
                shaped[name] += [dict(UNREADABLE) for _ in range((total or 0) - len(nodes))]
        if issue.get("parent_issue_url"):
            try:
                shaped["parent"] = self.target(self.rest(path + "/parent", repo)[0], repo)
            except RequestFailed as exc:
                if not exc.hidden:
                    raise
                shaped["parent"] = dict(UNREADABLE)
        shaped["truncated"].sort()
        return shaped

    def target(self, node, repo):
        """The reference to one issue of a REST list; `UNREADABLE` in another private repository (`hide_private`)."""
        # GitHub embeds the repository, but documents only its URL: without it, one read asks for the visibility.
        embedded = node.get("repository")
        home = embedded["full_name"] if embedded else "/".join(node["repository_url"].split("/")[-2:])
        if home.lower() != repo.lower():
            try:
                public = embedded.get("private") is False if embedded else self.is_public(home)
            except RequestFailed as exc:
                if not exc.hidden:
                    raise
                public = False
            if not public:
                return dict(UNREADABLE)
        return {"ref": f"{home}#{node['number']}", "state": node["state"].upper(), "readable": True}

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
            if operation == "repo-variable":
                values["name"] = variable_name(options["name"])
            prefix = "/repos/" + repo
            if operation == "user":  # the one read outside any repository
                values["login"], prefix = login_name(options["login"]), ""
            path = prefix + REST[operation].format(**values)
            if operation == "pull-diff":
                accept = "application/vnd.github.diff"
            if operation in {"issues", "pulls"}:
                parameters.update(state="all", sort="created", direction="desc")
        try:
            result, headers = self.rest(path, repo, parameters=parameters, accept=accept)
        except RequestFailed as exc:
            if operation != "repo-variable" or exc.status != 404:
                raise
            return self.unset_variable(repo, values["name"])
        return {"items": result, "next": page + 1 if has_next_page(headers) else None}

    def unset_variable(self, repo, name):
        """A variable that does not exist, told apart from one the account cannot read.

        GitHub answers 404 for both. Listing the variables succeeds only with the read scope, so a
        successful list proves the 404 meant "not set"; a failed list stays the refusal it is.
        """
        self.rest(f"/repos/{repo}/actions/variables", repo, parameters={"per_page": 1})
        return {"items": {"name": name, "value": None, "set": False}, "next": None}

    def read_graphql(self, operation, repo, options):
        owner, name = repo.split("/")
        query, path = GRAPHQL[operation]
        if "number" in options:
            query = GRAPHQL_OF_ISSUE.get(operation, query)
        variables = {"owner": owner, "name": name} if query.startswith("query($owner:") else {}
        if operation in GQL_PAGED:
            variable = BACKWARD.get(operation, FORWARD)[0]
            variables[variable] = bounded(options["cursor"], 512, "cursor") if "cursor" in options else None
        if "number" in options:
            variables["number"] = number(options["number"])
        if "id" in options:
            variables["id"] = node_id(options["id"])
        if operation == "discussions":
            variables["category"] = node_id(options["category"]) if "category" in options else None
        if operation == "search-discussions":
            variables["text"] = search_text(repo, options["text"])
        result = self.graphql(query, variables, repo, partial_ok=operation in PARTIAL_OK)
        if path[0] == "repository":
            repository = descend(result, ("repository",))
        elif path[0] == "node":
            repository = descend(result, ("node", "discussion", "repository"))
        else:
            repository = None
        if repository and repository["nameWithOwner"].lower() != repo.lower():
            raise Refusal("GitHub returned a different repository. Review the canonical destination.")
        data = descend(result, path)
        if operation in SHAPES:
            return {"items": SHAPES[operation](data), "next": None}
        if operation not in GQL_PAGED:
            return {"items": data, "next": None}
        items = descend(data, ("nodes",))
        _, more, at = BACKWARD.get(operation, FORWARD)
        if operation in BACKWARD:  # GitHub returns a `last:` page oldest first: turn it newest first
            items = items[::-1]
        if operation == "issue-timeline":
            spell_timeline_logins(items)
        cursor = descend(data, ("pageInfo", at)) if descend(data, ("pageInfo", more)) else None
        if operation == "search-discussions":
            if any(descend(item, ("repository", "nameWithOwner")).lower() != repo.lower() for item in items):
                raise Refusal("GitHub search returned a discussion outside the requested repository.")
        return {"items": items, "next": cursor}


OPERATIONS = tuple(sorted(REST.keys() | GRAPHQL.keys() | WEB_PAGES.keys() | {"search-issues", "issue-relationships"}))
