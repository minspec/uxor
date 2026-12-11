"""Execute the release workflow's shell where its launcher, evidence, provenance and required verdict meet.

Network, Docker and browsers are not needed: a failed launcher is stubbed, while its summary and
failure tools are real.
Run: python3 -m unittest tools/tests/test_release_checks_workflow.py
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.ci.release_failure import classify_failure  # noqa: E402
from tools.tests.workflow_step import step_in  # noqa: E402

WORKFLOW_FILE = ".github/workflows/release-checks.yml"
WORKFLOW = (REPO_ROOT / WORKFLOW_FILE).read_text(encoding="utf-8")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _unquote(value: str) -> str:
    text = re.sub(r"\s+#.*$", "", value)
    match = re.fullmatch(r"(['\"])(.*)\1", text)
    return match.group(2) if match else text


def _job_text(job: str, definition: str = WORKFLOW) -> str:
    lines = definition.split("\n")
    target = f"    {job}:"
    if target not in lines:
        raise AssertionError(f"missing job {job}")
    first = lines.index(target)
    end = first + 1
    while end < len(lines) and not re.match(r"^ {4}[a-z-]+:\s*$", lines[end]):
        end += 1
    return "\n".join(lines[first:end])


def _steps(job: str) -> list[dict[str, Any]]:
    lines = _job_text(job).split("\n")
    items: list[dict[str, Any]] = []
    step: dict[str, Any] | None = None
    i = lines.index("        steps:") + 1
    while i < len(lines):
        line = lines[i]
        if line.startswith("            - "):
            step = {"env": {}, "with": {}}
            items.append(step)
        entry = re.match(r"^ {12}(?:- | {2})([a-z-]+):\s?(.*)$", line)
        if not entry or step is None:
            i += 1
            continue
        key, value = entry.group(1), entry.group(2)
        if key == "run" and value.startswith("|"):
            block: list[str] = []
            while i + 1 < len(lines) and (not lines[i + 1].strip() or _indent(lines[i + 1]) > 14):
                i += 1
                block.append(lines[i])
            depths = [_indent(ln) for ln in block if ln.strip()]
            depth = min(depths) if depths else 0
            step["run"] = "\n".join(ln[depth:] for ln in block)
        elif key in ("with", "env"):
            while i + 1 < len(lines) and (not lines[i + 1].strip() or _indent(lines[i + 1]) > 14):
                i += 1
                item = re.match(r"^ {18}([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", lines[i])
                if item:
                    step[key][item.group(1)] = _unquote(item.group(2))
        else:
            step[key] = _unquote(value)
        i += 1
    return items


_TOKEN_RE = re.compile(
    r"""\s*(?:
        (?P<op>\|\||&&|==|!=|[!()])
        | (?P<sq>'(?:''|[^'])*')
        | (?P<dq>"(?:\\.|[^"\\])*")
        | (?P<call>(?:success|failure|always|cancelled)\(\))
        | (?P<path>(?:steps|github|needs|matrix|inputs)\.[A-Za-z0-9_.-]+)
        | (?P<bool>\b(?:true|false)\b)
        | (?P<num>\b[0-9]+\b)
        | (?P<bad>\S)
    )""",
    re.VERBOSE,
)


def _lookup_path(path: str, context: dict[str, Any]) -> Any:
    value: Any = context
    for part in path.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return ""
    return "" if value is None else value


def _expression_value(condition: str, context: dict[str, Any] | None = None, failed: bool = False) -> Any:
    """Evaluate the scalar/boolean subset used by workflow conditions and checkout refs; unknown syntax fails closed."""
    ctx = context or {}
    body = re.sub(r"^\$\{\{\s*|\s*\}\}$", "", condition)
    tokens: list[tuple[str, Any]] = []
    pos = 0
    while pos < len(body):
        m = _TOKEN_RE.match(body, pos)
        if not m:
            break
        if m.lastgroup == "bad":
            raise AssertionError(f"unsupported condition {condition}")
        kind = m.lastgroup
        raw = m.group(kind)
        if kind == "op":
            tokens.append((raw, raw))
        elif kind == "sq":
            tokens.append(("val", raw[1:-1].replace("''", "'")))
        elif kind == "dq":
            tokens.append(("val", raw[1:-1].replace('\\"', '"')))
        elif kind == "call":
            status_map = {"success()": not failed, "failure()": failed, "always()": True, "cancelled()": False}
            tokens.append(("val", status_map[raw]))
        elif kind == "path":
            tokens.append(("val", _lookup_path(raw, ctx)))
        elif kind == "bool":
            tokens.append(("val", raw == "true"))
        elif kind == "num":
            tokens.append(("val", int(raw)))
        pos = m.end()

    cursor = 0

    def peek() -> tuple[str, Any] | None:
        return tokens[cursor] if cursor < len(tokens) else None

    def consume() -> tuple[str, Any]:
        nonlocal cursor
        tok = tokens[cursor]
        cursor += 1
        return tok

    def parse_or() -> Any:
        left = parse_and()
        while (tok := peek()) and tok[0] == "||":
            consume()
            right = parse_and()
            left = left if left else right
        return left

    def parse_and() -> Any:
        left = parse_eq()
        while (tok := peek()) and tok[0] == "&&":
            consume()
            right = parse_eq()
            left = right if left else left
        return left

    def parse_eq() -> Any:
        left = parse_unary()
        while (tok := peek()) and tok[0] in ("==", "!="):
            op = consume()[0]
            right = parse_unary()
            eq = (left == right) if type(left) is type(right) else (str(left) == str(right) and not isinstance(left, bool) and not isinstance(right, bool))
            left = eq if op == "==" else not eq
        return left

    def parse_unary() -> Any:
        if (tok := peek()) and tok[0] == "!":
            consume()
            return not bool(parse_unary())
        return parse_primary()

    def parse_primary() -> Any:
        tok = peek()
        if tok is None:
            raise AssertionError(f"unsupported condition {condition}")
        if tok[0] == "(":
            consume()
            val = parse_or()
            if not peek() or consume()[0] != ")":
                raise AssertionError(f"unsupported condition {condition}")
            return val
        if tok[0] == "val":
            return consume()[1]
        raise AssertionError(f"unsupported condition {condition}")

    value = parse_or()
    if cursor != len(tokens):
        raise AssertionError(f"unsupported condition {condition}")
    return value


def _holds(condition: str | None, context: dict[str, Any] | None = None, failed: bool = False) -> bool:
    if not condition:
        return not failed
    explicit_status = bool(re.search(r"\b(?:success|failure|always|cancelled)\(\)", condition))
    return (explicit_status or not failed) and bool(_expression_value(condition, context, failed))


def _result(outcome: str, outputs: dict[str, str] | None = None) -> dict[str, Any]:
    return {"outcome": outcome, "conclusion": outcome, "outputs": outputs or {}}


class ReleaseChecksWorkflowTest(unittest.TestCase):
    def scratch(self) -> dict[str, Path]:
        directory = Path(tempfile.mkdtemp(prefix="release-checks-workflow-"))
        self.addCleanup(shutil.rmtree, directory, True)
        bin_dir = directory / "bin"
        temp_dir = directory / "temp"
        bin_dir.mkdir()
        temp_dir.mkdir()
        return {"dir": directory, "bin": bin_dir, "temp": temp_dir}

    def shell(self, script_text: str, fx: dict[str, Path], extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script_text],
            cwd=fx["dir"],
            capture_output=True,
            text=True,
            env={
                "PATH": f"{fx['bin']}:{os.environ.get('PATH', '')}",
                "RUNNER_TEMP": str(fx["temp"]),
                **(extra or {}),
            },
            check=False,
        )

    def executable(self, fx: dict[str, Path], name: str, script_text: str) -> None:
        target = fx["bin"] / name
        target.write_text(f"#!/usr/bin/env bash\n{script_text}\n", encoding="utf-8")
        os.chmod(target, 0o755)

    def test_launcher_failure_retains_exit_and_missing_evidence_fails_closed(self) -> None:
        fx = self.scratch()
        error = 'Error: Project(s) "unknown-project" not found.'
        stub = f"echo '{error}' >&2\nexit 37"
        self.executable(fx, "python3", stub)
        self.executable(fx, "node", stub)
        self.executable(fx, "npx", stub)
        launch = self.shell(
            step_in(WORKFLOW, "checks", "tests")["run"],
            fx,
            {"RELEASE_RUNNER": str(fx["dir"] / "release-runner.py")},
        )
        self.assertEqual(launch.returncode, 37, launch.stdout + launch.stderr)
        self.assertRegex(launch.stdout + launch.stderr, r"unknown-project")

        report = fx["dir"] / "playwright-results/results.json"
        output = fx["temp"] / "summary-output"
        summary = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools/ci/playwright_summary.py"), str(report)],
            cwd=fx["dir"],
            capture_output=True,
            text=True,
            env={"PATH": os.environ.get("PATH", ""), "TESTS_OUTCOME": "failure", "GITHUB_OUTPUT": str(output)},
            check=False,
        )
        self.assertEqual(summary.returncode, 2, summary.stdout + summary.stderr)
        self.assertFalse(report.exists(), "no fabricated browser report")
        browser_attempts = json.loads((fx["dir"] / "playwright-results/failed-attempts.json").read_text(encoding="utf-8"))
        self.assertEqual(browser_attempts["status"], "missing")
        self.assertIsNone(browser_attempts["counts"], "missing evidence is not measured zero failures")
        self.assertEqual(browser_attempts["attempts"], [])

    def test_missing_structural_evidence_remains_fatal_and_steps_cannot_be_tolerated(self) -> None:
        fx = self.scratch()
        check = _steps("checks")
        for step_id in ("tests", "evidence", "results", "properties"):
            step = next((s for s in check if s.get("id") == step_id), {})
            self.assertNotEqual(step.get("continue-on-error"), "true", f"{step_id} must remain fatal")
        ev = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools/ci/release_evidence.py"), "--project", "release", str(fx["dir"] / "missing.json")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ev.returncode, 1, ev.stdout + ev.stderr)

    def test_release_checks_run_suite_prod_image_and_engines_unconditionally_fresh(self) -> None:
        self.assertNotRegex(_job_text("checks"), r"(?m)^ {8}if:", "checks has no skip condition")
        self.assertNotRegex(_job_text("prod-image"), r"(?m)^ {8}if:", "prod-image has no skip condition")
        self.assertNotRegex(_job_text("prod-image"), r"\breuse\b", "prod-image never borrows a prior pass")
        self.assertRegex(_job_text("engines"), r"(?m)^ {8}if: github\.event_name == 'pull_request'$", "engines runs fresh on every PR into main")
        self.assertRegex(_job_text("engines"), r"browser: \[firefox, webkit\]")

    def test_required_verdict_fails_closed_whenever_any_fresh_lane_fails_or_skips(self) -> None:
        fx = self.scratch()
        verdict = next(s for s in _steps("verdict") if s.get("id") == "decide")
        cases = [
            # (event, record, changed, release_plan, suite, complete, image, engines, expected)
            ("daily", "false", "success", "skipped", "success", "skipped", "success", "skipped", 0),
            ("daily", "false", "success", "skipped", "failure", "skipped", "success", "skipped", 1),
            ("daily", "false", "success", "skipped", "skipped", "skipped", "success", "skipped", 1),
            ("daily", "false", "success", "skipped", "success", "skipped", "failure", "skipped", 1),
            ("daily", "false", "success", "skipped", "success", "skipped", "cancelled", "skipped", 1),
            ("daily", "false", "success", "skipped", "success", "skipped", "skipped", "skipped", 1),
            ("daily", "false", "failure", "skipped", "skipped", "skipped", "skipped", "skipped", 1),
            ("workflow_dispatch", "false", "success", "skipped", "success", "skipped", "success", "skipped", 0),
            ("workflow_dispatch", "true", "success", "skipped", "success", "success", "success", "skipped", 0),
            ("workflow_dispatch", "true", "success", "skipped", "success", "skipped", "success", "skipped", 1),
            ("workflow_dispatch", "true", "success", "skipped", "success", "failure", "success", "skipped", 1),
            ("workflow_dispatch", "false", "success", "skipped", "skipped", "skipped", "skipped", "skipped", 1),
            ("pull_request", "false", "success", "success", "success", "skipped", "success", "success", 0),
            ("pull_request", "false", "success", "failure", "success", "skipped", "success", "success", 1),
            ("pull_request", "false", "success", "skipped", "success", "skipped", "success", "success", 1),
            ("pull_request", "false", "success", "cancelled", "success", "skipped", "success", "success", 1),
            ("pull_request", "false", "success", "success", "failure", "skipped", "success", "success", 1),
            ("pull_request", "false", "success", "success", "skipped", "skipped", "success", "success", 1),
            ("pull_request", "false", "success", "success", "success", "skipped", "failure", "success", 1),
            ("pull_request", "false", "success", "success", "success", "skipped", "skipped", "success", 1),
            ("pull_request", "false", "success", "success", "success", "skipped", "success", "failure", 1),
            ("pull_request", "false", "success", "success", "success", "skipped", "success", "skipped", 1),
            ("pull_request", "false", "success", "success", "success", "failure", "success", "success", 1),
            ("pull_request", "false", "failure", "skipped", "skipped", "skipped", "skipped", "skipped", 1),
        ]
        for event, record, changed, release_plan, suite, complete, image, engines, expected in cases:
            out = self.shell(
                verdict["run"],
                fx,
                {
                    "EVENT": event,
                    "RECORD": record,
                    "CHANGED": changed,
                    "RELEASE_PLAN": release_plan,
                    "SUITE": suite,
                    "COMPLETE": complete,
                    "PROD_IMAGE": image,
                    "ENGINES": engines,
                },
            )
            self.assertEqual(
                out.returncode,
                expected,
                f"{event}/record={record}/{changed}/plan={release_plan}/suite={suite}/complete={complete}/image={image}/engines={engines}: {out.stdout}{out.stderr}",
            )
        self.assertRegex(
            _job_text("verdict"),
            r"(?m)^ {8}name: \$\{\{ github\.event_name == 'pull_request' && 'Release checks' \|\| ",
            "only the pull request publishes Release checks",
        )

    def test_verdict_and_daily_issue_wait_for_and_read_prod_image(self) -> None:
        for job in ("verdict", "issue"):
            text = _job_text(job)
            match = re.search(r"(?m)^ {8}needs:\s*\[([^\]]*)\]", text)
            needs = [name.strip() for name in match.group(1).split(",")] if match else []
            self.assertIn("prod-image", needs, f"{job} needs prod-image: {', '.join(needs)}")
            self.assertRegex(
                text,
                r"(?m)^\s+PROD_IMAGE:\s*\$\{\{\s*needs\.prod-image\.result\s*\}\}\s*$",
                f"{job} reads needs.prod-image.result as PROD_IMAGE",
            )

    def test_daily_issue_reports_failed_prod_image_and_closes_only_when_all_pass(self) -> None:
        issue = next(s for s in _steps("issue") if s.get("run"))
        for image, record, complete, closed, reported in (
            ("success", "false", "skipped", True, False),
            ("failure", "false", "skipped", False, True),
            ("cancelled", "false", "skipped", False, True),
            ("skipped", "false", "skipped", False, True),
            ("success", "true", "success", True, False),
            ("success", "true", "failure", False, True),
        ):
            fx = self.scratch()
            gh_log = fx["dir"] / "gh.log"
            self.executable(fx, "gh", f'echo "$*" >> "{gh_log}"\nif [ "$1 $2" = "issue list" ]; then echo 7; fi')
            out = self.shell(
                issue["run"],
                fx,
                {
                    "REPO": "owner/repo",
                    "RECORD": record,
                    "CHANGED": "success",
                    "RESULT": "success",
                    "COMPLETE": complete,
                    "PROD_IMAGE": image,
                    "COMMIT": "abc1234",
                    "RUN_URL": "https://example.test/run",
                },
            )
            self.assertEqual(out.returncode, 0, f"{image}: {out.stdout}{out.stderr}")
            calls = gh_log.read_text(encoding="utf-8") if gh_log.exists() else ""
            self.assertEqual(
                bool(re.search(r"(?m)^issue close 7\b", calls)),
                closed,
                f"production image {image}/record={record}/complete={complete}: gh calls:\n{calls}",
            )
            self.assertEqual(
                bool(re.search(r"(?m)^issue comment 7\b", calls)),
                reported,
                f"production image {image}/record={record}/complete={complete}: gh calls:\n{calls}",
            )

    def test_schedule_only_starts_daily_run_on_dev_and_nothing_else_runs(self) -> None:
        start = _steps("start")
        self.assertEqual(len(start), 1)
        self.assertRegex(start[0]["run"], r'^gh workflow run release-checks\.yml --repo "\$REPO" --ref dev -f daily=true$')
        self.assertNotRegex(_job_text("start"), r"actions/checkout")
        for job in ("changed", "verdict"):
            condition = re.search(r"(?m)^ {8}if: (.*)$", _job_text(job)).group(1)
            self.assertFalse(_holds(condition, {"github": {"event_name": "schedule"}}), f"{job} does not run on the schedule")
        issue_cond = re.search(r"(?m)^ {8}if: (.*)$", _job_text("issue")).group(1)
        needs = {"changed": {"result": "success"}, "checks": {"result": "failure"}, "complete": {"result": "skipped"}, "prod-image": {"result": "success"}}
        for event, daily, ref, expected in (
            ("workflow_dispatch", True, "refs/heads/dev", True),
            ("workflow_dispatch", True, "refs/heads/feature", False),
            ("workflow_dispatch", False, "refs/heads/dev", False),
            ("schedule", "", "refs/heads/main", False),
            ("pull_request", "", "refs/pull/7/merge", False),
        ):
            self.assertEqual(
                _holds(issue_cond, {"github": {"event_name": event, "ref": ref}, "inputs": {"daily": daily}, "needs": needs}),
                expected,
                f"issue: {event}/{daily}/{ref}",
            )

    def test_matrix_cannot_publish_baselines_until_all_lanes_and_frozen_checkout_succeed(self) -> None:
        self.assertRegex(_job_text("checks"), r"fail-fast: false")
        self.assertRegex(_job_text("checks"), r"lane: \[release, dark, harsh\]")
        self.assertRegex(_job_text("checks"), r"RELEASE_LANE: \$\{\{ matrix\.lane \}\}")
        self.assertNotRegex(_job_text("checks"), r"name: release-(?:checks-(?:pr-)?passed|baseline)")
        complete_cond = re.search(r"(?m)^ {8}if: (.*)$", _job_text("complete")).group(1)
        for event, record, state, expected in (
            ("workflow_dispatch", True, "success", True),
            ("workflow_dispatch", True, "failure", False),
            ("workflow_dispatch", True, "cancelled", False),
            ("workflow_dispatch", True, "skipped", False),
            ("workflow_dispatch", False, "success", False),
            ("pull_request", False, "success", False),
            ("pull_request", True, "success", False),
        ):
            self.assertEqual(
                _holds(
                    complete_cond,
                    {"github": {"event_name": event}, "inputs": {"record": record}, "needs": {"checks": {"result": state}}},
                ),
                expected,
                f"complete gate: {event}/record={record}/checks={state}",
            )
        properties = next(s for s in _steps("checks") if s.get("id") == "properties")
        for lane in ("release", "dark", "harsh"):
            self.assertEqual(
                _holds(properties["if"], {"matrix": {"lane": lane}, "steps": {"start": _result("success")}}),
                lane == "release",
                "PHP properties run once",
            )
        verdict = next(s for s in _steps("verdict") if s.get("id") == "decide")
        fx = self.scratch()
        for state in ("failure", "skipped", "cancelled"):
            out = self.shell(
                verdict["run"],
                fx,
                {
                    "EVENT": "workflow_dispatch",
                    "RECORD": "true",
                    "CHANGED": "success",
                    "RELEASE_PLAN": "skipped",
                    "SUITE": "success",
                    "COMPLETE": state,
                    "PROD_IMAGE": "success",
                    "ENGINES": "skipped",
                },
            )
            self.assertEqual(out.returncode, 1, "record=true requires aggregate completion")
        pr_pass = self.shell(
            verdict["run"],
            fx,
            {
                "EVENT": "pull_request",
                "RECORD": "false",
                "CHANGED": "success",
                "RELEASE_PLAN": "success",
                "SUITE": "success",
                "COMPLETE": "skipped",
                "PROD_IMAGE": "success",
                "ENGINES": "success",
            },
        )
        self.assertEqual(pr_pass.returncode, 0, "PR Release checks stays green when complete is gated off")
        complete_steps = _steps("complete")
        self.assertNotIn("continue-on-error", next(s for s in complete_steps if s.get("id") == "provenance"))
        record = next(s for s in complete_steps if s["with"].get("name") == "release-baseline")
        self.assertIn("success()", record["if"])
        self.assertNotIn("continue-on-error", record)
        for step in (s for s in _steps("checks") if "upload-artifact" in s.get("uses", "")):
            self.assertIn("${{ matrix.lane }}", step["with"]["name"], "concurrent lanes have distinct artifacts")

    def test_monthly_runs_for_non_draft_same_repo_release_branches_and_uses_dev_baseline(self) -> None:
        monthly = (REPO_ROOT / ".github/workflows/monthly.yml").read_text(encoding="utf-8")
        self.assertRegex(
            monthly,
            r"(?m)^ {4}pull_request:\n {8}types: \[opened, synchronize, reopened, ready_for_review\]\n {8}branches: \[main\]",
        )
        check = _job_text("eligible", monthly)
        condition = re.search(r"(?m)^ {8}if: (.*)$", check).group(1)
        eligibility = step_in(monthly, "eligible", "select")
        self.assertTrue(eligibility and eligibility["run"], "the central eligibility decision can be exercised")
        self.assertNotRegex(check, r"actions: write|actions/checkout", "eligibility reads only the event")

        fx = self.scratch()
        output = fx["temp"] / "monthly-output"
        cases = [
            ("pull_request", "dev", "example/project", False, True),
            ("pull_request", "dev", "example/project", True, False),
            ("pull_request", "release/0.3.5", "example/project", False, True),
            ("pull_request", "release/0.3.5", "example/project", True, False),
            ("pull_request", "release-0.3.5", "example/project", False, False),
            ("pull_request", "topic/release-0.3.5", "example/project", False, False),
            ("pull_request", "release/0.3.5", "fork/project", False, False),
            ("pull_request", "dev", "fork/project", False, False),
            ("pull_request", "maintenance", "example/project", False, False),
            ("pull_request", "automation/release/0.3.5", "example/project", False, False),
            ("pull_request", "release/v0.3.5", "example/project", False, False),
            ("pull_request", "release/0.3.5-rc.1", "example/project", False, False),
            ("pull_request", "release-0.3.5/follow-up", "example/project", False, False),
            ("workflow_dispatch", "maintenance", "example/project", False, True),
            ("schedule", "main", "example/project", False, False),
        ]
        for event, branch, repo, draft, eligible in cases:
            label = f"{event}/{branch}/{repo}/draft={draft}"
            github = {
                "event_name": event,
                "head_ref": branch,
                "ref_name": branch,
                "repository": "example/project",
                "event": {"pull_request": {"draft": draft, "head": {"repo": {"full_name": repo}}}},
            }
            output.write_text("", encoding="utf-8")
            if _holds(condition, {"github": github}):
                out = self.shell(eligibility["run"], fx, {"EVENT": event, "BRANCH": branch, "GITHUB_OUTPUT": str(output)})
                self.assertEqual(out.returncode, 0, f"{label}: {out.stdout}{out.stderr}")
            self.assertEqual(bool(re.search(r"(?m)^run=true$", output.read_text(encoding="utf-8"))), eligible, label)

        for job in ("php", "browsers", "report"):
            text = _job_text(job, monthly)
            self.assertRegex(text, r"(?m)^ {8}needs: .*\beligible\b", f"{job} waits on the same eligibility decision")
            self.assertRegex(text, r"needs\.eligible\.outputs\.run == 'true'", f"{job} uses the decision")
        report_text = _job_text("report", monthly)
        baseline = re.search(r"(?m)^ {18}REF: (.*)$", report_text).group(1)
        self.assertEqual(
            _expression_value(baseline, {"github": {"event_name": "pull_request", "head_ref": "release/0.3.5", "ref_name": "270/merge"}}),
            "dev",
        )
        self.assertEqual(
            _expression_value(baseline, {"github": {"event_name": "workflow_dispatch", "ref_name": "my-branch"}}),
            "my-branch",
        )

    def test_checkout_provenance_must_match_frozen_target_before_exposing_tested_revision(self) -> None:
        fx = self.scratch()
        actual = "a" * 40
        self.executable(fx, "git", f"echo '{actual}'")
        provenance = step_in(WORKFLOW, "checks", "provenance")
        output = fx["temp"] / "environment"
        for resolved in (actual, "b" * 40):
            output.write_text("", encoding="utf-8")
            run = self.shell(provenance["run"], fx, {"RESOLVED_SHA": resolved, "RESOLVED_REF": "dev", "GITHUB_ENV": str(output)})
            if resolved == actual:
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").strip().split("\n"))
                self.assertEqual(values, {"TESTED_SHA": actual, "TESTED_REF": "dev", "RESOLVED_SHA": resolved, "RESOLVED_REF": "dev"})
            else:
                self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
                self.assertRegex(run.stdout + run.stderr, r"differs from resolved target")
                self.assertEqual(output.read_text(encoding="utf-8"), "", "a mismatched checkout gets no tested revision")

    def test_checkout_trust_rejects_substituted_resolver_and_moving_dev_head(self) -> None:
        for job in ("checks", "engines", "complete"):
            with self.subTest(job=job):
                fx = self.scratch()

                def git(*args: str) -> str:
                    run = subprocess.run(
                        ["git", *args],
                        cwd=fx["dir"],
                        capture_output=True,
                        text=True,
                        env={"PATH": os.environ.get("PATH", "")},
                        check=False,
                    )
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    return run.stdout.strip()

                git("init", "--initial-branch=dev")

                def commit(text: str) -> str:
                    (fx["dir"] / "candidate.txt").write_text(f"{text}\n", encoding="utf-8")
                    git("add", "candidate.txt")
                    git("-c", "user.name=Local proof", "-c", "user.email=proof@example.invalid", "commit", "-m", "test: candidate revision")
                    return git("rev-parse", "HEAD")

                event_sha = commit("reviewed event revision")
                git("checkout", "-b", "outside-maintained-branch")
                substituted_sha = commit("resolver-selected code outside the maintained branch")
                git("checkout", "dev")
                advanced_dev = commit("dev advanced after target resolution")

                checkout = next(s for s in _steps(job) if s.get("id") == "checkout")
                provenance = step_in(WORKFLOW, job, "provenance")
                output = fx["temp"] / "environment"
                executed = fx["dir"] / "target-executed"

                self.assertEqual(checkout["with"]["ref"], "${{ github.sha }}", "no event checks out a branch name")
                if job == "checks":
                    self.assertNotIn("sparse-checkout", checkout["with"], "release-only specs and helpers require the full target checkout")

                cases = [
                    ("daily run cannot substitute another commit", "workflow_dispatch", substituted_sha, event_sha, 1),
                    ("daily run cannot be moved to an advanced dev", "workflow_dispatch", advanced_dev, event_sha, 1),
                    ("pull request cannot substitute another commit", "pull_request", substituted_sha, event_sha, 1),
                    ("daily run retains its immutable event", "workflow_dispatch", event_sha, event_sha, 0),
                    ("pull request retains its immutable event", "pull_request", event_sha, event_sha, 0),
                ]
                for name, event, resolved, expected_checkout, expected_status in cases:
                    ref = _expression_value(
                        checkout["with"]["ref"],
                        {"github": {"event_name": event, "sha": event_sha}, "needs": {"changed": {"outputs": {"ref": resolved}}}},
                    )
                    git("checkout", "--detach", ref)
                    actual = git("rev-parse", "HEAD")
                    output.write_text("", encoding="utf-8")
                    executed.unlink(missing_ok=True)
                    checked = self.shell(
                        f"{provenance['run']}\nprintf 'target command ran\\n' > target-executed",
                        fx,
                        {"RESOLVED_SHA": resolved, "RESOLVED_REF": "dev" if event == "workflow_dispatch" else "event", "GITHUB_ENV": str(output)},
                    )
                    self.assertEqual(checked.returncode, expected_status, f"{name}: {checked.stdout}{checked.stderr}")
                    self.assertEqual(actual, expected_checkout, name)
                    self.assertEqual(executed.exists(), expected_status == 0, name)
                    if expected_status:
                        self.assertRegex(checked.stdout + checked.stderr, r"differs from resolved target", name)
                        self.assertEqual(output.read_text(encoding="utf-8"), "", f"{name}: no false tested revision is exported")

    def test_issue_classification_names_first_causal_failure_ignoring_advisories(self) -> None:
        check = _steps("checks")
        name_of = lambda step_id: next(s["name"] for s in check if s.get("id") == step_id)
        failed = _result("failure")
        passed = _result("success")
        advisory = {"outcome": "failure", "conclusion": "success"}
        cases = [
            ({"start": failed, "tests": _result("skipped"), "results": failed}, "not-reached", "setup failure", "start"),
            ({"tests": failed, "evidence": failed, "results": failed}, "missing", "Playwright invocation failure (report unavailable)", "tests"),
            ({"tests": failed, "evidence": passed, "results": _result("success", {"failed": "1"})}, "valid", "browser test failure", "tests"),
            ({"tests": passed, "evidence": failed, "results": passed}, "valid", "incomplete release evidence", "evidence"),
            ({"tests": passed, "evidence": passed, "properties": failed, "results": passed}, "valid", "PHP property failure", "properties"),
            ({"tests": passed, "results": failed}, "invalid", "missing or invalid browser evidence", "results"),
            ({"tests": passed, "evidence": passed, "properties": passed, "results": passed, "timings": advisory}, "valid", "", None),
        ]
        for context, status, category, step_id in cases:
            self.assertEqual(classify_failure(context, status), {"category": category, "step": name_of(step_id) if step_id else ""})

    def test_issue_classification_cli_preserves_unavailable_counts_and_exports_category_and_step(self) -> None:
        fx = self.scratch()
        output = fx["temp"] / "classification-output"
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools/ci/release_failure.py")],
            cwd=fx["dir"],
            capture_output=True,
            text=True,
            env={
                "PATH": os.environ.get("PATH", ""),
                "GITHUB_OUTPUT": str(output),
                "REPORT_STATUS": "missing",
                "RELEASE_STEPS": json.dumps({"tests": _result("failure"), "evidence": _result("failure"), "results": _result("failure")}),
            },
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        data = json.loads((fx["dir"] / "playwright-results/release-failure.json").read_text(encoding="utf-8"))
        self.assertEqual(data["category"], "Playwright invocation failure (report unavailable)")
        self.assertEqual(data["step"], "Playwright (release checks)")
        self.assertNotIn("counts", data, "classification does not manufacture browser measurements")
        exported = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").strip().split("\n"))
        self.assertEqual(exported, {"category": data["category"], "step": data["step"]})

    def test_valid_report_with_global_error_and_no_failed_test_does_not_claim_browser_test_failure(self) -> None:
        fx = self.scratch()
        (fx["dir"] / "playwright-results").mkdir()
        error = "Error: Global setup failed before any browser test"
        (fx["dir"] / "playwright-results/results.json").write_text(
            json.dumps(
                {
                    "config": {
                        "version": "1.58.2",
                        "rootDir": str(fx["dir"]),
                        "projects": [{"name": "release"}, {"name": "release-dark"}, {"name": "release-harsh"}],
                    },
                    "suites": [],
                    "errors": [{"message": error}],
                    "stats": {"expected": 0, "skipped": 0, "unexpected": 0, "flaky": 0},
                }
            ),
            encoding="utf-8",
        )
        summary_output = fx["temp"] / "summary-output"
        summary = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools/ci/playwright_summary.py"), "playwright-results/results.json"],
            cwd=fx["dir"],
            capture_output=True,
            text=True,
            env={"PATH": os.environ.get("PATH", ""), "TESTS_OUTCOME": "failure", "GITHUB_OUTPUT": str(summary_output)},
            check=False,
        )
        self.assertEqual(summary.returncode, 0, summary.stdout + summary.stderr)
        outputs = dict(line.split("=", 1) for line in summary_output.read_text(encoding="utf-8").strip().split("\n"))
        self.assertEqual(outputs["status"], "valid")
        self.assertEqual(outputs["failed"], "0")
        attempts = json.loads((fx["dir"] / "playwright-results/failed-attempts.json").read_text(encoding="utf-8"))
        self.assertEqual(attempts["attempts"], [])
        self.assertEqual(attempts["globalErrors"], [error])
        self.assertEqual(attempts["counts"], {"passed": 0, "failed": 0, "flaky": 0, "skipped": 0})

        classified = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(REPO_ROOT / "tools/ci/release_failure.py")],
            cwd=fx["dir"],
            capture_output=True,
            text=True,
            env={
                "PATH": os.environ.get("PATH", ""),
                "REPORT_STATUS": outputs["status"],
                "RELEASE_STEPS": json.dumps({"tests": _result("failure"), "evidence": _result("failure"), "results": _result("success", outputs)}),
            },
            check=False,
        )
        self.assertEqual(classified.returncode, 0, classified.stdout + classified.stderr)
        failure = json.loads((fx["dir"] / "playwright-results/release-failure.json").read_text(encoding="utf-8"))
        self.assertEqual(
            failure,
            {"category": "Playwright run failure (no failed test reported)", "step": "Playwright (release checks)"},
        )

    def test_what_to_check_enforces_main_pr_target_policy_without_blocking_suites(self) -> None:
        changed = _steps("changed")
        self.assertFalse(any(s.get("id") == "release-plan" for s in changed), "release-plan runs in a parallel sibling job so suites are never starved")
        self.assertFalse(any(s.get("id") == "companion-readiness" for s in changed), "companion-readiness runs alongside release-plan, not in changed")
        policy = next((s for s in changed if s.get("id") == "branch-policy"), None)
        self.assertIsNotNone(policy, "What to check enforces allowed pull request branches into main")
        self.assertNotRegex(policy["run"], r"\$\{\{", "branch policy reads untrusted values from env, never inline expressions")
        for event in ("push", "schedule", "workflow_dispatch"):
            self.assertFalse(_holds(policy["if"], {"github": {"event_name": event}}), f"branch policy runs only on pull_request, not {event}")
        fx = self.scratch()
        cases = [
            ("dev", "xormania/uxor", 0),
            ("release/0.4.0", "xormania/uxor", 0),
            ("release/1.2.3", "xormania/uxor", 0),
            ("feat/my-fix", "xormania/uxor", 1),
            ("work/ux-css", "xormania/uxor", 1),
            ("release/v0.4.0", "xormania/uxor", 1),
            ("release/0.4.0-rc.1", "xormania/uxor", 1),
            ("release/next", "xormania/uxor", 1),
            ("dev", "fork/uxor", 1),
            ("release/0.4.0", "fork/uxor", 1),
        ]
        for head_ref, head_repo, expected in cases:
            run = self.shell(policy["run"], fx, {"HEAD_REF": head_ref, "HEAD_REPO": head_repo, "REPO": "xormania/uxor", "PR_NUMBER": "421"})
            self.assertEqual(run.returncode, expected, f"{head_repo}:{head_ref}: {run.stdout}{run.stderr}")
            if expected == 1:
                self.assertRegex(run.stdout + run.stderr, r"gh pr edit 421 --base dev")

    def test_parallel_release_plan_job_plans_dev_and_release_branches_and_gates_verdict(self) -> None:
        plan_job_text = _job_text("release-plan")
        self.assertRegex(plan_job_text, r"(?m)^ {8}needs: changed$", "release-plan runs in parallel with checks/engines/prod-image after changed")
        self.assertRegex(plan_job_text, r"(?m)^ {8}if: github\.event_name == 'pull_request'$", "release-plan runs only on pull requests into main")
        match = re.search(r"(?m)^ {8}needs:\s*\[([^\]]*)\]", _job_text("verdict"))
        verdict_needs = [name.strip() for name in match.group(1).split(",")] if match else []
        self.assertIn("release-plan", verdict_needs, f"verdict gates Release checks on release-plan: {', '.join(verdict_needs)}")

        job = _steps("release-plan")
        checkout_idx = next((i for i, s in enumerate(job) if s.get("uses", "").startswith("actions/checkout@")), -1)
        rehearsal_idx = next((i for i, s in enumerate(job) if re.search(r"tools/release-plan\.sh\b[^\n]*--expect\b", s.get("run", ""))), -1)
        self.assertGreaterEqual(checkout_idx, 0, "release-plan checks out the pull request")
        self.assertGreaterEqual(rehearsal_idx, 0, "release-plan runs tools/release-plan.sh on the pull request's merge commit")
        self.assertGreater(rehearsal_idx, checkout_idx, "the plan runs after the checkout it reads")
        step = job[rehearsal_idx]
        self.assertNotRegex(step["run"], r"\$\{\{", "the script reads GitHub values from its environment, not from expressions")

        merge = "c0ffee" * 6 + "c0ff"

        def plan(head_ref: str, expected_status: int = 0) -> str:
            fx = self.scratch()
            (fx["dir"] / "tools").mkdir()
            planner_path = fx["dir"] / "tools/release-plan.sh"
            planner_path.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$PLAN_CALLS"\n', encoding="utf-8")
            os.chmod(planner_path, 0o755)
            calls_file = fx["temp"] / "plan-calls"
            context = {
                "github": {
                    "event_name": "pull_request",
                    "head_ref": head_ref,
                    "sha": merge,
                    "event": {"pull_request": {"head": {"ref": head_ref}}},
                }
            }
            env = {
                name: str(_expression_value(val, context)) if re.fullmatch(r"\$\{\{.*\}\}", val) else val
                for name, val in step["env"].items()
            }
            run = self.shell(
                step["run"],
                fx,
                {
                    **env,
                    "GITHUB_SHA": merge,
                    "GITHUB_HEAD_REF": head_ref,
                    "GITHUB_EVENT_NAME": "pull_request",
                    "PLAN_CALLS": str(calls_file),
                },
            )
            self.assertEqual(run.returncode, expected_status, f"the step for {head_ref}: {run.stdout}{run.stderr}")
            return calls_file.read_text(encoding="utf-8") if calls_file.exists() else ""

        for version in ("0.3.6", "1.2.3"):
            calls = plan(f"release/{version}")
            self.assertRegex(calls, rf"(^|\s)--expect(\s|=){re.escape(version)}(\s|$)", f"the number is release/{version}'s: {calls}")
            self.assertRegex(calls, rf"(^|\s)--ref(\s|=){merge}(\s|$)", f"the ref is the merge commit: {calls}")

        dev_calls = plan("dev")
        self.assertRegex(dev_calls, r"(^|\s)--expect-new(\s|$)", f"dev -> main requires a new untagged release heading: {dev_calls}")
        self.assertRegex(dev_calls, rf"(^|\s)--ref(\s|=){merge}(\s|$)", f"the ref is the merge commit: {dev_calls}")

        plan("feature/release-notes", 1)


if __name__ == "__main__":
    unittest.main()
