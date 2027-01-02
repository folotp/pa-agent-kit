"""Loading and checking `.github/issue-triage.json` (ADR 0001 D13 and D15, guide section 4.1).

The file holds a repository's structural choices. It is read from the default branch of `origin`, never
from the working tree, so a change reaches triage only through a reviewed PR. No file means triage is
inactive, which is not an error. Everything else the guide does not allow is refused, and `check` reports
every problem it finds at once so one `validate` run is enough to fix a file.

Failure behaviour: `check` and `parse` raise `ConfigError` (its `problems` lists each refusal) and never
return a partly valid configuration. `load` raises `ConfigError` for a file it cannot read or a default
branch it cannot determine, and returns `None` only when the file is absent from the default branch.
Only `load_remote` and `expand_areas` read GitHub, through the reader they are given; `load` runs read-only
git commands in the repository it is given.
"""

import base64
import binascii
import json
import os
import re
import subprocess

from github_http import AGENT_ACCOUNT, MAX_LOGIN_LENGTH, RequestFailed, is_login

from . import vocabulary

SUPPORTED_VERSIONS = (1,)
CONFIG_PATH = ".github/issue-triage.json"
MAX_CONFIG_BYTES = 64 * 1024          # a configuration larger than this is not a configuration
GIT_TIMEOUT_SECONDS = 20
MAX_LABEL_LENGTH = 50                 # GitHub's limit for a label name
GIT_LOCATION_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                          "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")

MODES = ("propose", "apply")

# Every key the file may hold, with the default that applies when an optional key is absent. `autonomy` is
# the ceiling of what a machine identity may do on its own (D15); `off` allows nothing, and the
# `TRIAGE_AUTONOMY` variable can only lower it. `in_review_status_id` is None when absent: the status
# adapter then decides by definition order (ADR D3).
REQUIRED_KEYS = ("version", "machine_identities", "types", "priority")
DEFAULTS = {
    "mode": "propose",
    "areas": [],
    "autonomy": "off",
    "in_review_status_id": None,
}
KNOWN_KEYS = REQUIRED_KEYS + tuple(DEFAULTS)

CONTROL = re.compile(r"[\x00-\x1f\x7f]")
DIRECTORIES = re.compile(r"[^*/][^*]*/\*")  # `plugins/*`: each directory directly under one path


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
            self.refuse(where, "expected one of %s" % ", ".join('"%s"' % a for a in allowed))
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
        if not is_login(value):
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
        if "machine_identities" in data:
            self.machine_identities(data["machine_identities"])
        if "types" in data:
            self.types_section(data["types"])
        if "priority" in data:
            self.priority(data["priority"])
        if "areas" in data:
            self.areas(data["areas"])
        if "autonomy" in data:
            self.choice("autonomy", data["autonomy"], vocabulary.AUTONOMY_LEVELS)
        if "in_review_status_id" in data:
            self.text("in_review_status_id", data["in_review_status_id"])

    def version(self, value):
        if isinstance(value, bool) or not isinstance(value, int):
            self.refuse("version", "expected an integer")
        elif value not in SUPPORTED_VERSIONS:
            self.refuse("version", "version %d is not supported; accepted: %s"
                        % (value, ", ".join(str(v) for v in SUPPORTED_VERSIONS)))

    def machine_identities(self, value):
        logins = self.string_list("machine_identities", value, self.login)
        for index, login in enumerate(logins):
            if not login.endswith("[bot]") and login.casefold() != AGENT_ACCOUNT:
                self.refuse("machine_identities[%d]" % index, "expected a bot login or %s" % AGENT_ACCOUNT)

    def types_section(self, value):
        if not isinstance(value, dict) or not value:
            self.refuse("types", "expected a non-empty object mapping each type to a category")
            return
        for name, category in value.items():
            if self.text("types key %r" % name, name) is not None:
                self.choice("types.%s" % name, category, vocabulary.CATEGORY_NAMES)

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
        if label.lower() in self.area_labels:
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
        if pattern is not None and pattern.count("{name}") != 1:
            self.refuse(where + ".label_pattern", "must contain {name} exactly once")
        if "from_directories" in area:
            source = self.text(where + ".from_directories", area["from_directories"], 200)
            if source is not None and not DIRECTORIES.fullmatch(source):
                self.refuse(where + ".from_directories", "expected a directory followed by /*, such as plugins/*")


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


