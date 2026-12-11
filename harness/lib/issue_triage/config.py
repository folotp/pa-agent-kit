"""Loading and checking `.github/issue-triage.json` (ADR 0001 D13, guide section 4.1).

The file holds a repository's structural choices. It is read from the default branch of `origin`, never
from the working tree, so a change reaches triage only through a reviewed PR. No file means triage is
inactive, which is not an error. Everything else the guide does not allow is refused, and `check` reports
every problem it finds at once so one `validate` run is enough to fix a file.

Failure behaviour: `check` and `parse` raise `ConfigError` (its `problems` lists each refusal) and never
return a partly valid configuration. `load` raises `ConfigError` for a file it cannot read or a default
branch it cannot determine, and returns `None` only when the file is absent from the default branch.
This module makes no network call; it runs read-only git commands in the repository it is given.
"""

import json
import os
import re
import subprocess

from . import vocabulary

SUPPORTED_VERSIONS = (1,)
CONFIG_PATH = ".github/issue-triage.json"
MAX_CONFIG_BYTES = 64 * 1024          # a configuration larger than this is not a configuration
GIT_TIMEOUT_SECONDS = 20
PILOT_MIN_ISSUES_BOUNDS = (1, 20)
MAX_LABEL_LENGTH = 50                 # GitHub's limit for a label name
GIT_LOCATION_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                          "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")

MODES = ("propose", "apply")
WRITERS = ("none", "actions")
SCHEDULES = ("manual", "auto")
LANGUAGES = ("en", "fr")

# Every key the file may hold, with the default that applies when an optional key is absent.
REQUIRED_KEYS = ("version", "machine_identities", "types", "priority")
DEFAULTS = {
    "mode": "propose",
    "automatic_writer": "none",
    "schedule": "manual",
    "approvers": [],
    "areas": [],
    "legacy_labels": {},
    "readiness": {},
    "approvals": {"enabled": False},
    "notify_owner": True,
    "language": "en",
    "pilot": {"min_issues": 20},
}
KNOWN_KEYS = REQUIRED_KEYS + tuple(DEFAULTS)
NESTED_DEFAULT_KEYS = ("approvals", "pilot")  # objects whose own keys have defaults

# The refusals that carry their own explanation, because a person is likely to try them.
REFUSED_VALUE_HELP = {
    ("automatic_writer", "local"): 'the automatic writer is "none" or "actions"; a local run is attended and '
                                   'is never the automatic writer (D13)',
}

