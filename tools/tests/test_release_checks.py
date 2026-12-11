"""The cases of tools/ci/release_checks.py: pinned project discovery, lane partitioning and evidence.

Run: python3 -m unittest tools/tests/test_release_checks.py
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools/ci/release_checks.py"
EVIDENCE_SCRIPT = REPO_ROOT / "tools/ci/release_evidence.py"
CONFIGURED = json.loads((REPO_ROOT / "tools/tests/fixtures/release-checks/projects.json").read_text(encoding="utf-8"))["projects"]
PROJECTS = ["release", "release-dark", "release-harsh"]
REQUIRED_SPECS = ["release.timings.spec.ts", "release.long-session.spec.ts", "release.fuzz.spec.ts"]
REQUIRED_BEHAVIOR = {
    "dark": [
        "lab.overlays",
        "dropdown",
        "lab.popover",
        "popover",
        "lab.tooltip",
        "lab.live-modal",
        "lab.live-drawer",
        "lab.editor",
        "editor",
        "lab.markdown-editor",
        "markdown-editor",
    ],
    "harsh": [
        "lab.data-table-frame",
        "lab.data-table-live",
        "lab.editor",
        "lab.date-picker",
        "date-picker",
        "lab.autocomplete",
        "chart",
        "lab.chart",
    ],
}
LANES = ["release", "dark", "harsh"]


def _e2e(file_name: str) -> str:
    return f"tests/e2e/{file_name}"


def _report(lane: str = "all") -> dict:
    suites = []
    for index, part in enumerate(LANES):
        if lane != "all" and lane != part:
            continue
        project = PROJECTS[index]
        files = REQUIRED_SPECS if part == "release" else [f"{name}.spec.ts" for name in REQUIRED_BEHAVIOR[part]]
        for rel in (_e2e(name) for name in files):
            suites.append(
                {
                    "file": rel,
                    "specs": [
                        {
                            "file": rel,
                            "title": title,
                            "id": f"{project}:{rel}:{title}",
                            "tests": [
                                {
                                    "projectName": project,
                                    "status": "expected",
                                    "expectedStatus": "passed",
                                    "results": [{"status": "passed"}],
                                }
                            ],
                        }
                        for title in ("first", "second")
                    ],
                }
            )
    return {"suites": suites}


class ReleaseChecksTest(unittest.TestCase):
    def fixture(self, overrides: dict | None = None) -> dict:
        directory = Path(tempfile.mkdtemp(prefix="release-checks-"))
        self.addCleanup(shutil.rmtree, directory, True)
        inherited = {
            k: v
            for k, v in os.environ.items()
            if k not in ("GITHUB_ACTIONS", "GITHUB_OUTPUT", "RELEASE_SELECTION_SHA256", "SEED")
        }
        (directory / "node_modules/@playwright/test").mkdir(parents=True, exist_ok=True)
        (directory / "tools/ci").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(EVIDENCE_SCRIPT, directory / "tools/ci/release_evidence.py")
        scenario = {
            "discovery": {"config": {"projects": [{"name": name} for name in CONFIGURED]}, **_report()},
            "discoveryStatus": 0,
            "runStatus": 0,
            "results": _report(),
            **(overrides or {}),
        }
        (directory / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")
        (directory / "node_modules/@playwright/test/cli.js").write_text("// stub playwright cli\n", encoding="utf-8")
        bin_dir = directory / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        node_stub = bin_dir / "node"
        node_stub.write_text(
            f"#!{sys.executable}\n"
            """import json, os, pathlib, sys
expected_cli = (pathlib.Path.cwd() / 'node_modules/@playwright/test/cli.js').resolve()
if len(sys.argv) < 2 or pathlib.Path(sys.argv[1]).resolve() != expected_cli:
    sys.stderr.write(f'unexpected node invocation: {sys.argv[1:]}\\n')
    sys.exit(98)
args = sys.argv[2:]
scenario = json.loads(pathlib.Path('scenario.json').read_text(encoding='utf-8'))
listing = '--list' in args
record = {'args': args, 'selectionExists': pathlib.Path('playwright-results/release-selection.json').exists()}
for key, env_name in (
    ('release', 'RELEASE_CHECKS'),
    ('seed', 'SEED'),
    ('output', 'PLAYWRIGHT_JSON_OUTPUT_FILE'),
    ('name', 'PLAYWRIGHT_JSON_OUTPUT_NAME'),
    ('githubOutput', 'GITHUB_OUTPUT'),
):
    if env_name in os.environ:
        record[key] = os.environ[env_name]
