"""Sanitization of every string the writer posts, and the outsider's stub summary (ADR D8, D10).

Untrusted text must never widen what the writer does. Whatever the writer posts, quoted from an issue or
written by a model, passes through `sanitize` (prose) or `quote` (a fenced quotation):

- markers stripped: every HTML comment is removed (one left open, to the end of the text, as GitHub
  hides it), so no posted text can carry a summary marker or hidden text;
- @mentions neutralized: a zero-width space after the `@`, so GitHub links and notifies nobody;
- closing keywords broken: a zero-width space inside the keyword, so `Fixes #7` closes nothing if the
  text ever reaches a pull request or a commit;
- fences longer than any backtick run: `quote` opens and closes with more backticks than the text holds,
  so the text cannot end the quotation early.

The stub summary of an outsider's issue is fixed text: no title, link or other string of the outsider
reaches it, and it costs no model. These functions are pure: no network, no writes.
"""

import json
import re

from . import phrases, reasons, vocabulary
from .limits import SUMMARY_VERSION
from .text import markdown_lines, strip_comments

ZERO_WIDTH_SPACE = "​"
# An `@` that starts a mention: not inside a word or an e-mail address, followed by a login or a team.
MENTION = re.compile(r"(?<![\w@/`])@(?=[A-Za-z0-9])")
# A closing keyword followed by an issue reference: `#7`, `owner/repo#7`, `GH-7` or an issue URL.
CLOSING_KEYWORD = re.compile(
    r"(?i)\b(close[sd]?|fix(?:e[sd])?|resolve[sd]?)(?=\s*:?\s*(?:[\w.-]+/[\w.-]+)?(?:#|GH-)\d"
    r"|\s*:?\s*https?://)")
BACKTICK_RUN = re.compile(r"`+")
# A code span on one line. An escaped backtick opens none, and one that crosses a line is read as prose, because a
# line that starts with `<!--` hides text whatever the backticks around it say.
CODE_SPAN = re.compile(r"(?<![\\`])(`+)(?!`)(?:[^\n]*?[^`\n])\1(?!`)")
KEPT = re.compile("\x00([0-9]+)\x00")


def sanitize(text):
    """`text` safe to post as prose: no marker, no live mention, no working closing keyword."""
    text = strip_comments(text)
    text = MENTION.sub("@" + ZERO_WIDTH_SPACE, text)
    return CLOSING_KEYWORD.sub(lambda m: m.group(1)[0] + ZERO_WIDTH_SPACE + m.group(1)[1:], text)


def sanitize_own(text):
    """`text` of a session, sanitized outside its code: GitHub shows code as written, so nothing there is hidden or live.

    None when a comment is left open outside code: GitHub would hide the rest, and `sanitize` would drop it unsaid.
    """
    kept = []

    def keep(code):
        kept.append(code)
        return "\x00%d\x00" % (len(kept) - 1)

    lines = [keep(line) if fenced else CODE_SPAN.sub(lambda m: keep(m.group(0)), line)
             for line, fenced in markdown_lines(text.replace("\x00", ""))]
    prose = "\n".join(lines)
    if "<!--" in re.sub(r"<!--.*?-->", "", prose, flags=re.S):
        return None
    return KEPT.sub(lambda m: kept[int(m.group(1))], sanitize(prose))


def quote(text):
    """`text` sanitized and fenced with more backticks than its longest run, so it cannot close the fence."""
    text = sanitize(text)
    longest = max((len(run) for run in BACKTICK_RUN.findall(text)), default=0)
    fence = "`" * max(3, longest + 1)
    return "%stext\n%s\n%s" % (fence, text, fence)


def stub_summary(revision, since, rev=1):
    """The summary comment of an outsider's issue (D8): the marker, then fixed lines only.

    `revision` is the issue's revision hash and `since` the date the move became PA's (YYYY-MM-DD); both
    come from the code, never from the issue's text; `rev` is the summary's count (D10), one more than the
    newest valid summary's. The JSON marks the stub, which never counts as triaged (D3).
    """
    reason = next(r for r in reasons.REASONS if r.code == "untrusted-unreviewed")
    details = {"schema": SUMMARY_VERSION, "state": "waiting-pa", "reason": reason.code, "stub": True,
               "revision": revision}
    labels = phrases.SUMMARY_LABELS
    marker = vocabulary.MARKERS["summary"].replace("rev=N", "rev=%d" % rev)
    lines = [
        "**%s**" % phrases.HEADLINES["waiting-pa"].format(reason=reason.why.rstrip(".")),
        "%s: %s" % (labels["why"], phrases.STUB_SUMMARY),
        "%s: %s" % (labels["do_next"], reason.do_next[0].upper() + reason.do_next[1:]),
        "%s: %s" % (labels["since"], since),
        "",
        "<details><summary>%s</summary>" % labels["details"],
        "",
        "```json",
        json.dumps(details, sort_keys=True),
        "```",
        "</details>",
    ]
    # The marker is the code's own line; everything under it goes through the same sanitization as any
    # posted text, although it is fixed, so no later edit of a phrase can bypass it.
    return marker + "\n" + sanitize("\n".join(lines))
