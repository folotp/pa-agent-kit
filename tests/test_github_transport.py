"""The fixed-host GitHub transport and the reader command on canned responses. No credentials, no network.

`gh` is a stand-in (gh_stub), so what the transport asks of it is what these tests check.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gh_stub

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness/lib"))
from github_http import (API, NO_GRAPHQL, NO_LOGIN, NOT_ATTACHED, PATH_REFUSED, GitHub, Refusal, RequestFailed,
                         connection as tls_connection, proxy_for, session_login)
from github_read import GRAPHQL, Reader, UNREADABLE

REPO = "project/source"
URL = f"https://github.com/{REPO}"
LOADER = importlib.machinery.SourceFileLoader("github_read_command", str(ROOT / "harness/github-read"))
CLI = importlib.util.module_from_spec(importlib.util.spec_from_loader(LOADER.name, LOADER))
LOADER.exec_module(CLI)


class Response(io.BytesIO):
    def __init__(self, status, data, headers=None):
        super().__init__(json.dumps(data).encode())
        self.status = status
        self.headers = headers or {}

    def getheaders(self):
        return self.headers.items()


class WebFixture:
    """Transport fixture sees the HTTP request after serialization and authentication."""
    def __init__(self):
        self.requests = []
        self.responses = []

    def connect(self, host, timeout):
        fixture = self

        class Connection:
            def connect(self):
                pass

            def request(self, method, path, body, headers):
                fixture.requests.append((host, timeout, method, path, json.loads(body) if body else None, headers))

            def getresponse(self):
                response = fixture.responses.pop(0)
                if isinstance(response, BaseException):
                    raise response
                return response

            def close(self):
                pass

        return Connection()


def connection(nodes, next_=None):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": next_ is not None, "endCursor": next_}}


class ReaderTest(unittest.TestCase):
    def test_first_public_cross_repo_read_and_rest_pagination(self):
        fixture = WebFixture()
        reader = Reader(GitHub(fixture.connect))
        second = {"Link": '<https://example.invalid/ignored>; rel="next"'}
        fixture.responses = [
            Response(200, [{"state": "open"}], second),
            Response(200, [{"state": "closed"}]),
            Response(200, [{"state": "APPROVED"}], second),
            Response(200, [{"state": "COMMENTED"}]),
            Response(200, [{"name": "Bug"}]),
            Response(200, [{"name": "config.yml"}, {"name": "1-bug.yml"}]),
            Response(200, {"encoding": "base64", "content": "dHlwZTogQnVnCg=="}),
        ]
        self.assertEqual(reader.read("issues", REPO)["next"], 2)
        self.assertIsNone(reader.read("issues", REPO, page=2)["next"])
        self.assertEqual(reader.read("pull-reviews", "third/repository", number=8)["next"], 2)
        self.assertEqual(reader.read("pull-reviews", "third/repository", number=8, page=2)["items"][0]["state"], "COMMENTED")
        self.assertEqual(reader.read("issue-types", REPO)["items"][0]["name"], "Bug")
        self.assertEqual(reader.read("file", "project/.github", path=".github/ISSUE_TEMPLATE")["items"][0]["name"], "config.yml")
        self.assertEqual(reader.read("file", "project/.github", path=".github/ISSUE_TEMPLATE/1-bug.yml")["items"]["encoding"], "base64")
        self.assertTrue(all(r[0] == API and r[2] == "GET" and "Authorization" not in r[5] for r in fixture.requests))
        self.assertIn("page=2", fixture.requests[3][3])

    def test_rate_limit_and_refused_arguments(self):
        fixture = WebFixture()
        reader = Reader(GitHub(fixture.connect))
        fixture.responses = [Response(403, {}, {"X-RateLimit-Remaining": "0"})]
        with self.assertRaisesRegex(Refusal, "rate limited"):
            reader.read("issues", REPO)
        for args in ({"operation": "mutation"}, {"operation": "file", "path": "../../../etc"},
                     {"operation": "repository", "command": "echo unexpected"},
                     {"operation": "search-issues", "text": "repo:other/repo"}):
            with patch.object(CLI, "Reader", return_value=reader):
                with self.assertRaises(Refusal):
                    CLI.main([json.dumps({"repo": REPO, **args})])
        self.assertEqual(len(fixture.requests), 1)

    def test_a_secondary_limit_named_only_in_the_body_is_a_rate_limit(self):
        for message, limited in (("You have exceeded a secondary rate limit.", True), ("Resource not accessible", False)):
            for cloud in ({}, {"CLAUDE_CODE_REMOTE": "true"}):
                fixture = WebFixture()
                fixture.responses = [Response(403, {"message": message})]
                with patch.dict(os.environ, cloud, clear=True), self.assertRaises(RequestFailed) as caught:
                    GitHub(fixture.connect).request("/repos/%s/issues" % REPO)
                self.assertEqual(caught.exception.rate_limited, limited)

    def test_a_run_for_one_repository_reads_another_only_when_it_is_public(self):
        """The agent account can see every repository of PA's; triage must not carry one into another's issues."""
        for answer in (Response(200, {"private": True}), Response(404, {}), Response(200, {})):
            fixture = WebFixture()
            fixture.responses = [answer]
            reader = Reader(GitHub(fixture.connect), home="project/home")
            for _ in range(2):
                with self.assertRaises(RequestFailed) as caught:
                    reader.read("issue", REPO, number=1)
                self.assertEqual(404, caught.exception.status)
            self.assertEqual(1, len(fixture.requests))  # visibility is asked once, the issue never
        fixture = WebFixture()  # a refusal says nothing about the repository, so it is not told as "not there"
        fixture.responses = [Response(403, {"message": "refused"})]
        with self.assertRaises(RequestFailed) as caught:
            Reader(GitHub(fixture.connect), home="project/home").read("issue", REPO, number=1)
        self.assertEqual((403, 1), (caught.exception.status, len(fixture.requests)))
        fixture = WebFixture()
        fixture.responses = [Response(200, {"private": False}), Response(200, {"number": 1}), Response(200, {"number": 2})]
        reader = Reader(GitHub(fixture.connect), home="project/home")
        self.assertEqual(1, reader.read("issue", REPO, number=1)["items"]["number"])
        self.assertEqual(2, reader.read("issue", "Project/Home", number=2)["items"]["number"])

    def test_graphql_never_shows_an_issue_of_another_private_repository(self):
        fixture = WebFixture()
        hidden = {"number": 5, "state": "OPEN", "repository": {"nameWithOwner": "project/secret", "isPrivate": True}}
        shown = {"number": 6, "state": "OPEN", "repository": {"nameWithOwner": "project/open", "isPrivate": False}}
        unsaid = {"number": 7, "state": "OPEN", "repository": {"nameWithOwner": "project/unsaid"}}
        own = {"number": 8, "state": "OPEN", "repository": {"nameWithOwner": REPO, "isPrivate": True}}
        extra = {"merged": False, "isDraft": False, "headRefName": "secret-branch"}
        fixture.responses = [Response(200, {"data": {"repository": {
            "id": "R", "nameWithOwner": REPO, "isPrivate": True, "issueOrPullRequest": {
                "__typename": "Issue", **own, "linkedBranches": connection([]),
                "closedByPullRequestsReferences": connection([{**item, **extra} for item in (hidden, shown, unsaid, own)])}}}})]
        result = Reader(GitHub(fixture.connect)).read("issue-development", REPO, number=8)["items"]["pull_requests"]
        self.assertEqual([UNREADABLE, "project/open#6", UNREADABLE, f"{REPO}#8"],
                         [item["ref"] if item["readable"] else item for item in result])

    def test_discussion_comment_and_later_reply_page(self):
        fixture = WebFixture()
        reader = Reader(GitHub(fixture.connect))
        repository = {"id": "R_1", "nameWithOwner": REPO, "isPrivate": False}
        fixture.responses = [
            Response(200, {"data": {"repository": {**repository, "discussion": {
                "comments": connection([{"id": "TOP"}], "comment-cursor")}}}}),
            Response(200, {"data": {"repository": {**repository, "discussion": {
                "comments": connection([{"id": "PARENT"}])}}}}),
            Response(200, {"data": {"node": {"discussion": {"repository": repository},
                                           "replies": connection([{"isAnswer": False}], "reply-cursor")}}}),
            Response(200, {"data": {"node": {"discussion": {"repository": repository},
                                           "replies": connection([{"isAnswer": True, "url": URL + "/discussions/1#discussioncomment-250"}])}}}),
        ]
        self.assertEqual(reader.read("discussion-comments", REPO, number=1)["next"], "comment-cursor")
        self.assertEqual(reader.read("discussion-comments", REPO, number=1, cursor="comment-cursor")["items"][0]["id"], "PARENT")
        first = reader.read("discussion-replies", REPO, id="PARENT")
        self.assertFalse(first["items"][0]["isAnswer"])
        reply = reader.read("discussion-replies", REPO, id="PARENT", cursor=first["next"])["items"][0]
        self.assertTrue(reply["isAnswer"])
        request = fixture.requests[-1]
        self.assertEqual(request[4]["variables"], {"id": "PARENT", "after": "reply-cursor"})
        self.assertEqual(request[4]["query"], GRAPHQL["discussion-replies"][0])
        self.assertTrue(all(r[4]["query"].startswith("query") for r in fixture.requests))


class SessionCredentialTest(unittest.TestCase):
    """The transport sends each API request through `gh api`: the credential is gh's, and never seen here."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def environment(self, directory, **extra):
        base = {"PATH": f"{directory}:/usr/bin:/bin", **extra}
        return patch.dict("os.environ", base, clear=True)

    def request(self, status, body, path="/repos/" + REPO, environ=None, headers=(), **options):
        directory = gh_stub.answering_gh(self.directory, status, body, headers)
        with self.environment(directory, **(environ or {})):
            return GitHub().request(path, **options)

    def sent(self):
        return (self.directory / "arguments").read_text().split("\0")[:-1]

    def test_a_read_and_a_write_as_gh_receives_them(self):
        result, headers = self.request("200 OK", {"private": False}, headers=[("Link", '<x>; rel="next"')],
                                       parameters={"page": 2})
        self.assertEqual(({"private": False}, '<x>; rel="next"'), (result, headers["link"]))
        self.assertEqual(["api", "--hostname", "github.com", "--include", "--method", "GET", f"/repos/{REPO}?page=2",
                          "--header", "Accept: application/vnd.github+json", "--header", "X-GitHub-Api-Version: 2022-11-28"],
                         self.sent())
        self.request("201 Created", {}, data={"body": "@file \u00e9"}, expected=201)
        self.assertEqual(["--input", "-"], self.sent()[-2:])
        self.assertIn("POST", self.sent())
        self.assertEqual({"body": "@file \u00e9"}, json.loads((self.directory / "input").read_text()))

    def test_no_credential_is_asked_for_or_passed_on_the_command_line(self):
        self.request("200 OK", {}, environ={"GH_TOKEN": "fixture-token"})
        self.assertNotIn("fixture-token", " ".join(self.sent()))
        self.assertNotIn("Authorization", " ".join(self.sent()))
        for name in ("github_http.py", "github_read.py"):
            text = (ROOT / "harness/lib" / name).read_text()
            for forbidden in ("GH_TOKEN", "GITHUB_TOKEN", "auth token", "security find", "Bearer"):
                self.assertNotIn(forbidden, text, name)

    def test_settings_that_make_gh_print_the_request_are_dropped(self):
        noisy = {"GH_DEBUG": "api", "DEBUG": "1", "GH_FORCE_TTY": "1", "CLICOLOR_FORCE": "1"}
        self.request("200 OK", {}, environ=noisy)
        seen = {line.split("=", 1)[0] for line in (self.directory / "environment").read_text().splitlines()}
        self.assertEqual(set(), seen & noisy.keys())
        self.assertIn("GH_PROMPT_DISABLED", seen)

    def test_gh_reports_no_usage_to_another_host(self):
        self.request("200 OK", {}, environ={"GH_TELEMETRY": "log"})
        self.assertIn("GH_TELEMETRY=false", (self.directory / "environment").read_text().splitlines())

    def test_a_missing_login_or_gh_is_named(self):
        with self.environment(gh_stub.signed_out_gh(self.directory)):
            with self.assertRaises(Refusal) as caught:
                GitHub().request("/user")
        self.assertEqual(NO_LOGIN, str(caught.exception))
        with patch.dict("os.environ", {"PATH": str(self.directory / "empty")}, clear=True):
            with self.assertRaisesRegex(Refusal, "not on PATH. Run `./dev setup`"):
                GitHub().request("/user")

    def test_gh_without_an_answer_is_unreachable_and_its_message_is_not_repeated(self):
        gh = gh_stub.write_gh(self.directory, 'echo "proxyconnect tcp: user:secret@proxy.test:3128" >&2\nexit 1\n')
        with self.environment(gh), self.assertRaises(RequestFailed) as caught:
            GitHub().request("/user")
        self.assertIn("could not be reached", str(caught.exception))
        self.assertNotIn("proxy.test", str(caught.exception))

    def test_the_two_refusals_of_a_claude_code_cloud_session_are_named(self):
        cloud = {"CLAUDE_CODE_REMOTE": "true"}
        for path, body, environ, expected in (
                ("/graphql", {"message": "GraphQL is not available"}, cloud, NO_GRAPHQL),
                ("/repos/o/r", {"message": "Repository o/r is not enabled for this session"}, cloud, NOT_ATTACHED),
                ("/users/o", {"message": "This GitHub API path is not available: sessions are bound to their configured "
                                         "repositories."}, cloud, PATH_REFUSED),
                ("/repos/o/r/actions/variables", {"message": "Access to this GitHub Actions path is not permitted through "
                                                             "this proxy."}, cloud, PATH_REFUSED),
                ("/repos/o/r", {"message": "Resource not accessible"}, cloud, "HTTP 403"),
                ("/graphql", {"message": "Resource not accessible"}, {}, "HTTP 403")):
            with self.subTest(path=path, expected=expected), self.assertRaises(RequestFailed) as caught:
                self.request("403 Forbidden", body, path, environ)
            self.assertIn(expected, str(caught.exception))
            self.assertEqual(403, caught.exception.status)
        self.assertIn("ADR 0003", NO_GRAPHQL)

    def test_an_answer_from_another_repository_is_refused(self):
        """gh follows the redirect of a renamed repository or a transferred issue without saying so."""
        moved = {"url": "https://api.github.com/repos/other/place/issues/9"}
        for body in (moved, [moved]):
            with self.subTest(body=body), self.assertRaises(RequestFailed) as caught:
                self.request("200 OK", body, f"/repos/{REPO}/issues/1")
            self.assertEqual(301, caught.exception.status)
        same = {"url": "https://api.github.com/repos/Project/Source/issues/1"}
        self.assertEqual(same, self.request("200 OK", same, f"/repos/{REPO}/issues/1")[0])
        # a list of related issues is expected to name other repositories
        self.assertEqual([moved], self.request("200 OK", [moved], f"/repos/{REPO}/issues/1/sub_issues")[0])

    def test_a_deletion_answers_without_a_body(self):
        self.assertIsNone(self.request("204 No Content", "", method="DELETE", expected=204)[0])

    def test_the_session_login(self):
        with self.environment(gh_stub.answering_gh(self.directory, "200 OK", {"login": "folotp-agent"})):
            self.assertEqual("folotp-agent", session_login())
        with self.environment(gh_stub.answering_gh(self.directory, "200 OK", {"login": "not a login"})):
            with self.assertRaisesRegex(Refusal, "did not name the account"):
                session_login()


