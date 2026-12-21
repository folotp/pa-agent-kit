#!/usr/bin/env python3
"""Run unittest suites in parallel processes, splitting each long module into shards.

Usage: python3 -B tools/workshop/run_tests.py <start-dir>... [--jobs N] [--shard-size N]

Discovery is the same as `python3 -B -m unittest discover -s <start-dir> -p <module> -v` for each
`test_*.py` file directly under each <start-dir>, so the modules keep the import path and the
isolation they have under plain discovery. A first process per start directory lists every
module's tests. A module then runs as ceil(tests / shard-size) shards: each shard is its own
process that loads the module again and runs one contiguous slice of its tests in loader order, so
one slow module no longer bounds the run (#257). The costliest shards start first, estimated from
the module's size.

Each shard's output is printed whole when it finishes, never interleaved. A child writes its result
(the listing, or that the shard finished) to a file of its own, never to the output it shares with
the tests. Exit status: 0 only when every shard finished and passed, so that the shards together
ran every test the listing found once (a test skipped by its class or module fixture counts as
skipped, as under unittest). 1 when any test failed or errored, a shard ended without finishing,
a module changed between the listing and its shard, a module has no test, or a start directory
has no test_*.py module (an empty run must not pass silently).

Contract: the tests must not share fixed paths; each uses its own temporary directory, which is
already the convention of this repository's suites. A class or module fixture (setUpClass,
setUpModule) runs once in each shard that holds one of its tests; slices keep a class together.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import NamedTuple, Optional

SCRIPT = Path(__file__).resolve()


def module_tests(start: str, name: str) -> list[unittest.TestCase]:
    """The tests of one module, in loader order, exactly as `unittest discover -s start -p name` finds them.

    A module that cannot be imported yields one failing placeholder test, as under plain discovery.
    """
    tests, pending = [], [unittest.TestLoader().discover(start, pattern=name)]
    while pending:
        item = pending.pop()
        if isinstance(item, unittest.TestSuite):
            pending.extend(reversed(list(item)))
        else:
            tests.append(item)
    return tests


def list_main(out: str, start: str) -> int:
    """Child mode: write {module: test count} as JSON to out, for every test_*.py directly under start."""
    counts = {p.name: len(module_tests(start, p.name)) for p in sorted(Path(start).glob("test_*.py"))}
    Path(out).write_text(json.dumps(counts))
    return 0


def bounds(index: int, count: int, tests: int) -> range:
    """The positions of shard index of count in a module of `tests` tests: one contiguous slice, so a
    class's tests stay together and its setUpClass runs in as few shards as possible."""
    return range(index * tests // count, (index + 1) * tests // count)


def shard_main(out: str, start: str, name: str, index: int, count: int, expected: int) -> int:
    """Child mode: run one shard of a module, then write the number of tests run to out.

    Refuses when the module no longer has the number of tests the listing found (the listing and
    the shard are separate imports), since the shards would then not partition it.
    """
    tests = module_tests(start, name)
    if len(tests) != expected:
        print(f"run_tests: {name} has {len(tests)} tests, the listing found {expected}")
        return 1
    span = bounds(index, count, expected)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(unittest.TestSuite(tests[span.start:span.stop]))
    Path(out).write_text(str(result.testsRun))
    return 0 if result.wasSuccessful() else 1


class Shard(NamedTuple):
    start: str
    name: str
    index: int
    count: int
    tests: int  # of the whole module, as listed

    @property
    def label(self) -> str:
        return f"{self.start}/{self.name}"


def run_child(args: list[str]) -> tuple[subprocess.CompletedProcess, Optional[str]]:
    """Run this script in a child mode; return the process and what it wrote to its result file
    (None when it wrote nothing, which means it did not finish)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "result")
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), args[0], str(out), *args[1:]],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        return done, out.read_text() if out.exists() else None


def run_shard(shard: Shard) -> tuple[bool, str, float]:
    """Run one shard; it passed only when it exited 0 and finished.

    Finishing catches a shard that ended early with status 0 (os._exit in a test)."""
    began = time.monotonic()
    done, ran = run_child(["--shard", shard.start, shard.name, str(shard.index), str(shard.count), str(shard.tests)])
    output = done.stdout.rstrip("\n")
    if ran is None:
        output += "\nrun_tests: the shard ended before its tests finished"
    return done.returncode == 0 and ran is not None, output, time.monotonic() - began


def positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main() -> int:
    mode, rest = sys.argv[1:2], sys.argv[2:]
    if mode in (["--list"], ["--shard"]):
        # The import path of `python3 -m unittest`: the working directory first, not this script's.
        sys.path[0] = os.getcwd()
        if mode == ["--list"]:
            return list_main(*rest)
        out, start, name, *numbers = rest
        return shard_main(out, start, name, *map(int, numbers))

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("starts", nargs="+", metavar="start", help="directory to discover test_*.py modules in")
    parser.add_argument("--jobs", type=positive, default=os.cpu_count() or 2, help="processes run at once (default: CPU count)")
    parser.add_argument("--shard-size", type=positive, default=6, help="tests per shard of a module (default: 6)")
    args = parser.parse_args()
    began = time.monotonic()

    # One listing process per start directory, as plain discovery would use: two directories may
    # hold modules of the same name. Each directory must hold a module, so a renamed or emptied
    # suite cannot pass unnoticed next to another one.
    modules = []
    for start in args.starts:
        done, listed = run_child(["--list", start])
        counts = json.loads(listed) if done.returncode == 0 and listed is not None else None
        if not counts:
            print(done.stdout, end="")
            reason = "listing its tests failed" if counts is None else "no test_*.py module"
            print(f"run_tests: {start}: {reason}", file=sys.stderr)
            return 1
        modules += [(start, name, n) for name, n in counts.items()]

    failed = {f"{start}/{name}" for start, name, n in modules if n == 0}
    for module in sorted(failed):
        print(f"run_tests: {module} has no test")
    shards = []
    for start, name, n in modules:
        count = math.ceil(n / args.shard_size)
        shards += [Shard(start, name, i, count, n) for i in range(count)]
    # Costliest first, estimated from the module's size per shard.
    shards.sort(key=lambda s: Path(s.start, s.name).stat().st_size / s.count, reverse=True)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = {pool.submit(run_shard, shard): shard for shard in shards}
        for future in as_completed(futures):
            shard = futures[future]
            passed, output, seconds = future.result()
            print(f"== {shard.name} [{shard.index + 1}/{shard.count}] ({seconds:.1f}s): {'ok' if passed else 'FAILED'}")
            print(output, flush=True)
            if not passed:
                failed.add(shard.label)

    total = time.monotonic() - began
    if failed:
        print(f"run_tests: {len(failed)} of {len(modules)} modules failed in {total:.1f}s: {', '.join(sorted(failed))}", file=sys.stderr)
        return 1
    tests = sum(n for _, _, n in modules)
    print(f"run_tests: {len(modules)} modules passed in {total:.1f}s ({tests} tests in {len(shards)} shards)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
