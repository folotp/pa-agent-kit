"""The fixed-host GitHub transport and the reader command on canned responses. No credentials, no network."""
import importlib.machinery
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness/lib"))
from github_http import API, GitHub, Refusal, RequestFailed, connection as tls_connection, proxy_for
from github_read import GRAPHQL, Reader

REPO = "project/source"
URL = f"https://github.com/{REPO}"
LOADER = importlib.machinery.SourceFileLoader("harness_mcp", str(ROOT / "harness/github-read"))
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
        reader_keychain = Mock(side_effect=AssertionError("public REST must not use Keychain"))
        reader = Reader(GitHub(fixture.connect), reader_keychain)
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
        reader_keychain.assert_not_called()

    def test_private_fallback_rate_limit_and_query_variables(self):
        fixture = WebFixture()
        reader_keychain = Mock(return_value="fixture-reader-only")
        reader = Reader(GitHub(fixture.connect), reader_keychain)
        fixture.responses = [Response(404, {}), Response(200, {"private": True}),
                             Response(403, {}, {"X-RateLimit-Remaining": "0"})]
        self.assertTrue(reader.read("repository", REPO)["items"]["private"])
        self.assertEqual(fixture.requests[1][5]["Authorization"], "Bearer fixture-reader-only")
        with self.assertRaisesRegex(Refusal, "rate limited"):
            reader.read("issues", REPO)
        reader_keychain.assert_called_once_with("project")
        for args in ({"operation": "mutation"}, {"operation": "file", "path": "../../../etc"},
                     {"operation": "repository", "command": "echo unexpected"},
                     {"operation": "search-issues", "text": "repo:other/repo"}):
            with patch.object(CLI, "LocalReader", return_value=reader):
                with self.assertRaises(Refusal):
                    CLI.main(["codex", json.dumps({"repo": REPO, **args})])
        self.assertEqual(len(fixture.requests), 3)

    def test_discussion_comment_and_later_reply_page(self):
        fixture = WebFixture()
        reader = Reader(GitHub(fixture.connect), lambda owner: "fixture-reader-only")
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
