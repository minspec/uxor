"""audit.yml's coverage of the browser packages each importmap.php selects, which no lock file lists.

Every tracked importmap.php has a lane that runs `importmap:audit` and fails on its failure, pull requests changing
it start the workflow, the lane names the package versions it checked, and `importmap:outdated` reports in a separate
step that never fails the lane (a newer version is not an advisory).
Run: python3 -B -m unittest tools/tests/test_importmap_audit.py
"""

import json
import os
from pathlib import Path
import posixpath
import re
import shlex
import subprocess
import tempfile
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = ".github/workflows/audit.yml"
WORKFLOW = (REPO_ROOT / WORKFLOW_PATH).read_text(encoding="utf-8")

TOKEN_VARIABLE = "AUDIT_GITHUB_TOKEN"
LANE_CONFIG = "config/packages/zz_audit_github.yaml"
FAKE_TOKEN = "ghs_FAKE0token0for0the0test"

OUTDATED = json.dumps(
    [
        {"name": "@hotwired/stimulus", "current": "3.2.1", "latest": "3.2.2", "latest-status": "semver-safe-update"},
        {"name": "lodash", "current": "3.10.1", "latest": "4.17.21", "latest-status": "update-possible"},
    ],
    indent=4,
    allow_nan=False,
)


def _tracked_importmaps() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "*importmap.php"],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return sorted(line for line in result.stdout.split("\n") if line)


IMPORTMAPS = _tracked_importmaps()


def _jobs() -> list[dict[str, str]]:
    """The jobs of audit.yml (this repository's layout: jobs at 4 spaces, steps at 12), by id."""
    body = WORKFLOW[WORKFLOW.index("\njobs:\n") :]
    return [
        {"id": match.group(1), "text": match.group(2)}
        for match in re.finditer(
            r"^ {4}([a-z][a-z0-9-]*):\n([\s\S]*?)(?=^ {4}[a-z][a-z0-9-]*:\n|\Z)",
            body,
            re.MULTILINE,
        )
    ]


def _steps(job: dict[str, str]) -> list[str]:
    return re.split(r"^ {12}- ", job["text"], flags=re.MULTILINE)[1:]


def _script(step: str) -> str:
    """A step's shell script: its `run:` value, one line or a block, comment lines left out."""
    match = re.search(r"^ {12,14}run: ?(.*)\n((?: {16,}.*\n?|\s*\n)*)", f"{step}\n", re.MULTILINE)
    if not match:
        return ""
    body = match.group(2) if match.group(1) in ("|", ">") else f"{match.group(1)}\n"
    # dedented as YAML's block scalar is, so a heredoc keeps its own indentation
    lines = [line for line in body.split("\n") if line.strip() and not line.strip().startswith("#")]
    if not lines:
        return ""
    indent = min(len(line) - len(line.lstrip()) for line in lines)
    return "\n".join(line[indent:] for line in lines)


def _runs_command(step: str, command: str) -> bool:
    """Whether a step's script runs `bin/console [options] <command>` as a command, not as an argument."""
    pattern = rf"(?:^\s*|[;&|]\s*)(?:php\s+)?(?:\./)?bin/console(?:\s+-[^\s]+)*\s+{re.escape(command)}\b"
    return re.search(pattern, _script(step), re.MULTILINE) is not None


def _non_failing(step: str) -> bool:
    return bool(re.search(r"^ {14}continue-on-error: true\b", step, re.MULTILINE)) or bool(
        re.search(r"\|\|\s*(?:true|:)\s*$", step, re.MULTILINE)
    )


def _directories(job: dict[str, str]) -> list[str]:
    """The directories a job works in: its matrix's `directory:` values, or its literal working directories."""
    matrix = [match.group(1) for match in re.finditer(r"^ {20,22}directory: (\S+)\s*$", job["text"], re.MULTILINE)]
    if matrix:
        return matrix
    return [match.group(1) for match in re.finditer(r"^ {14}working-directory: ([^$\s][^\s]*)\s*$", job["text"], re.MULTILINE)]


def _audit_jobs() -> list[dict[str, str]]:
    return [job for job in _jobs() if any(_runs_command(step, "importmap:audit") for step in _steps(job))]


