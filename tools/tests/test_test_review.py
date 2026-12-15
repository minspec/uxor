"""Run the manual review step with a local HTTP stand-in and only fixture inputs."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.tests.workflow_step import load_yaml  # noqa: E402

WORKFLOW = ROOT / ".github/workflows/test-review.yml"
STEP = load_yaml(WORKFLOW.read_text(encoding="utf-8"), file=str(WORKFLOW))["jobs"]["review"]["steps"][0]
MODEL = "fixture-1.2.3"
INPUTS = dict(BEFORE_SETUP='Submit "café".', BEFORE_OUTCOME="Check the returned name.",
              AFTER_SETUP="Submit an empty name.", AFTER_OUTCOME="Expect a validation message.")

OFFLINE = """
import http.client, json, os, runpy, signal, sys
from pathlib import Path
from unittest.mock import Mock

responses = iter(json.load(sys.stdin))

def respond():
    status, body = next(responses)
    if os.environ.get("EXPIRE") and signal.getitimer(signal.ITIMER_REAL)[0] > 0:
        signal.raise_signal(signal.SIGALRM)
    if not status:
        raise OSError(body)
    return Mock(status=status, read=Mock(return_value=body.encode()))

http.client.HTTPSConnection = client = Mock()
client.return_value.getresponse.side_effect = respond
try:
    runpy.run_path("step.py")
finally:
    calls = [call.args for call in client.return_value.request.call_args_list]
    Path("requests.json").write_text(json.dumps(calls))
"""


def vote(evidence="available", setup="same", outcome="changed"):
    return [
        (200, json.dumps({"model": MODEL, "answers": {name: {"type": "choice", "choice": value}}}))
        for name, value in (("evidence", evidence), ("setup", setup), ("outcome", outcome))
    ]


class TestReviewWorkflow(unittest.TestCase):
    def run_step(self, responses, **inputs):
        env = dict(MODEL=MODEL, **INPUTS, TYPESAFE_API_KEY="fixture-only", GITHUB_STEP_SUMMARY="summary")
        env.update(inputs)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "step.py").write_text(STEP["run"], encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-c", OFFLINE], cwd=root, env=env,
                text=True, input=json.dumps(responses), capture_output=True, timeout=10,
            )
            requests = json.loads((root / "requests.json").read_text())
            summary = root / "summary"
            report = summary.read_text(encoding="utf-8") if summary.exists() else ""
        for value in (*INPUTS.values(), "fixture-only", "provider-marker"):
            self.assertNotIn(value, result.stdout + result.stderr + report)
        return result, requests, report

    def test_three_votes_compare_the_supplied_summaries(self):
        result, requests, report = self.run_step(vote() * 3)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(requests), 9)
        for index, (method, path, body, headers) in enumerate(requests, 1):
            self.assertEqual((method, path), ("POST", "/v1/systemone"))
            self.assertEqual(headers["Authorization"], "Bearer fixture-only")
            request = json.loads(body)
            self.assertEqual(request["model"], MODEL)
            name = ("evidence", "setup", "outcome")[(index - 1) % 3]
            self.assertEqual(list(request["questions"]), [name])
            fields = ("SETUP", "OUTCOME") if name == "evidence" else (name.upper(),)
            before = " ".join(INPUTS["BEFORE_" + key] for key in fields)
            after = " ".join(INPUTS["AFTER_" + key] for key in fields)
            self.assertEqual(request["state"], f"Before\n{before}\n\nAfter\n{after}")
        for index in (1, 2, 3):
            self.assertIn(f"| {index} | available | same | changed |", report)
        self.assertIn("Advisory only", report)
        self.assertIn(MODEL, report)
        self.assertNotIn("disagree", report)
        self.assertNotIn("omitted", report)

    def test_expired_budget_stops_requests_without_a_partial_result(self):
        result, requests, report = self.run_step(vote() * 3, EXPIRE="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("time limit", result.stderr)
        self.assertEqual(len(requests), 1)
        self.assertEqual(report, "")

    def test_disagreement_and_missing_context_are_independent(self):
        for votes, split, missing in (
            (vote() * 2 + vote(setup="changed"), True, False),
            (vote("missing", "unknown", "unknown") * 3, False, True),
            (vote() * 2 + vote(outcome="unknown"), True, True),
        ):
            with self.subTest(split=split, missing=missing):
                result, _, report = self.run_step(votes)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual("disagree" in report, split)
                self.assertEqual("omitted" in report, missing)

    def test_provider_errors_and_unknown_choices_never_publish_partial_results(self):
        extra = json.loads(vote()[1][1])
        extra["answers"]["outcome"] = {"type": "choice", "choice": "changed"}
        for failure in (vote(setup="provider-marker")[1], (200, json.dumps(extra)), vote()[2],
                        (503, "provider-marker"), (0, "provider-marker"), (200, "provider-marker")):
            with self.subTest(failure=failure):
                result, requests, report = self.run_step([vote()[0], failure])
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("TypeSafe", result.stderr)
                self.assertEqual(len(requests), 2)
                self.assertEqual(report, "")

    def test_missing_binding_and_invalid_inputs_stop_before_request(self):
        for invalid in ({"TYPESAFE_API_KEY": ""}, {"MODEL": "latest"}, {"BEFORE_SETUP": "  "}, {"AFTER_OUTCOME": "x" * 501}):
            with self.subTest(field=next(iter(invalid))):
                result, requests, report = self.run_step([], **invalid)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(requests, [])
                self.assertEqual(report, "")
