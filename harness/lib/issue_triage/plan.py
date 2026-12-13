"""The plan: its versioned prompt and schema, strict validation, scope withholding and the confidence rule (ADR D9, D16).

A model (in the Actions judge job only, D16 §7) answers with one JSON plan. Nothing it says is trusted until
`validate` has checked it:

- the schema (`prompts/plan.schema.json`) is strict: `additionalProperties: false`, enums, string length caps
  and an operation-count cap. One small checker interprets that file, so the schema the model is given and
  the schema the code enforces cannot differ. A plan that fails writes nothing, and the move becomes PA's
  (`schema-rejected`);
- an operation that targets anything but the run's issue, its existing steps, or an edge incident to the
  run's issue is `withheld: out of scope` (D9). The rest of the plan still stands;
- a type or an area outside the configured ones is withheld with a reason and dropped from the validated plan,
  so no write can follow from it (#279). The model is given the configured values, but nothing it says is
  trusted to stay inside them;
- a direct write of the type or the priority needs confidence HIGH, a machine-set (or absent) current value
  and `mode: apply`; anything else is a proposal in the summary (D9, D10).

The prompt and the schema are static, byte-stable files (D16 §9): the static text comes first in a model call
and the projection last, so the cache holds. Changing either bumps `PROMPT_VERSION` or `RUBRIC_VERSION` in
`limits.py` and the hashes pinned in the tests. Nothing here calls a model or writes.
"""

import functools
import hashlib
import json
import re
from collections import namedtuple
from pathlib import Path

from .limits import PROMPT_VERSION, RUBRIC_VERSION
from .rules import Write

PROMPTS = Path(__file__).resolve().parent / "prompts"
SCHEMA_FILE, PROMPT_FILE = PROMPTS / "plan.schema.json", PROMPTS / "plan-system.md"
MAX_PLAN_BYTES = 16 * 1024            # the plan is read as text first; a larger answer is not a plan
REF = re.compile(r"(?:([\w.-]+/[\w.-]+))?#([1-9][0-9]{0,8})\Z")
EDGE_OPERATIONS = ("add_blocked_by", "add_relates_to")
SAME_REPOSITORY_EDGES = ("add_relates_to",)  # D5: blocked_by may cross repositories, relates_to may not
DIRECT_FIELDS = ("type", "priority")
KINDS = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int}


@functools.lru_cache(maxsize=None)
def prompt_bytes():
    """The static system prompt, as the model is given it."""
    return PROMPT_FILE.read_bytes()


@functools.lru_cache(maxsize=None)
def schema_bytes():
    """The plan schema, as `--json-schema` is given it."""
    return SCHEMA_FILE.read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


@functools.lru_cache(maxsize=None)
def schema():
    """The parsed schema. Cached: the file is static, and the checker never mutates it."""
    return json.loads(schema_bytes())


def check(value, rule, path, errors):
    """Check `value` against the JSON-schema subset the plan schema uses; append each problem to `errors`."""
    kind = rule.get("type")
    if kind and (not isinstance(value, KINDS[kind]) or (kind == "integer" and isinstance(value, bool))):
        errors.append("%s: not a %s" % (path, kind))
        return
    if "enum" in rule and value not in rule["enum"]:
        errors.append("%s: not one of %s" % (path, ", ".join(map(str, rule["enum"]))))
    if kind == "string" and len(value) > rule.get("maxLength", len(value)):
        errors.append("%s: longer than %d characters" % (path, rule["maxLength"]))
    if kind == "integer" and value < rule.get("minimum", value):
        errors.append("%s: below %d" % (path, rule["minimum"]))
    if kind == "array":
        if len(value) > rule.get("maxItems", len(value)):
            errors.append("%s: more than %d items" % (path, rule["maxItems"]))
        for index, item in enumerate(value[:rule.get("maxItems", len(value))]):
            check(item, rule.get("items", {}), "%s[%d]" % (path, index), errors)
    if kind == "object":
        properties = rule.get("properties", {})
        errors += ["%s.%s: missing" % (path, name) for name in rule.get("required", ()) if name not in value]
        if rule.get("additionalProperties") is False:
            errors += ["%s.%s: not allowed" % (path, name) for name in sorted(value) if name not in properties]
        for name, item in value.items():
            if name in properties:
                check(item, properties[name], "%s.%s" % (path, name), errors)


Validated = namedtuple("Validated", "ok errors plan operations withheld request")


def parse_ref(text, repo):
    """`(owner/repo, number)` for `#7` or `owner/repo#7` (a bare number is in `repo`), else None."""
    match = REF.match(text.strip()) if isinstance(text, str) else None
    return (match.group(1) or repo, int(match.group(2))) if match else None


def in_scope(operation, run, steps, repo):
    """Whether D9 lets `operation` write: the run's issue, its existing steps, or an edge incident to the run.

    `run` is the run's issue number, `steps` the numbers of its existing steps. The run's parent is not in
    scope here: row 14 writes it itself (`rules.row14`), never on a model's say-so.
    """
    subject, other = parse_ref(operation["subject"], repo), parse_ref(operation["other"], repo)
    if subject is None or other is None:
        return False
    here = (repo, run)
    if operation["op"] in EDGE_OPERATIONS:
        if operation["op"] in SAME_REPOSITORY_EDGES and subject[0] != other[0]:
            return False  # D5: only `blocked_by` may cross repositories
        return here in (subject, other) and subject != other
    allowed = {here} | {(repo, number) for number in steps}
    # a duplicate is closed in this repository: its target must be one too
    return operation["op"] == "close_duplicate" and subject in allowed and subject != other and other[0] == repo


