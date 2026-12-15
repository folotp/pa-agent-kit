"""Recognize and resolve same-repository review evidence without interpreting its contents."""

import re
from urllib.parse import urlsplit

from github_http import Refusal

DESIGN_COMMENT = r"/issues/(\d+)#issuecomment-(\d+)"
EVIDENCE_PATH = (
    r"/(?:actions/runs/[1-9]\d*(?:/job/[1-9]\d*)?|pull/[1-9]\d*|issues/[1-9]\d*#issuecomment-[1-9]\d*"
    r"|blob/[0-9a-f]{40}/[A-Za-z0-9._/-]+)"
)


def location(url, repo, pattern):
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (parsed.scheme != "https" or parsed.netloc != "github.com" or parsed.query
            or any(c.isspace() for c in url) or not parsed.path.startswith("/" + repo + "/")
            or any(segment in (".", "..", "") for segment in parsed.path[1:].split("/"))):
        return None
    suffix = parsed.path[len(repo) + 1:] + ("#" + parsed.fragment if parsed.fragment else "")
    return re.fullmatch(pattern, suffix, re.ASCII)


def design_comment(url, repo, bundle, producer):
    match = location(url, repo, DESIGN_COMMENT)
    return bool(match and int(match[1]) == bundle["issue"]["number"] and any(
        c["id"] == int(match[2]) and c["role"] == "comment"
        and c["author"]["login"].casefold() == producer.casefold()
        and (c["author"].get("edited_by") or {}).get("provenance") != "outsider"
        for c in bundle["comments"]))


def resolve(reader, repo, url):
    """Read enough remote metadata to prove the evidence exists and refers to the URL's subject."""
    match = location(url, repo, EVIDENCE_PATH)
    if not match:
        raise Refusal("use a GitHub evidence URL from this repository")
    kind, *parts = match[0][1:].split("/")
    root = "/repos/" + repo
    if kind == "pull":
        found = reader.read("pull", repo, number=int(parts[0]))["items"]
        valid = found.get("number") == int(parts[0])
    elif kind == "actions":
        run = int(parts[1])
        if len(parts) == 4:
            job = int(parts[3])
            found, _ = reader.rest("%s/actions/jobs/%d" % (root, job), repo)
            valid = found.get("id") == job and found.get("run_id") == run
        else:
            found, _ = reader.rest("%s/actions/runs/%d" % (root, run), repo)
            valid = found.get("id") == run
    elif kind == "issues":
        number, _, comment = parts[0].partition("#issuecomment-")
        found, _ = reader.rest("%s/issues/comments/%d" % (root, int(comment)), repo)
        valid = (found.get("id") == int(comment)
                 and found.get("issue_url") == "https://api.github.com%s/issues/%s" % (root, number))
    else:
        owner, name = repo.split("/")
        query = ("query($owner:String!,$name:String!,$expr:String!) { repository(owner:$owner,name:$name) {"
                 " nameWithOwner object(expression:$expr) { __typename } } }")
        data = reader.graphql(query, {"owner": owner, "name": name, "expr": parts[0] + ":" + "/".join(parts[1:])}, repo)
        repository = data.get("repository") or {}
        valid = repository.get("nameWithOwner", "").casefold() == repo.casefold() and (
            repository.get("object") or {}).get("__typename") == "Blob"
    if not valid:
        raise Refusal("the verification evidence did not resolve to the cited GitHub object")
