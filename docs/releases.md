# Releases and the `stable` pin

## Find releases by component

The [component release index](component-releases.md) links directly to published GitHub releases by tag family. A plugin's tags begin with its manifest name and `/v`. Harness tags begin with `harness-v`. To check the current published history directly, filter the paginated release list by exact prefix. This example lists Organon. Substitute the corresponding prefix for another component.

```bash
gh api --method GET 'repos/folotp/pa-agent-kit/releases?per_page=100' --paginate \
  --jq '.[] | select((.draft | not) and (.tag_name | startswith("organon/v"))) | [.tag_name, .html_url] | @tsv'
```

Agents use the repository's read-only GitHub token wrapper for this command. Marketplace announcements are dated entries in the [marketplace changelog](marketplace-changelog.md).

## Refresh the component release index

After publishing a plugin or harness release, regenerate the index in a feature worktree and review the Markdown diff. The renderer reads the marketplace manifest and groups the published releases by tag family.

```bash
(
  set -o pipefail
  index_tmp=$(mktemp)
  trap 'if [ -e "$index_tmp" ]; then rm -- "$index_tmp"; fi' EXIT
  gh api --method GET 'repos/folotp/pa-agent-kit/releases?per_page=100' --paginate --slurp |
    python3 -B tools/workshop/render_release_index.py > "$index_tmp" &&
    mv "$index_tmp" docs/component-releases.md
)
```

Agents use the repository's read-only GitHub token wrapper for the `gh api` command. Include the refreshed index in a normal PR.

## How a release happens

Use /dev-help to find the workshop release command. Run `/dev-plugin-release <plugin>` in Claude Code or invoke the same skill by name in Codex or Antigravity. Run it again after each checkpoint.

1. Start a new bump with `/dev-plugin-release <plugin> patch` (or `minor` or `major`). The command plans the manifest and README bump. After explicit approval it opens a draft PR as the bot. PA reviews, marks it ready and merges it when checks pass. Use `/dev-status` to find the PR.
2. After the merge, `/dev-plugin-release <plugin>` dry-runs the tag plan against `origin/main`, then the agent runs [the tag script](../scripts/tag-release.py), pinned to the full bump commit SHA. The client asks PA first: **this is PA's first yes**. The script checks the plan, starts the [Release write workflow](../.github/workflows/release-write.yml) on `main`, waits for it and reads the tag back. The workflow runs the same checks again and pushes the tag. The `release-tags` ruleset lets only PA and the workflow's deploy key create `*/v*`, `harness-v*` and `stable` tags.
3. The new tag starts the [release workflow](../.github/workflows/release.yml). It opens a draft, builds the plugin archive and one zip per skill from the tagged commit using [the packaging script](../scripts/plugin_zip.py), and attaches them.
4. `/dev-plugin-release <plugin>` checks for all expected uploaded assets, then the agent runs [the publish script](../scripts/publish-release.py) with the release ID and the approved commit. The client asks PA again: **this is PA's second yes**. The script checks the draft, its tag, its commit and its archives once more, has the same workflow publish by ID and reads the release back. It supplies `tag_name` with the edit so GitHub keeps the draft associated with the correct tag.
5. `/dev-plugin-release <plugin>` confirms the release is published and immutable. Refresh with `/plugin marketplace update pa-marketplace` and then `/reload-plugins` in Claude Code, or run `codex plugin marketplace upgrade` in Codex.

