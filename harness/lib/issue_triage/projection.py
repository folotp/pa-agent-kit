"""The judgment projection and its `input_hash` (ADR D16 §3 and §4): the only input a model ever sees.

`project` cuts the evidence bundle down to trusted items:

- the issue's title and body, without HTML comments;
- its contract sections (D7, D12);
- trusted comments, whatever their age (summaries and spoofed markers excluded);
- the trusted candidates of the `judge` band, each with its Scope and Acceptance criteria or, without
  them, its body, cut at 2 KB; a cut candidate is marked `cut`, so its verdict can only be a proposal (D7);
- readable native blocker states and same-repository reference states, without target titles or bodies;
- the configured areas.

An outsider's issue has no projection at all (D8, D16 §3). The projection is capped at 16 KB of canonical
JSON. **Earlier** comments, those up to the newest summary's, only use the space the rest leaves (ADR 0011):
when they do not all fit, the oldest are dropped first, before anything else is cut. When the rest alone is
too large, the body is cut first, then the oldest comments are dropped, then the lowest-scoring candidates,
then the longest section is cut, then issue context is dropped. `cut` lists what was cut.

"Earlier" counts by comment ID, so the writer's edit of its summary in place (R4) keeps the order of
cutting, and with it an unchanged `input_hash`.

`input_hash` covers the projection, the task class and the prompt and rubric versions, never the model.
It ignores checkbox ticks. Canonical JSON (sorted keys, no spaces, UTF-8) makes it the same in every
client. Pure functions: no network, no writes.
"""

import hashlib
import json
import re

from . import text, vocabulary
from .limits import JUDGE_CANDIDATE_BYTES, PROJECTION_MAX_BYTES, PROJECTION_VERSION, PROMPT_VERSION, RUBRIC_VERSION
from .limits import PROJECTED_BLOCKERS, REFERENCE_ISSUES, WORKFLOW_PROJECTION_VERSION
from .scorer import JUDGE
from .vocabulary import OUTSIDER, TRUSTED

TASKS = tuple(task.name for task in vocabulary.TASK_CLASSES)
CANDIDATE_SECTIONS = ("Scope", "Acceptance criteria")
# What the model reads of an area: its name and meaning. Paths are matched by code, never by the model.
AREA_KEYS = ("label", "label_pattern", "description")
REPOSITORY = r"[a-z0-9-]+/[a-z0-9_.-]+"
REFERENCE = re.compile(
    r"(?<![\w/#.-])(?:https://github\.com/(?P<url_repo>" + REPOSITORY + r")/issues/"
    r"|(?:(?P<short_repo>" + REPOSITORY + r"))?#)(?P<number>[1-9][0-9]{0,15})(?![\w/])",
    re.IGNORECASE | re.ASCII,
)


class ProjectionTooLarge(ValueError):
    """The parts that are never cut (the title, the areas) do not fit the projection's cap."""


def canonical(value):
    """The canonical JSON text of `value`: what is measured and hashed."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def size(value):
    return len(canonical(value).encode("utf-8"))


def candidate_text(candidate):
    """A candidate's Scope and Acceptance criteria, or without them its body; `(text, cut)` within 2 KB."""
    found = text.sections(candidate["body"])
    parts = ["## %s\n\n%s" % (name, found[name]) for name in CANDIDATE_SECTIONS if name in found]
    return text.cut_utf8("\n\n".join(parts) if parts else text.strip_comments(candidate["body"]).strip(),
                         JUDGE_CANDIDATE_BYTES)


def comment_after(bundle):
    """The comment ID up to which comments are "earlier"; fixed while judgment is deferred or being retried."""
    summary = bundle["summary"] or {}
    before_retry = (summary.get("data") or {}).get("plan_retry_comment_after")
    if type(before_retry) is int and before_retry >= 0:
        return before_retry
    return summary.get("comment_id") or 0


