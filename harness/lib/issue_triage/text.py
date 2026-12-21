"""Text normalization, the revision hash and the contract sections of an issue (ADR D3, D7, D16).

Pure functions over issue text: no network, no writes. They decide what counts as a change of an issue,
so they are deliberately small and exact:

- `revision` is the SHA-256 of the normalized title and body (D3): whitespace, checkbox states and HTML
  comments do not change it;
- `untick` makes a checkbox tick invisible to the `input_hash` (D16 §3), outside fenced code;
- `sections` reads the creation contract's and the forms' headings (D7, D12) as evidence.
"""

import hashlib
import json
import re
from datetime import datetime

# An HTML comment hides everything up to its end; one left open hides the rest of the text, as on GitHub.
HTML_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
CHECKBOX = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)\[[ xX]\]", re.M)
WHITESPACE = re.compile(r"\s+")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")

# The headings of the creation contract and the forms (D7, D12, D17), in their order.
CONTRACT_SECTIONS = ("Scope", "Acceptance criteria", "Deliverable", "Duplicate candidates", "Regression test")
FORM_SECTIONS = ("Priority", "Area", "What happened", "Expected behaviour", "Steps to reproduce",
                 "Affected system", "Impact", "Started", "Detected how", "Current state", "Mitigation so far",
                 "Problem", "Outcome wanted")


def timestamp(at):
    """A GitHub-style UTC stamp (`2026-12-12T12:00:00Z`) of the aware or UTC datetime `at`: `facts.moment` reads it."""
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def strip_comments(text):
    return HTML_COMMENT.sub("", text or "")


def markdown_lines(text):
    """Each line of `text` with whether it belongs to a fenced code block (its fence lines included).

    A fence opens on three or more backticks or tildes and closes on a line of the same character, at
    least as long, with nothing but spaces after it (CommonMark): "```html" inside a fence is code.
    """
    fence = None
    for line in text.split("\n"):
        opened = FENCE.match(line)
        if fence:
            if (opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence)
                    and not line[opened.end():].strip()):
                fence = None
            yield line, True
        elif opened:
            fence = opened.group(1)
            yield line, True
        else:
            yield line, False


def untick(text):
    """`text` with every task-list checkbox unticked, outside fenced code (a `- [x]` in code is code)."""
    return "\n".join(line if code else CHECKBOX.sub(r"\1[ ]", line) for line, code in markdown_lines(text))


def normalize_text(text):
    """`text` without HTML comments, checkbox states or layout whitespace: what a revision compares."""
    return WHITESPACE.sub(" ", untick(strip_comments((text or "").replace("\r\n", "\n")))).strip()


def revision(title, body):
    """The issue's revision (D3): the SHA-256 hex digest of its normalized title and body."""
    canonical = json.dumps([normalize_text(title), normalize_text(body)], ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cut_utf8(text, limit):
    """`(prefix, cut)`: the longest prefix of `text` whose UTF-8 form fits in `limit` bytes, and whether
    anything was left out. The cut never splits a character."""
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text, False
    return raw[:max(limit, 0)].decode("utf-8", "ignore"), True


def sections(body, *, names=CONTRACT_SECTIONS):
    """The contract sections of `body`, `{heading: text}` in `CONTRACT_SECTIONS` order.

    A section is a level-2 or level-3 heading with one of the contract's names (any case), up to the next
    heading of level 1 to 3. Headings inside a fenced code block do not count. HTML comments are removed
    first. The first occurrence of a heading wins; a missing section is absent from the result.
    """
    canonical_names = {name.casefold(): name for name in names}
    found, current = {}, None
    for line, code in markdown_lines(strip_comments(body).replace("\r\n", "\n")):
        heading = None if code else HEADING.match(line)
        if heading and len(heading.group(1)) <= 3:
            name = canonical_names.get(heading.group(2).casefold()) if len(heading.group(1)) >= 2 else None
            current = name if name and name not in found else None
            if current:
                found[current] = []
            continue
        if current:
            found[current].append(line)
    return {name: "\n".join(found[name]).strip() for name in names if name in found}


def days_since(stamp, today):
    """Whole days from an ISO date or timestamp to `today`; 0 for a missing or unparsable stamp (never negative-guessing)."""
    try:
        return (today - datetime.strptime(stamp[:10], "%Y-%m-%d").date()).days
    except (TypeError, ValueError):
        return 0
