"""The cases of tools/ci/release_timings.py: release checks' timings against the baseline and --record.

Run: python3 -m unittest tools/tests/test_release_timings.py
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.ci.release_timings import baseline, markdown, metrics_of  # noqa: E402
from tools.monthly.timings import gather  # noqa: E402

SCRIPT = REPO_ROOT / "tools/ci/release_timings.py"


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", "")},
        check=False,
    )


def _report(runs: list[tuple[str, list[dict]]]) -> dict:
    return {
        "config": {"version": "1.58.2", "projects": []},
        "suites": [
            {
                "title": "f",
                "file": "f",
                "specs": [
                    {
                        "title": "t",
                        "file": "f",
                        "line": 1,
                        "ok": True,
                        "tests": [
                            {
                                "projectName": "smoke",
                                "status": "expected",
                                "annotations": [],
                                "results": [
                                    {"status": status, "annotations": annotations}
                                    for status, annotations in runs
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }


def _timing(step: str, duration_ms: int | float, inp_ms: int | float | None, metrics: dict | None = None) -> dict:
    payload: dict = {"step": step, "durationMs": duration_ms, "inpMs": inp_ms}
    if metrics is not None:
        payload["metrics"] = metrics
    return {"type": "timing", "description": json.dumps(payload)}


def _five_runs(ms_values: list[int | float]) -> dict:
    inps = (24, 16, 40, 24, 32)
    return _report(
        [
            ("passed", [_timing("table sort", value, inps[i % 5], {"tbtMs": value / 10, "layoutMs": 2})])
            for i, value in enumerate(ms_values)
        ]
    )


class ReleaseTimingsTest(unittest.TestCase):
    def scratch(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="release-timings-"))
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def test_each_metrics_median_excludes_failed_runs(self) -> None:
        with_failure = _five_runs([100, 90, 300, 110, 120])
        with_failure["suites"][0]["specs"][0]["tests"][0]["results"].append(
            {"status": "failed", "annotations": [_timing("table sort", 9999, 999, {"tbtMs": 999, "layoutMs": 99})]}
        )
        steps = gather([with_failure])["steps"]
        self.assertEqual(
            metrics_of(steps["table sort"]),
            {
                "durationMs": {"median": 110, "spread": 20, "runs": 5},
                "inpMs": {"median": 24, "spread": 8, "runs": 5},
                "layoutMs": {"median": 2, "spread": 0, "runs": 5},
                "tbtMs": {"median": 11, "spread": 2, "runs": 5},
            },
        )

    def test_report_compares_against_baseline_and_never_fails_on_a_number(self) -> None:
        current = gather([_five_runs([200, 210, 190, 205, 195])])
        base = baseline(gather([_five_runs([100, 90, 300, 110, 120])]), {"commit": "abcdef1234567890", "date": "2026-10-10"})
        text = markdown(current, base)
        self.assertRegex(text, r"Baseline: commit `abcdef123456`, 2026-10-10\.")
        self.assertRegex(text, r"\| table sort \| duration \| 5 \| 200 ms \| 110 ms \| \+90 ms \(\+82%\) \| 20 ms \|")
        self.assertRegex(text, r"\| table sort \| layout \| 5 \| 2 ms \| 2 ms \| 0 ms \(0%\) \| 0 ms \|")

        directory = self.scratch()
        (directory / "results.json").write_text(json.dumps(_five_runs([900, 900, 900, 900, 900])), encoding="utf-8")
        (directory / "baseline.json").write_text(json.dumps(base), encoding="utf-8")
        result = _run_cli(["--baseline", str(directory / "baseline.json"), "--out", str(directory), str(directory / "results.json")])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(
            (directory / "release-timings.md").read_text(encoding="utf-8"),
            r"\| table sort \| duration \| 5 \| 900 ms \| 110 ms \| \+790 ms",
        )

    def test_without_baseline_reports_metrics_and_names_missing_steps(self) -> None:
        directory = self.scratch()
        (directory / "results.json").write_text(json.dumps(_five_runs([10, 10, 10, 10, 10])), encoding="utf-8")
        missing = _run_cli(["--baseline", str(directory / "nope.json"), str(directory / "results.json")])
        self.assertEqual(missing.returncode, 0, missing.stderr)
        self.assertRegex(missing.stdout, r"No baseline to compare with \(.*nope\.json does not exist\)")
        self.assertRegex(missing.stdout, r"\| table sort \| duration \| 5 \| 10 ms \| — \| — \| — \|")

        base = {"commit": "c", "date": "d", "steps": {"old step": {"durationMs": {"median": 1, "spread": 0, "runs": 5}}}}
        self.assertRegex(
            markdown(gather([_five_runs([10, 10, 10, 10, 10])]), base),
            r"In the baseline, not timed in this run: old step\.",
        )

    def test_record_writes_baseline_with_commit_date_and_spread(self) -> None:
        directory = self.scratch()
        (directory / "results.json").write_text(json.dumps(_five_runs([100, 90, 300, 110, 120])), encoding="utf-8")
        result = _run_cli(
            [
                "--record",
                str(directory / "perf/baseline.json"),
                "--commit",
                "abc",
                "--date",
                "2026-10-10",
                str(directory / "results.json"),
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads((directory / "perf/baseline.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["commit"], "abc")
        self.assertEqual(saved["date"], "2026-10-10")
        self.assertEqual(saved["steps"]["table sort"]["durationMs"], {"median": 110, "spread": 20, "runs": 5})
        self.assertEqual(saved["steps"]["table sort"]["inpMs"], {"median": 24, "spread": 8, "runs": 5})

    def test_empty_timings_bad_usage_and_unreadable_baseline_exit_codes(self) -> None:
        directory = self.scratch()
        (directory / "results.json").write_text(json.dumps(_report([("passed", [])])), encoding="utf-8")
        empty = _run_cli([str(directory / "results.json")])
        self.assertEqual(empty.returncode, 1)
        self.assertRegex(empty.stderr, r"no timing")
        self.assertEqual(_run_cli([]).returncode, 64)
        self.assertEqual(_run_cli(["--baseline"]).returncode, 64)
        (directory / "bad.json").write_text("{", encoding="utf-8")
        (directory / "ok.json").write_text(json.dumps(_five_runs([1, 1, 1, 1, 1])), encoding="utf-8")
        self.assertEqual(_run_cli(["--baseline", str(directory / "bad.json"), str(directory / "ok.json")]).returncode, 64)
        for value in ("nope", "0", "-1", "2.5", "Infinity", ""):
            with self.subTest(min_runs=value):
                bad = _run_cli(["--record", str(directory / "never.json"), "--min-runs", value, str(directory / "ok.json")])
                self.assertEqual(bad.returncode, 64, f"--min-runs {value!r}: {bad.stdout}{bad.stderr}")
                self.assertFalse((directory / "never.json").exists())

    def test_different_timing_harness_is_not_compared(self) -> None:
        directory = self.scratch()
        (directory / "results.json").write_text(json.dumps(_five_runs([200, 200, 200, 200, 200])), encoding="utf-8")
        old = baseline(gather([_five_runs([100, 100, 100, 100, 100])]), {"commit": "abcdef1234567890", "date": "2026-10-10"})
        old["harness"] = 1
        (directory / "old.json").write_text(json.dumps(old), encoding="utf-8")
        result = _run_cli(["--baseline", str(directory / "old.json"), str(directory / "results.json")])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(
            result.stdout,
            r"No baseline to compare with \(.*old\.json was recorded with timing harness 1, this run uses 2: record it again\)",
        )
        self.assertNotRegex(result.stdout, r"\| 100 ms \|")

        recorded = directory / "new.json"
        self.assertEqual(_run_cli(["--record", str(recorded), "--commit", "abc", str(directory / "results.json")]).returncode, 0)
        self.assertEqual(json.loads(recorded.read_text(encoding="utf-8"))["harness"], 2)
        self.assertRegex(_run_cli(["--baseline", str(recorded), str(directory / "results.json")]).stdout, r"Baseline: commit `abc`")

    def test_record_refuses_partial_baseline(self) -> None:
        directory = self.scratch()
        three = _report([("passed", [_timing("table sort", value, 20)]) for value in (100, 100, 100)])
        (directory / "three.json").write_text(json.dumps(three), encoding="utf-8")
        few = _run_cli(["--record", str(directory / "few.json"), "--commit", "abc", str(directory / "three.json")])
        self.assertEqual(few.returncode, 2, few.stdout + few.stderr)
        self.assertRegex(few.stderr, r"table sort: 3 runs of durationMs, 5 needed")
        self.assertFalse((directory / "few.json").exists())

        base = baseline(gather([_five_runs([100, 100, 100, 100, 100])]), {"commit": "abc", "date": "2026-10-10"})
        base["steps"]["dashboard back"] = base["steps"]["table sort"]
        (directory / "base.json").write_text(json.dumps(base), encoding="utf-8")
        (directory / "five.json").write_text(json.dumps(_five_runs([100, 100, 100, 100, 100])), encoding="utf-8")
        missing = _run_cli(
            [
                "--baseline",
                str(directory / "base.json"),
                "--record",
                str(directory / "partial.json"),
                "--commit",
                "abc",
                str(directory / "five.json"),
            ]
        )
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)
        self.assertRegex(missing.stderr, r"dashboard back: in the baseline, not timed")
        self.assertFalse((directory / "partial.json").exists())

        old = {**base, "harness": 1}
        (directory / "old.json").write_text(json.dumps(old), encoding="utf-8")
        old_missing = _run_cli(
            [
                "--baseline",
                str(directory / "old.json"),
                "--record",
                str(directory / "old-partial.json"),
                "--commit",
                "abc",
                str(directory / "five.json"),
            ]
        )
        self.assertEqual(old_missing.returncode, 2, old_missing.stdout + old_missing.stderr)
        self.assertRegex(old_missing.stderr, r"dashboard back: in the baseline, not timed")
        self.assertFalse((directory / "old-partial.json").exists())

        self.assertEqual(_run_cli(["--record", str(directory / "ok.json"), "--commit", "abc", str(directory / "five.json")]).returncode, 0)
        self.assertEqual(json.loads((directory / "ok.json").read_text(encoding="utf-8"))["steps"]["table sort"]["durationMs"]["runs"], 5)


if __name__ == "__main__":
    unittest.main()
