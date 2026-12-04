"""Exercise the website job's report.json artifact handoff via a local recording sink.
Trace archives, attachments, screenshots, Actions console and advisory exports need separate checks.
No real uploader runs. Process output (including the seeded failing command) stays private to the test.
Requires PyYAML and the checkout's Playwright client.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import uuid

import yaml


ROOT = Path(__file__).resolve().parents[3]
STAGE = "Fast Track website setup failed at ux:install button (exit 41)."


def selected(condition, outcomes, failed):
    """Evaluate the status/outcome conditions used between journey and upload."""
    if not condition:
        return not failed
    expression = condition.removeprefix("${{").removesuffix("}}").strip()
    if failed and not re.search(r"\b(?:success|failure|cancelled|always)\(\)", expression):
        return False
    for clause in expression.split(" && "):
        if clause.strip() in ("!cancelled()", "always()"):
            continue
        if clause.strip() == "success()":
            if failed:
                return False
            continue
        match = re.fullmatch(r"steps\.([\w-]+)\.(outcome|conclusion|outputs\.[\w-]+)\s*(!=|==)\s*'([^']*)'", clause.strip())
        if not match:
            raise ValueError("Unsupported artifact guard in test driver")
        step, key, op, expected = match.groups()
        equals = outcomes.get(step, {}).get(key, "") == expected
        if equals != (op == "=="):
            return False
    return True


class DiagnosticExport(unittest.TestCase):
    def test_contaminated_journey_report_is_rejected_before_export(self):
        steps = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]["fasttrack-website"]["steps"]
        start = next(i for i, step in enumerate(steps) if step.get("id") == "journey")
        end = next(i for i, step in enumerate(steps[start + 1:], start + 1)
                   if step.get("uses", "").startswith("actions/upload-artifact@"))
        journey = steps[start]
        with tempfile.TemporaryDirectory(prefix="fasttrack-no-export-") as tmp:
            private = Path(tmp)
            base_env = {"PATH": os.environ["PATH"], "HOME": tmp, "TMPDIR": tmp}
            result = subprocess.run([
                "node", "-e", 'process.stdout.write(require.resolve("@playwright/test/cli"))',
            ], cwd=ROOT, env=base_env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, "Install the checkout's Playwright client before running this case")
            cli = result.stdout
            # Random, non-functional test value. Only the fake child and the offline oracle know it.
            canary = "fixture-bearer-" + uuid.uuid4().hex

            def attempt(contaminated):
                stage = private / ("dirty" if contaminated else "clean")
                report = Path(journey["env"]["PLAYWRIGHT_JSON_OUTPUT_FILE"].replace("${{ runner.temp }}", str(stage)))
                report.parent.mkdir(parents=True)
                installer = stage / "install.sh"
                output = [f"echo '{STAGE}' >&2"]
                if contaminated:
                    output.append(f"echo 'Authorization: Bearer {canary}' >&2")
                installer.write_text("\n".join([*output, "exit 41", ""]))
                journey_run = subprocess.run([
                    "node", cli, "test", "-c", "tools/tests/fasttrack/playwright.config.mjs",
                    "--project=fasttrack-website", "-g", "Mate finds", "--workers=1", "--reporter=line,json",
                    "--output", str(stage / "browser"),
                ], cwd=ROOT, env={**base_env, "UXOR_FASTTRACK_TEST_URL": installer.as_uri(),
                                   "PLAYWRIGHT_JSON_OUTPUT_FILE": str(report)}, capture_output=True, timeout=45)
                self.assertEqual(journey_run.returncode, 1)
                self.assertTrue(STAGE.encode() in journey_run.stdout + journey_run.stderr,
                                "The safe primary stage and status must survive independently of the artifact")
                # Verify the genuine worker failure, as emitted by Playwright. The test never patches the report.
                suites = list(json.loads(report.read_bytes())["suites"])
                cause_found = False
                contaminated_cause = False
                while suites:
                    suite = suites.pop()
                    suites.extend(suite.get("suites", []))
                    for spec in suite.get("specs", []):
                        for test_case in spec["tests"]:
                            for attempt_result in test_case["results"]:
                                for error in attempt_result.get("errors", []):
                                    message = error.get("message", "")
                                    if STAGE in message:
                                        cause_found = True
                                        contaminated_cause |= canary in message
                self.assertTrue(cause_found, "The safe causal stage and status must be present in a real worker failure")
                self.assertEqual(contaminated_cause, contaminated,
                                 "The fixture must exercise actual contamination inside the nested failed result")
                (report.parent / "versions.txt").write_text("fixture versions\n")
                (stage / "fasttrack-http.log").touch()
                outputs = stage / "outputs"
                outcomes = {"journey": {"outcome": "failure", "conclusion": "failure"}}
                saw_failure = True
                for step in steps[start + 1:end + 1]:
                    if not selected(step.get("if"), outcomes, saw_failure):
                        continue
                    if step.get("uses", "").startswith("actions/upload-artifact@"):
                        files = set()
                        for pattern in step["with"]["path"].splitlines():
                            relative = pattern.strip().removeprefix("${{ runner.temp }}/")
                            self.assertFalse(Path(relative).is_absolute() or ".." in Path(relative).parts)
                            files.update(path for path in stage.glob(relative) if path.is_file())
                        # Recording sink only. Counts and booleans are all that leave this function.
                        return True, report in files, any(canary.encode() in path.read_bytes() for path in files)
                    self.assertIn("run", step, "Review new pre-upload actions before simulating them offline")
                    outputs.write_text("")
                    run = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=ROOT, env={
                        **base_env, "RUNNER_TEMP": str(stage), "GITHUB_OUTPUT": str(outputs), "GITHUB_SHA": "a" * 40,
                    }, capture_output=True, timeout=15)
                    self.assertFalse(canary.encode() in run.stdout + run.stderr,
                                     "A pre-upload step printed the test value")
                    self.assertFalse(canary in outputs.read_text(), "A pre-upload step included the test value in its outputs")
                    state = "success" if run.returncode == 0 else "failure"
                    if step.get("id"):
                        details = {"outcome": state, "conclusion": state}
                        for line in outputs.read_text().splitlines():
                            key, sep, value = line.partition("=")
                            if sep:
                                details["outputs." + key] = value
                        outcomes[step["id"]] = details
                    saw_failure |= run.returncode != 0
                return False, False, False

            self.assertEqual(attempt(False), (True, True, False), "The clean failed-journey report should reach the sink")
            called, _, leaked = attempt(True)
            self.assertEqual((called, leaked), (False, False),
                             "Contaminated evidence reached the local recording sink; no uploader was invoked")


if __name__ == "__main__":
    unittest.main()
