#!/usr/bin/env python3
"""Run tracked Python unittest modules in parallel isolated subprocesses.

Each module executes in its own `python3 -I -S -B` process with the repository
root appended to `sys.path`, so stdlib always beats repo-root shadow files and
ambient PYTHONPATH / PYTHONSTARTUP / venv `.pth` hooks are ignored.

Usage:
  python3 -I -S -B tools/ci/run_python_tests.py <rel_path.py> [...]
Environment:
  UXOR_CHECK_WORKERS  Positive integer worker cap (default: min(cpu_count, 8)).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys

_WORKER_CODE = """import os, sys, unittest
root = os.path.realpath(os.getcwd())
sys.path.append(root)
rel = sys.argv[1]
suite = unittest.TestLoader().loadTestsFromName(rel[:-3].replace("/", "."))
if suite.countTestCases() == 0:
    raise SystemExit(f"python-tool-tests: zero tests loaded from {rel}")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if result.testsRun == 0 or not result.wasSuccessful():
    raise SystemExit(1)
"""


def resolve_worker_count(file_count: int, raw_env: str | None = None) -> int:
    if file_count <= 1:
        return max(0, file_count)
    raw = (os.environ.get("UXOR_CHECK_WORKERS", "") if raw_env is None else raw_env).strip()
    if raw.isascii() and raw.isdigit() and int(raw) >= 1:
        return min(file_count, int(raw))
    return min(file_count, max(1, min(os.cpu_count() or 1, 8)))


def run_test_modules(files: list[str], *, root: str | None = None, workers: int | None = None) -> int:
    unique_files = list(dict.fromkeys(files))
    if not unique_files:
        sys.stderr.write("python-tool-tests: zero tests loaded\n")
        return 1
    bad = [rel for rel in unique_files if not rel.endswith(".py")]
    if bad:
        sys.stderr.write(f"python-tool-tests: non-Python test module(s): {', '.join(bad)}\n")
        return 1

    repo_root = os.path.realpath(os.getcwd() if root is None else root)
    worker_count = resolve_worker_count(len(unique_files)) if workers is None else min(len(unique_files), max(1, workers))

    def run_one(rel: str) -> tuple[str, int, str]:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", _WORKER_CODE, rel],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        return (rel, proc.returncode, (proc.stdout or "") + (proc.stderr or ""))

    def safe_size(rel: str) -> int:
        try:
            return os.path.getsize(os.path.join(repo_root, rel))
        except OSError:
            return 0

    # Schedule largest modules first so the slowest suites start at t=0 and avoid tail stragglers.
    scheduled = sorted(unique_files, key=safe_size, reverse=True)
    if worker_count <= 1:
        results_by_file = {rel: (rc, out) for rel, rc, out in (run_one(r) for r in scheduled)}
    else:
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            results_by_file = {rel: (rc, out) for rel, rc, out in pool.map(run_one, scheduled)}

    failed = 0
    for rel in unique_files:
        rc, output = results_by_file[rel]
        if rc != 0:
            failed += 1
            sys.stderr.write(f"=== FAIL: {rel} (exit {rc}) ===\n{output}\n")
        else:
            sys.stdout.write(f"ok: {rel}\n")

    return 1 if failed else 0


def main(argv: list[str]) -> int:
    return run_test_modules(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
