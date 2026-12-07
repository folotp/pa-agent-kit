"""Fixed-host HTTP and Keychain fixtures for issue #136. No credentials or GitHub writes."""
import importlib.machinery
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_guard import antigravity, claude, run_guard

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness/lib"))
from github_credentials import upstream_token
from github_http import API, GitHub, Refusal, RequestFailed, Uncertain, connection as tls_connection, proxy_for
from github_read import GRAPHQL, Reader
from github_upstream import Receipt, backlink, preview, publish, reconcile, snapshot

REPO = "project/source"
TRACK = "workshop/tracker"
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


class PublisherTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "draft"
        self.state = self.path.parent / "state"
        self.fixture = WebFixture()
        self.api = GitHub(self.fixture.connect)
        self.keychain = Mock(return_value="fixture-upstream-only")
        self.meta = {"full_name": REPO, "private": False, "visibility": "public", "node_id": "R1",
                     "archived": False, "disabled": False, "has_issues": True, "has_discussions": True,
                     "owner": {"login": "project"}}
        self.issue = {"node_id": "I3", "locked": False, "html_url": URL + "/issues/3"}
        self.track = {"node_id": "I1", "locked": False}
        self.category = {"id": "C2", "slug": "help", "isAnswerable": True}
        self.discussion = {"id": "D3", "locked": False, "url": URL + "/discussions/3"}
        self.parent = {"id": "P10", "url": URL + "/discussions/3#discussioncomment-10",
                       "discussion": {"id": "D3"}, "replyTo": None}
        self.comment_pages = []
        self.recent = []
        self.reader = Mock()
        self.reader.read.side_effect = self.read

    def read(self, operation, repo, **args):
        data = {"repository": self.meta, "categories": [self.category], "discussion": self.discussion,
                "discussion-comment": self.parent, "issues": self.recent,
                "discussion-replies": self.recent, "issue-comments": self.comment_pages}
        return {"items": (self.track if repo == TRACK else self.issue) if operation == "issue" else data[operation],
                "next": None}

    def draft(self, action="issue", **overrides):
        common = {"action": action, "repo": REPO, "repo_id": "R1", "author": "contributor",
                  "body": "## Reproduction\nExact evidence\n", "tracking": {"repo": TRACK, "number": 1, "id": "I1"}}
        per_action = {"issue": {"title": "[Bug] Fix overflow"},
                      "issue-comment": {"number": 3, "target_id": "I3"},
                      "discussion": {"title": "[Help] Overflow", "category_id": "C2", "category_slug": "help"},
                      "discussion-comment": {"number": 3, "target_id": "D3"},
                      "discussion-reply": {"number": 3, "target_id": "D3", "parent_id": "P10", "parent_url": self.parent["url"]}}
        self.path.write_text(json.dumps({**common, **per_action[action], **overrides}), encoding="utf-8")
        value, digest = snapshot(self.path)
        return value, digest, Receipt(self.state, digest)

    def identity_response(self):
        return Response(200, {"login": "contributor"}, {"X-OAuth-Scopes": "public_repo"})

    def test_approved_actions_and_exact_form_values(self):
        cases = {"issue": (URL + "/issues/9", None),
                 "issue-comment": (URL + "/issues/3#issuecomment-44", None),
                 "discussion": (URL + "/discussions/8", "createDiscussion"),
                 "discussion-comment": (URL + "/discussions/3#discussioncomment-45", "addDiscussionComment"),
                 "discussion-reply": (URL + "/discussions/3#discussioncomment-46", "addDiscussionComment")}
        for action, (url, gql) in cases.items():
            with self.subTest(action=action):
                draft, digest, receipt = self.draft(action)
                self.keychain.reset_mock()
                if gql:
                    result = {"id": "N1", "url": url, "category": self.category,
                              "discussion": self.discussion,
                              "replyTo": self.parent if action == "discussion-reply" else None}
                    response = Response(200, {"data": {gql: {"discussion" if action == "discussion" else "comment": result}}})
                else:
                    response = Response(201, {"id": 33, "html_url": url})
                self.fixture.responses += [self.identity_response(), response]
                self.assertEqual(publish(self.reader, self.api, draft, digest, receipt, self.keychain), url)
                self.keychain.assert_called_once_with("contributor")
                request = self.fixture.requests[-1]
                self.assertEqual((request[0], request[2]), (API, "POST"))
                sent = request[4]["variables"]["input"] if gql else request[4]
                self.assertEqual(sent["body"], draft["body"])
                self.assertEqual(sent.get("title"), draft.get("title"))
                self.assertEqual(sent.get("replyToId"), draft.get("parent_id"))
                self.assertEqual(sent.get("categoryId"), draft.get("category_id"))

    def test_typed_native_form_and_category_restriction_precede_value_read(self):
        draft, digest, receipt = self.draft(native_form={"template": "bug.yml", "reason": "Applies the enabled Bug issue type."})
        self.assertEqual(preview(self.reader, draft, digest)["native_url"], URL + "/issues/new?template=bug.yml")
        with self.assertRaisesRegex(Refusal, "native form"):
            publish(self.reader, self.api, draft, digest, receipt, self.keychain)
        self.category["isAnswerable"] = False
        draft, digest, receipt = self.draft("discussion")
        with self.assertRaisesRegex(Refusal, "native form"):
            publish(self.reader, self.api, draft, digest, receipt, self.keychain)
        self.keychain.assert_not_called()

    def test_changed_draft_and_privacy_are_refused(self):
        _, digest, _ = self.draft()
        self.draft(body="changed")
        with self.assertRaisesRegex(Refusal, "digest differs"):
            snapshot(self.path, digest)
        for text, reason in [("/Users/someone/file", "home path"), ("build.internal", "internal host"),
                             ("someone@example.org", "email address"), ("192.168.10.2", "private address")]:
            with self.subTest(reason=reason), self.assertRaisesRegex(Refusal, f"{reason} on line 2"):
                self.draft(body="output\n" + text)
        self.keychain.assert_not_called()

    def test_wrong_destination_or_target_fails_before_keychain(self):
        for key, value in (("private", True), ("node_id", "OTHER"), ("full_name", "move/source"), ("has_issues", False)):
            prior = self.meta[key]
            self.meta[key] = value
            with self.subTest(key=key), self.assertRaises(Refusal):
                publish(self.reader, self.api, *self.draft(), self.keychain)
            self.meta[key] = prior
        with self.assertRaisesRegex(Refusal, "third-party"):
            self.draft(repo="workshop/other")
        self.issue["locked"] = True
        with self.assertRaisesRegex(Refusal, "locked"):
            publish(self.reader, self.api, *self.draft("issue-comment"), self.keychain)
        self.issue.update(locked=False, pull_request={"url": "fixture"})
        with self.assertRaisesRegex(Refusal, "pull request"):
            publish(self.reader, self.api, *self.draft("issue-comment"), self.keychain)
        self.parent["discussion"]["id"] = "OTHER"
        with self.assertRaisesRegex(Refusal, "parent"):
            publish(self.reader, self.api, *self.draft("discussion-reply"), self.keychain)
        self.keychain.assert_not_called()

    def test_keychain_denial_never_releases_value_or_sends(self):
        with patch("github_credentials.sys.platform", "darwin"), patch("github_credentials.subprocess.run") as keychain:
            keychain.side_effect = subprocess.CalledProcessError(1, "security", output=b"ignore")
            with self.assertRaisesRegex(Refusal, "denied"):
                publish(self.reader, self.api, *self.draft(), upstream_token)
            keychain.assert_called_once()
        self.assertEqual(self.fixture.requests, [])

    def test_unwritable_state_refuses_before_keychain_and_backlink_posts_nothing(self):
        """A read-only state directory (the Claude Code sandbox, #208) says nothing was sent."""
        self.state.mkdir(mode=0o700)
        self.state.chmod(0o500)
        self.addCleanup(self.state.chmod, 0o700)
        draft, digest, receipt = self.draft()
        with self.assertRaisesRegex(Refusal, "not writable; nothing was sent"):
            publish(self.reader, self.api, draft, digest, receipt, self.keychain)
        self.keychain.assert_not_called()
        self.assertEqual((self.fixture.requests, list(self.state.iterdir())), ([], []))
        self.state.chmod(0o700)
        self.fixture.responses += [self.identity_response(), Response(201, {"id": 33, "html_url": URL + "/issues/9"})]
        publish(self.reader, self.api, draft, digest, receipt, self.keychain)
        receipt.directory.chmod(0o500)
        self.addCleanup(receipt.directory.chmod, 0o700)
        sent = len(self.fixture.requests)
        with self.assertRaisesRegex(Refusal, "not writable; nothing was sent"):
            backlink(self.reader, self.api, draft, receipt, "fixture-local-bot", TRACK)
        self.assertEqual(len(self.fixture.requests), sent)

    def test_response_loss_graphql_error_and_backlink_recover_without_second_public_post(self):
        for action, fault in (("issue", ConnectionResetError()), ("discussion-reply", Response(200, {"errors": [{"message": "fixture"}]}))):
            with self.subTest(action=action):
                draft, digest, receipt = self.draft(action)
                self.fixture.responses += [self.identity_response(), fault]
                with self.assertRaises(Uncertain):
                    publish(self.reader, self.api, draft, digest, receipt, self.keychain)
                self.assertEqual(receipt.read("published"), None)
                seen = receipt.read("attempt")["sent_after"]
                if action == "issue":
                    url = URL + "/issues/9"
                    self.recent = [{"created_at": seen, "html_url": url, "user": {"login": draft["author"]},
                                    "title": draft["title"], "body": draft["body"]}]
                else:
                    url = URL + "/discussions/3#discussioncomment-55"
                    self.recent = [{"createdAt": seen, "url": url, "author": {"login": draft["author"]},
                                    "replyTo": self.parent, "body": draft["body"]}]
                self.assertEqual(reconcile(self.reader, draft, receipt), url)
                with self.assertRaisesRegex(Refusal, "reservation"):
                    publish(self.reader, self.api, draft, digest, receipt, self.keychain)
                self.fixture.responses.append(Response(503, {}))
                with self.assertRaises(Uncertain):
                    backlink(self.reader, self.api, draft, receipt, "fixture-local-bot", TRACK)
                self.comment_pages = [{"body": f"Different item: {url}9"}]
                with self.assertRaises(Uncertain):
                    backlink(self.reader, self.api, draft, receipt, "fixture-local-bot", TRACK)
                # Local acceptance with an unusable response: the next local attempt finds the URL.
                self.comment_pages = [{"body": f"Filed upstream: {url}"}]
                self.assertEqual(backlink(self.reader, self.api, draft, receipt, "fixture-local-bot", TRACK), url)
                self.comment_pages = []
        posts = [r for r in self.fixture.requests if r[2] == "POST"]
        self.assertEqual([r[3] for r in posts], [f"/repos/{REPO}/issues", f"/repos/{TRACK}/issues/1/comments",
                                                "/graphql", f"/repos/{TRACK}/issues/1/comments"])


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


class UpstreamGuardTest(unittest.TestCase):
    def test_guard_prefilter_and_attended_command(self):
        publish_cmd = "harness/gh-token.sh upstream-publish /tmp/draft " + "a" * 64
        self.assertEqual(run_guard("codex", claude(publish_cmd)).returncode, 0)
        for command in (publish_cmd + " -- extra", publish_cmd + " && true",
                        "harness/github-upstream publish /tmp/draft " + "a" * 64,
                        "harness/gh-token.sh upstream-identity arbitrary command",
                        "/usr/bin/security find-generic-password -w -s github-owner-token",
                        "security find-generic-password -g -s github-upstream-token"):
            with self.subTest(command=command):
                self.assertEqual(run_guard("codex", claude(command)).returncode, 2)
        self.assertEqual(run_guard("codex", claude(publish_cmd, "dontAsk")).returncode, 2)
        self.assertEqual(run_guard("claude", claude(publish_cmd), {"CLAUDE_CODE_REMOTE": "true"}).returncode, 2)
        self.assertIn("deny", run_guard("antigravity", antigravity(publish_cmd)).stdout)
