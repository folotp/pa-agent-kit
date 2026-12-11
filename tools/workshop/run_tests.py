#!/usr/bin/env python3
"""Run a unittest suite with one process per test module, several modules at a time.

Usage: python3 -B tools/workshop/run_tests.py <start-dir> [--jobs N]

Same discovery as `python3 -B -m unittest discover -s <start-dir> -v`, split by module: each
`test_*.py` file under <start-dir> runs as `unittest discover -s <start-dir> -p <file>` in its own
process, so the modules keep the import path and the isolation they have under plain discovery.
The largest files start first, so the slowest modules do not end the run alone (issue #257: the
serial `tests/` suite was about 95 % of `./dev ci`).

CI skip: when PROSE_ONLY_CHANGE=true, the suite is not run and the command exits 0 after saying
so. Only `validate.yml` sets it, from tools/workshop/prose_only.py in its `changes` job; the
aggregate check still requires every other check of `./dev ci` to pass.

Each module's output is printed whole when it finishes, never interleaved. Exit status: 0 when
every module passed, 1 when any module failed or errored, or when no module was found (an empty
run must not pass silently). Contract: the tests must not share fixed paths; each uses its own
temporary directory, which is already the convention of this repository's suites.
"""
import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


def run_module(start: Path, module: Path) -> tuple[Path, int, str, float]:
    began = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(start), "-p", module.name, "-v"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    return module, result.returncode, result.stdout, time.monotonic() - began


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("start", type=Path, help="directory to discover test_*.py modules in")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2, help="modules run at once (default: CPU count)")
    args = parser.parse_args()

    if os.environ.get("PROSE_ONLY_CHANGE") == "true":
        print(f"run_tests: {args.start} skipped: the change is prose-only (tools/workshop/prose_only.py)")
        return 0

    modules = sorted(args.start.glob("test_*.py"), key=lambda p: p.stat().st_size, reverse=True)
    if not modules:
        print(f"run_tests: no test_*.py module in {args.start}", file=sys.stderr)
        return 1

    began = time.monotonic()
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(run_module, args.start, m) for m in modules]
        for future in as_completed(futures):
            module, code, output, seconds = future.result()
            print(f"== {module.name} ({seconds:.1f}s): {'ok' if code == 0 else 'FAILED'}")
            print(output, end="" if output.endswith("\n") else "\n", flush=True)
            if code != 0:
                failed.append(module.name)

    total = time.monotonic() - began
    if failed:
        print(f"run_tests: {len(failed)} of {len(modules)} modules failed in {total:.1f}s: {', '.join(sorted(failed))}", file=sys.stderr)
        return 1
    print(f"run_tests: {len(modules)} modules passed in {total:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