def expand_areas(reader, repo, loaded):
    """`loaded` with each area pattern replaced by one area per directory on `repo`'s default branch.

    The judge, the validation of its plan, the writer and the sessions then share one list of real labels
    (#543). Each expanded area has a `label` and a `description` that names its directory. An explicit area
    wins over an expanded one of the same name. A path that does not exist gives no area; any other failed
    read is raised. Without a pattern, nothing is read. `loaded` is not changed.
    """
    if not any("label_pattern" in area for area in loaded["areas"]):
        return loaded
    declared = {area["label"].casefold() for area in loaded["areas"] if "label" in area}
    areas = []
    for area in loaded["areas"]:
        if "label_pattern" not in area:
            areas.append(area)
            continue
        parent = area["from_directories"][:-len("/*")]
        try:
            entries = reader.read("file", repo, path=parent)["items"]
        except RequestFailed as exc:
            if exc.status != 404:
                raise
            entries = []
        if not isinstance(entries, list):
            raise ConfigError(["areas: %s is not a directory" % parent])
        for name in sorted(entry["name"] for entry in entries if entry.get("type") == "dir"):
            label = area["label_pattern"].replace("{name}", name)
            if label.casefold() not in declared:
                declared.add(label.casefold())
                areas.append({"label": label, "description": "Work on %s/%s/" % (parent, name)})
    return dict(loaded, areas=areas)


def load_remote(reader, repo):
    """Read the configuration from `repo`'s default branch through a GitHub reader (`github_read.Reader`).

    The areas come back expanded (`expand_areas`): every one has a `label`.

    The same rules as `load`: None when the file is absent (triage inactive), ConfigError for a link, a
    directory, an oversized or undecodable file, or a refused configuration. GitHub's contents API answers
    a link to a regular file with the target's content, so the entry's type is read from the listing of
    its directory first, and the file read must be that entry (same blob SHA).
    """
    directory, name = CONFIG_PATH.rsplit("/", 1)
    try:
        listing = reader.read("file", repo, path=directory)["items"]
    except RequestFailed as exc:
        if exc.status != 404:
            raise
        listing = []
    if not isinstance(listing, list):
        raise ConfigError(["%s: expected a directory" % directory])
    entry = next((e for e in listing if isinstance(e, dict) and e.get("name") == name), None)
    if entry is None:
        # GitHub also answers 404 for a repository the token cannot see: only a readable repository proves
        # that the file is absent.
        reader.read("repository", repo)
        return None
    if entry.get("type") != "file":
        raise ConfigError(["%s: expected a regular file, not a link or a directory" % CONFIG_PATH])
    item = reader.read("file", repo, path=CONFIG_PATH)["items"]
    if (not isinstance(item, dict) or item.get("type") != "file" or item.get("path") != CONFIG_PATH
            or item.get("sha") != entry.get("sha")):
        raise ConfigError(["%s: expected a regular file, not a link or a directory" % CONFIG_PATH])
    if not isinstance(item.get("size"), int) or item["size"] > MAX_CONFIG_BYTES:
        raise ConfigError(["%s: larger than %d bytes" % (CONFIG_PATH, MAX_CONFIG_BYTES)])
    try:
        loaded = parse(base64.b64decode(item.get("content") or "").decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError):
        raise ConfigError(["%s: not valid base64 or UTF-8" % CONFIG_PATH]) from None
    return expand_areas(reader, repo, loaded)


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
