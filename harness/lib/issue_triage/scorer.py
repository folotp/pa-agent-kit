"""The deterministic duplicate scorer and its bands (ADR D16 §5, D7).

The score is the token-set (Jaccard) similarity of two issues' texts: the normalized title and the first
1 KB of the body (HTML comments removed, checkbox states ignored, case folded). Tokens are runs of letters
and digits of two characters or more. The score only chooses what a later step looks at: a score alone
never authorizes a closure (D7).

| Score | Band | Treatment |
|---|---|---|
| below 0.35 | `dropped` | not listed |
| 0.35 to 0.6 | `related` | listed as "possibly related", without a model |
| 0.6 or more | `judge` | sent to `JUDGE` |
"""

import re

from .limits import DUPLICATE_DROP_BELOW, DUPLICATE_JUDGE_AT, SCORER_BODY_BYTES
from .text import cut_utf8, normalize_text

DROPPED, RELATED, JUDGE = "dropped", "related", "judge"
TOKEN = re.compile(r"[^\W_]{2,}")
SCORE_DIGITS = 4  # scores are rounded so a bundle is byte-stable across platforms


def tokens(title, body):
    """The token set of an issue: its normalized title and the first `SCORER_BODY_BYTES` of its body."""
    head, _ = cut_utf8(normalize_text(body), SCORER_BODY_BYTES)
    return frozenset(TOKEN.findall(("%s %s" % (normalize_text(title), head)).casefold()))


def similarity(left, right):
    """Jaccard similarity of two token sets, in [0, 1]; two empty sets score 0, not 1."""
    union = left | right
    return round(len(left & right) / len(union), SCORE_DIGITS) if union else 0.0


def band(score):
    if score < DUPLICATE_DROP_BELOW:
        return DROPPED
    return JUDGE if score >= DUPLICATE_JUDGE_AT else RELATED


def rank(subject, candidates):
    """The candidates scoring at least `DUPLICATE_DROP_BELOW`, best first (ties: lower number first).

    `subject` and each candidate are dicts with `number`, `title` and `body`. Returns new dicts:
    the candidate's keys plus `score` and `band`. The subject itself is never its own candidate.
    """
    mine = tokens(subject["title"], subject["body"])
    scored = []
    for candidate in candidates:
        if candidate["number"] == subject["number"]:
            continue
        score = similarity(mine, tokens(candidate["title"], candidate["body"]))
        kind = band(score)
        if kind != DROPPED:
            scored.append(dict(candidate, score=score, band=kind))
    return sorted(scored, key=lambda c: (-c["score"], c["number"]))
