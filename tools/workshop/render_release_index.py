#!/usr/bin/env python3
"""Render the component index from paginated GitHub Releases API JSON."""

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def render(pages, plugin_names):
    """Group published releases by exact tag prefix, newest first."""
    families = {"Harness core": "harness-v"}
    families.update({name: f"{name}/v" for name in sorted(plugin_names)})
    published = sorted(
        (release for page in pages for release in page
         if not release["draft"] and release["published_at"]),
        key=lambda release: (release["published_at"], release["tag_name"]),
        reverse=True,
    )
    lines = [
        "# Component releases",
        "",
        "[Refresh this index](releases.md#refresh-the-component-release-index) after publishing.",
    ]
    for name, prefix in families.items():
        lines.extend(("", f"## {name}", ""))
        matches = [release for release in published if release["tag_name"].startswith(prefix)]
        if not matches:
            lines.append("No published releases yet.")
            continue
        lines.extend(("| Release | Published (UTC) |", "| --- | --- |"))
        for release in matches:
            tag = release["tag_name"]
            url = release["html_url"]
            date = release["published_at"][:10]
            lines.append(f"| [`{tag}`]({url}) | {date} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    manifest = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    names = [plugin["name"] for plugin in manifest["plugins"]]
    print(render(json.load(sys.stdin), names), end="")
