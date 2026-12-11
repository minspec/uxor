"""The cases of tools/ci/playwright_summary.py, run as CI runs it.

A process reading a results.json, with the GitHub Actions files it writes to.
Run: python3 -m unittest tools/tests/test_playwright_summary.py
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
SCRIPT = REPO_ROOT / "tools/ci/playwright_summary.py"
FIXTURES = REPO_ROOT / "tools/tests/fixtures/playwright-results"

EXIT = {"valid": 0, "missing": 2, "invalid": 3, "notReached": 4}
STUB_NODE_VERSION = "v26.0.0"


def _annotations(stdout: str, kind: str) -> list[str]:
    return [line for line in stdout.split("\n") if line.startswith(f"::{kind} ")]


class PlaywrightSummaryTest(unittest.TestCase):
    def summarize(self, fixture: str | None, env: dict[str, str] | None = None) -> dict:
        directory = Path(tempfile.mkdtemp(prefix="pw-summary-"))
        self.addCleanup(shutil.rmtree, directory, True)
        results = directory / "playwright-results"
        report = results / "results.json"
        if fixture:
            results.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIXTURES / fixture, report)
        summary_file = directory / "step-summary.md"
        output_file = directory / "output.txt"
        summary_file.write_text("", encoding="utf-8")
        output_file.write_text("", encoding="utf-8")
        bin_dir = directory / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        node_stub = bin_dir / "node"
        node_stub.write_text(f"#!/usr/bin/env bash\necho {STUB_NODE_VERSION}\n", encoding="utf-8")
        node_stub.chmod(0o755)
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(SCRIPT), str(report)],
            capture_output=True,
            text=True,
            env={
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "GITHUB_ACTIONS": "true",
                "GITHUB_STEP_SUMMARY": str(summary_file),
                "GITHUB_OUTPUT": str(output_file),
                "GITHUB_SHA": "0123456789abcdef0123456789abcdef01234567",
                "GITHUB_REF_NAME": "ci/evidence",
                "SHARD": "1/3",
                "RUNTIME": "PHP=8.5.11\nSymfony=8.1.8\nTurbo=8.0.23",
                **(env or {}),
            },
            check=False,
        )

        def read_opt(path: Path) -> str | None:
            return path.read_text(encoding="utf-8") if path.exists() else None

        attempts_file = results / "failed-attempts.json"
        durations_file = results / "durations.json"
        raw_output = (read_opt(output_file) or "").strip()
        outputs = (
            dict(line.split("=", 1) for line in raw_output.split("\n") if line)
            if raw_output
            else {}
        )
        return {
            "code": run.returncode,
            "stdout": run.stdout,
            "stderr": run.stderr,
            "summary": read_opt(summary_file),
            "localSummary": read_opt(results / "summary.md"),
            "outputs": outputs,
            "attempts": json.loads(read_opt(attempts_file)) if attempts_file.exists() else None,
            "durations": json.loads(read_opt(durations_file)) if durations_file.exists() else None,
        }

    def test_clean_pass_counts_event_context_runtime_versions_no_annotation(self) -> None:
        run = self.summarize("clean.json")
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertRegex(run["summary"], r"Playwright, shard 2/3: all 3 passed")
        self.assertRegex(run["summary"], r"\| 3 \| 0 \| 0 \| 0 \|")
        self.assertRegex(run["summary"], r"0123456789abcdef0123456789abcdef01234567")
        self.assertRegex(run["summary"], r"- Tested commit: unknown \(TESTED_SHA not supplied\)")
        self.assertRegex(run["summary"], r"- Event commit: `0123456789abcdef0123456789abcdef01234567` \(ci/evidence\)")
        self.assertRegex(run["summary"], r"smoke, examples")
        for version in (f"Node {STUB_NODE_VERSION}", "Playwright 1.58.2", "PHP 8.5.11", "Symfony 8.1.8", "Turbo 8.0.23"):
            self.assertIn(version, run["summary"], f"the summary names {version}")
        self.assertNotRegex(run["summary"], r"## Failed|## Flaky")
        self.assertEqual(
            run["localSummary"],
            run["summary"],
            "the same summary is kept next to the report, for the log and the artifact",
        )
        self.assertEqual(_annotations(run["stdout"], "error"), [])
        self.assertEqual(_annotations(run["stdout"], "warning"), [])
        self.assertEqual(run["outputs"], {"status": "valid", "passed": "3", "failed": "0", "flaky": "0", "skipped": "0"})
        self.assertEqual(run["attempts"]["status"], "valid")
        self.assertEqual(run["attempts"]["shard"], "2/3")
        self.assertEqual(run["attempts"]["sha"], "0123456789abcdef0123456789abcdef01234567")
        self.assertEqual(run["attempts"]["ref"], "ci/evidence")
        self.assertEqual(
            run["attempts"]["provenance"],
            {
                "event": {"sha": "0123456789abcdef0123456789abcdef01234567", "ref": "ci/evidence"},
                "workflow": {"sha": None, "ref": None},
                "resolved": {"sha": None, "ref": None},
                "checkout": {"sha": None, "ref": None},
            },
        )
        self.assertEqual(run["durations"]["provenance"], run["attempts"]["provenance"])
        self.assertEqual(run["attempts"]["projects"], ["smoke", "examples"])
        self.assertEqual(run["attempts"]["counts"], {"passed": 3, "failed": 0, "flaky": 0, "skipped": 0})
        self.assertEqual(run["attempts"]["attempts"], [])

    def test_scheduled_run_distinguishes_tested_dev_checkout_from_main_event_and_workflow(self) -> None:
        event_sha = "1" * 40
        workflow_sha = "2" * 40
        tested_sha = "3" * 40
        workflow_ref = "example/kit/.github/workflows/release-checks.yml@refs/heads/main"
        env = {
            "GITHUB_SHA": event_sha,
            "GITHUB_REF_NAME": "main",
            "GITHUB_WORKFLOW_SHA": workflow_sha,
            "GITHUB_WORKFLOW_REF": workflow_ref,
            "RESOLVED_SHA": tested_sha,
            "RESOLVED_REF": "refs/heads/dev",
            "TESTED_SHA": tested_sha,
            "TESTED_REF": "refs/heads/dev",
        }
        expected = {
            "event": {"sha": event_sha, "ref": "main"},
            "workflow": {"sha": workflow_sha, "ref": workflow_ref},
            "resolved": {"sha": tested_sha, "ref": "refs/heads/dev"},
            "checkout": {"sha": tested_sha, "ref": "refs/heads/dev"},
        }
        # Setup can fail before the report exists: provenance must survive on both paths.
        for fixture in ("clean.json", None):
            run = self.summarize(fixture, env)
            self.assertEqual(run["code"], EXIT["valid"] if fixture else EXIT["missing"], run["stderr"])
            self.assertIn(f"- Tested commit: `{tested_sha}` (refs/heads/dev)", run["summary"])
            self.assertIn(f"- Resolved target: `{tested_sha}` (refs/heads/dev)", run["summary"])
            self.assertIn(f"- Event commit: `{event_sha}` (main)", run["summary"])
            self.assertIn(f"- Workflow definition: `{workflow_sha}` ({workflow_ref})", run["summary"])
            self.assertNotIn(f"- Tested commit: `{event_sha}`", run["summary"])
            self.assertEqual(run["localSummary"], run["summary"])
            for artifact in (run["attempts"], run["durations"]):
                self.assertEqual(artifact["schema"], 1, "additive provenance preserves the existing schema")
                self.assertEqual(artifact["sha"], tested_sha)
                self.assertEqual(artifact["ref"], "refs/heads/dev")
                self.assertEqual(artifact["provenance"], expected)

    def test_resolved_target_alone_is_not_checkout_evidence_and_refs_are_never_guessed(self) -> None:
        resolved_sha = "3" * 40
        target_only = self.summarize("clean.json", {"RESOLVED_SHA": resolved_sha, "RESOLVED_REF": "dev"})
        self.assertRegex(target_only["summary"], r"- Tested commit: unknown \(TESTED_SHA not supplied\)")
        self.assertIn(f"- Resolved target: `{resolved_sha}` (dev)", target_only["summary"])
        self.assertEqual(target_only["attempts"]["sha"], "0123456789abcdef0123456789abcdef01234567")
        self.assertEqual(target_only["attempts"]["provenance"]["checkout"], {"sha": None, "ref": None})

        checkout_only = self.summarize("clean.json", {"TESTED_SHA": resolved_sha})
        self.assertIn(f"- Tested commit: `{resolved_sha}`\n", checkout_only["summary"])
        self.assertEqual(checkout_only["attempts"]["sha"], resolved_sha)
        self.assertIsNone(checkout_only["attempts"]["ref"], "the main event ref must not be attributed to another checkout")
        self.assertIsNone(checkout_only["durations"]["ref"])

    def test_failure_names_each_failed_test_with_first_error_lines_and_annotation(self) -> None:
        run = self.summarize("failed.json")
        # Playwright's exit status is the verdict: a valid report is read, whatever it holds
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertRegex(run["summary"], r"Playwright, shard 1/3: 2 failed")
        self.assertRegex(run["summary"], r"\| 1 \| 2 \| 0 \| 0 \|")
        self.assertRegex(run["summary"], r"## Failed \(2\)")
        self.assertIn("[smoke] tests/e2e/lab.popover.spec.ts:20 › closes on Back", run["summary"])
        self.assertIn("Error: expect(locator).toBeHidden() failed", run["summary"], "the error without its colors")
        self.assertIn("Test timeout of 30000ms exceeded.", run["summary"], "the last attempt’s error")
        self.assertNotRegex(run["summary"], r"\x1b")
        # A recipe spec runs as a generated copy (one header line added): the annotation points at the committed file
        self.assertIn("[examples] alert/tests/alert.spec.ts:8 › dismisses each alert independently", run["summary"])

        errors = _annotations(run["stdout"], "error")
        self.assertEqual(len(errors), 2)
        self.assertRegex(
            errors[0],
            r"^::error file=tests/e2e/transitions\.ts,line=88,col=9,title=\[smoke\] closes on Back \(failed in 2 attempts\)::Error: expect\(locator\)\.toBeHidden\(\) failed%0A",
        )
        self.assertRegex(errors[1], r"^::error file=alert/tests/alert\.spec\.ts,line=13,col=5,title=")
        self.assertEqual(run["outputs"]["failed"], "2")

        self.assertEqual(
            [[a["title"], a["project"], a["retry"], a["status"], a["outcome"]] for a in run["attempts"]["attempts"]],
            [
                ["closes on Back", "smoke", 0, "failed", "failed"],
                ["closes on Back", "smoke", 1, "timedOut", "failed"],
                ["dismisses each alert independently", "examples", 0, "failed", "failed"],
                ["dismisses each alert independently", "examples", 1, "failed", "failed"],
            ],
        )
        first = run["attempts"]["attempts"][0]
        self.assertEqual(first["testId"], "ccc-111@smoke")
        self.assertEqual(first["file"], "tests/e2e/lab.popover.spec.ts")
        self.assertEqual(first["line"], 20)
        self.assertEqual(first["shard"], "1/3")
        self.assertEqual(first["durationMs"], 5000)
        self.assertEqual(first["errorLocation"], {"file": "tests/e2e/transitions.ts", "line": 88, "column": 9})
        self.assertRegex(first["error"], r"^Error: expect\(locator\)\.toBeHidden\(\) failed\n")
        self.assertNotRegex(first["error"], r"\x1b")

    def test_pass_on_retry_is_flaky_with_warning_annotation_and_failed_attempt(self) -> None:
        run = self.summarize("flaky.json")
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertRegex(run["summary"], r"Playwright, shard 3/3: 1 flaky \(passed on retry\)")
        self.assertNotRegex(run["summary"], r"all \d+ passed")
        self.assertRegex(run["summary"], r"\| 1 \| 0 \| 1 \| 0 \|")
        self.assertRegex(run["summary"], r"## Flaky: failed, then passed on retry \(1\)")
        self.assertIn("[smoke] tests/e2e/lab.data-table-frame.spec.ts:31 › search, filter, sort", run["summary"])
        self.assertIn("Expected pattern: /size=10/", run["summary"])
        self.assertEqual(_annotations(run["stdout"], "error"), [])
        warnings = _annotations(run["stdout"], "warning")
        self.assertEqual(len(warnings), 1)
        self.assertRegex(
            warnings[0],
            r"^::warning file=tests/e2e/lab\.data-table-frame\.spec\.ts,line=52,col=9,title=\[smoke\] search%2C filter%2C sort.* \(flaky - passed on retry 1\)::Error: expect\(page\)\.toHaveURL",
        )
        self.assertEqual(run["outputs"]["flaky"], "1")
        self.assertEqual(
            [[a["retry"], a["status"], a["outcome"]] for a in run["attempts"]["attempts"]],
            [[0, "failed", "flaky"]],
            "only the failed attempt: the later step reads one assessment per failed attempt",
        )

    def test_skipped_test_is_counted_not_reported_as_failure(self) -> None:
        run = self.summarize("skipped.json")
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertRegex(run["summary"], r"\| 1 \| 0 \| 0 \| 1 \|")
        self.assertRegex(run["summary"], r"Playwright, shard 1/3: 1 passed, 1 skipped")
        self.assertEqual(_annotations(run["stdout"], "error"), [])
        self.assertEqual(_annotations(run["stdout"], "warning"), [])
        self.assertEqual(run["outputs"], {"status": "valid", "passed": "1", "failed": "0", "flaky": "0", "skipped": "1"})

    def test_missing_report_is_no_test_evidence_never_a_pass(self) -> None:
        run = self.summarize(None)
        self.assertEqual(run["code"], EXIT["missing"])
        self.assertRegex(run["summary"], r"no test evidence: tests not reached or report not written")
        self.assertRegex(run["summary"], r"shard 1/3")
        self.assertNotRegex(run["summary"], r"passed")
        errors = _annotations(run["stdout"], "error")
        self.assertRegex(errors[0] if errors else "", r"no test evidence")
        self.assertEqual(run["outputs"], {"status": "missing"})
        self.assertEqual(run["attempts"]["status"], "missing")
        self.assertIsNone(run["attempts"]["counts"])

    def test_unparseable_report_is_invalid_distinct_from_missing(self) -> None:
        run = self.summarize("invalid.json")
        self.assertEqual(run["code"], EXIT["invalid"])
        self.assertRegex(run["summary"], r"report invalid: .*results\.json does not parse")
        self.assertNotRegex(run["summary"], r"no test evidence")
        self.assertEqual(run["outputs"], {"status": "invalid"})
        self.assertEqual(run["attempts"]["status"], "invalid")

    def test_non_playwright_json_is_invalid(self) -> None:
        run = self.summarize("not-a-report.json")
        self.assertEqual(run["code"], EXIT["invalid"])
        self.assertRegex(run["summary"], r"report invalid: .*not a Playwright JSON report")

    def test_null_config_is_invalid_not_a_crash(self) -> None:
        run = self.summarize("null-config.json")
        self.assertEqual(run["code"], EXIT["invalid"])
        self.assertRegex(run["summary"], r"report invalid: .*not a Playwright JSON report")
        self.assertEqual(run["outputs"], {"status": "invalid"})

    def test_failed_setup_step_is_named_as_not_reached(self) -> None:
        run = self.summarize(
            None,
            {
                "SETUP_STEPS": "Build the test host image=success\nStart the test host=failure\nInstall Playwright=skipped",
                "TESTS_OUTCOME": "skipped",
            },
        )
        self.assertEqual(run["code"], EXIT["notReached"])
        self.assertRegex(run["summary"], r"tests not reached: setup failed at Start the test host")
        self.assertNotRegex(run["summary"], r"report")
        errors = _annotations(run["stdout"], "error")
        self.assertRegex(errors[0] if errors else "", r"tests not reached: setup failed at Start the test host")
        self.assertEqual(run["outputs"], {"status": "not-reached"})
        self.assertEqual(run["attempts"]["status"], "not-reached")
        self.assertEqual(run["attempts"]["reason"], "tests not reached: setup failed at Start the test host")

    def test_skipped_playwright_step_with_passing_setup_is_not_reached(self) -> None:
        run = self.summarize(None, {"SETUP_STEPS": "Build the test host image=success", "TESTS_OUTCOME": "skipped"})
        self.assertEqual(run["code"], EXIT["notReached"])
        self.assertRegex(run["summary"], r"tests not reached: the Playwright step did not run")

    def test_passing_setup_leaves_report_to_decide(self) -> None:
        run = self.summarize(
            "clean.json",
            {"SETUP_STEPS": "Build the test host image=success\nStart the test host=success", "TESTS_OUTCOME": "success"},
        )
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertEqual(run["outputs"]["status"], "valid")

    def test_durations_report_wall_summed_slowest_and_per_file(self) -> None:
        run = self.summarize("timed.json")
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertRegex(run["summary"], r"## Durations \(report only\)")
        self.assertRegex(run["summary"], r"- Wall time: 40\.3 s, 2 workers")
        self.assertRegex(run["summary"], r"- Summed test time: 67\.5 s over 14 attempts \(1 without a time\)")
        self.assertRegex(run["summary"], r"### Slowest 10 tests")
        slowest = run["summary"].split("### Slowest 10 tests")[1].split("### Per file")[0]
        self.assertEqual(len([line for line in slowest.split("\n") if line.startswith("| ") and line[2:3].isdigit()]), 10)
        self.assertIn(r"| 12.5 s | 1 | [examples] alert/tests/alert.spec.ts:8 › dismisses \\\| each alert |", slowest)
        self.assertIn("| 10.0 s | 2 | [smoke] tests/e2e/lab.turbo-stream-toast.spec.ts:19 › pauses while hovered |", slowest)
        self.assertNotRegex(slowest, r"page 1 passes axe", "the 11th slowest is left out")
        self.assertRegex(
            run["summary"],
            r"\| 45\.0 s \| 9 \| tests/e2e/a11y\.spec\.ts \|\n\| 12\.5 s \| 1 \| alert/tests/alert\.spec\.ts \|\n\| ≥ 10\.0 s \| 3 \| tests/e2e/lab\.turbo-stream-toast\.spec\.ts \|",
        )
        self.assertEqual(_annotations(run["stdout"], "error"), [])
        self.assertEqual(len(_annotations(run["stdout"], "warning")), 1)
        self.assertEqual(run["outputs"], {"status": "valid", "passed": "11", "failed": "0", "flaky": "1", "skipped": "1"})

        d = run["durations"]
        self.assertEqual(d["schema"], 1)
        self.assertEqual(d["status"], "valid")
        self.assertEqual(d["sha"], "0123456789abcdef0123456789abcdef01234567")
        self.assertEqual(d["shard"], "1/3")
        self.assertEqual(d["wallMs"], 40251)
        self.assertEqual(d["summedTestMs"], 67500)
        self.assertEqual(d["attempts"], 14)
        self.assertEqual(d["untimedAttempts"], 1)
        self.assertEqual(d["workers"], {"configured": 2, "actual": 2})
        self.assertEqual(len(d["slowest"]), 10)
        self.assertEqual(
            d["slowest"][1],
            {
                "project": "smoke",
                "file": "tests/e2e/lab.turbo-stream-toast.spec.ts",
                "line": 19,
                "title": "pauses while hovered",
                "outcome": "flaky",
                "durationMs": 10000,
                "untimedAttempts": 0,
                "attemptMs": [4000, 6000],
            },
        )
        self.assertEqual(
            [[f["file"], f["tests"], f["durationMs"], f["untimedAttempts"]] for f in d["files"]],
            [
                ["tests/e2e/a11y.spec.ts", 9, 45000, 0],
                ["alert/tests/alert.spec.ts", 1, 12500, 0],
                ["tests/e2e/lab.turbo-stream-toast.spec.ts", 3, 10000, 1],
            ],
        )
        self.assertEqual(len(d["tests"]), 13)
        untimed_test = next(t for t in d["tests"] if t["title"] == "closes from its button")
        self.assertIsNone(untimed_test["durationMs"])
        self.assertEqual(untimed_test["untimedAttempts"], 1)

    def test_durations_of_clean_and_missing_runs(self) -> None:
        clean = self.summarize("clean.json")
        self.assertEqual(clean["durations"]["wallMs"], 20741)
        self.assertEqual(clean["durations"]["summedTestMs"], 2612)
        self.assertIsNone(clean["durations"]["workers"]["configured"], "a report that does not say how many workers")
        self.assertRegex(clean["summary"], r"- Wall time: 20\.7 s\n")

        missing = self.summarize(None)
        self.assertEqual(missing["code"], EXIT["missing"])
        self.assertEqual(missing["durations"]["status"], "missing")
        self.assertIsNone(missing["durations"]["wallMs"])
        self.assertEqual(missing["durations"]["unavailable"], "no report")
        self.assertNotRegex(missing["summary"], r"Durations")

    def test_untimed_report_is_still_read_with_verdict_preserved(self) -> None:
        run = self.summarize("untimed.json")
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertEqual(run["outputs"], {"status": "valid", "passed": "1", "failed": "0", "flaky": "0", "skipped": "0"})
        self.assertRegex(run["summary"], r"## Durations \(report only\)\n\n- Wall time: unknown time")
        self.assertRegex(run["summary"], r"- Summed test time: 0\.0 s over 1 attempt \(1 without a time\)")
        self.assertIsNone(run["durations"]["wallMs"])

    def test_browser_names_engine_with_shard_across_summary_and_artifacts(self) -> None:
        run = self.summarize("failed.json", {"BROWSER": "firefox"})
        self.assertEqual(run["code"], EXIT["valid"], run["stderr"])
        self.assertRegex(run["summary"], r"Playwright, shard firefox 1/3: 2 failed")
        self.assertEqual(run["attempts"]["shard"], "firefox 1/3")
        self.assertEqual(list(dict.fromkeys(a["shard"] for a in run["attempts"]["attempts"])), ["firefox 1/3"])
        self.assertEqual(run["durations"]["shard"], "firefox 1/3")
        self.assertRegex(_annotations(run["stdout"], "error")[0], r"title=\[smoke\] closes on Back")

        missing = self.summarize(None, {"BROWSER": "webkit", "SHARD": "2/3"})
        self.assertEqual(missing["code"], EXIT["missing"])
        self.assertRegex(missing["summary"], r"Playwright, shard webkit 2/3: ")

    def test_artifact_names_come_from_workflow_env_never_invented(self) -> None:
        ci = self.summarize(
            "failed.json",
            {"RESULTS_ARTIFACT": "playwright-results-webkit-1", "REPORT_ARTIFACT": "playwright-report-webkit-1"},
        )
        self.assertIn(
            "`failed-attempts.json` in the `playwright-results-webkit-1` artifact; traces and the HTML report in `playwright-report-webkit-1`.",
            ci["summary"],
        )
        self.assertIn("`durations.json` in the `playwright-results-webkit-1` artifact.", ci["summary"])

        monthly = self.summarize("failed.json", {"RESULTS_ARTIFACT": "monthly-playwright-results-1"})
        self.assertIn("`failed-attempts.json` in the `monthly-playwright-results-1` artifact.", monthly["summary"])
        self.assertNotRegex(monthly["summary"], r"playwright-report|<browser>|<shard>")

        plain = self.summarize("failed.json")
        self.assertIn("`failed-attempts.json` next to the report (`playwright-results/`).", plain["summary"])
        self.assertIn("`durations.json` next to the report (`playwright-results/`).", plain["summary"])
        self.assertNotRegex(plain["summary"], r"<browser>|<shard>")


if __name__ == "__main__":
    unittest.main()
