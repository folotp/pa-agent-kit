"""`.github/issue-triage.json`: loading from the default branch, every key of guide 4.1 and its refusals
(ADR D13). Nothing here calls GitHub: the repository is a scratch clone of a scratch repository."""

import copy
import json
import os
import re
import subprocess
import tempfile
import unittest

from repo_fixtures import clone_local

import triage_support as support
from triage_ids import covers

from issue_triage import config, tables, vocabulary  # noqa: F401  (tables: the sys.path entry is set by triage_support)


def guide_example():
    """The JSON example of guide 4.1, with its `<owner>` placeholder replaced by a login."""
    block = re.search(r"```json\n(.*?)\n```", support.GUIDE.read_text().split("### 4.1", 1)[1], re.S)
    return json.loads(block.group(1).replace("<owner>", "owner"))


def minimal():
    return {
        "version": 1,
        "machine_identities": ["owner-claude[bot]"],
        "types": {"Bug": "defect", "Task": "work"},
        "priority": {"field": "Priority", "levels": {"High": "High", "Low": "Low"}},
    }


def refusals(data):
    try:
        config.check(data)
    except config.ConfigError as exc:
        return exc.problems
    return []


def git(cwd, *args):
    """A git call for building scratch repositories, as unaffected by a hook's GIT_* variables as the code."""
    env = {k: v for k, v in os.environ.items() if k not in config.GIT_LOCATION_VARIABLES}
    subprocess.run(("git", "-C", str(cwd)) + args, check=True, capture_output=True,
                   env=dict(env, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull))


def make_clone(root, files=None, branch="trunk"):
    """A clone whose origin's default branch is `branch` and holds `files` (path -> text)."""
    origin, clone = os.path.join(root, "origin"), os.path.join(root, "clone")
    git(root, "init", "-q", "-b", branch, origin)
    git(origin, "config", "user.email", "t@example.invalid")
    git(origin, "config", "user.name", "t")
    for path, text in (files or {"README.md": "x"}).items():
        full = os.path.join(origin, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as handle:
            handle.write(text)
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "init")
    clone_local(git, root, origin, clone)
    git(clone, "remote", "set-head", "origin", "-a")
    return clone


def run_command(*args, cwd):
    return subprocess.run([str(support.COMMAND), *args], cwd=cwd, capture_output=True, text=True, timeout=30)


class AcceptedConfigurationTest(unittest.TestCase):
    def test_the_guide_example_is_accepted(self):
        loaded = config.check(guide_example())
        self.assertEqual(1, loaded["version"])
        self.assertEqual("propose", loaded["mode"])
        self.assertEqual("off", loaded["autonomy"])

    def test_a_minimal_file_gets_every_default_of_the_guide(self):
        loaded = config.check(minimal())
        self.assertEqual("propose", loaded["mode"])
        self.assertEqual("off", loaded["autonomy"])
        self.assertEqual([], loaded["areas"])
        self.assertEqual(set(config.KNOWN_KEYS), set(loaded))

    def test_checking_does_not_change_its_input_and_defaults_are_not_shared(self):
        data = minimal()
        before = copy.deepcopy(data)
        first = config.check(data)
        first["areas"].append({"label": "x"})
        self.assertEqual(before, data)
        self.assertEqual([], config.check(data)["areas"])

    def test_every_autonomy_level_is_accepted(self):
        for level in vocabulary.AUTONOMY_LEVELS:
            self.assertEqual(level, config.check(dict(minimal(), autonomy=level))["autonomy"])

    def test_both_area_shapes(self):
        data = dict(minimal(), areas=[
            {"label": "area: core", "paths": ["src/"], "description": "Core"},
            {"label_pattern": "area: plugin/{name}", "from_directories": "plugins/*"},
        ])
        self.assertEqual([], refusals(data))


