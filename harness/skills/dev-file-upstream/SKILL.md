---
name: dev-file-upstream
description: Research an upstream GitHub issue from a local tracker, follow the destination's intake, and prepare one public contribution that PA posts from a link, then record it on the tracker.
---

# File upstream

Only PA posts in a repository PA does not own. You research, prepare the exact text and a link, and hand both to PA. PA posts. You then read the post back and record it on the local tracker. The guard refuses any other route.

Start from a local tracking issue. `<core>` is `harness` in the workshop and `.harness` in a consumer. Use `./<core>/github-read <bot> JSON` for research. Its failures are read failures.

In a Claude Code cloud session, every GitHub read reaches only the repositories attached to the session, and discussions cannot be read. Read GitHub with `gh api` (REST) instead of `github-read`, and attach the upstream repository if the session offers a way to. When the destination stays out of reach, say which of the checks below you could not make, and continue: PA sees the destination's own page before posting.

## Find the destination and prior work

1. Read the local tracker and all its comments. Inspect the proposed upstream repository and its default branch. Follow maintainer instructions and contact links.
2. Search open and closed issues, PRs and discussions, including PA's earlier posts (`author:LOGIN`). Use `search-issues` with `is:issue` or `is:pr`, and `search-discussions`. Follow each returned `next` as `page` or `cursor`. Read the relevant issue or discussion and paginate comments and replies. A discussion's `answer` can point directly to the accepted answer, including a reply. Show useful matches and their links. If a match resolves the request, end with its link. Suggest a comment or a specific reply only if new evidence belongs there. Local workshop #133 and #134 are practice cases for duplicate research.
3. Inspect the effective issue chooser. List the upstream .github/ISSUE_TEMPLATE directory and read its configuration and candidate Markdown or YAML files with `file` (decode the base64 content as UTF-8). Valid local templates or configuration suppress the default directory. Inspect applicable single Markdown templates and contributing guidance in `.github`, the root, then `docs`. Check the owner's public `OWNER/.github` defaults when the repository has no applicable local files. Follow `contact_links` and `blank_issues_enabled`, including redirects to Discussions.
4. For Discussions, read all category pages, then choose the category from its description and slug. Look for the upstream .github/DISCUSSION_TEMPLATE/SLUG.yml file, including applicable inherited defaults. A Q&A category allows accepted answers. An announcement may allow comments while restricting creation. A reply must target a top-level comment.
5. Fill from evidence, including the template's title prefix, required fields, Markdown headings, dropdown choices, and checkbox answers. Ask only for missing facts or attestations. Redact diagnostics. Save the relevant matches, intake choice and any limitation for the review message.

## Prepare the post

Write the draft as a private temporary JSON file, with the schema in the core's `gh-token.md` ('Upstream posts'). Run, from the tracking repository:

```sh
<core>/gh-token.sh <bot> --read-only -- <core>/upstream-draft preview DRAFT
```

In a Claude Code cloud session, run `<core>/upstream-draft preview DRAFT` alone.

When the preview refuses the draft or its destination, fix the cause it names and preview again. If it shows `already_posted`, stop and show PA that link.

## Hand it to PA

Give PA, in this order:

1. the `post_url` as a link;
2. what is left to do there: nothing but submitting when `paste` is empty, otherwise each field named in `paste`, with its exact text in a code block to copy;
3. the destination, action and exact title and body, the relevant matches and limitations, and the SHA-256;
4. the tracking issue that will get the backlink.

When `verified` is false, say that the destination was not checked. For a YAML form, list the answers of the fields that the link does not fill, and any dropdown or checkbox to choose. PA's submission is the approval: ask for nothing else. Do not wait in a loop: continue when PA says it is posted. If PA asks for a change, edit the draft and preview it again.

When you cannot reach PA in the session, follow the core's [approval queue instruction](../../github-policy.md#when-an-ask-cannot-reach-pa) with the same content.

## Read it back and record it

```sh
<core>/gh-token.sh <bot> --read-only -- <core>/upstream-draft find DRAFT SHA256 [PERMALINK]
```

- It finds the post by its author, title and text. When it finds none or several, ask PA for the permalink and pass it.
- `matches_draft` false means that PA changed the text or a form composed it: read the post and tell PA what differs. Confirm an issue type or label on the post before describing it as applied.
- `read_back` false means that only PA's link names the post: say so.

If `backlink_posted` is false, post the `backlink` text once on the tracking issue, with the REST comment endpoint (`gh api -X POST repos/OWNER/NAME/issues/NUMBER/comments -f body=…`; locally through `<core>/gh-token.sh <bot> --`). If that call fails or its answer is lost, run `find` again before retrying. Report the upstream permalink and the backlink's link.
