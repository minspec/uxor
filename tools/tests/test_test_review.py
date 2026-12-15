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
BEFORE = 'Submit "café" and check the returned name.'
AFTER = "Submit an empty name.\nExpect a validation message."

OFFLINE = """
import http.client, json, runpy, sys
from pathlib import Path
from unittest.mock import Mock

responses = iter(json.load(sys.stdin))

def respond():
    status, body = next(responses)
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
    answers = {name: {"type": "choice", "choice": value}
               for name, value in (("evidence", evidence), ("setup", setup), ("outcome", outcome))}
    return 200, json.dumps({"model": MODEL, "answers": answers})


class TestReviewWorkflow(unittest.TestCase):
    def run_step(self, responses, **inputs):
        env = dict(MODEL=MODEL, BEFORE=BEFORE, AFTER=AFTER, TYPESAFE_API_KEY="fixture-only", GITHUB_STEP_SUMMARY="summary")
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
        for value in (BEFORE, AFTER, "fixture-only", "provider-marker"):
            self.assertNotIn(value, result.stdout + result.stderr + report)
        return result, requests, report

    def test_three_votes_compare_the_supplied_summaries(self):
        result, requests, report = self.run_step([vote()] * 3)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(requests), 3)
        for index, (method, path, body, headers) in enumerate(requests, 1):
            self.assertEqual((method, path), ("POST", "/v1/systemone"))
            self.assertEqual(headers["Authorization"], "Bearer fixture-only")
            request = json.loads(body)
            self.assertEqual(request["model"], MODEL)
            self.assertEqual(request["state"], f"Before\n{BEFORE}\n\nAfter\n{AFTER}")
            self.assertEqual(set(request["questions"]), {"evidence", "setup", "outcome"})
            self.assertIn(f"| {index} | available | same | changed |", report)
        self.assertIn("Advisory only", report)
        self.assertNotIn("disagree", report)
        self.assertNotIn("omitted", report)

    def test_disagreement_and_missing_context_are_independent(self):
        for votes, split, missing in (
            ([vote(), vote(), vote(setup="changed")], True, False),
            ([vote("missing", "unknown", "unknown")] * 3, False, True),
            ([vote(), vote(), vote(outcome="unknown")], True, True),
        ):
            with self.subTest(split=split, missing=missing):
                result, _, report = self.run_step(votes)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual("disagree" in report, split)
                self.assertEqual("omitted" in report, missing)

    def test_provider_errors_and_unknown_choices_never_publish_partial_results(self):
        for failure in (vote(outcome="provider-marker"), (503, "provider-marker"), (0, "provider-marker"), (200, "provider-marker")):
            with self.subTest(failure=failure):
                result, requests, report = self.run_step([vote(), failure])
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("TypeSafe", result.stderr)
                self.assertEqual(len(requests), 2)
                self.assertEqual(report, "")

    def test_missing_binding_and_invalid_inputs_stop_before_request(self):
        for invalid in ({"TYPESAFE_API_KEY": ""}, {"MODEL": "latest"}, {"BEFORE": "  "}, {"AFTER": "x" * 4001}):
            with self.subTest(field=next(iter(invalid))):
                result, requests, report = self.run_step([], **invalid)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(requests, [])
                self.assertEqual(report, "")