Those two prompts are the only ones of a release; [moving `stable`](#pin-your-own-installs-to-stable) is a separate one. Never publish from GitHub's new-release form: that skips the draft and its archives, and the release job then refuses the tag as already published ([harness ADR 0007](../harness/docs/adr/0007-github-access-identities-and-approvals.md), decision 6).

**Where the prompt reaches PA.** The client's rendered rule asks (`release_tag`, `publish_release` and `move_stable` in [the GitHub policy](../harness/github-policy.md)): in Claude Code local sessions, in Claude Code cloud sessions in default or Accept Edits mode, and in local Codex with `approvals_reviewer` set to `user`. Anywhere else the command is refused, or must not be run: follow ["When an ask cannot reach PA"](../harness/github-policy.md#when-an-ask-cannot-reach-pa).

**Which session can tag.** Only one that acts as `folotp-agent` (`gh api user --jq .login`), which a cloud session does. Until harness session GA9 (#308) gives local sessions the same credential, the skill prints the same commands behind the owner wrapper there, and PA runs them in the terminal with `/dev-run-with-owner-token`.

**Why a workflow.** A Claude Code cloud session can write neither a tag nor a release: its GitHub proxy answers 403. It can start a workflow, so every client uses that path (issue #398). The workflow does not know whether PA approved. The approval is the client's prompt on the tag and publish scripts, and the guard refuses a direct start of the workflow (`start_release_write`).

**The deploy key.** The workflow pushes tags with a deploy key, because GitHub does not accept the GitHub Actions App as a bypass actor on a personal repository, and because a tag pushed with the job's own token starts no Release run. PA sets it up once:

1. In a terminal: `ssh-keygen -t ed25519 -N '' -C release-tags -f release-tags-key`.
2. Under [Settings → Environments](https://github.com/folotp/pa-agent-kit/settings/environments), create `release-tags`. Set **Selected branches and tags** and add one **Branch** rule, `main`. Then add the environment secret `RELEASE_TAGS_DEPLOY_KEY` with the content of `release-tags-key`.
3. Under [Settings → Deploy keys](https://github.com/folotp/pa-agent-kit/settings/keys), add the content of `release-tags-key.pub` with **Allow write access**.
4. In the [`release-tags` ruleset](https://github.com/folotp/pa-agent-kit/settings/rules), add **Deploy keys** to the bypass list, in mode Always, and remove `folotp-agent`.
5. Delete both key files.

The bypass admits every deploy key of the repository with write access, so add no other one. The [settings baseline](../tools/new-repo/baseline.json) for new repositories leaves the entry out, because only this repository makes releases this way. To replace the key, repeat steps 1 to 3 and 5 and delete the old one.

The harness core has no Release run, so [its draft](../scripts/draft-release.py) goes through the same workflow. `/dev-harness-release` prints that command between the two approvals, and it raises no prompt, because a draft is not public.

**When a run fails.** The script prints the run's link. Read its log, then run the inspection again: the tag or the release on GitHub decides, not the run. If a tag stands without a draft, start the Release workflow on that tag.

Draft read-back uses the session's normal token and the releases list or release ID. The wrapper's `--read-only` token cannot see drafts. Use the release ID or list for drafts because the tag lookup endpoints, including `gh release view <tag>`, can omit them. [GitHub REST release endpoints](https://docs.github.com/en/rest/releases/releases#list-releases).

For a local preview, run `./dev x python3 scripts/release-plugins.py --base <commit> --head <branch>` to list tags, or `./dev x python3 scripts/release-plugins.py --tag <plugin>/v<version> --head <commit> --dry-run` to check a tag. The workflow's manual Preview job is available under Actions. 

The `release` job is the only one with a write token, and it refuses before its script runs (session 24b, K8, and the Codex second read, C1; reshaped in session 25):

- it starts only for a pushed tag, never for a branch or a dispatch;
- the tagged commit must be on `origin/main`: the job runs the checked-out `release-plugins.py` with a contents-write token, so a tag on an unmerged commit would run unreviewed code with it;
- the script refuses a tag that is not `<plugin>/v<version>`, whose plugin is not in the marketplace manifest, or whose version differs from the plugin's `plugin.json` at the tagged commit, and a tag whose release is already published.

Agents create releases as drafts only: the guard denies `gh release create` without `--draft`, and a `gh api` release write without `draft=true` unless it publishes an existing draft, which needs PA's yes (`docs/harness-core.md`, 'Guard'). For steps 2 and 4 use `/dev-plugin-release`.

### The `.plugin` zips

The zip carries a plugin's payload with the plugin root at the archive root; it is how skills are loaded by hand in the Gemini app. Selection: the plugin's `config/package-files.json` when it exists (an allowlist of files and directories), otherwise every tracked file; development configuration (`.claude`, `.codex`, `.agents`, `.github`, `tests`) never ships. It is built from a git revision, not the working tree, so local files cannot leak in. Entries are sorted with fixed timestamps, so two builds of one commit give the same bytes on the same Python and zlib (across other zlib versions the compressed bytes may differ while the contents stay the same).

The Gemini app accepts skills, not plugins (tested 2026-11-17: it refused a `.plugin`), so the release also gets one `<skill>.zip` per skill, with `SKILL.md` at the zip root. Build them with `--skills`.

Build locally, any plugin and revision: `./dev x python3 scripts/plugin_zip.py --ref HEAD --out dist --list organon` (no names builds all four). If the upload step fails in a release run, the draft stays without some or all of its assets: rerun the failed job (the draft is reused and its assets replaced), or build the zips with the command above at the tagged commit and `gh release upload --clobber <tag> <file>`. Design and recovery notes: [protected-main.md](protected-main.md).

## Pin your own installs to `stable`

Installs follow the default branch unless you pin them. `stable` is a moving tag that PA points at a commit PA has checked; installs that use it change only when the tag moves.

After a plugin release is published and immutable, use `/dev-plugin-release <plugin> --move-stable` in the workshop to pin the entire marketplace to that release commit. The skill shows the target commit, the current remote pin and whether the pin moves forward or back. The agent then runs [the pin script](../scripts/pin-release.py), and the client asks PA **each time**. The script checks the plan again, has the [Release write workflow](../.github/workflows/release-write.yml) move the tag, and stops if `stable` changed since the inspection. Do not re-run its workflow run: the script refuses that, because each move needs a new yes. Run the same skill again to verify the remote pin before refreshing installs.

The prompt reaches PA, and the session can write the tag, under the same conditions as [the release's own two prompts](#how-a-release-happens). The script is the only way for an agent to move `stable`: the policy's `move_stable` row asks for it, and `change_release_tag` refuses every other move and every deletion (harness ADR 0007, decision 6).

Claude Code:

```text
/plugin marketplace add folotp/pa-agent-kit@stable
/plugin install <plugin-name>@pa-marketplace
```

Codex:

```text
codex plugin marketplace add folotp/pa-agent-kit --ref stable
codex plugin add <plugin-name>@pa-marketplace
```

To move an existing install onto `stable`, remove the marketplace and add it again with the ref. To follow a moved tag later, run `/plugin marketplace update pa-marketplace` (Claude Code) or `codex plugin marketplace upgrade` (Codex). Only `organon` is listed for Codex.

## Harness core releases

After PA merges the core PR, run `/dev-harness-release harness-vX.Y` in the workshop. Supply the merged PR number if requested. The command verifies the merge on main and Marketplace validation on that SHA. The agent then creates the annotated tag with [the tag script](../scripts/tag-release.py) after PA's first yes, creates a draft with the release notes, and publishes it by ID with [the publish script](../scripts/publish-release.py) after PA's second yes. No workflow checks a harness tag, so the tag script itself refuses a commit that is not on `main`. Marketplace validation has no push trigger: if the merge commit has no run, the command prints how to start one. The default Latest choice preserves the current Latest release.

Run the command again after each action. Following an ambiguous API response it reads GitHub again and supplies the Releases page and form values if manual recovery is needed. After verifying the published tag, immutability and Latest, run `/dev-harness-sync harness-vX.Y` in network-config and then ha-config.