def judged_comments(bundle):
    """Every trusted comment that is not a summary or a spoofed marker, in GitHub order."""
    return [c for c in bundle["comments"] if c["role"] == "comment" and c["author"]["provenance"] in TRUSTED]


def reference_numbers(bundle, comments=None):
    """Distinct same-repository issue references in judged text: the title, the body, then the newest comment first.

    Newest first, so that older comments never take the place of a newer one's references. `comments` are the
    comments the projection keeps; without it, all that it could keep.
    """
    issue, repo = bundle["issue"], bundle["repo"].casefold()
    comments = judged_comments(bundle) if comments is None else comments
    sources = [issue["title"], issue["body"], *(c["body"] for c in reversed(comments))]
    seen = {issue["number"]}
    numbers = []
    for source in sources:
        for match in REFERENCE.finditer(text.strip_comments(source)):
            home = match["url_repo"] or match["short_repo"] or repo
            number = int(match["number"])
            if home.casefold() == repo and number < 2**31 and number not in seen:
                numbers.append(number)
                seen.add(number)
                if len(numbers) == REFERENCE_ISSUES:
                    return numbers
    return numbers


def blocker_states(bundle):
    """Readable native blockers only, with states from the relationship reader."""
    relationships = bundle["relationships"] or {}
    return {edge["ref"].casefold(): edge["state"].lower() for edge in relationships.get("blocked_by", ())
            if edge["readable"] and edge["ref"] and edge["state"] in ("OPEN", "CLOSED")}


def project(bundle, areas, types=None):
    """The judgment projection of `bundle`, or None for an outsider's issue.

    `areas` is the configuration's; `types` too, where the workflow judges (it adds the issue's current type).
    """
    issue = bundle["issue"]
    if issue["author"]["provenance"] not in TRUSTED:
        return None
    candidates = []
    for candidate in bundle["candidates"]:
        if candidate["band"] == JUDGE and candidate["provenance"] in TRUSTED:
            body, cut = candidate_text(candidate)
            candidates.append({"number": candidate["number"], "title": candidate["title"],
                               "state": candidate["state"], "score": candidate["score"], "text": body, "cut": cut})
    blockers = blocker_states(bundle)
    shown_blockers = dict(sorted(blockers.items())[:PROJECTED_BLOCKERS])
    states = bundle.get("reference_states", {})
    repo = bundle["repo"].casefold()
    blockers_cut = (len(blockers) > PROJECTED_BLOCKERS
                    or "blocked_by" in (bundle["relationships"] or {}).get("truncated", ()))

    def assemble(comments, earlier_cut):
        """The projection with these comments and the issues they reference, before any other cut."""
        refs = (("%s#%d" % (repo, number), states[number]) for number in reference_numbers(bundle, comments)
                if number in states)
        projection = {
            "version": PROJECTION_VERSION,
            "issue": {"number": issue["number"], "title": issue["title"], "body": text.strip_comments(issue["body"]),
                      "author": issue["author"]["provenance"]},
            "sections": dict(issue["sections"]),
            "comments": [{"author": c["author"]["provenance"], "created_at": c["created_at"],
                          "body": text.strip_comments(c["body"])} for c in comments],
            "blocked_by": dict(shown_blockers),
            # Prefer the native dependency entry when a blocker also appears in the text.
            "referenced_issues": {ref: state for ref, state in refs if ref not in shown_blockers},
            "candidates": list(candidates),
            "areas": [{key: area[key] for key in AREA_KEYS if key in area} for area in areas],
            "cut": ["blocked_by"] * blockers_cut + ["earlier_comments"] * earlier_cut,
        }
        if types is not None:
            projection.update(version=WORKFLOW_PROJECTION_VERSION, types=sorted(types), current_type=issue["type"])
        return projection

    since, comments = comment_after(bundle), judged_comments(bundle)
    earlier = [c for c in comments if c["id"] <= since]
    recent = [c for c in comments if c["id"] > since]
    projection = assemble(recent, bool(earlier))
    if size(projection) > PROJECTION_MAX_BYTES:
        return fit(projection)
    # Newest first, and no gap: an older decision must not show without the newer comment that replaced it.
    for first in reversed(range(len(earlier))):
        wider = assemble(earlier[first:] + recent, first > 0)
        if size(wider) > PROJECTION_MAX_BYTES:
            break
        projection = wider
    return projection