def configured_value(value, allowed):
    """The configured spelling of `value`, or None when it is not one of `allowed`.

    An exact match wins. Otherwise the value is compared without surrounding whitespace and case, and counts
    only when exactly one configured value matches, so a variant never turns into a different value. What a
    caller writes is always the configured spelling, never the model's.
    """
    if not isinstance(value, str):
        return None
    if value in allowed:
        return value
    matches = [name for name in allowed if name.strip().casefold() == value.strip().casefold()]
    return matches[0] if len(matches) == 1 else None


def validate(raw, run, steps=(), repo="", *, types=(), areas=()):
    """Validate a plan given as text (or an object). Returns `Validated`; `ok` False means nothing is written.

    `types` and `areas` are the configured type names and area labels (the configuration's `types` keys and
    the `label` of each `areas` entry). They default to none, so a caller that forgets them withholds every
    type and area instead of trusting the model's.

    A rejected plan carries `request == "schema-rejected"` (D3). An accepted one lists the operations in scope
    and, for the others, `withheld` entries `{op, subject, other, reason: "out of scope"}`. A type or an area
    outside the configuration is withheld as `{field: "type" | "area", value, reason}` and removed from
    `plan`; a value that differs only in case or surrounding whitespace is replaced by the configured one.
    """
    errors = []
    if isinstance(raw, (str, bytes)):
        if len(raw.encode() if isinstance(raw, str) else raw) > MAX_PLAN_BYTES:
            return Validated(False, ["the plan is larger than %d bytes" % MAX_PLAN_BYTES], None, (), (), "schema-rejected")
        try:
            plan = json.loads(raw)
        except (ValueError, RecursionError):
            return Validated(False, ["the plan is not JSON"], None, (), (), "schema-rejected")
    else:
        plan = raw
    check(plan, schema(), "plan", errors)
    if not errors and plan["issue"] != run:
        errors.append("plan.issue: the plan is for #%s, not #%s" % (plan["issue"], run))
    if errors:
        return Validated(False, errors, None, (), (), "schema-rejected")
    kept, withheld = [], []
    plan = dict(plan)  # the caller's object is left as it was; only this copy is cleaned
    if "type" in plan:
        name = configured_value(plan["type"]["value"], types)
        if name is None:
            withheld.append({"field": "type", "value": plan["type"]["value"], "reason": "not a configured type"})
            del plan["type"]
        else:
            plan["type"] = dict(plan["type"], value=name)
    if "areas" in plan:
        names = []
        for area in plan["areas"]:
            name = configured_value(area, areas)
            if name is None:
                withheld.append({"field": "area", "value": area, "reason": "not a configured area"})
            elif name not in names:
                names.append(name)
        plan["areas"] = names
    for operation in plan.get("operations", ()):
        if in_scope(operation, run, steps, repo):
            kept.append(operation)
        else:
            withheld.append(dict(operation, reason="out of scope"))
    return Validated(True, [], plan, tuple(kept), tuple(withheld), None)


def proposal_text(field, value, current):
    """The "Proposed:" line for a field the writer does not set (D9, D10)."""
    now = current or "none"
    where = {"priority": "issue sidebar › Priority", "type": "issue sidebar › Type"}[field]
    return "%s %s (now %s). To apply: %s" % (field.capitalize(), value, now, where)


def direct_writes(validated, current, mode):
    """`(writes, proposals)` for the type and the priority of a validated plan (D9, D10).

    `current` maps each field to `(value, set_by)` with `set_by` "human", "machine" or None. A direct write
    needs confidence HIGH, `mode: apply`, and no human-set value; every other case is a proposal. A field
    that `validate` withheld (a type outside the configuration) produces neither.
    """
    writes, proposals = [], []
    withheld = {entry.get("field") for entry in getattr(validated, "withheld", ())}
    for field in DIRECT_FIELDS:
        choice = (validated.plan or {}).get(field)
        if not choice or field in withheld:  # a withheld value is neither written nor proposed
            continue
        value, set_by = current.get(field, (None, None))
        if choice["value"] == value:
            continue
        direct = (choice["confidence"] == "HIGH" and mode == "apply"
                  and (value is None or set_by == "machine"))  # an unknown setter is not permission to overwrite
        if direct:
            writes.append(Write("set_" + field, {"value": choice["value"], "rationale": choice["rationale"],
                                                 "confidence": choice["confidence"]}, judgment=True))
        else:
            proposals.append(proposal_text(field, choice["value"], value))
    return tuple(writes), tuple(proposals)


def versions():
    """What an `input_hash` covers besides the projection (D16 §3): the prompt, rubric and schema."""
    return {"prompt": PROMPT_VERSION, "rubric": RUBRIC_VERSION, "prompt_sha256": digest(prompt_bytes()),
            "schema_sha256": digest(schema_bytes())}
