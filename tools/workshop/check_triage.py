#!/usr/bin/env python3
"""The offline checks of issue triage that `./dev check` runs (ADR 0001, D1 and D17).

Three checks, each printing one line per finding, all run before the exit status is chosen:

1. Traceability: every scenario ID of harness/docs/issue-triage-acceptance.md has a test that cites it
   (`@covers`, tests/triage_ids.py) or a `pending` entry (tests/triage_pending.py); a citation of an
   unknown ID, an ID both covered and pending, a duplicate or malformed ID, and a malformed pending
   session are failures.
2. The guide: the tables of harness/issue-triage.md equal the constants of harness/lib/issue_triage.
3. The fast subset: the triage unit tests (tests/test_issue_triage_*.py) pass.

It prints the IDs with a passing test out of the total, and the pending IDs by session. It contacts
nothing and writes nothing.

Usage: check_triage.py [--no-tests] [--root DIR]
  --no-tests  skip check 3 (the tests of this script use it)
  --root DIR  read the documents and tests below DIR instead of this repository (the tests of this script)
"""

import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True  # the package under harness/lib is core: leave no __pycache__ in it
sys.path.insert(0, str(ROOT / "harness" / "lib"))
from issue_triage import guide, tables  # noqa: E402

ACCEPTANCE = Path("harness/docs/issue-triage-acceptance.md")
GUIDE = Path("harness/issue-triage.md")
TESTS = Path("tests")
PENDING = TESTS / "triage_pending.py"
SECTIONS = ("CC", "SN", "CL", "DR", "SM", "CD", "TR", "PA", "AC", "CO", "BA")  # the acceptance list's section codes
ID = re.compile(r"^AT-(?:%s)-\d{2,3}$" % "|".join(SECTIONS))
SESSION = re.compile(r"^S\d+\.\d+$")  # the plan owns which sessions exist
TEST_GLOB = "test_issue_triage_*.py"


def acceptance_ids(text):
    """Return `(ids, problems)`: the live scenario IDs of the acceptance document, in order.

    A scenario row whose expected result starts with "Retired" keeps its ID reserved but is not listed.
    """
    ids, problems, seen = [], [], set()
    for header, rows in tables.find_tables(text):
        if header[:1] != ["ID"]:
            if "Scenario" in header:
                problems.append("acceptance: a scenario table without an ID column (header %r)" % header)
            continue
        for row in rows:
            if not ID.match(row[0]):
                problems.append("acceptance: malformed ID %r" % row[0])
            elif row[0] in seen:
                problems.append("acceptance: duplicate ID %s" % row[0])
            else:
                seen.add(row[0])
                if not row[-1].startswith("Retired"):
                    ids.append(row[0])
    return ids, problems


def _string_args(call):
    return [a.value for a in call.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]


def _calls(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name:
            yield node


def _covers_decorations(tree):
    """Yield `(call, decorates_a_test)` for every `covers(...)` call of `tree`.

    A call counts only as a decorator of a `test*` function or of a class, since a call on a helper or
    anywhere else proves nothing.
    """
    decorators = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            runnable = isinstance(node, ast.ClassDef) or node.name.startswith("test")
            for decorator in node.decorator_list:
                decorators.add((decorator, runnable))
    marked = {id(d): ok for d, ok in decorators}
    for call in _calls(tree, "covers"):
        yield call, marked.get(id(call), False)


def covered_ids(root):
    """Return `({id: [file, …]}, problems)` from the `covers(...)` decorators of tests/test_issue_triage_*.py."""
    found, problems = {}, []
    for path in sorted((root / TESTS).glob(TEST_GLOB)):
        for call, on_a_test in _covers_decorations(ast.parse(path.read_text(), str(path))):
            if not on_a_test:
                problems.append("%s:%d: covers() must decorate a test_* function or a test class" % (path.name, call.lineno))
            elif len(_string_args(call)) != len(call.args):
                problems.append("%s:%d: covers() takes string literals only" % (path.name, call.lineno))
            else:
                for id_ in _string_args(call):
                    found.setdefault(id_, []).append(path.name)
    return found, problems


def pending_ids(root):
    """Return `({id: session}, problems)` from the `pending(session, ids…)` calls of tests/triage_pending.py."""
    found, problems = {}, []
    path = root / PENDING
    for call in _calls(ast.parse(path.read_text(), str(path)), "pending"):
        args = _string_args(call)
        if len(args) != len(call.args) or not args or not SESSION.match(args[0]):
            problems.append("%s:%d: pending() takes a session like S2.1, then ID strings" % (path.name, call.lineno))
            continue
        for id_ in args[1:]:
            if id_ in found:
                problems.append("%s:%d: %s is pending twice" % (path.name, call.lineno, id_))
            found[id_] = args[0]
    return found, problems


def traceability(root):
    """Return `(problems, covered, pending_by_session, total)`; the pure part of check 1."""
    ids, problems = acceptance_ids((root / ACCEPTANCE).read_text())
    covered, more = covered_ids(root)
    pending, more2 = pending_ids(root)
    problems += more + more2
    known = set(ids)
    for id_ in sorted(known - covered.keys() - pending.keys()):
        problems.append("%s has neither a test (@covers) nor a pending entry" % id_)
    for id_ in sorted(covered.keys() - known):
        problems.append("%s cites %s, which is not an acceptance ID" % (", ".join(covered[id_]), id_))
    for id_ in sorted(pending.keys() - known):
        problems.append("%s: pending %s is not an acceptance ID" % (PENDING.name, id_))
    for id_ in sorted(covered.keys() & pending.keys() & known):
        problems.append("%s is covered by %s and still pending for %s" % (id_, ", ".join(covered[id_]), pending[id_]))
    by_session = {}
    for id_ in ids:
        if id_ in pending and id_ not in covered:
            by_session.setdefault(pending[id_], []).append(id_)
    return problems, [i for i in ids if i in covered], by_session, len(ids)


def run_fast_tests(root):
    """Run the triage unit tests; return their combined output when they fail, else None.

    This is the subset of the `unit-tests` check of harness.toml (the same `unittest discover`), so
    `./dev check` stays fast; `./dev ci` runs the whole suite.
    """
    done = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", TEST_GLOB],
                          cwd=root, capture_output=True, text=True)
    return None if done.returncode == 0 else done.stdout + done.stderr


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--no-tests", action="store_true", help="skip the fast subset (check 3)")
    args.add_argument("--root", type=Path, default=ROOT, help="repository root to check")
    options = args.parse_args(argv)
    root = options.root
    problems, covered, by_session, total = traceability(root)
    problems += ["guide: " + line for line in guide.compare((root / GUIDE).read_text())]
    failure = None if options.no_tests else run_fast_tests(root)
    for line in problems:
        print("check_triage: " + line)
    if failure:
        print("check_triage: the triage unit tests fail:\n" + failure.rstrip())
    if problems or failure:
        return 1
    suffix = "" if options.no_tests else " passing"
    print("%-12s %d/%d acceptance IDs have a%s test" % ("triage", len(covered), total, suffix))
    print("%-12s pending by session: %s" % ("", ", ".join("%s %d" % (s, len(v)) for s, v in sorted(
        by_session.items(), key=lambda kv: [int(n) for n in kv[0][1:].split(".")])) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