class RefusedConfigurationTest(unittest.TestCase):
    @covers("AT-CC-06")
    def test_an_unknown_key_is_refused_at_every_level(self):
        for data, where in (
            (dict(minimal(), mood="calm"), "mood"),
            (dict(minimal(), areas=[{"label": "a", "color": "red"}]), "areas[0].color"),
            (dict(minimal(), areas=[{"label_pattern": "a/{name}", "from_directories": "d/*", "x": 1}]), "areas[0].x"),
        ):
            self.assertTrue([p for p in refusals(data) if p.startswith(where + ":")], where)

    @covers("AT-CC-06")
    def test_the_keys_of_the_earlier_design_are_refused(self):
        dropped = {
            "legacy_labels": {"bug": {"type": "Bug"}}, "approvers": ["alice"], "schedule": "auto",
            "automatic_writer": "actions", "readiness": {"require_priority": True},
            "approvals": {"enabled": False}, "notify_owner": True, "language": "fr", "pilot": {"min_issues": 5},
        }
        for key, value in dropped.items():
            self.assertEqual(["%s: unknown key" % key], refusals(dict(minimal(), **{key: value})), key)

    @covers("AT-CC-06")
    def test_priority_labels_are_refused_whatever_else_the_priority_holds(self):
        data = minimal()
        data["priority"]["labels"] = {"P1": "High"}
        problems = refusals(data)
        self.assertEqual(["priority.labels: triage uses no priority labels; priority is the owner's field"],
                         [p for p in problems if p.startswith("priority.labels")])

    @covers("AT-CC-06")
    def test_an_autonomy_outside_the_levels_is_refused(self):
        for value in ("max", "HIGH", "", None, True, 1, ["low"]):
            self.assertEqual(1, len(refusals(dict(minimal(), autonomy=value))), value)

    def test_an_area_declared_twice_is_refused_and_names_compare_without_case(self):
        for areas in ([{"label": "a"}, {"label": "a"}], [{"label": "Area: X"}, {"label": "area: x"}]):
            self.assertEqual(1, len(refusals(dict(minimal(), areas=areas))), areas)

    def test_a_login_with_a_trailing_newline_is_refused(self):
        self.assertTrue(refusals(dict(minimal(), machine_identities=["x[bot]\n"])))

    def test_area_paths_differing_only_by_case_are_distinct_but_an_exact_repeat_is_not(self):
        two = dict(minimal(), areas=[{"label": "area: api", "paths": ["src/API/", "src/api/"]}])
        self.assertEqual([], refusals(two))
        again = dict(minimal(), areas=[{"label": "area: api", "paths": ["src/api/", "src/api/"]}])
        self.assertEqual(1, len(refusals(again)))

    def test_two_levels_cannot_share_one_priority_option(self):
        data = minimal()
        data["priority"]["levels"] = {"Urgent": "P1", "High": "p1", "Low": "P3"}
        problems = refusals(data)
        self.assertEqual(1, len(problems))
        self.assertIn("priority.levels.High", problems[0])
        data["priority"]["levels"] = {"Urgent": "P0", "High": "P1", "Low": "P3"}
        self.assertEqual([], refusals(data))

    def test_logins_follow_githubs_hyphen_and_length_rules(self):
        for login in ("alice--x[bot]", "-alice[bot]", "a" * 40 + "[bot]", "x-[bot]", "[bot]", "a b[bot]", "al_ice[bot]",
                      "alice"):
            self.assertTrue(refusals(dict(minimal(), machine_identities=[login])), login)
        for login in ("alice[bot]", "al-ice[bot]", "a" * 39 + "[bot]", "A1-b2-c3[bot]", "folotp-agent", "FOLOTP-AGENT"):
            self.assertEqual([], refusals(dict(minimal(), machine_identities=[login])), login)

    def test_an_unsupported_or_malformed_version_is_refused_and_names_the_accepted_ones(self):
        for version in (0, 2, "1", 1.0, True, None):
            problems = refusals(dict(minimal(), version=version))
            self.assertEqual(1, len(problems), version)
            self.assertTrue(problems[0].startswith("version:"), version)
        self.assertIn("accepted: 1", refusals(dict(minimal(), version=2))[0])

    def test_every_required_key_is_required(self):
        for key in config.REQUIRED_KEYS:
            data = minimal()
            del data[key]
            self.assertEqual(["%s: required key is missing" % key], refusals(data), key)

    def test_one_run_reports_every_problem(self):
        data = dict(minimal(), mode="auto", autonomy="max", machine_identities=["alice"])
        self.assertEqual(3, len(refusals(data)))

    def test_enumerated_values_and_types(self):
        cases = (
            {"mode": "apply "}, {"mode": 1}, {"autonomy": "off "},
            {"in_review_status_id": ""}, {"in_review_status_id": 7}, {"in_review_status_id": " a"},
            {"types": {}}, {"types": {"Bug": "bug"}}, {"types": {"": "defect"}},
            {"priority": {"field": "", "levels": {"High": "High"}}},
            {"priority": {"field": "P", "levels": {"Critical": "X"}}},
            {"priority": {"field": "P", "levels": {}}},
            {"machine_identities": ["alice"]}, {"machine_identities": ["a\nb[bot]"]}, {"machine_identities": "x"},
            {"machine_identities": ["a[bot]", "A[bot]"]},
            {"areas": {"label": "a"}}, {"areas": [{"label": "a", "paths": "src/"}]},
            {"areas": [{"label_pattern": "area:", "from_directories": "p/*"}]},
            {"areas": [{"label_pattern": "{name}{name}", "from_directories": "p/*"}]},
            {"areas": [{"label_pattern": "a/{name}", "from_directories": "plugins"}]},
            {"areas": [{"label_pattern": "a/{name}", "from_directories": "a/*/b/*"}]},
            {"areas": [{"label_pattern": "a/{name}"}]}, {"areas": [{"label": "x" * 51}]},
        )
        for extra in cases:
            self.assertTrue(refusals(dict(minimal(), **extra)), extra)

    def test_the_in_review_status_id_is_optional_and_defaults_to_none(self):
        self.assertFalse(refusals(dict(minimal(), in_review_status_id="PVTSSF_x")))
        self.assertFalse(refusals(minimal()))
        self.assertIsNone(config.DEFAULTS["in_review_status_id"])

    def test_the_top_level_must_be_an_object(self):
        for data in ([], "x", 3, None):
            self.assertEqual(["(file): expected a JSON object"], refusals(data), data)