class TransportProxyTest(unittest.TestCase):
    """Sandboxed agents reach GitHub only through https_proxy (regression from #155)."""

    def test_direct_without_proxy_or_when_exempted(self):
        self.assertIsNone(proxy_for(API, {}))
        for exempt in ("*", "api.github.com", "github.com", ".github.com", "example.org, github.com"):
            with self.subTest(no_proxy=exempt):
                self.assertIsNone(proxy_for(API, {"https_proxy": "http://proxy.test:3128", "NO_PROXY": exempt}))
        self.assertIsNotNone(proxy_for(API, {"https_proxy": "http://proxy.test:3128", "no_proxy": "hub.com"}))

    def test_proxy_credentials_go_only_to_the_tunnel(self):
        host, port, headers = proxy_for(API, {"HTTPS_PROXY": "http://us%40er:p%3Ass@proxy.test:3128"})
        self.assertEqual((host, port), ("proxy.test", 3128))
        self.assertEqual(headers, {"Proxy-Authorization": "Basic dXNAZXI6cDpzcw=="})
        self.assertEqual(proxy_for(API, {"https_proxy": "proxy.test"}), ("proxy.test", 1080, {}))
        with patch.dict("os.environ", {"https_proxy": "http://u:p@proxy.test:3128"}, clear=True):
            stream = tls_connection(API, 15)
        self.assertEqual((stream.host, stream.port), ("proxy.test", 3128))
        self.assertEqual((stream._tunnel_host, stream._tunnel_port), (API, 443))
        self.assertEqual(stream._tunnel_headers["Proxy-Authorization"], "Basic dTpw")

    def test_unsupported_proxy_is_refused_not_bypassed(self):
        for raw in ("socks5://proxy.test:1080", "https://proxy.test:443", "http://proxy.test:notaport"):
            with self.subTest(proxy=raw), self.assertRaises(Refusal):
                proxy_for(API, {"https_proxy": raw})

    def test_unreachable_github_is_named_without_the_address(self):
        class Unreachable:
            def connect(self):
                raise OSError("proxy.test:3128 refused")

            def close(self):
                pass

        with self.assertRaises(RequestFailed) as caught:
            GitHub(lambda host, timeout: Unreachable()).request("/repos/" + REPO)
        self.assertIn("could not be reached", str(caught.exception))
        self.assertNotIn("proxy.test", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
