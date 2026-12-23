"""Check operator handoffs and find the manual steps shown by the command index."""

import argparse
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote

PA_STEP = re.compile(
    r"\bgh-token\.sh owner --|\b(?:tag|pin)-release\.py\b|--draft=false\b|\bdraft=false\b"
    r"|\bgit branch -D\b|\bgit pull\b|\bcodex exec\b|\bgh workflow run\b"
)
DEV_COMMAND = re.compile(r"(?<![\w:/])(?:/|\$)dev-[a-z0-9]+(?:-[a-z0-9]+)*\b")
LIST_ITEM = re.compile(r"^\s*(?:[-*+] |\d+\. )")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
MANUAL_STEP = re.compile(r"^\s*(?:[-*+] |\d+\. )?([Nn]o command, because \S.*?)\s*$")
ROOT_DOCS = ("AGENTS.md", "CLAUDE.md")


def paragraphs(content):
    """Keep a fenced example with its introduction and track which lines are code."""
    paragraph = []
    fence = ""
    for number, line in enumerate(content.splitlines(), 1):
        marker = FENCE.match(line)
        if fence:
            paragraph.append((number, line, True))
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = ""
        elif marker:
            fence = marker[1]
            paragraph.append((number, line, True))
        elif not line.strip():
            if paragraph and paragraph[-1][1]:
                paragraph.append((number, "", False))
        elif paragraph and (
            not paragraph[-1][1] or LIST_ITEM.match(line)
            or (line.startswith("|") and paragraph[-1][1].startswith("|"))
        ):
            standalone_example = paragraph[0][2]
            if not (standalone_example and line[0].isalpha()):
                yield paragraph
                paragraph = []
            paragraph.append((number, line, False))
        else:
            paragraph.append((number, line, False))
    if paragraph:
        yield paragraph


def manual_steps(paragraph):
    for number, line, code in paragraph:
        if not code and (match := MANUAL_STEP.match(line)):
            yield number, match[1]


def docs_issues(path, owner_doc):
    content = path.read_text(encoding="utf-8")
    # The shipped guide names the owner-token skill once for all its wrapper recipes.
    owner_guide = path == owner_doc and "/dev-run-with-owner-token" in content
    for paragraph in paragraphs(content):
        text = "\n".join(line for _, line, _ in paragraph)
        if DEV_COMMAND.search(text) or next(manual_steps(paragraph), None):
            continue
        for number, line, _ in paragraph:
            match = PA_STEP.search(line)
            if match and not (owner_guide and match[0].startswith("gh-token.sh owner")):
                yield number, f"operator step '{match[0]}' needs its /dev- command or a manual reason"


def source_files(root, patterns):
    """Use Git's inventory to exclude ignored files and skip symlinked sources."""
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *patterns], cwd=root
    )
    paths = {root / os.fsdecode(name) for name in names.split(b"\0") if name}
    return sorted(path for path in paths if path.suffix == ".md" and path.is_file() and path.resolve() == path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "manual"))
    parser.add_argument("root", type=Path)
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--include", default="", help="additional repository paths for the default check")
    args = parser.parse_args()
    root = args.root.resolve()
    owner_doc = Path(__file__).resolve().parents[1] / "gh-token.md"

    paths = args.paths or [Path(path) for path in args.include.split()]
    patterns = []
    for arg in paths:
        path = (root / arg).resolve()
        if not path.is_relative_to(root) or not path.exists() or (
            not path.is_dir() and path.suffix != ".md"
        ):
            parser.error(f"expected a Markdown file or directory in the repository: {arg}")
        patterns.append(f":(literal){path.relative_to(root)}")
    if args.mode == "manual":
        patterns.extend((*ROOT_DOCS, "README.md", ":(glob)docs/**/*.md", ":(glob)*/README.md"))
        for path in source_files(root, patterns):
            for paragraph in paragraphs(path.read_text(encoding="utf-8")):
                for line, reason in manual_steps(paragraph):
                    label = f"{path.relative_to(root)}:{line}"
                    print(f"  [{label}](<{quote(str(path), safe='/')}:{line}>) — {reason}")
        return 0

    if not args.paths:
        patterns.extend(ROOT_DOCS)
        if owner_doc.is_relative_to(root) and owner_doc.is_file():
            patterns.append(f":(literal){owner_doc.relative_to(root)}")
    sources = source_files(root, patterns)

    failed = False
    for path in sources:
        for line, message in docs_issues(path, owner_doc):
            print(f"{path.relative_to(root)}:{line}: {message}")
            failed = True
    if not failed:
        print(f"check-docs: OK ({len(sources)} files)")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