class ParseTest(unittest.TestCase):
    def test_malformed_json_duplicate_keys_and_non_finite_numbers_are_refused(self):
        for text in ("", "{", '{"version": 1, "version": 1}', '{"version": NaN}', '{"version": Infinity}', "[" * 100000):
            with self.assertRaises(config.ConfigError, msg=text[:20]) as caught:
                config.parse(text)
            self.assertTrue(caught.exception.problems[0].startswith("(file): not valid JSON"), text[:20])

    def test_a_valid_text_parses(self):
        self.assertEqual("apply", config.parse(json.dumps(dict(minimal(), mode="apply")))["mode"])


class LoadFromTheDefaultBranchTest(unittest.TestCase):
    @covers("AT-CC-05")
    def test_no_file_on_the_default_branch_means_inactive(self):
        with tempfile.TemporaryDirectory() as root:
            clone = make_clone(root)
            self.assertIsNone(config.load(clone))
            done = run_command("validate", cwd=clone)
            self.assertEqual((0, ""), (done.returncode, done.stderr))
            self.assertIn("inactive", done.stdout)

    @covers("AT-CC-05")
    def test_a_file_only_in_the_working_tree_does_not_count(self):
        with tempfile.TemporaryDirectory() as root:
            clone = make_clone(root)
            os.makedirs(os.path.join(clone, ".github"))
            with open(os.path.join(clone, config.CONFIG_PATH), "w") as handle:
                json.dump(minimal(), handle)
            self.assertIsNone(config.load(clone))

    def test_the_file_is_read_from_the_default_branch_whatever_the_branch_checked_out(self):
        with tempfile.TemporaryDirectory() as root:
            clone = make_clone(root, {config.CONFIG_PATH: json.dumps(dict(minimal(), mode="apply"))})
            git(clone, "checkout", "-q", "-b", "other")
            os.remove(os.path.join(clone, config.CONFIG_PATH))
            self.assertEqual("apply", config.load(clone)["mode"])

    def test_validate_works_from_a_subdirectory_and_names_the_refusals(self):
        with tempfile.TemporaryDirectory() as root:
            bad = dict(minimal(), legacy_labels={})
            clone = make_clone(root, {config.CONFIG_PATH: json.dumps(bad), "src/a.txt": "x"})
            done = run_command("validate", cwd=os.path.join(clone, "src"))
            self.assertEqual(1, done.returncode)
            self.assertEqual("", done.stdout)
            self.assertIn("legacy_labels", done.stderr)

    def test_a_repository_without_a_remote_head_is_refused_not_guessed(self):
        with tempfile.TemporaryDirectory() as root:
            git(root, "init", "-q", "-b", "main", os.path.join(root, "r"))
            with self.assertRaises(config.ConfigError) as caught:
                config.load(os.path.join(root, "r"))
            self.assertIn("default branch", caught.exception.problems[0])

    def test_a_link_or_an_oversized_file_on_the_default_branch_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            clone = make_clone(root, {config.CONFIG_PATH: " " * (config.MAX_CONFIG_BYTES + 1)})
            with self.assertRaises(config.ConfigError) as caught:
                config.load(clone)
            self.assertIn("larger than", caught.exception.problems[0])
        with tempfile.TemporaryDirectory() as root:
            # The size is read before the content, so an oversized file is refused without being captured.
            clone = make_clone(root, {config.CONFIG_PATH: "x" * (config.MAX_CONFIG_BYTES * 20)})
            calls = []
            real = config._git
            config._git = lambda r, *args: (calls.append(args[:2]), real(r, *args))[1]
            try:
                with self.assertRaises(config.ConfigError):
                    config.load(clone)
            finally:
                config._git = real
            self.assertNotIn(("cat-file", "blob"), calls)
        with tempfile.TemporaryDirectory() as root:
            origin = os.path.join(root, "o")
            git(root, "init", "-q", "-b", "trunk", origin)
            git(origin, "config", "user.email", "t@example.invalid")
            git(origin, "config", "user.name", "t")
            os.makedirs(os.path.join(origin, ".github"))
            os.symlink("elsewhere.json", os.path.join(origin, config.CONFIG_PATH))
            git(origin, "add", "-A")
            git(origin, "commit", "-q", "-m", "link")
            clone_local(git, root, origin, os.path.join(root, "c"))
            git(os.path.join(root, "c"), "remote", "set-head", "origin", "-a")
            with self.assertRaises(config.ConfigError) as caught:
                config.load(os.path.join(root, "c"))
            self.assertIn("regular file", caught.exception.problems[0])