def _required_audit_jobs() -> list[dict[str, str]]:
    found = _audit_jobs()
    if not found:
        raise AssertionError(f"{WORKFLOW_PATH} has a job running importmap:audit")
    return found


def _condition(text: str, indent: int) -> str | None:
    """A step's or job's `if:` (none: always), at its own indentation."""
    match = re.search(rf"^ {{{indent}}}if: (.+)$", text, re.MULTILINE)
    if not match:
        return None
    return re.sub(r"\s+#.*$", "", match.group(1)).strip()


def _evaluate(expression: str | None, *, event: str, outputs: dict[str, str] | None = None) -> bool:
    """Evaluate this workflow's condition grammar for one event; reject anything unrecognized."""
    if expression is None:
        return True
    resolved_outputs = outputs or {}

    def atom(term: str) -> bool:
        text = re.sub(r"^\$\{\{\s*|\s*\}\}\Z", "", term.strip())
        compare = re.fullmatch(r"github\.event_name\s*(==|!=)\s*'([a-z_]+)'", text)
        if compare:
            return event == compare.group(2) if compare.group(1) == "==" else event != compare.group(2)
        output = re.fullmatch(r"steps\.([\w-]+)\.outputs\.([\w-]+)", text, re.ASCII)
        if output:
            return bool(resolved_outputs.get(f"{output.group(1)}.{output.group(2)}"))
        if text in ("true", "success()"):
            return True
        if text == "false":
            return False
        raise AssertionError(f"unsupported condition: {term}")

    return any(
        all(atom(all_term) for all_term in re.split(r"\s*&&\s*", any_term))
        for any_term in re.split(r"\s*\|\|\s*", expression)
    )


def _step_env(step: str) -> dict[str, str]:
    """A step's own `env:` mapping (at 14 spaces, its entries at 16 or more), as name => value."""
    match = re.search(r"^ {14}env:\n((?: {16,}.*\n?)*)", f"{step}\n", re.MULTILINE)
    block = match.group(1) if match else ""
    return {
        m.group(1): m.group(2)
        for m in re.finditer(r"^ {16,}([A-Za-z_][A-Za-z0-9_]*):\s*(.*?)\s*$", block, re.MULTILINE)
    }


