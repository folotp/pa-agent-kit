"""Allowlisted GitHub reads shared by the reader command, issue triage and the upstream draft check."""
import json
import re
import subprocess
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
    # identity that a triage configuration names by login (ADR 0001, D8). `repo` still selects the token.
    "user": "/users/{login}",
}
REST_PAGED = {
    "issues", "issue-comments", "pulls", "pull-files", "pull-reviews",
    "pull-review-comments", "pull-comments", "issue-types", "labels", "search-issues",
}
# One run may spend this many requests (ADR 0001, "engineering limits"); a search also counts as a read.
READS_PER_RUN = 150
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
ISSUE_REF = "number state repository { nameWithOwner }"
# `__typename` lets the reader restore the `[bot]` suffix GraphQL drops from an App's bot (#290).
ACTOR = "createdAt actor { __typename login }"
ASSIGNEE = "assignee { __typename ... on User { login } ... on Bot { login } }"
TIMELINE_EVENTS = (
    "LABELED_EVENT", "UNLABELED_EVENT", "ISSUE_TYPE_ADDED_EVENT", "ISSUE_TYPE_CHANGED_EVENT",
    "ISSUE_TYPE_REMOVED_EVENT", "ISSUE_FIELD_ADDED_EVENT", "ISSUE_FIELD_CHANGED_EVENT",
    "ISSUE_FIELD_REMOVED_EVENT", "PROJECT_V2_ITEM_STATUS_CHANGED_EVENT", "ASSIGNED_EVENT",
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
    f"... on ProjectV2ItemStatusChangedEvent {{ {ACTOR} previousStatus status wasAutomated }} "
    f"... on AssignedEvent {{ {ACTOR} {ASSIGNEE} }} "
    f"... on UnassignedEvent {{ {ACTOR} {ASSIGNEE} }} "
    f"... on ClosedEvent {{ {ACTOR} stateReason }} "
    f"... on ReopenedEvent {{ {ACTOR} stateReason }} "
    f"... on CrossReferencedEvent {{ {ACTOR} isCrossRepository willCloseTarget "
    f"source {{ __typename ... on Issue {{ {ISSUE_REF} }} ... on PullRequest {{ {ISSUE_REF} }} }} }} "
    f"}} {PAGE_BACKWARD} }} }}",
)
LINKS = "nodes { " + ISSUE_REF + " } " + PAGE
RELATIONSHIPS = repo_query(
    ",$number:Int!",
    f"issue(number:$number) {{ number state parent {{ {ISSUE_REF} }} "
    f"subIssuesSummary {{ total }} subIssues(first:100) {{ {LINKS} }} "
    f"issueDependenciesSummary {{ totalBlockedBy totalBlocking }} "
    f"blockedBy(first:100) {{ {LINKS} }} blocking(first:100) {{ {LINKS} }} "
    f"relatesTo(first:100) {{ totalCount {LINKS} }} }}",
)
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
    if node.get("readable") is False:  # already marked by `mark_unreadable`
        return dict(UNREADABLE)
    return {"ref": f"{node['repository']['nameWithOwner']}#{node['number']}", "state": node["state"], "readable": True}


def link_targets(connection, total):
    """The targets of one relationship, with an explicit unreadable entry for each one GitHub hid.

    A target in a repository the token cannot read comes back as a null node, or not at all. The
    relationship's own total still counts it, so every missing node becomes `UNREADABLE`.
    """
    nodes = connection["nodes"]
    items = [link_ref(node) if node else dict(UNREADABLE) for node in nodes]
    if not connection["pageInfo"]["hasNextPage"]:
        items += [dict(UNREADABLE) for _ in range(total - len(nodes))]
    return items