class HookEnvironmentTest(unittest.TestCase):
    def test_a_hooks_git_location_variables_do_not_redirect_the_read(self):
        with tempfile.TemporaryDirectory() as root:
            clone = make_clone(root, {config.CONFIG_PATH: json.dumps(minimal())})
            other = os.path.join(root, "other")
            git(root, "init", "-q", other)
            saved = {k: os.environ.get(k) for k in ("GIT_DIR", "GIT_INDEX_FILE")}
            os.environ["GIT_DIR"] = os.path.join(other, ".git")
            os.environ["GIT_INDEX_FILE"] = os.path.join(other, ".git", "index")
            try:
                self.assertEqual(1, config.load(clone)["version"])
            finally:
                for key, value in saved.items():
                    os.environ.pop(key, None)
                    if value is not None:
                        os.environ[key] = value


class ValidateCommandTest(unittest.TestCase):
    def write(self, scratch, data):
        path = os.path.join(scratch, "c.json")
        with open(path, "w") as handle:
            handle.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_a_valid_file_is_accepted_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = self.write(scratch, minimal())
            done = run_command("validate", path, cwd=scratch)
            self.assertEqual((0, ""), (done.returncode, done.stderr))
            self.assertIn("valid:", done.stdout)
            self.assertEqual(["c.json"], os.listdir(scratch))

    def test_a_refused_file_exits_1_and_lists_each_refusal_on_stderr(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = self.write(scratch, dict(minimal(), mood=1, legacy_labels={}))
            done = run_command("validate", path, cwd=scratch)
            self.assertEqual((1, ""), (done.returncode, done.stdout))
            self.assertEqual(2, done.stderr.count("\n  - "))

    def test_a_missing_directory_or_binary_file_is_refused_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as scratch:
            binary = os.path.join(scratch, "b.json")
            with open(binary, "wb") as handle:
                handle.write(b"\xff\xfe")
            for target in (os.path.join(scratch, "missing.json"), scratch, binary):
                done = run_command("validate", target, cwd=scratch)
                self.assertEqual(1, done.returncode, target)
                self.assertNotIn("Traceback", done.stderr)

    def test_a_flag_or_a_non_regular_file_is_refused_without_blocking(self):
        done = run_command("validate", "--help", cwd=".")
        self.assertEqual((2, ""), (done.returncode, done.stdout))
        with tempfile.TemporaryDirectory() as scratch:
            fifo = os.path.join(scratch, "pipe")
            os.mkfifo(fifo)
            done = run_command("validate", fifo, cwd=scratch)
            self.assertEqual(1, done.returncode)
            self.assertIn("not a regular file", done.stderr)

    def test_a_symlink_to_a_valid_file_is_refused_like_a_committed_link(self):
        with tempfile.TemporaryDirectory() as scratch:
            real = self.write(scratch, minimal())
            link = os.path.join(scratch, "link.json")
            os.symlink(real, link)
            done = run_command("validate", link, cwd=scratch)
            self.assertEqual((1, ""), (done.returncode, done.stdout))
            self.assertIn("not a regular file", done.stderr)
            self.assertEqual(0, run_command("validate", real, cwd=scratch).returncode)

    def test_two_paths_are_a_usage_error(self):
        done = run_command("validate", "a", "b", cwd=".")
        self.assertEqual(2, done.returncode)
        self.assertIn("Usage", done.stderr)


if __name__ == "__main__":
    unittest.main()
