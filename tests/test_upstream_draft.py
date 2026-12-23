"""The upstream draft check, PA's link and the read-back (ADR 0007, decision 5). No network, no credential."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from test_guard import antigravity, claude, run_guard

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness/lib"))
from github_http import Refusal, RequestFailed
from upstream_draft import MAX_LINK, PA, find, preview, snapshot

REPO = "project/source"
TRACK = "folotp/tracker"
URL = f"https://github.com/{REPO}"
ORG = "https://github.com/orgs/project/discussions/3"
PARENT = URL + "/discussions/3#discussioncomment-10"
PER_ACTION = {
    "issue": {"title": "[Bug] Fix overflow"},
    "issue-comment": {"number": 3},
    "discussion": {"title": "[Help] Overflow", "category": "help"},
    "discussion-comment": {"number": 3},
    "discussion-reply": {"number": 3, "parent_url": PARENT},
}


class UpstreamDraftTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "draft"
        self.meta = {"full_name": REPO, "private": False, "visibility": "public", "archived": False,
                     "disabled": False, "has_issues": True, "has_discussions": True}
        self.target = {"locked": False}
        self.track = {"locked": False}
        self.parent = {"id": "P10", "url": PARENT, "replyTo": None}
        self.posts = []
        self.comments = []
        self.refusal = None
        self.reader = Mock()
        self.reader.read.side_effect = self.read

    def read(self, operation, repo, **args):
        if repo == TRACK:
            return {"items": self.track if operation == "issue" else self.comments, "next": None}
        if self.refusal:
            raise self.refusal
        if operation in ("issue", "discussion"):
            item = next((post for post in self.posts if (post.get("html_url") or post["url"]).endswith(f"/{args['number']}")),
                        self.target)
            return {"items": item, "next": None}
        parents = [self.parent] if operation == "discussion-comments" else []
        return {"items": {"repository": self.meta, "categories": [{"slug": "help"}]}.get(operation, parents + self.posts), "next": None}

    def draft(self, action="issue", **overrides):
        self.path.write_text(json.dumps({
            "action": action, "repo": REPO, "body": "## Reproduction\nExact evidence\n",
            "tracking": {"repo": TRACK, "number": 1}, **PER_ACTION[action], **overrides}), encoding="utf-8")
        return snapshot(self.path)

    def post(self, draft, url, **overrides):
        """A post as REST (`user`, `html_url`) or GraphQL (`author`, `url`) returns it, from a CRLF web form."""
        graphql = draft["action"].startswith("discussion")
        return {"author" if graphql else "user": {"login": PA}, "url" if graphql else "html_url": url,
                "title": draft.get("title"), "body": draft["body"].replace("\n", "\r\n").strip(), **overrides}

    def test_each_action_gets_its_page_and_the_text_left_to_paste(self):
        cases = {"issue-comment": (URL + "/issues/3", ["body"]),
                 "discussion": (URL + "/discussions/new?category=help", ["title", "body"]),
                 "discussion-comment": (URL + "/discussions/3", ["body"]),
                 "discussion-reply": (PARENT, ["body"])}
        for action, (link, paste) in cases.items():
            with self.subTest(action=action):
                draft, digest = self.draft(action)
                result = preview(self.reader, draft, digest)
                self.assertEqual((result["post_url"], result["link_fills"], result["paste"]), (link, [], paste))
                self.assertEqual((result["sha256"], result["verified"], result["draft"]), (digest, True, draft))

    def test_a_new_issue_link_carries_the_exact_title_and_body(self):
        body = "Line & <tag> #1 100% + é\n\n```sh\necho 'a=b'\n```\n"
        draft, digest = self.draft(body=body)
        result = preview(self.reader, draft, digest)
        link = urlsplit(result["post_url"])
        self.assertEqual((link.netloc, link.path), ("github.com", f"/{REPO}/issues/new"))
        self.assertEqual(parse_qs(link.query), {"title": [draft["title"]], "body": [body]})
        self.assertNotIn("+", link.query)
        self.assertEqual((result["link_fills"], result["paste"]), (["title", "body"], []))

    def test_a_body_too_long_for_a_link_is_left_to_paste(self):
        for size, fits in ((3000, True), (MAX_LINK, False)):
            draft, digest = self.draft(body="x" * size)
            result = preview(self.reader, draft, digest)
            self.assertEqual(result["paste"], [] if fits else ["body"])
            self.assertLessEqual(len(result["post_url"]), MAX_LINK)

    def test_issue_templates_and_forms(self):
        cases = ((({"template": "bug.md"}), {"body"}, []),
                 (({"template": "bug.yml", "fields": {"version": "1.2"}}), {"version"}, []),
                 (({"template": "bug.yml"}), set(), ["body"]))
        for form, filled, paste in cases:
            with self.subTest(form=form):
                draft, digest = self.draft(form=form)
                result = preview(self.reader, draft, digest)
                self.assertEqual(parse_qs(urlsplit(result["post_url"]).query).keys(), {"template", "title"} | filled)
                self.assertEqual(result["paste"], paste)
        for form in ({"template": "../bug.yml"}, {"template": "bug.md", "fields": {"version": "1"}},
                     {"template": "bug.yml", "fields": {"assignees": "x"}},
                     {"template": "bug.yml", "fields": {"path": "/Users/someone/file"}}):
            with self.subTest(form=form), self.assertRaises(Refusal):
                self.draft(form=form)
        with self.assertRaisesRegex(Refusal, "Unexpected"):
            self.draft("discussion", form={"template": "bug.yml"})

    def test_changed_draft_and_privacy_are_refused(self):
        _, digest = self.draft()
        self.draft(body="changed")
        with self.assertRaisesRegex(Refusal, "digest differs"):
            snapshot(self.path, digest)
        for text, reason in [("/Users/someone/file", "home path"), ("build.internal", "internal host"),
                             ("someone@example.org", "email address"), ("192.168.10.2", "private address")]:
            with self.subTest(reason=reason), self.assertRaisesRegex(Refusal, f"{reason} on line 2"):
                self.draft(body="output\n" + text)

    def test_only_a_rehearsal_targets_a_repository_of_pa(self):
        with self.assertRaisesRegex(Refusal, "third-party"):
            self.draft(repo="Folotp/other")
        with self.assertRaisesRegex(Refusal, "PA's repositories"):
            self.draft(tracking={"repo": "elsewhere/tracker", "number": 1})
        with self.assertRaisesRegex(Refusal, "third-party"):
            self.draft(rehearsal=True)
        self.meta.update(full_name="folotp/other", private=True, visibility="private")
        draft, digest = self.draft(repo="folotp/other", rehearsal=True)
        self.assertTrue(preview(self.reader, draft, digest)["verified"])

    def test_a_destination_that_cannot_take_the_post_is_refused(self):
        for key, value in (("private", True), ("full_name", "move/source"), ("archived", True), ("has_issues", False)):
            with self.subTest(key=key), self.assertRaises(Refusal):
                prior, self.meta[key] = self.meta[key], value
                try:
                    preview(self.reader, *self.draft())
                finally:
                    self.meta[key] = prior
        self.target = {"locked": True}
        with self.assertRaisesRegex(Refusal, "locked"):
            preview(self.reader, *self.draft("issue-comment"))
        self.target = {"locked": False, "pull_request": {"url": "x"}}
        with self.assertRaisesRegex(Refusal, "pull request"):
            preview(self.reader, *self.draft("issue-comment"))
        self.target = {"locked": False}
        with self.assertRaisesRegex(Refusal, "slug"):
            preview(self.reader, *self.draft("discussion", category="ideas"))
        self.parent["replyTo"] = {"id": "P1"}
        with self.assertRaisesRegex(Refusal, "top-level"):
            preview(self.reader, *self.draft("discussion-reply"))
        self.track["locked"] = True
        with self.assertRaisesRegex(Refusal, "tracking item"):
            preview(self.reader, *self.draft())

    def test_the_read_back_finds_the_post_and_its_backlink_state(self):
        cases = {"issue": URL + "/issues/9", "issue-comment": URL + "/issues/3#issuecomment-44",
                 "discussion": URL + "/discussions/8", "discussion-comment": URL + "/discussions/3#discussioncomment-45",
                 "discussion-reply": URL + "/discussions/3#discussioncomment-46"}
        for action, url in cases.items():
            with self.subTest(action=action):
                draft, digest = self.draft(action)
                self.posts = [self.post(draft, url), self.post(draft, url + "7", **{
                    "author" if action.startswith("discussion") else "user": {"login": "someone"}})]
                self.comments = [{"body": f"Other: {url}9"}]
                found = find(self.reader, draft)
                self.assertEqual(found, {"url": url, "matches_draft": True, "read_back": True,
                                         "backlink": f"Filed upstream: {url}", "backlink_posted": False})
                self.comments.append({"body": found["backlink"]})
                self.assertTrue(find(self.reader, draft)["backlink_posted"])
                self.assertEqual(preview(self.reader, draft, digest)["already_posted"], [url])

    def test_an_edited_post_is_found_by_title_or_permalink_and_said_to_differ(self):
        draft, _ = self.draft()
        self.posts = [self.post(draft, URL + "/issues/9", body="PA's own words")]
        self.assertFalse(find(self.reader, draft)["matches_draft"])
        self.posts[0]["title"] = "Another title"
        with self.assertRaisesRegex(Refusal, "No post by folotp"):
            find(self.reader, draft)
        found = find(self.reader, draft, URL + "/issues/9")
        self.assertEqual((found["matches_draft"], found["read_back"]), (False, True))

    def test_an_ambiguous_or_foreign_permalink_is_refused(self):
        draft, _ = self.draft()
        self.posts = [self.post(draft, URL + "/issues/9"), self.post(draft, URL + "/issues/10")]
        with self.assertRaisesRegex(Refusal, "More than one"):
            find(self.reader, draft)
        self.assertEqual(find(self.reader, draft, URL + "/issues/10")["url"], URL + "/issues/10")
        for url in ("https://github.com/other/source/issues/9", URL + "/pull/9", URL + "/issues/9?x=1"):
            with self.subTest(url=url), self.assertRaisesRegex(Refusal, "permalink"):
                find(self.reader, draft, url)
        self.posts[0]["user"]["login"] = "someone"
        with self.assertRaisesRegex(Refusal, "No post"):
            find(self.reader, draft, URL + "/issues/9")

    def test_an_organization_discussion_belongs_to_its_owner_only(self):
        """#220: GitHub gives /orgs/OWNER/discussions/N for a discussion that a repository of OWNER holds."""
        draft, _ = self.draft("discussion-comment")
        url = ORG + "#discussioncomment-45"
        self.posts = [self.post(draft, url)]
        self.assertEqual(find(self.reader, draft)["url"], url)
        with self.assertRaisesRegex(Refusal, "permalink"):
            find(self.reader, draft, url.replace("orgs/project", "orgs/other"))
        self.assertEqual(find(self.reader, draft, URL + "/discussions/3#discussioncomment-45")["url"], url)
        for parent, given in ((ORG, URL + "/discussions/3"), (URL + "/discussions/3", ORG)):
            self.parent["url"] = parent + "#discussioncomment-10"
            reply, digest = self.draft("discussion-reply", parent_url=given + "#discussioncomment-10")
            self.assertTrue(preview(self.reader, reply, digest)["verified"])

    def test_an_unreachable_destination_is_reported_and_leaves_the_post_to_pa(self):
        """A Claude Code cloud session answers 403 for a repository that is not attached to it (G1)."""
        self.refusal = RequestFailed(403)
        draft, digest = self.draft()
        result = preview(self.reader, draft, digest)
        self.assertFalse(result["verified"])
        self.assertIn("/issues/new?", result["post_url"])
        with self.assertRaisesRegex(Refusal, "Ask PA for the permalink"):
            find(self.reader, draft)
        url = URL + "/issues/9"
        self.assertEqual(find(self.reader, draft, url),
                         {"url": url, "read_back": False, "backlink": f"Filed upstream: {url}", "backlink_posted": False})
        for refusal in (RequestFailed(404), RequestFailed(403, {"x-ratelimit-remaining": "0"}),
                        RequestFailed(403, {"x-ratelimit-remaining": "4000", "retry-after": "60"}), RequestFailed(500)):
            self.refusal = refusal
            with self.subTest(refusal=str(refusal)), self.assertRaises(RequestFailed):
                preview(self.reader, draft, digest)

    def test_the_command_needs_a_token_and_offers_no_write(self):
        self.draft()
        env = {key: value for key, value in os.environ.items() if key not in ("GH_TOKEN", "GITHUB_TOKEN")}

        def run(*args):
            return subprocess.run([sys.executable, "-IB", str(ROOT / "harness/upstream-draft"), *args],
                                  capture_output=True, text=True, env=env)

        result = run("preview", str(self.path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("gh-token.sh <bot> --read-only", result.stderr)
        self.assertEqual(run("publish", str(self.path), "a" * 64).returncode, 2)


class RetiredTokenTest(unittest.TestCase):
    def test_every_github_token_in_the_keychain_stays_refused_in_every_client(self):
        """PA's retired posting token can stay in the Keychain after its code is gone."""
        for item in ("github-owner-token", "github-" + "upstream" + "-token"):
            for command in (f"security find-generic-password -g -s {item}",
                            f"/usr/bin/security find-generic-password -w -s {item}"):
                with self.subTest(command=command):
                    self.assertEqual(run_guard("codex", claude(command)).returncode, 2)
                    self.assertEqual(run_guard("claude", claude(command)).returncode, 2)
                    self.assertIn("deny", run_guard("antigravity", antigravity(command)).stdout)

    def test_the_wrapper_has_no_posting_mode(self):
        for mode in ("publish", "identity"):
            result = subprocess.run(["bash", str(ROOT / "harness/gh-token.sh"), "upstream-" + mode, "x"],
                                    capture_output=True, text=True, cwd=ROOT)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