MAX_LOGIN_LENGTH = 39                # GitHub's limit, not counting a bot's "[bot]"
# Alphanumeric runs joined by single hyphens: no leading, trailing or doubled hyphen. Used with fullmatch.
LOGIN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*(?:\[bot\])?")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class ConfigError(ValueError):
    """The configuration is refused. `problems` holds one sentence per refusal."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


class _Checker:
    """Walks the parsed JSON once and collects every refusal; `where` is the key path used in messages."""

    def __init__(self, data):
        self.data = data
        self.problems = []
        self.area_labels = []       # labels declared by `areas`, lower-cased: GitHub compares names without case
        self.area_patterns = []     # compiled label_pattern regexes
        self.types = {}
        self.levels = ()            # the priority levels this file maps to field options

    def refuse(self, where, message):
        self.problems.append("%s: %s" % (where, message))

    # --- Small typed readers: each returns the value, or None after recording a refusal.
    def text(self, where, value, limit=MAX_LABEL_LENGTH):
        if not isinstance(value, str) or not value.strip():
            self.refuse(where, "expected a non-empty string")
        elif value != value.strip() or CONTROL.search(value):
            self.refuse(where, "must not have surrounding whitespace or control characters")
        elif len(value) > limit:
            self.refuse(where, "longer than %d characters" % limit)
        else:
            return value
        return None

    def choice(self, where, value, allowed):
        if not isinstance(value, str) or value not in allowed:
            hint = REFUSED_VALUE_HELP.get((where, value)) if isinstance(value, str) else None
            self.refuse(where, hint or "expected one of %s" % ", ".join('"%s"' % a for a in allowed))
            return None
        return value

    def flag(self, where, value):
        if not isinstance(value, bool):
            self.refuse(where, "expected true or false")
            return None
        return value

    def mapping(self, where, value, keys):
        """A JSON object whose keys are all in `keys`; unknown keys are refused by name."""
        if not isinstance(value, dict):
            self.refuse(where, "expected an object")
            return None
        for key in value:
            if key not in keys:
                self.refuse("%s.%s" % (where, key), "unknown key")
        return value

    def string_list(self, where, value, item, fold_case=True):
        """Items checked by `item`, in order. A repeat is refused: without case, unless `fold_case` is false
        (paths, which git compares exactly)."""
        if not isinstance(value, list):
            self.refuse(where, "expected a list")
            return []
        seen, out = set(), []
        for index, entry in enumerate(value):
            checked = item("%s[%d]" % (where, index), entry)
            if checked is None:
                continue
            key = checked.lower() if fold_case else checked
            if key in seen:
                self.refuse("%s[%d]" % (where, index), "duplicate of an earlier entry")
            seen.add(key)
            out.append(checked)
        return out

    def login(self, where, value):
        name = value[:-len("[bot]")] if isinstance(value, str) and value.endswith("[bot]") else value
        if not isinstance(value, str) or not LOGIN.fullmatch(value) or len(name) > MAX_LOGIN_LENGTH:
            self.refuse(where, "expected a GitHub login (letters, digits and single hyphens, at most %d characters)"
                        % MAX_LOGIN_LENGTH)
            return None
        return value

    # --- Sections.
    def run(self):
        data = self.data
        if not isinstance(data, dict):
            self.refuse("(file)", "expected a JSON object")
            return
        for key in data:
            if key not in KNOWN_KEYS:
                self.refuse(key, "unknown key")
        for key in REQUIRED_KEYS:
            if key not in data:
                self.refuse(key, "required key is missing")
        if "version" in data:
            self.version(data["version"])
        if "mode" in data:
            self.choice("mode", data["mode"], MODES)
        if "automatic_writer" in data:
            self.choice("automatic_writer", data["automatic_writer"], WRITERS)
        if "schedule" in data:
            self.choice("schedule", data["schedule"], SCHEDULES)
        machines = self.machine_identities(data["machine_identities"]) if "machine_identities" in data else []
        if "approvers" in data:
            self.approvers(data["approvers"], machines)
        if "types" in data:
            self.types_section(data["types"])
        if "priority" in data:
            self.priority(data["priority"])
        if "areas" in data:
            self.areas(data["areas"])
        if "legacy_labels" in data:
            self.legacy_labels(data["legacy_labels"])
        if "readiness" in data:
            self.readiness(data["readiness"])
        if "approvals" in data:
            body = self.mapping("approvals", data["approvals"], ("enabled",))
            if body is not None and "enabled" in body:
                self.flag("approvals.enabled", body["enabled"])
        if "notify_owner" in data:
            self.flag("notify_owner", data["notify_owner"])
        if "language" in data:
            self.choice("language", data["language"], LANGUAGES)
        if "pilot" in data:
            self.pilot(data["pilot"])

    def version(self, value):
        if isinstance(value, bool) or not isinstance(value, int):
            self.refuse("version", "expected an integer")
        elif value not in SUPPORTED_VERSIONS:
            self.refuse("version", "version %d is not supported; accepted: %s"
                        % (value, ", ".join(str(v) for v in SUPPORTED_VERSIONS)))

    def machine_identities(self, value):
        logins = self.string_list("machine_identities", value, self.login)
        for index, login in enumerate(logins):
            if not login.endswith("[bot]"):
                self.refuse("machine_identities[%d]" % index, "expected a bot login ending in [bot]")
        return [login.lower() for login in logins]

    def approvers(self, value, machines):
        capabilities = vocabulary.CAPABILITIES
        if isinstance(value, dict):
            body = self.mapping("approvers", value, capabilities)
            groups = [("approvers.%s" % cap, body[cap]) for cap in capabilities if body and cap in body]
        else:
            groups = [("approvers", value)]
        for where, group in groups:
            for index, login in enumerate(self.string_list(where, group, self.login)):
                if login.endswith("[bot]") or login.lower() in machines:
                    self.refuse("%s[%d]" % (where, index), "a machine identity cannot be an approver in version 1")

    def types_section(self, value):
        if not isinstance(value, dict) or not value:
            self.refuse("types", "expected a non-empty object mapping each type to a category")
            return
        for name, category in value.items():
            if self.text("types key %r" % name, name) is not None:
                self.choice("types.%s" % name, category, vocabulary.CATEGORY_NAMES)
                self.types[name] = category

    def priority(self, value):
        if isinstance(value, dict) and "labels" in value:
            self.refuse("priority.labels", "triage uses no priority labels; priority is the owner's field")
        # `labels` is refused above with its own reason, so it is not also reported as an unknown key.
        body = self.mapping("priority", value, ("field", "levels", "labels"))
        if body is None:
            return
        for key in ("field", "levels"):
            if key not in body:
                self.refuse("priority.%s" % key, "required key is missing")
        if "field" in body:
            self.text("priority.field", body["field"])
        levels = body.get("levels")
        if "levels" not in body:
            return
        if not isinstance(levels, dict) or not levels:
            self.refuse("priority.levels", "expected a non-empty object mapping levels to the field's options")
            return
        self.levels = tuple(level for level in levels if level in vocabulary.PRIORITY_LEVEL_NAMES)
        options = {}
        for level, option in levels.items():
            if level not in vocabulary.PRIORITY_LEVEL_NAMES:
                self.refuse("priority.levels.%s" % level, "unknown level; expected one of %s"
                            % ", ".join(vocabulary.PRIORITY_LEVEL_NAMES))
            if self.text("priority.levels.%s" % level, option) is None:
                continue
            earlier = options.setdefault(option.casefold(), level)
            if earlier != level:  # two levels on one option: the field could not be read back as one level
                self.refuse("priority.levels.%s" % level, "option %r is already the option of %s; each level "
                            "needs its own option" % (option, earlier))

    def areas(self, value):
        if not isinstance(value, list):
            self.refuse("areas", "expected a list")
            return
        for index, area in enumerate(value):
            where = "areas[%d]" % index
            if not isinstance(area, dict):
                self.refuse(where, "expected an object")
            elif "label_pattern" in area or "from_directories" in area:
                self.area_pattern(where, area)
            else:
                self.area_label(where, area)

    def declare_area(self, where, label):
        if label.lower() in vocabulary.HOLDS:
            self.refuse(where, "%r is a hold label, which triage manages itself" % label)
        elif label.lower() in self.area_labels:
            self.refuse(where, "area label %r is declared twice (names are compared without case)" % label)
        else:
            self.area_labels.append(label.lower())

    def area_label(self, where, area):
        self.mapping(where, area, ("label", "paths", "description"))
        if "label" not in area:
            self.refuse(where + ".label", "required key is missing")
        label = self.text(where + ".label", area["label"]) if "label" in area else None
        if label is not None:
            self.declare_area(where + ".label", label)
        if "paths" in area:
            self.string_list(where + ".paths", area["paths"], lambda w, v: self.text(w, v, 200), fold_case=False)
        if "description" in area:
            self.text(where + ".description", area["description"], 200)

    def area_pattern(self, where, area):
        self.mapping(where, area, ("label_pattern", "from_directories"))
        for key in ("label_pattern", "from_directories"):
            if key not in area:
                self.refuse("%s.%s" % (where, key), "required key is missing")
        pattern = self.text(where + ".label_pattern", area["label_pattern"]) if "label_pattern" in area else None
        if pattern is not None:
            if pattern.count("{name}") != 1:
                self.refuse(where + ".label_pattern", "must contain {name} exactly once")
            else:
                head, tail = pattern.split("{name}")
                rule = re.compile("%s.+%s" % (re.escape(head), re.escape(tail)), re.IGNORECASE)
                for hold in vocabulary.HOLDS:  # `waiting:{name}` would label a `pa` directory as a hold
                    if rule.fullmatch(hold):
                        self.refuse(where + ".label_pattern", "can produce the hold label %r, which triage "
                                    "manages itself" % hold)
                self.area_patterns.append(rule)
        if "from_directories" in area:
            self.text(where + ".from_directories", area["from_directories"], 200)

    def is_area_label(self, label):
        return label.lower() in self.area_labels or any(p.fullmatch(label) for p in self.area_patterns)

    def legacy_labels(self, value):
        if not isinstance(value, dict):
            self.refuse("legacy_labels", "expected an object mapping each legacy label to its conversion")
            return
        seen = set()
        for label, rule in value.items():
            where = "legacy_labels.%s" % label
            if self.text("legacy_labels key %r" % label, label) is None:
                continue
            if label.lower() in seen:
                self.refuse(where, "declared twice (names are compared without case)")
            seen.add(label.lower())
            if label.lower() in vocabulary.HOLDS or self.is_area_label(label):
                self.refuse(where, "this is a managed label; a legacy label must be one triage does not manage")
            body = self.mapping(where, rule, ("type", "priority", "area", "retire", "remove"))
            if body is None:
                continue
            actions = [key for key in ("type", "priority", "area", "retire") if key in body]
            if len(actions) != 1:
                self.refuse(where, "expected exactly one of type, priority, area or retire")
                continue
            action = actions[0]
            if action == "retire":
                if body["retire"] is not True:
                    self.refuse(where + ".retire", "expected true")
                if "remove" in body:
                    self.refuse(where + ".remove", "retire archives the label; remove does not apply")
                continue
            self.legacy_target(where, action, body[action])
            if "remove" in body:
                self.flag(where + ".remove", body["remove"])

    def legacy_target(self, where, action, target):
        where = "%s.%s" % (where, action)
        if action == "type":
            if not isinstance(target, str) or target not in self.types:
                self.refuse(where, "expected one of the types this file declares")
        elif action == "priority":
            if not isinstance(target, str) or target not in self.levels:
                self.refuse(where, "expected one of the priority levels this file maps")
        elif not isinstance(target, str) or not self.is_area_label(target):
            self.refuse(where, "expected one of the area labels this file declares")

    def readiness(self, value):
        body = self.mapping("readiness", value, ("design_required", "require_form_fields", "require_priority"))
        if body is None:
            return
        if "design_required" in body:
            design = self.mapping("readiness.design_required", body["design_required"], ("types", "areas"))
            if design is not None:
                if "types" in design:
                    for index, name in enumerate(self.string_list("readiness.design_required.types",
                                                                  design["types"], self.text)):
                        if name not in self.types:
                            self.refuse("readiness.design_required.types[%d]" % index,
                                        "%r is not a type this file declares" % name)
                if "areas" in design:
                    for index, label in enumerate(self.string_list("readiness.design_required.areas",
                                                                   design["areas"], self.text)):
                        if not self.is_area_label(label):
                            self.refuse("readiness.design_required.areas[%d]" % index,
                                        "%r is not an area label this file declares" % label)
        if "require_form_fields" in body:
            fields = body["require_form_fields"]
            if not isinstance(fields, dict):
                self.refuse("readiness.require_form_fields", "expected an object mapping a type to headings")
            else:
                for name, headings in fields.items():
                    where = "readiness.require_form_fields.%s" % name
                    if name not in self.types:
                        self.refuse(where, "%r is not a type this file declares" % name)
                    self.string_list(where, headings, lambda w, v: self.text(w, v, 200))
        if "require_priority" in body:
            self.flag("readiness.require_priority", body["require_priority"])

    def pilot(self, value):
        body = self.mapping("pilot", value, ("min_issues",))
        if body is None or "min_issues" not in body:
            return
        low, high = PILOT_MIN_ISSUES_BOUNDS
        number = body["min_issues"]
        if isinstance(number, bool) or not isinstance(number, int) or not low <= number <= high:
            self.refuse("pilot.min_issues", "expected an integer from %d to %d" % (low, high))


def check(data):
    """Return `data` with the defaults of the optional keys filled in, or raise ConfigError.

    `data` is the parsed JSON. The result is a new dict; `data` is not changed.
    """
    checker = _Checker(data)
    checker.run()
    if checker.problems:
        raise ConfigError(checker.problems)
    merged = {key: json.loads(json.dumps(default)) for key, default in DEFAULTS.items()}
    merged.update(data)
    for key in NESTED_DEFAULT_KEYS:  # a partial object keeps the defaults of the keys it leaves out
        merged[key] = dict(DEFAULTS[key], **merged[key])
    return merged


def _no_duplicate_keys(pairs):
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ValueError("duplicate key %s" % ", ".join(repr(k) for k in repeated))
    return dict(pairs)


def _refuse_constant(name):
    raise ValueError("%s is not valid JSON" % name)


def parse(text):
    """Parse the file's text and check it; raise ConfigError for malformed JSON or any refusal."""
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys, parse_constant=_refuse_constant)
    except (ValueError, RecursionError) as exc:
        raise ConfigError(["(file): not valid JSON: %s" % exc]) from None
    return check(data)


