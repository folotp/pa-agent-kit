# Organon releases

Run `/dev-plugin-release organon` from the workshop. For a new version, supply `patch`, `minor` or `major`. The workshop command guides the bump PR, tag, draft assets and publication. The canonical version lives in `plugin.json`; preserve the Claude manifest symlink. See the [workshop release guide](https://github.com/folotp/pa-agent-kit/blob/main/docs/releases.md).

## Packaging and verification

The workshop release workflow builds the archive from the tagged revision using Organon’s `config/package-files.json`. Its inventory includes portable skills, Claude agents and command, documentation, the upstream-check script, protected-reference inventory, metadata, assets, README, license and provenance pin. Development instructions, hooks, tests, environments and development scripts stay outside the archive.

The validation workflow bundled with the standalone Organon source checks out a pinned revision of the external `folotp/pa-toolkit` repository. Its release driver reads Organon’s `config/release.json` to select `scripts/dev release-check` and `scripts/dev package`. The Organon wrapper accepts an explicitly supplied external packager, stages the approved inventory and verifies the resulting archive. Changes to the external driver or packager take effect there when its pin is updated.

The upstream HEAD comparison is advisory. Validate the adapted references and inventory independently. Claude plugin validation is an optional client compatibility check.

## Release notes

Read `git log --first-parent <previous-tag>..HEAD`, including subjects and bodies. Include both merge commits and single-parent PR commits; never use `--merges` as the sole source. Use explicit PR numbers/branch names only when present in Git history. Group changes by documented prefixes; preserve uncategorized changes under Other. Mark unverifiable compatibility claims for review. Return a draft; publishing belongs to the authorized release workflow.
