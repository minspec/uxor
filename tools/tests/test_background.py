"""The cases of tools/ci/background.py: a command started in the background of a CI job,
and waited for later, with its failure, a timeout or a missing start reported instead of read as done.

Run: python3 -m unittest tools/tests/test_background.py
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools/ci/background.py"


def _run(scratch_dir: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
    output_file = scratch_dir / "github-output"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env={**os.environ, "RUNNER_TEMP": str(scratch_dir), "GITHUB_OUTPUT": str(output_file)},
        check=False,
    )
    outputs: dict[str, str] = {}
    if output_file.exists():
        text = output_file.read_text(encoding="utf-8").strip()
        if text:
            for line in text.split("\n"):
                key, _, value = line.partition("=")
                outputs[key] = value
    return proc, outputs


class BackgroundTest(unittest.TestCase):
    def scratch(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="background-"))
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def test_command_that_succeeds_reports_run_and_wait_durations(self) -> None:
        scratch_dir = self.scratch()
        started, _ = _run(scratch_dir, "start", "pull", "--", "sh", "-c", "echo pulled; sleep 1")
        self.assertEqual(started.returncode, 0, started.stderr)
        waited, outputs = _run(scratch_dir, "wait", "pull", "--timeout", "30")
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.assertRegex(waited.stdout, r"pulled", "the command output is shown")
        self.assertGreaterEqual(int(outputs["pull-seconds"]), 1, str(outputs))
        self.assertGreaterEqual(int(outputs["pull-wait-seconds"]), 0, str(outputs))

    def test_start_returns_before_the_command_ends(self) -> None:
        scratch_dir = self.scratch()
        begin = time.monotonic()
        started, _ = _run(scratch_dir, "start", "slow", "--", "sleep", "30")
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertLess(time.monotonic() - begin, 2.0, "start did not wait for the command")
        # Stop the detached process group cleanly without waiting 30 s.
        _run(scratch_dir, "wait", "slow", "--timeout", "0")

    def test_command_that_fails_exits_with_its_status_and_output(self) -> None:
        scratch_dir = self.scratch()
        _run(scratch_dir, "start", "pull", "--", "sh", "-c", 'echo "manifest unknown" >&2; exit 3')
        waited, _ = _run(scratch_dir, "wait", "pull", "--timeout", "30")
        self.assertEqual(waited.returncode, 3)
        self.assertRegex(waited.stdout, r"::error::.*pull.*exit status 3")
        self.assertRegex(waited.stdout, r"manifest unknown")

    def test_command_that_does_not_finish_in_time_fails_bounded(self) -> None:
        scratch_dir = self.scratch()
        _run(scratch_dir, "start", "stuck", "--", "sleep", "30")
        begin = time.monotonic()
        waited, _ = _run(scratch_dir, "wait", "stuck", "--timeout", "1")
        self.assertNotEqual(waited.returncode, 0)
        self.assertLess(time.monotonic() - begin, 10.0, "the wait is bounded")
        self.assertRegex(waited.stdout, r"::error::.*stuck.*did not finish in 1 s")

    def test_command_that_cannot_be_run_fails_never_a_pass(self) -> None:
        scratch_dir = self.scratch()
        _run(scratch_dir, "start", "missing", "--", "no-such-command-uxor")
        waited, _ = _run(scratch_dir, "wait", "missing", "--timeout", "30")
        self.assertNotEqual(waited.returncode, 0)
        self.assertRegex(waited.stdout, r"::error::")

    def test_wait_for_command_never_started_exits_2(self) -> None:
        scratch_dir = self.scratch()
        waited, _ = _run(scratch_dir, "wait", "never", "--timeout", "1")
        self.assertEqual(waited.returncode, 2)
        self.assertRegex(waited.stdout, r"::warning::.*never.*not started")

    def test_usage_error_exits_64(self) -> None:
        scratch_dir = self.scratch()
        self.assertEqual(_run(scratch_dir, "start", "x")[0].returncode, 64, "no command")
        self.assertEqual(_run(scratch_dir, "start", "../x", "--", "true")[0].returncode, 64, "a name that is not a plain word")
        self.assertEqual(_run(scratch_dir, "wait", "x", "--timeout", "soon")[0].returncode, 64, "a timeout that is not a number")
        self.assertEqual(_run(scratch_dir, "other")[0].returncode, 64)


if __name__ == "__main__":
    unittest.main()