def _git_environment():
    """The environment for a git call: without the repository-selecting variables a hook or a caller set.

    GIT_DIR, GIT_INDEX_FILE and the like would point git at another repository than `root`, so the
    file would be read from the wrong place. Every other variable, GIT_CONFIG_* included, is kept.
    """
    return {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARIABLES}


def _git(root, *args):
    try:
        done = subprocess.run(("git", "-C", str(root)) + args, capture_output=True, timeout=GIT_TIMEOUT_SECONDS,
                              env=_git_environment())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConfigError(["git: %s" % exc]) from None
    return done


def default_branch(root):
    """The name of origin's default branch, from the local `refs/remotes/origin/HEAD`; ConfigError if unset."""
    done = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    ref = done.stdout.decode("utf-8", "replace").strip()
    if done.returncode != 0 or not ref.startswith("origin/") or len(ref) <= len("origin/"):
        raise ConfigError(["git: cannot determine origin's default branch (refs/remotes/origin/HEAD is not set); "
                           "run `git remote set-head origin -a`, or fetch with a checkout that records it"])
    return ref[len("origin/"):]


def load(root):
    """Read the configuration from `origin/<default>` of the repository at `root`.

    Returns the checked configuration, or None when the default branch has no file (triage is inactive).
    The working tree is never read: an uncommitted or unmerged file does not count.
    """
    ref = "origin/%s" % default_branch(root)
    listed = _git(root, "ls-tree", "--full-tree", ref, "--", CONFIG_PATH)
    if listed.returncode != 0:
        raise ConfigError(["git: cannot read %s" % ref])
    line = listed.stdout.decode("utf-8", "replace").strip()
    if not line:
        return None
    mode, kind, blob_and_path = line.split(None, 2)
    blob = blob_and_path.split(None, 1)[0]
    if kind != "blob" or mode not in ("100644", "100755"):
        raise ConfigError(["%s: expected a regular file, not a link or a directory" % CONFIG_PATH])
    # Ask for the size first, by the blob's id: the id cannot change under us, and git never prints more than
    # a number here, so an oversized file is refused before any of it is read into memory.
    sized = _git(root, "cat-file", "-s", blob)
    size = sized.stdout.strip()
    if sized.returncode != 0 or not size.isdigit():
        raise ConfigError(["git: cannot read %s on %s" % (CONFIG_PATH, ref)])
    if int(size) > MAX_CONFIG_BYTES:
        raise ConfigError(["%s: larger than %d bytes" % (CONFIG_PATH, MAX_CONFIG_BYTES)])
    shown = _git(root, "cat-file", "blob", blob)
    if shown.returncode != 0:
        raise ConfigError(["git: cannot read %s on %s" % (CONFIG_PATH, ref)])
    try:
        return parse(shown.stdout.decode("utf-8"))
    except UnicodeDecodeError:
        raise ConfigError(["%s: not valid UTF-8" % CONFIG_PATH]) from None