with open('calls.jsonl', 'a', encoding='utf-8') as fh:
    fh.write(json.dumps(record) + '\\n')
if listing:
    selection = [arg.split('=', 1)[1] for arg in args if arg.startswith('--project=')]
    discovery = scenario.get('discovery')
    if selection and isinstance(discovery, dict) and isinstance(discovery.get('suites'), list):
        discovery['suites'] = [
            suite for suite in discovery['suites']
            if any(
                any(test.get('projectName') in selection for test in spec.get('tests', []))
                for spec in suite.get('specs', [])
            )
        ]
    raw_discovery = scenario.get('rawDiscovery')
    print(raw_discovery if raw_discovery is not None else json.dumps(discovery))
    if scenario.get('discoveryStatus'):
        sys.stderr.write('original discovery error\\n')
    sys.exit(int(scenario.get('discoveryStatus') or 0))
if scenario.get('results') is not None:
    pathlib.Path(os.environ['PLAYWRIGHT_JSON_OUTPUT_FILE']).write_text(
        json.dumps(scenario['results']), encoding='utf-8'
    )
if scenario.get('runStatus'):
    sys.stderr.write('original test failure\\n')
sys.exit(int(scenario.get('runStatus') or 0))
""",
            encoding="utf-8",
        )
        node_stub.chmod(0o755)

        def run_cmd(mode: str = "run", runner: Path = SCRIPT, lane: str = "all", env: dict | None = None):
            extra = dict(env or {})
            base_path = extra.pop("PATH", inherited.get("PATH", ""))
            return subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(runner), mode],
                cwd=directory,
                capture_output=True,
                text=True,
                env={
                    **inherited,
                    "PATH": f"{bin_dir}:{base_path}",
                    "RELEASE_LANE": lane,
                    "PLAYWRIGHT_JSON_OUTPUT_FILE": str(directory / "wrong.json"),
                    "PLAYWRIGHT_JSON_OUTPUT_NAME": "wrong.json",
                    **extra,
                },
                check=False,
            )

        def calls() -> list[dict]:
            return [json.loads(line) for line in (directory / "calls.jsonl").read_text(encoding="utf-8").strip().split("\n") if line]

        def selection() -> dict:
            return json.loads((directory / "playwright-results/release-selection.json").read_text(encoding="utf-8"))

        return {"dir": directory, "run": run_cmd, "calls": calls, "selection": selection}

    def test_control_runner_selects_pinned_contract_then_checks_same_evidence(self) -> None:
        fx = self.fixture()
        run = fx["run"]()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        calls = fx["calls"]()
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0]["args"], ["test", r"/release\.[^/]*\.spec\.ts$", "--list", "--reporter=json"])
        filt = re.compile(calls[0]["args"][1])
        self.assertIsNotNone(filt.search("/tmp/release-checkout/tests/e2e/release.timings.spec.ts"))
        self.assertIsNone(filt.search("/tmp/release-checkout/tests/e2e/chart.spec.ts"))
        self.assertEqual(calls[0]["release"], "1")
        self.assertNotIn("output", calls[0])
        self.assertNotIn("name", calls[0])
        self.assertFalse(calls[0]["selectionExists"])
        self.assertEqual([a for a in calls[1]["args"] if a.startswith("--project=")], [f"--project={p}" for p in PROJECTS])
        self.assertIn("--list", calls[1]["args"], "the same project selection is enumerated before execution")
        self.assertEqual(calls[1]["release"], "1")
        self.assertFalse(calls[1]["selectionExists"])
        self.assertEqual(
            calls[2]["args"],
            ["test", *[f"--project={p}" for p in PROJECTS], "--workers=1", "--reporter=list,html,json"],
        )
        self.assertEqual(calls[2]["release"], "1")
        self.assertRegex(calls[2].get("seed") or "", r"^\d+$", "release lane pins one numeric fuzz seed per run so retries replay it")
        self.assertTrue(calls[2]["selectionExists"])
        self.assertEqual(calls[2]["output"], str(fx["dir"] / "playwright-results/results.json"))
        self.assertEqual(fx["selection"]()["projects"], PROJECTS)
        checked = fx["run"]("evidence")
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertRegex(checked.stdout, r"Release evidence complete")

    def test_unknown_partial_mixed_duplicate_and_malformed_discovery_cannot_launch_tests(self) -> None:
        cases = [
            ["smoke", "examples"],
            ["release", "release-dark"],
            [*CONFIGURED, "release-harsh-next"],
            [*CONFIGURED, "release-next"],
            [*CONFIGURED, "release"],
            ["smoke-dark@release", "harsh@release"],
        ]
        for names in cases:
            fx = self.fixture({"discovery": {"config": {"projects": [{"name": name} for name in names]}, "suites": []}})
            self.assertEqual(fx["run"]().returncode, 1)
            self.assertEqual(len(fx["calls"]()), 1)
            self.assertFalse((fx["dir"] / "playwright-results/release-selection.json").exists())
        for overrides in (
            {"rawDiscovery": "not JSON"},
            {"discovery": {}},
            {"discovery": {"config": {"projects": [{"name": name} for name in CONFIGURED]}, "suites": [], "errors": [{"message": "collection failed"}]}},
        ):
            fx = self.fixture(overrides)
            self.assertEqual(fx["run"]().returncode, 1)
            self.assertEqual(len(fx["calls"]()), 1)

    def test_discovery_error_preserves_exit_and_removes_stale_files(self) -> None:
        fx = self.fixture({"discoveryStatus": 64})
        (fx["dir"] / "playwright-results").mkdir()
        (fx["dir"] / "playwright-results/release-selection.json").write_text("{}", encoding="utf-8")
        (fx["dir"] / "playwright-results/results.json").write_text("{}", encoding="utf-8")
        run = fx["run"]()
        self.assertEqual(run.returncode, 64)
        self.assertRegex(run.stderr, r"original discovery error")
        self.assertEqual(len(fx["calls"]()), 1)
        self.assertFalse((fx["dir"] / "playwright-results/release-selection.json").exists())
        self.assertFalse((fx["dir"] / "playwright-results/results.json").exists())
        self.assertEqual(fx["run"]("evidence").returncode, 1)

    def test_test_failure_preserves_exit_with_no_retry_even_without_report(self) -> None:
        fx = self.fixture({"runStatus": 7, "results": None})
        run = fx["run"]()
        self.assertEqual(run.returncode, 7)
        self.assertRegex(run.stderr, r"original test failure")
        self.assertEqual(len(fx["calls"]()), 3)
        self.assertEqual(fx["selection"]()["projects"], PROJECTS)
        checked = fx["run"]("evidence")
        self.assertEqual(checked.returncode, 1)
        self.assertRegex(checked.stdout, r"No release evidence")

    def test_missing_projects_specs_and_skipped_required_specs_remain_fatal(self) -> None:
        missing_project = _report()
        missing_project["suites"] = [s for s in missing_project["suites"] if s["specs"][0]["tests"][0]["projectName"] != "release-harsh"]
        missing_spec = _report()
        missing_spec["suites"] = [s for s in missing_spec["suites"] if s["file"] != _e2e(REQUIRED_SPECS[2])]
        skipped_spec = _report()
        skipped_spec["suites"][2]["specs"][0]["tests"].append({"projectName": "release-harsh", "status": "skipped"})
        for results in (missing_project, missing_spec, skipped_spec, None):
            fx = self.fixture({"results": results})
            self.assertEqual(fx["run"]().returncode, 0)
            checked = fx["run"]("evidence")
            self.assertEqual(checked.returncode, 1)
            self.assertRegex(checked.stdout, r"Incomplete release checks|No release evidence")

    def test_behavior_lanes_reject_missing_required_spec_at_discovery_and_altered_tests(self) -> None:
        for lane, file_name in (("dark", "lab.live-modal.spec.ts"), ("harsh", "lab.chart.spec.ts")):
            project = PROJECTS[LANES.index(lane)]
            with self.subTest(lane=lane, check="missing_at_discovery"):
                discovered = _report()
                discovered["suites"] = [s for s in discovered["suites"] if s["file"] != _e2e(file_name)]
                fx = self.fixture(
                    {
                        "discovery": {"config": {"projects": [{"name": name} for name in CONFIGURED]}, **discovered},
                        "results": _report(lane),
                    }
                )
                run = fx["run"]("run", SCRIPT, lane)
                self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
                self.assertRegex(run.stdout + run.stderr, re.escape(file_name), f"the missing {project} spec is named")
                self.assertTrue(all("--list" in call["args"] for call in fx["calls"]()), "browser tests do not start with narrowed discovery")

            for change in ("omitted", "skipped", "unrecorded"):
                with self.subTest(lane=lane, change=change):
                    results = _report(lane)
                    target = next(s for s in results["suites"] if s["file"] == _e2e(file_name))
                    if change == "omitted":
                        target["specs"].pop()
                    elif change == "skipped":
                        target["specs"][1]["tests"][0].update({"status": "skipped", "results": [{"status": "skipped"}]})
                    elif change == "unrecorded":
                        target["specs"][1]["tests"][0]["results"] = []
                    fx = self.fixture({"results": results})
                    run = fx["run"]("run", SCRIPT, lane)
                    self.assertEqual(run.returncode, 0, f"{change}: {run.stdout}{run.stderr}")
                    proof = fx["run"]("evidence", SCRIPT, lane)
                    self.assertEqual(proof.returncode, 1, f"{change}: {proof.stdout}{proof.stderr}")
                    self.assertRegex(proof.stdout + proof.stderr, re.escape(file_name), change)

    def test_expected_to_fail_case_cannot_satisfy_behavior_verdict(self) -> None:
        results = _report("dark")
        file_path = _e2e("lab.overlays.spec.ts")
        result = next(s for s in results["suites"] if s["file"] == file_path)["specs"][0]["tests"][0]
        result.update({"expectedStatus": "failed", "status": "expected", "results": [{"status": "failed"}]})
        fx = self.fixture({"results": results})
        self.assertEqual(fx["run"]("run", SCRIPT, "dark").returncode, 0, "Playwright considers the declared expected failure green")
        evidence_run = fx["run"]("evidence", SCRIPT, "dark")
        self.assertEqual(evidence_run.returncode, 1, evidence_run.stdout + evidence_run.stderr)
        self.assertRegex(evidence_run.stdout + evidence_run.stderr, r"lab\.overlays\.spec\.ts")

    def test_control_evidence_ignores_replaced_or_deleted_target_checker(self) -> None:
        control = Path(tempfile.mkdtemp(prefix="release-control-"))
        self.addCleanup(shutil.rmtree, control, True)
        (control / "tools/ci").mkdir(parents=True, exist_ok=True)
        control_runner = control / "tools/ci/release_checks.py"
        shutil.copyfile(SCRIPT, control_runner)
        shutil.copyfile(EVIDENCE_SCRIPT, control / "tools/ci/release_evidence.py")

        missing_project = _report()
        missing_project["suites"] = [s for s in missing_project["suites"] if s["specs"][0]["tests"][0]["projectName"] != PROJECTS[2]]
        missing_spec = _report()
        missing_spec["suites"] = [s for s in missing_spec["suites"] if s["file"] != _e2e(REQUIRED_SPECS[2])]
        skipped_spec = _report()
        skipped_spec["suites"][2]["specs"][0]["tests"][0]["status"] = "skipped"

        cases = [
            ("missing project", missing_project, "accept", 1, r"Incomplete release checks: project"),
            ("missing spec", missing_spec, "accept", 1, r"Incomplete release checks: release\.fuzz\.spec\.ts"),
            ("skipped spec", skipped_spec, "accept", 1, r"Incomplete release checks"),
            ("missing report", None, "accept", 1, r"No release evidence"),
            ("incompatible target checker", _report(), "reject", 0, r"Release evidence complete"),
            ("deleted target checker", _report(), "deleted", 0, r"Release evidence complete"),
        ]
        for name, results, target_checker, expected, message in cases:
            with self.subTest(case=name):
                fx = self.fixture({"results": results})
                target = fx["dir"] / "tools/ci/release_evidence.py"
                if target_checker == "deleted":
                    target.unlink()
                else:
                    exit_code = 0 if target_checker == "accept" else 97
                    target.write_text(
                        f"from pathlib import Path\nPath('target-checker-ran').write_text('target code executed')\nraise SystemExit({exit_code})\n",
                        encoding="utf-8",
                    )
                run = fx["run"]("run", control_runner)
                self.assertEqual(run.returncode, 0, f"{name}: {run.stdout}{run.stderr}")
                checked = fx["run"]("evidence", control_runner)
                self.assertEqual(checked.returncode, expected, f"{name}: {checked.stdout}{checked.stderr}")
                self.assertRegex(checked.stdout, message, name)
                self.assertFalse((fx["dir"] / "target-checker-ran").exists(), f"{name}: target checker must never execute")

    def test_evidence_refuses_narrowed_unsupported_or_malformed_saved_contract(self) -> None:
        fx = self.fixture()
        self.assertEqual(fx["run"]().returncode, 0)
        complete = fx["selection"]()
        for saved in (
            {**complete, "projects": ["release"]},
            {**complete, "specs": REQUIRED_SPECS[:2]},
            {**complete, "family": "current"},
            {**complete, "schema": 3},
            {**complete, "grep": "@release"},
            {**complete, "extra": True},
            None,
        ):
            (fx["dir"] / "playwright-results/release-selection.json").write_text(json.dumps(saved), encoding="utf-8")
            self.assertEqual(fx["run"]("evidence").returncode, 1)
        (fx["dir"] / "playwright-results/release-selection.json").write_text("not JSON", encoding="utf-8")
        self.assertEqual(fx["run"]("evidence").returncode, 1)

    def test_hosted_evidence_rejects_saved_selection_narrowed_after_recording(self) -> None:
        fx = self.fixture({"results": _report("dark")})
        output = fx["dir"] / "github-output"
        run = fx["run"]("run", SCRIPT, "dark", {"GITHUB_OUTPUT": str(output)})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        match = re.search(r"^selection-sha256=([0-9a-f]{64})$", output.read_text(encoding="utf-8"), re.MULTILINE)
        self.assertIsNotNone(match, "the control launcher recorded the discovery digest")
        sha = match.group(1)
        self.assertTrue(all(not call.get("githubOutput") for call in fx["calls"]()), "target Playwright receives no step output path")
        env = {"GITHUB_ACTIONS": "true", "RELEASE_SELECTION_SHA256": sha}
        self.assertEqual(fx["run"]("evidence", SCRIPT, "dark", env).returncode, 0)
        self.assertEqual(fx["run"]("evidence", SCRIPT, "dark", {"GITHUB_ACTIONS": "true"}).returncode, 1, "hosted evidence requires a discovery digest")

        current = fx["selection"]()
        current["tests"] = current["tests"][1:]  # every required spec remains represented
        results = _report("dark")
        results["suites"][0]["specs"].pop(0)
        (fx["dir"] / "playwright-results/release-selection.json").write_text(json.dumps(current), encoding="utf-8")
        (fx["dir"] / "playwright-results/results.json").write_text(json.dumps(results), encoding="utf-8")
        checked = fx["run"]("evidence", SCRIPT, "dark", env)
        self.assertEqual(checked.returncode, 1)
        self.assertRegex(checked.stdout + checked.stderr, r"(?i)selection.*(digest|differ|changed|match)")

    def test_unsupported_runner_arguments_exit_64_without_discovery(self) -> None:
        fx = self.fixture()
        self.assertEqual(fx["run"]("list").returncode, 64)
        self.assertFalse((fx["dir"] / "calls.jsonl").exists())

    def test_three_lanes_partition_whole_project_contract(self) -> None:
        selected: list[str] = []
        for index, lane in enumerate(("release", "dark", "harsh")):
            project = PROJECTS[index]
            results = _report(lane)
            fx = self.fixture({"results": results})
            run = fx["run"]("run", SCRIPT, lane)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            args = fx["calls"]()[-1]["args"]
            self.assertEqual([a for a in args if a.startswith("--project=")], [f"--project={project}"])
            expected_workers = 3 if lane == "harsh" else (2 if lane == "dark" else 1)
            self.assertIn(f"--workers={expected_workers}", args)
            selected.extend(fx["selection"]()["projects"])
            self.assertEqual(fx["run"]("evidence", SCRIPT, lane).returncode, 0)
            self.assertEqual(fx["run"]("evidence").returncode, 1, "a lane report cannot stand in for the complete suite")
            other = "harsh" if lane == "dark" else "dark"
            self.assertEqual(fx["run"]("evidence", SCRIPT, other).returncode, 1, "a different lane cannot accept this saved selection")
            results["suites"] = []
            (fx["dir"] / "playwright-results/results.json").write_text(json.dumps(results), encoding="utf-8")
            self.assertEqual(fx["run"]("evidence", SCRIPT, lane).returncode, 1, "an empty lane fails structural evidence")
        self.assertEqual(selected, PROJECTS, "all required projects run once across the matrix")

    def test_explicit_seed_is_preserved_across_release_lane_run(self) -> None:
        fx = self.fixture({"results": _report("release")})
        run = fx["run"]("run", SCRIPT, "release", {"SEED": "1430321236"})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(fx["calls"]()[-1]["seed"], "1430321236")
        self.assertRegex(run.stdout, r"Release fuzz seed: SEED=1430321236")

    def test_unsupported_lane_cannot_launch_or_accept_contract(self) -> None:
        fx = self.fixture()
        self.assertEqual(fx["run"]("run", SCRIPT, "typo").returncode, 1)
        self.assertEqual(len(fx["calls"]()), 1, "only discovery ran")
        self.assertEqual(fx["run"]().returncode, 0)
        self.assertEqual(fx["run"]("evidence", SCRIPT, "typo").returncode, 1)


if __name__ == "__main__":
    unittest.main()