def shape_relationships(issue):
    totals = issue["issueDependenciesSummary"]
    relations = {
        "sub_issues": (issue["subIssues"], issue["subIssuesSummary"]["total"]),
        "blocked_by": (issue["blockedBy"], totals["totalBlockedBy"]),
        "blocking": (issue["blocking"], totals["totalBlocking"]),
        "relates_to": (issue["relatesTo"], issue["relatesTo"]["totalCount"]),
    }
    shaped = {name: link_targets(*pair) for name, pair in relations.items()}
    shaped["parent"] = link_ref(issue["parent"]) if issue["parent"] else None
    shaped["number"], shaped["state"] = issue["number"], issue["state"]
    shaped["truncated"] = sorted(name for name, (connection, _) in relations.items()
                                 if connection["pageInfo"]["hasNextPage"])
    return shaped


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
                      closing_issues=[link_ref(node) if node else dict(UNREADABLE)
                                      for node in subject["closingIssuesReferences"]["nodes"]],
                      truncated=subject["closingIssuesReferences"]["pageInfo"]["hasNextPage"])
        return shaped
    branches, pulls = subject["linkedBranches"], subject["closedByPullRequestsReferences"]
    # `committed_at` is the branch tip's commit time, the newest commit of the branch (a claim's activity, D6)
    shaped["linked_branches"] = [{"name": node["ref"]["name"], "oid": node["ref"]["target"]["oid"],
                                  "committed_at": node["ref"]["target"].get("committedDate")}
                                 for node in branches["nodes"] if node["ref"]]
    shaped["pull_requests"] = [{**link_ref(node), "merged": node["merged"], "draft": node["isDraft"],
                                "head": node["headRefName"]} for node in pulls["nodes"]]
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


def mark_unreadable(data, errors):
    """Put an `UNREADABLE` entry where GitHub nulled out a target it hid, so a hidden one never reads as absent.

    A `NOT_FOUND` or `FORBIDDEN` error carries the path of the node it hid: an issue's parent, one
    entry of a list, or the source of a cross-reference. An error without a path leaves the data as sent.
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
    "issue-relationships": shape_relationships,
    "issue-development": shape_development,
    "issue-fields": shape_issue_fields,
    "planning-statuses": shape_planning_statuses,
}
# Operations that take an optional `number` and then add that issue's own values to the repository's.
GRAPHQL_OF_ISSUE = {"issue-fields": ISSUE_FIELDS_OF_ISSUE, "planning-statuses": PLANNING_STATUSES_OF_ISSUE}
# A target in a repository the token cannot read makes GitHub answer with an error beside the data.
PARTIAL_OK = {"issue-relationships", "issue-development", "issue-timeline"}
GRAPHQL = {
    "issue-timeline": (TIMELINE, ("repository", "issue", "timelineItems")),
    "issue-relationships": (RELATIONSHIPS, ("repository", "issue")),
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
    """One reading run, bounded by its `budget`.

    A REST read is first sent without a token, and with `credential`'s token only when GitHub refuses it,
    which suits public repositories. With `token_first`, every read carries the token from the start: a
    run that holds a token for one private repository (issue triage) then spends one request per read and
    never depends on the anonymous rate limit.
    """

    def __init__(self, api=None, credential=lambda _owner: None, budget=None, token_first=False):
        self.budget = budget or Budget()
        self.api = Metered(api or GitHub(), self.budget)
        self.credential = credential
        self.token_first = token_first

    def rest(self, path, repo, **kwargs):
        token = self.credential(repo.partition("/")[0]) if self.token_first else None
        if token:
            return self.api.request(path, token=token, **kwargs)
        try:
            return self.api.request(path, **kwargs)
        except RequestFailed as exc:
            if exc.status not in {401, 403, 404} or exc.headers.get("x-ratelimit-remaining") == "0":
                raise
            token = self.credential(repo.partition("/")[0])
            if not token:
                raise
            return self.api.request(path, token=token, **kwargs)

    def graphql(self, query, variables, repo, partial_ok=False):
        token = self.credential(repo.partition("/")[0])
        if not token:
            raise Refusal("GitHub GraphQL needs the existing scoped read-only App token.")
        payload, _ = self.api.request("/graphql", token=token, data={"query": query, "variables": variables})
        errors = payload.get("errors") or [] if isinstance(payload, dict) else [None]
        # An unreadable target comes back as NOT_FOUND or FORBIDDEN beside the readable data.
        hidden_only = partial_ok and payload.get("data") and all(
            isinstance(error, dict) and error.get("type") in {"NOT_FOUND", "FORBIDDEN"} for error in errors)
        if errors and not hidden_only:
            raise Refusal("GitHub refused the GraphQL read. Check the reader's access and rate limit.")
        data = descend(payload, ("data",))
        if errors:
            mark_unreadable(data, errors)
        return data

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
        more = bool(re.search(r';\s*rel="next"', headers.get("link", "")))
        return {"items": result, "next": page + 1 if more else None}

    def unset_variable(self, repo, name):
        """A variable that does not exist, told apart from one the App cannot read.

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