class ImportmapAuditTest(unittest.TestCase):
    def _guard_selects(self, job: dict[str, str], directory: str, changed: str) -> bool:
        guard = next(
            (step for step in _steps(job) if re.search(r"^id: changed$|^ {14}id: changed$", step, re.MULTILINE)),
            None,
        )
        self.assertIsNotNone(guard, f"{job['id']} has a changed-files guard")
        assert guard is not None
        self.assertTrue(_evaluate(_condition(guard, 14), event="pull_request"), f"{job['id']}: its guard runs on a pull request")

        with tempfile.TemporaryDirectory(prefix="importmap-audit-guard-") as tmp:
            scratch = Path(tmp)

            def git(*args: str) -> None:
                result = subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=test",
                        "-c",
                        "user.email=test@example.invalid",
                        "-c",
                        "commit.gpgSign=false",
                        *args,
                    ],
                    cwd=scratch,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

            def write(rel_path: str, content: str) -> None:
                target = scratch / rel_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

            git("init", "-q")
            for rel_path in (
                f"{directory}/importmap.php",
                f"{directory}/composer.lock",
                "docs/GUIDE.md",
                ".github/workflows/audit.yml",
            ):
                write(rel_path, "before\n")
            git("add", "-A")
            git("commit", "-q", "-m", "base")
            write(changed, "after\n")
            git("add", "-A")
            git("commit", "-q", "-m", "change")

            output = scratch / ".github-output"
            output.write_text("", encoding="utf-8")
            env = {**os.environ, "GITHUB_OUTPUT": str(output)}
            for match in re.finditer(r"^ {18}([A-Z_][A-Z0-9_]*): (.+)$", guard, re.MULTILINE):
                env[match.group(1)] = re.sub(r"\$\{\{\s*matrix\.directory\s*\}\}", directory, match.group(2).strip())

            result = subprocess.run(
                ["bash", "-e", "-c", _script(guard)],
                cwd=scratch,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, f"{job['id']}: its guard runs: {result.stderr}")
            return re.search(r"^files=true$", output.read_text(encoding="utf-8"), re.MULTILINE) is not None

    def _run_outdated(self, job: dict[str, str], *, status: int, stdout: str = "", stderr: str = "") -> dict[str, Any]:
        step = next((candidate for candidate in _steps(job) if _runs_command(candidate, "importmap:outdated")), None)
        self.assertIsNotNone(step, f"{job['id']} has an importmap:outdated step")
        assert step is not None
        with tempfile.TemporaryDirectory(prefix="importmap-audit-outdated-") as tmp:
            scratch = Path(tmp)
            (scratch / "bin").mkdir()
            (scratch / "runner-temp").mkdir()
            stdout_path = scratch / "stdout"
            stderr_path = scratch / "stderr"
            stdout_path.write_text(stdout, encoding="utf-8")
            stderr_path.write_text(stderr, encoding="utf-8")
            stub = scratch / "bin/console"
            stub.write_text(
                "#!/usr/bin/env bash\n"
                f"case \" $* \" in *' importmap:outdated '*'--format=json '*|*' --format=json '*'importmap:outdated '*) "
                f"cat {shlex.quote(str(stdout_path))}; cat {shlex.quote(str(stderr_path))} >&2; exit {status} ;; esac\n"
                "exit 64\n",
                encoding="utf-8",
            )
            os.chmod(stub, 0o755)
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", _script(step)],
                cwd=scratch,
                env={**os.environ, "RUNNER_TEMP": str(scratch / "runner-temp")},
                text=True,
                capture_output=True,
                check=False,
            )
            return {"status": result.returncode, "stdout": result.stdout, "stderr": result.stderr}

    def _run_audit(
        self,
        job: dict[str, str],
        *,
        token: str | None = None,
        status: int = 0,
        output: str = "No vulnerabilities found.",
    ) -> dict[str, Any]:
        step = next((candidate for candidate in _steps(job) if _runs_command(candidate, "importmap:audit")), None)
        self.assertIsNotNone(step, f"{job['id']} has an importmap:audit step")
        assert step is not None
        with tempfile.TemporaryDirectory(prefix="importmap-audit-token-") as tmp:
            scratch = Path(tmp)
            (scratch / "bin").mkdir()
            (scratch / "config/packages").mkdir(parents=True)
            (scratch / "runner-temp").mkdir()
            # a container an earlier boot built, and a log the cache clearing must leave alone
            (scratch / "var/cache/dev").mkdir(parents=True)
            (scratch / "var/log").mkdir(parents=True)
            (scratch / "var/cache/dev/built-before.marker").write_text("container\n", encoding="utf-8")
            (scratch / "var/log/kept.log").write_text("log\n", encoding="utf-8")

            seen = scratch / "runner-temp/seen-config.yaml"
            cache_at_audit = scratch / "runner-temp/cache-at-audit"
            stub = scratch / "bin/console"
            safe_output = output.replace("'", "")
            stub.write_text(
                "#!/usr/bin/env bash\n"
                f"case \" $* \" in *' importmap:audit '*) "
                f"[ -f {shlex.quote(LANE_CONFIG)} ] && cp {shlex.quote(LANE_CONFIG)} {shlex.quote(str(seen))}; "
                f"[ -e var/cache/dev/built-before.marker ] && echo present > {shlex.quote(str(cache_at_audit))}; "
                f"printf '%s\\n' '{safe_output}'; exit {status} ;; esac\n"
                "exit 64\n",
                encoding="utf-8",
            )
            os.chmod(stub, 0o755)
            env = {**os.environ, "RUNNER_TEMP": str(scratch / "runner-temp")}
            env.pop(TOKEN_VARIABLE, None)
            if token is not None:
                env[TOKEN_VARIABLE] = token
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", _script(step)],
                cwd=scratch,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            return {
                "status": result.returncode,
                "log": result.stdout + result.stderr,
                "seen": seen.read_text(encoding="utf-8") if seen.exists() else None,
                "left": (scratch / LANE_CONFIG).exists(),
                "stale_cache_at_audit": cache_at_audit.exists(),
                "log_kept": (scratch / "var/log/kept.log").exists(),
            }

    def _assert_lane_config(self, label: str, yaml_text: str | None) -> None:
        self.assertTrue(yaml_text, f"{label}: the config exists when importmap:audit runs")
        assert yaml_text is not None
        self.assertRegex(yaml_text, re.compile(r"^framework:\s*$", re.MULTILINE), f"{label}: a framework section")
        self.assertRegex(yaml_text, re.compile(r"^ +http_client:\s*$", re.MULTILINE), f"{label}: http_client")
        self.assertRegex(yaml_text, re.compile(r"^ +scoped_clients:\s*$", re.MULTILINE), f"{label}: scoped_clients")
        self.assertRegex(
            yaml_text,
            re.compile(r"^ +audit_github\.client:\s*$", re.MULTILINE),
            f"{label}: the audit_github.client scoped client",
        )
        self.assertRegex(
            yaml_text,
            re.compile(r"""^ +scope:\s*(?:'\^https://api\\\.github\\\.com/'|"\^https://api\\\\\.github\\\\\.com/")\s*$""", re.MULTILINE),
            f"{label}: scope anchored on https://api.github.com/, its dots escaped",
        )
        self.assertRegex(
            yaml_text,
            re.compile(r"""^ +Authorization:\s*['"]Bearer %env\(AUDIT_GITHUB_TOKEN\)%['"]\s*$""", re.MULTILINE),
            f"{label}: the header reads the variable at run time",
        )
        self.assertNotRegex(yaml_text, r"default_options", f"{label}: no default headers, so no other host gets the token")
        self.assertRegex(yaml_text, re.compile(r"^services:\s*$", re.MULTILINE), f"{label}: a services section")
        self.assertRegex(
            yaml_text,
            re.compile(
                r"""^ +asset_mapper\.http_client:\s*(?:'@audit_github\.client'|"@audit_github\.client"|\n +alias:\s*['"]?audit_github\.client['"]?)\s*$""",
                re.MULTILINE,
            ),
            f"{label}: asset_mapper.http_client is the scoped client",
        )
        self.assertNotIn(FAKE_TOKEN, yaml_text, f"{label}: the token's value is not written into the file")

    def test_repository_tracks_the_importmaps(self) -> None:
        self.assertEqual(IMPORTMAPS, ["test-host/importmap.php"])

    def test_every_tracked_importmap_has_an_audit_lane_and_no_extra_directory(self) -> None:
        lanes = sorted(posixpath.normpath(d) for job in _audit_jobs() for d in _directories(job))
        expected = [posixpath.dirname(path) or "." for path in IMPORTMAPS]
        self.assertEqual(lanes, expected, f"{WORKFLOW_PATH} importmap:audit lanes")

    def test_importmap_audit_failure_fails_its_lane(self) -> None:
        audits = [
            {"job": job["id"], "step": step}
            for job in _audit_jobs()
            for step in _steps(job)
            if _runs_command(step, "importmap:audit")
        ]
        self.assertGreater(len(audits), 0, f"{WORKFLOW_PATH} runs importmap:audit")
        for item in audits:
            job_id, step = item["job"], item["step"]
            self.assertFalse(_non_failing(step), f"{job_id}: the importmap:audit step neither continues on error nor ends in || true")
            for line in [text for text in step.split("\n") if "importmap:audit" in text]:
                self.assertNotRegex(line, r"\|\|", f"{job_id}: importmap:audit's status is not replaced: {line.strip()}")
                if re.search(r"[^|]\|[^|]", line):
                    self.assertRegex(
                        step,
                        r"set -o pipefail|set -[a-z]*o pipefail",
                        f"{job_id}: a piped importmap:audit keeps its status (pipefail)",
                    )

    def test_pull_requests_changing_importmap_start_audit_and_lane_runs(self) -> None:
        paths = WORKFLOW[WORKFLOW.index("    pull_request:") : WORKFLOW.index("    workflow_dispatch:")]
        path_lines = [line.strip() for line in paths.split("\n")]
        for path in IMPORTMAPS:
            self.assertIn(f"- {path}", path_lines, f"pull requests changing {path} start {WORKFLOW_PATH}")
        for job in _audit_jobs():
            changed = next(
                (step for step in _steps(job) if re.search(r"^id: changed$|^ {14}id: changed$", step, re.MULTILINE)),
                None,
            )
            if changed is not None:
                self.assertRegex(changed, r"importmap\.php", f"{job['id']}: its changed-files guard looks at importmap.php")

    def test_each_importmap_audit_lane_prints_package_versions_checked(self) -> None:
        with tempfile.TemporaryDirectory(prefix="importmap-audit-listing-") as tmp:
            scratch = Path(tmp)
            (scratch / "importmap.php").write_text(
                "<?php\nreturn [\n"
                "    'app' => ['path' => './assets/app.js', 'entrypoint' => true],\n"
                "    '@hotwired/stimulus' => ['version' => '3.2.2'],\n"
                "    'lodash' => ['version' => '4.17.21'],\n"
                "];\n",
                encoding="utf-8",
            )
            for job in _required_audit_jobs():
                candidates = [
                    step
                    for step in _steps(job)
                    if re.search(r"importmap\.php", _script(step)) and not re.search(r"\b(?:composer|bin/console|git)\b", _script(step))
                ]
                printed = []
                for step in candidates:
                    res = subprocess.run(
                        ["bash", "-e", "-c", _script(step)],
                        cwd=scratch,
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    if res.returncode == 0:
                        printed.append(res.stdout)
                self.assertTrue(
                    any(
                        re.search(r"^.*@hotwired/stimulus.*\b3\.2\.2\b.*$", out, re.MULTILINE)
                        and re.search(r"^.*lodash.*\b4\.17\.21\b.*$", out, re.MULTILINE)
                        for out in printed
                    ),
                    f"{job['id']}: a step reading importmap.php prints each package with its version (printed: {json.dumps(printed)})",
                )

        for job in _required_audit_jobs():
            listing = next(
                (
                    step
                    for step in _steps(job)
                    if not _runs_command(step, "importmap:audit")
                    and not _runs_command(step, "importmap:outdated")
                    and "importmap" in step
                    and re.search(r"version", step, re.IGNORECASE)
                    and re.search(r"\b(?:run|echo|printf|php|cat|jq)\b", step)
                ),
                None,
            )
            self.assertIsNotNone(listing, f"{job['id']}: a step lists the importmap packages and versions audited")

    def test_importmap_outdated_reports_in_separate_non_failing_step(self) -> None:
        for job in _required_audit_jobs():
            outdated = [step for step in _steps(job) if _runs_command(step, "importmap:outdated")]
            self.assertGreater(len(outdated), 0, f"{job['id']}: a step runs importmap:outdated")
            for step in outdated:
                self.assertFalse(_runs_command(step, "importmap:audit"), f"{job['id']}: importmap:outdated is not in the audit's step")
                self.assertTrue(_non_failing(step), f"{job['id']}: the importmap:outdated step cannot fail the lane (continue-on-error: true or || true)")

    def test_each_lane_runs_install_listing_and_audit_on_manual_and_selected_pr(self) -> None:
        for job in _required_audit_jobs():
            needed = [
                step
                for step in _steps(job)
                if _runs_command(step, "importmap:audit")
                or re.search(r"composer install\b", _script(step))
                or ("importmap" in step and re.search(r"version", step, re.IGNORECASE) and not _runs_command(step, "importmap:outdated"))
            ]
            self.assertGreaterEqual(len(needed), 3, f"{job['id']}: an install, a listing and an audit step")
            scenarios: list[tuple[str, str, dict[str, str]]] = [
                ("a manual run", "workflow_dispatch", {}),
                ("a pull request whose guard selected the lane", "pull_request", {"changed.files": "true"}),
            ]
            for label, event, outputs in scenarios:
                self.assertTrue(_evaluate(_condition(job["text"], 8), event=event, outputs=outputs), f"{job['id']} runs on {label}")
                for step in needed:
                    first_line = step.split("\n", 1)[0]
                    self.assertTrue(
                        _evaluate(_condition(step, 14), event=event, outputs=outputs),
                        f'{job["id"]}: "{first_line}" runs on {label}',
                    )

    def test_guard_selects_lane_for_importmap_or_workflow_and_not_unrelated_file(self) -> None:
        for job in _required_audit_jobs():
            for directory in _directories(job):
                self.assertTrue(
                    self._guard_selects(job, directory, f"{directory}/importmap.php"),
                    f"{job['id']} ({directory}): a change to its importmap.php selects it",
                )
                self.assertTrue(
                    self._guard_selects(job, directory, ".github/workflows/audit.yml"),
                    f"{job['id']} ({directory}): a change to the workflow selects it",
                )
                self.assertFalse(
                    self._guard_selects(job, directory, "docs/GUIDE.md"),
                    f"{job['id']} ({directory}): an unrelated change does not",
                )

    def test_outdated_with_nothing_newer_ends_quietly(self) -> None:
        for job in _required_audit_jobs():
            run = self._run_outdated(job, status=0, stdout="[]\n")
            self.assertEqual(run["status"], 0, run["stderr"])
            self.assertNotRegex(run["stdout"] + run["stderr"], r"::(?:notice|warning|error)", f"{job['id']}: {run['stdout']}")

    def test_outdated_listing_newer_versions_prints_them_and_notice_with_count(self) -> None:
        for job in _required_audit_jobs():
            run = self._run_outdated(job, status=1, stdout=f"{OUTDATED}\n")
            self.assertEqual(run["status"], 0, f"{job['id']}: the step passes ({run['stderr']})")
            self.assertRegex(
                run["stdout"],
                re.compile(r"^.*@hotwired/stimulus.*3\.2\.1.*3\.2\.2.*$", re.MULTILINE),
                f"{job['id']} lists each package: {run['stdout']}",
            )
            self.assertRegex(
                run["stdout"],
                re.compile(r"^.*lodash.*3\.10\.1.*4\.17\.21.*$", re.MULTILINE),
                f"{job['id']} lists each package: {run['stdout']}",
            )
            self.assertRegex(run["stdout"], re.compile(r"^::notice::.*\b2\b.*$", re.MULTILINE), f"{job['id']}: a notice names the count")
            self.assertNotRegex(run["stdout"] + run["stderr"], r"::(?:warning|error)", f"{job['id']}: {run['stdout']}")

    def test_outdated_that_cannot_check_ends_with_warning_and_log(self) -> None:
        cases = (
            ("no output, an error", {"status": 1, "stderr": "In ImportMapUpdateChecker: the registry cannot be reached\n"}),
            (
                "an object, not a list",
                {
                    "status": 1,
                    "stdout": '{"error": "unexpected"}\n',
                    "stderr": "In ImportMapUpdateChecker: the registry cannot be reached\n",
                },
            ),
            (
                "an empty list with a failure",
                {
                    "status": 1,
                    "stdout": "[]\n",
                    "stderr": "In ImportMapUpdateChecker: the registry cannot be reached\n",
                },
            ),
            (
                "not JSON",
                {
                    "status": 1,
                    "stdout": "Fatal error\n",
                    "stderr": "In ImportMapUpdateChecker: the registry cannot be reached\n",
                },
            ),
        )
        for job in _required_audit_jobs():
            for label, outcome in cases:
                run = self._run_outdated(job, **outcome)
                self.assertEqual(run["status"], 0, f"{job['id']}, {label}: the step passes ({run['stderr']})")
                self.assertRegex(run["stdout"], re.compile(r"^::warning::", re.MULTILINE), f"{job['id']}, {label}: a warning says nothing could be checked")
                self.assertNotRegex(run["stdout"] + run["stderr"], r"::(?:notice|error)", f"{job['id']}, {label}: {run['stdout']}")
                self.assertRegex(run["stderr"], r"the registry cannot be reached", f"{job['id']}, {label}: the command's error reaches the log")

    def test_only_importmap_audit_step_gets_job_token_at_step_level(self) -> None:
        wf_match = re.search(r"^env:\n((?: {4,}.*\n?)*)", WORKFLOW, re.MULTILINE)
        workflow_env = wf_match.group(1) if wf_match else ""
        self.assertNotRegex(workflow_env, re.escape(TOKEN_VARIABLE), "no workflow-level env carries it")
        for job in _required_audit_jobs():
            job_match = re.search(r"^ {8}env:\n((?: {12,}.*\n?)*)", job["text"], re.MULTILINE)
            job_env = job_match.group(1) if job_match else ""
            self.assertNotRegex(job_env, re.escape(TOKEN_VARIABLE), f"{job['id']}: no job-level env carries it")
            all_steps = _steps(job)
            audit_steps = [step for step in all_steps if _runs_command(step, "importmap:audit")]
            self.assertEqual(len(audit_steps), 1, f"{job['id']}: one importmap:audit step")
            self.assertEqual(
                _step_env(audit_steps[0]).get(TOKEN_VARIABLE),
                "${{ github.token }}",
                f"{job['id']}: the audit step sets {TOKEN_VARIABLE}: ${{{{ github.token }}}}",
            )
            for step in all_steps:
                if step is audit_steps[0]:
                    continue
                first_line = step.split("\n", 1)[0]
                self.assertNotRegex(
                    step,
                    rf"{re.escape(TOKEN_VARIABLE)}|github\.token",
                    f'{job["id"]}: "{first_line}" does not get the token',
                )

    def test_with_token_audit_step_writes_config_hides_token_and_removes_config(self) -> None:
        for job in _required_audit_jobs():
            run = self._run_audit(job, token=FAKE_TOKEN)
            self.assertEqual(run["status"], 0, f"{job['id']}: {run['log']}")
            self._assert_lane_config(job["id"], run["seen"])
            self.assertNotIn(FAKE_TOKEN, run["log"], f"{job['id']}: the token never reaches the log")
            self.assertFalse(run["left"], f"{job['id']}: the config is gone when the step ends, so a later step does not load it")

    def test_without_token_audit_step_writes_no_config_and_stays_anonymous(self) -> None:
        for job in _required_audit_jobs():
            for label, token in (("unset", None), ("empty", "")):
                run = self._run_audit(job, token=token)
                self.assertEqual(run["status"], 0, f"{job['id']}, {label}: {run['log']}")
                self.assertIsNone(run["seen"], f"{job['id']}, {label}: no lane config when importmap:audit runs")
                self.assertFalse(run["left"], f"{job['id']}, {label}: none left")

    def test_refused_advisory_request_fails_audit_step_and_leaves_no_config(self) -> None:
        refused = "Error 403 auditing packages. Response: API rate limit exceeded"
        for job in _required_audit_jobs():
            for label, token in (("with the token", FAKE_TOKEN), ("without", None)):
                run = self._run_audit(job, token=token, status=1, output=refused)
                self.assertNotEqual(run["status"], 0, f"{job['id']}, {label}: the step fails")
                self.assertNotRegex(run["log"], r"::(?:warning|notice)::", f"{job['id']}, {label}: not turned into a warning or a notice")
                self.assertRegex(run["log"], r"Error 403 auditing packages", f"{job['id']}, {label}: the error reaches the log")
                self.assertFalse(run["left"], f"{job['id']}, {label}: the config is gone even when the step fails")

    def test_no_tracked_file_of_test_host_configures_token_or_api_github_com(self) -> None:
        result = subprocess.run(
            ["git", "ls-files", "-z", "test-host/config"],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        files = [path for path in result.stdout.split("\0") if path]
        self.assertGreater(len(files), 0, "the applications have tracked config")
        # the file's words and host names, a regular expression's escaped dots read as dots: none is the variable or the API host
        for rel_path in files:
            text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
            names = [token.replace("\\", "").lower() for token in re.findall(r"[\w.\\-]+", text, re.ASCII)]
            found = [name for name in names if name in (TOKEN_VARIABLE.lower(), "api.github.com")]
            self.assertEqual(found, [], f"{rel_path} holds no token configuration")

    def test_with_token_audit_step_clears_app_cache_before_audit_and_without_it_cache_stays(self) -> None:
        for job in _required_audit_jobs():
            with_token = self._run_audit(job, token=FAKE_TOKEN)
            self.assertEqual(with_token["status"], 0, f"{job['id']}: {with_token['log']}")
            self.assertFalse(
                with_token["stale_cache_at_audit"],
                f"{job['id']}: with the token, var/cache from an earlier boot is gone when importmap:audit runs",
            )
            self.assertTrue(with_token["log_kept"], f"{job['id']}: only the cache is cleared, var/log stays")
            for label, token in (("unset", None), ("empty", "")):
                run = self._run_audit(job, token=token)
                self.assertTrue(run["stale_cache_at_audit"], f"{job['id']}, {label}: without the token the cache is left alone")
                self.assertTrue(run["log_kept"], f"{job['id']}, {label}: var/log stays")


if __name__ == "__main__":
    unittest.main()
