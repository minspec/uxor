"""The runner's public CLI, with a local test host and a stand-in for Playwright. No dependency downloads.

Run: python3 -B -m unittest tools/tests/test_planted_faults.py
"""

import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER = REPO_ROOT / "tools/plant-fault.py"
CATALOG = REPO_ROOT / "config/tests/planted-faults.json"
IDS = [
    "calendar-select-nothing",
    "calendar-change-twice",
    "calendar-silent-removal",
    "dropzone-remove-name",
    "popover-escape-focus",
    "data-table-status-short",
    "data-table-live-selection",
    "data-table-live-status-short",
    "data-table-page-link-next",
    "dropdown-disconnect-leak",
    "dropdown-close-leak",
    "modal-not-modal",
    "drawer-not-modal",
    "theme-after-first-paint",
    "lab-link-full-load",
    "sidebar-not-permanent",
    "toast-region-not-permanent",
    "importmap-not-reload-tracked",
    "copy-button-stale-fallback",
    "dialog-stream-rebind",
]


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def _write_executable(directory: Path, name: str, source: str) -> None:
    path = directory / name
    path.write_text(source, encoding="utf-8")
    os.chmod(path, 0o755)


class PlantedFaultsTest(unittest.TestCase):
    def test_all_named_faults_still_match_their_sources_exactly_once(self) -> None:
        faults = _loads_strict_json(CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(sorted(faults.keys()), sorted(IDS))
        self.assertEqual(len(faults["theme-after-first-paint"]["edits"]), 2)
        self.assertEqual(len(faults["dialog-stream-rebind"]["edits"]), 2)
        for name, fault in faults.items():
            for edit in fault["edits"]:
                source = (REPO_ROOT / edit["path"]).read_text(encoding="utf-8")
                self.assertEqual(source.count(edit["search"]), 1, name)
                self.assertNotEqual(edit["search"], edit["replace"], name)
            if "expect" in fault:
                expect = fault["expect"]
                self.assertIsInstance(expect["test"], str, f"{name}: expect.test")
                self.assertGreater(len(expect["test"]), 0, f"{name}: expect.test non-empty")
                self.assertIsInstance(expect["assertion"], str, f"{name}: expect.assertion")
                self.assertGreater(len(expect["assertion"]), 0, f"{name}: expect.assertion non-empty")

    def test_served_confirmation_gates_playwright_propagates_failures_and_preserves_checkout(self) -> None:
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="uxor-fault-test-")))
        repo = directory / "occupied"
        scratch = directory / "scratch"
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        scratch.mkdir()

        clone = subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--", str(REPO_ROOT), str(repo)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(clone.returncode, 0, clone.stderr)

        occupied = repo / "test-host/templates/base.html.twig"
        occupied.write_text("in-progress work that must survive\n", encoding="utf-8")

        _write_executable(
            bin_dir,
            "composer",
            """#!/bin/sh
set -eu
cat >public/index.php <<'PHP'
<?php
if (str_starts_with($_SERVER['REQUEST_URI'], '/lab/data-table-frame')) {
    echo '<a href="?sort=name&amp;page=3" aria-label="Page 3">3</a>',
         '<a aria-label="Page 2" class="pagination" href="?sort=name&amp;page=', getenv('SERVED_PAGE'), '">2</a>';
    return;
}
$layout = file_get_contents(__DIR__.'/../templates/base.html.twig');
echo getenv('SERVE_STALE') ? 'old page' : str_replace("{{ path('app_lab') }}", '/lab', $layout);
PHP
printf '%s\\n' '<?php' > bin/console
""",
        )
        _write_executable(
            bin_dir,
            "npm",
            """#!/bin/sh
set -eu
mkdir -p node_modules/.bin
cat >node_modules/.bin/playwright <<'PLAYWRIGHT'
#!/bin/sh
printf '%s\\n' "$TEST_HOST_URL" "$@" > "$PLANT_TEST_ARGS"
if [ -n "$WAIT_FOR_SIGNAL" ]; then exec sleep 60; fi
exit 19
PLAYWRIGHT
chmod +x node_modules/.bin/playwright
""",
        )

        log = directory / "args"
        base_env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
            "TMPDIR": str(scratch),
            "PLANT_TEST_ARGS": str(log),
            "TEST_HOST_URL": "https://occupied.invalid",
        }
        cmd = [sys.executable, "-B", str(RUNNER), "lab-link-full-load", "--", "tests/e2e/smoke.spec.ts", "--retries=0"]

        for stale in (True, False):
            result = subprocess.run(
                cmd,
                cwd=repo,
                text=True,
                capture_output=True,
                timeout=25,
                env={**base_env, "SERVE_STALE": "1" if stale else ""},
                check=False,
            )
            output = result.stdout + result.stderr
            if stale:
                self.assertRegex(output, re.compile(r"not served", re.IGNORECASE))
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(log.exists())
            else:
                confirmed = re.search(r"Confirmed the planted fault at (http://127\.0\.0\.1:\d+)$", output, re.MULTILINE)
                self.assertIsNotNone(confirmed, output)
                assert confirmed is not None
                self.assertEqual(result.returncode, 19, output)
                self.assertEqual(
                    log.read_text(encoding="utf-8").strip().split("\n"),
                    [confirmed.group(1), "test", "tests/e2e/smoke.spec.ts", "--retries=0"],
                )
            self.assertEqual(occupied.read_text(encoding="utf-8"), "in-progress work that must survive\n")
            self.assertEqual(os.listdir(scratch), [])

        # Page 3 may already exist on the clean page. Only the destination of the Page 2 link proves this mutation.
        for page, flags, status, message in (
            ("2", [], 1, re.compile(r"planted fault is not served", re.IGNORECASE)),
            ("3", [], 0, re.compile(r"confirmed the planted fault", re.IGNORECASE)),
            ("2", ["--baseline"], 0, re.compile(r"confirmed the clean baseline", re.IGNORECASE)),
            ("3", ["--baseline"], 1, re.compile(r"marker already served in the clean baseline", re.IGNORECASE)),
        ):
            result = subprocess.run(
                [sys.executable, "-B", str(RUNNER), "data-table-page-link-next", "--confirm-only", *flags],
                cwd=repo,
                text=True,
                capture_output=True,
                timeout=25,
                env={**base_env, "SERVED_PAGE": page},
                check=False,
            )
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, status, output)
            self.assertRegex(output, message)

        log.unlink()
        proc = subprocess.Popen(
            cmd,
            cwd=repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**base_env, "WAIT_FOR_SIGNAL": "1"},
        )
        try:
            for _ in range(200):
                if log.exists() or proc.poll() is not None:
                    break
                time.sleep(0.05)
            self.assertTrue(log.exists(), "Playwright started")
            proc.send_signal(signal.SIGTERM)
            try:
                proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                self.fail("plant-fault.py did not exit after SIGTERM")
            self.assertEqual(proc.returncode, 130)
            self.assertEqual(occupied.read_text(encoding="utf-8"), "in-progress work that must survive\n")
            self.assertEqual(os.listdir(scratch), [])
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    def test_judge_classifies_detected_survived_empty_unrelated_and_baseline(self) -> None:
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="uxor-fault-judge-")))
        repo = directory / "repo"
        scratch = directory / "scratch"
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        scratch.mkdir()

        clone = subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--", str(REPO_ROOT), str(repo)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(clone.returncode, 0, clone.stderr)

        _write_executable(
            bin_dir,
            "composer",
            """#!/bin/sh
set -eu
cat >public/index.php <<'PHP'
<?php
if ($_SERVER['REQUEST_URI'] === '/lab') {
    echo '<script type="importmap">{"imports":{"/assets/controllers/uxor_calendar_controller.js":"/assets/cal.js"}}</script>';
    return;
}
echo file_get_contents(__DIR__.'/../../calendar/assets/controllers/uxor_calendar_controller.js');
PHP
printf '%s\\n' '<?php' > bin/console
""",
        )
        _write_executable(
            bin_dir,
            "npm",
            """#!/bin/sh
set -eu
mkdir -p node_modules/.bin
cat >node_modules/.bin/playwright <<'PLAYWRIGHT'
#!/bin/sh
if [ -n "${PLAYWRIGHT_JSON_OUTPUT_NAME:-}" ] && [ -n "${MOCK_PW_REPORT:-}" ]; then
    printf '%s' "$MOCK_PW_REPORT" > "$PLAYWRIGHT_JSON_OUTPUT_NAME"
fi
exit "${MOCK_PW_EXIT:-0}"
PLAYWRIGHT
chmod +x node_modules/.bin/playwright
""",
        )

        def run_judge(
            fault_name: str,
            flags: list[str],
            report: dict[str, Any] | None,
            exit_code: int,
        ) -> subprocess.CompletedProcess[str]:
            result = subprocess.run(
                [sys.executable, "-B", str(RUNNER), fault_name, "--judge", *flags, "--", "tests/e2e/calendar.spec.ts"],
                cwd=repo,
                text=True,
                capture_output=True,
                timeout=25,
                env={
                    **os.environ,
                    "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                    "TMPDIR": str(scratch),
                    "MOCK_PW_REPORT": json.dumps(report, allow_nan=False) if report is not None else "",
                    "MOCK_PW_EXIT": str(exit_code),
                },
                check=False,
            )
            self.assertEqual(os.listdir(scratch), [])
            return result

        def parse_summary(stdout: str) -> dict[str, Any]:
            start = stdout.find("{")
            self.assertGreaterEqual(start, 0, f"expected JSON summary in stdout:\n{stdout}")
            return _loads_strict_json(stdout[start:])

        passing_report = {
            "suites": [
                {
                    "title": "calendar.spec.ts",
                    "specs": [
                        {
                            "title": "a pick dispatches one input and one change event on the hidden input",
                            "tests": [{"projectName": "smoke", "status": "expected", "results": [{"status": "passed"}]}],
                        }
                    ],
                }
            ],
            "errors": [],
        }
        matching_fail_report = {
            "suites": [
                {
                    "title": "calendar.spec.ts",
                    "specs": [
                        {
                            "title": "a pick dispatches one input and one change event on the hidden input",
                            "tests": [
                                {
                                    "projectName": "smoke",
                                    "status": "unexpected",
                                    "results": [
                                        {
                                            "status": "failed",
                                            "error": {"message": 'expect.poll failed\n\x1b[31m+ "change": 2,\x1b[39m'},
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
            "errors": [],
        }
        unrelated_fail_report = {
            "suites": [
                {
                    "title": "calendar.spec.ts",
                    "specs": [
                        {
                            "title": "unrelated spec title",
                            "tests": [
                                {
                                    "projectName": "smoke",
                                    "status": "unexpected",
                                    "results": [{"status": "failed", "error": {"message": "net::ERR_CONNECTION_REFUSED"}}],
                                }
                            ],
                        }
                    ],
                }
            ],
            "errors": [],
        }
        empty_report: dict[str, Any] = {"suites": [], "errors": []}

        # 1. Clean baseline passing -> exit 0, baseline_passed.
        base_pass = run_judge("calendar-change-twice", ["--baseline"], passing_report, 0)
        self.assertEqual(base_pass.returncode, 0, base_pass.stdout + base_pass.stderr)
        self.assertEqual(parse_summary(base_pass.stdout)["verdict"], "baseline_passed")

        # 2. Clean baseline failing -> exit 1, baseline_failed.
        base_fail = run_judge("calendar-change-twice", ["--baseline"], matching_fail_report, 1)
        self.assertEqual(base_fail.returncode, 1, base_fail.stdout + base_fail.stderr)
        self.assertEqual(parse_summary(base_fail.stdout)["verdict"], "baseline_failed")

        # 3. Planted fault detected with matching test + ANSI-stripped assertion -> exit 0, detected.
        detected = run_judge("calendar-change-twice", [], matching_fail_report, 1)
        self.assertEqual(detected.returncode, 0, detected.stdout + detected.stderr)
        detected_summary = parse_summary(detected.stdout)
        self.assertEqual(detected_summary["verdict"], "detected")
        self.assertRegex(detected_summary["matchedTest"], r"a pick dispatches one input and one change event")

        # 4. Planted fault passing all tests -> exit 1, survived.
        survived = run_judge("calendar-change-twice", [], passing_report, 0)
        self.assertEqual(survived.returncode, 1, survived.stdout + survived.stderr)
        self.assertEqual(parse_summary(survived.stdout)["verdict"], "survived")

        # 5. Empty Playwright selection -> exit 1, empty_selection.
        empty = run_judge("calendar-change-twice", [], empty_report, 0)
        self.assertEqual(empty.returncode, 1, empty.stdout + empty.stderr)
        self.assertEqual(parse_summary(empty.stdout)["verdict"], "empty_selection")

        # 6. Failure on wrong test or assertion -> exit 1, unrelated_failure.
        unrelated = run_judge("calendar-change-twice", [], unrelated_fail_report, 1)
        self.assertEqual(unrelated.returncode, 1, unrelated.stdout + unrelated.stderr)
        self.assertEqual(parse_summary(unrelated.stdout)["verdict"], "unrelated_failure")

        # 7. Fault lacking an expect clause fails before running Playwright.
        missing_expect = run_judge("lab-link-full-load", [], passing_report, 0)
        self.assertNotEqual(missing_expect.returncode, 0)
        self.assertRegex(missing_expect.stderr, re.compile(r"no 'expect' clause", re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