def fit(projection, limit=PROJECTION_MAX_BYTES):
    """`projection` reduced until its canonical JSON fits in `limit` bytes, in the order the module states.

    Removing a character shrinks the JSON by at least its UTF-8 length, so a text cut by the overflow
    (plus the few bytes the `cut` entry itself adds) fits in one pass.
    """
    cut = projection["cut"]

    def mark(name):
        if name not in cut:
            cut.append(name)

    while True:
        overflow = size(projection) - limit
        if overflow <= 0:
            return projection
        issue, sections = projection["issue"], projection["sections"]
        if issue["body"]:
            mark("body")
            issue["body"], _ = text.cut_utf8(issue["body"], len(issue["body"].encode("utf-8")) - overflow - 16)
        elif projection["comments"]:
            mark("comments")
            projection["comments"].pop(0)
        elif projection["candidates"]:
            mark("candidates")
            projection["candidates"].pop()
        elif any(sections.values()):
            mark("sections")
            name = max(sections, key=lambda key: (len(sections[key].encode("utf-8")), key))
            sections[name], _ = text.cut_utf8(sections[name], len(sections[name].encode("utf-8")) - overflow - 16)
        elif projection["referenced_issues"]:
            mark("referenced_issues")
            projection["referenced_issues"].popitem()
        elif projection["blocked_by"]:
            mark("blocked_by")
            projection["blocked_by"].popitem()
        else:
            raise ProjectionTooLarge("the title and the configured areas alone exceed the judgment projection's "
                                     "%d bytes; shorten the area descriptions or merge areas" % limit)


def _untick_all(value):
    if isinstance(value, str):
        return text.untick(value)
    if isinstance(value, list):
        return [_untick_all(item) for item in value]
    if isinstance(value, dict):
        return {key: _untick_all(item) for key, item in value.items()}
    return value


def input_hash(projection, task):
    """The SHA-256 of the projection (checkboxes unticked), the task class and the prompt and rubric versions."""
    if task not in TASKS:
        raise ValueError("unknown task class %r" % task)
    payload = {"projection": _untick_all(projection), "task": task, "prompt_version": PROMPT_VERSION,
               "rubric_version": RUBRIC_VERSION}
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def for_model(bundle, areas, *, status=None, types=None):
    """What `evidence --for-model` prints: the projection, its size, an `input_hash` per task class, and
    why no model would run (`skip`): `outsider`, `closed`, `scope-pending` or `unchanged` (D16).

    `unchanged` means the newest valid summary records the same `input_hash` for every task class.
    An unscheduled migration waits for PA to schedule or take it before expanding scope.
    """
    projection = project(bundle, areas, types)
    if projection is None:
        return {"issue": bundle["issue"]["number"], "skip": OUTSIDER, "bytes": 0, "input_hash": None,
                "projection": None}
    hashes = {task: input_hash(projection, task) for task in TASKS}
    record = (bundle["summary"] or {}).get("data") or {}
    recorded = record.get("input_hash")
    skip = None
    if bundle["issue"]["state"] != "open":
        skip = "closed"
    elif record.get("scope_pending") and status in (None, "Backlog"):
        skip = "scope-pending"
    elif recorded == hashes and not (record.get("plan_retry") or record.get("closed")):
        skip = "unchanged"
    return {"issue": bundle["issue"]["number"], "skip": skip, "bytes": size(projection), "input_hash": hashes,
            "projection": projection}
