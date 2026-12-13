"""Exercise audit.yml's project selection and locked Composer/npm audits on isolated Git repositories and runners.

Run: python3 -B -m unittest tools/tests/test_dependency_audit.py
"""

import json
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import tempfile
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import load_yaml, step_in, workflow_jobs  # noqa: E402

WORKFLOW_PATH = ".github/workflows/audit.yml"
WORKFLOW = (REPO_ROOT / WORKFLOW_PATH).read_text(encoding="utf-8")
WORKFLOW_DATA = load_yaml(WORKFLOW, file=WORKFLOW_PATH)
JOBS = workflow_jobs(WORKFLOW, file=WORKFLOW_PATH)
DEPENDABOT = (REPO_ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
DEPENDABOT_DATA = load_yaml(DEPENDABOT, file=".github/dependabot.yml")


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def _job(name: str) -> dict[str, Any]:
    job = JOBS.get(name)
    if not isinstance(job, dict):
        raise AssertionError(f"job {name} exists")
    return job


def _steps(job: str) -> list[dict[str, Any]]:
    return [step for step in (_job(job).get("steps") or []) if isinstance(step, dict)]


def _step(job: str, step_id: str) -> dict[str, Any]:
    found = next((s for s in _steps(job) if s.get("id") == step_id), None)
    if found is None:
        raise AssertionError(f"step {job}/{step_id} exists")
    return found


def _project_files(ecosystem: dict[str, Any], directory: str) -> list[str]:
    return [posixpath.normpath(posixpath.join(directory, name)) for name in (ecosystem["manifest"], ecosystem["lock"])]


ECOSYSTEMS: list[dict[str, Any]] = []
for _eco in (
    {
        "name": "Composer",
        "tool": "composer",
        "job": "composer-audit",
        "manifest": "composer.json",
        "lock": "composer.lock",
        "args": ["audit", "--locked"],
        "installed": "vendor",
    },
    {
        "name": "npm",
        "tool": "npm",
        "job": "npm-audit",
        "manifest": "package.json",
        "lock": "package-lock.json",
        "args": ["audit", "--package-lock-only"],
        "installed": "node_modules",
    },
):
    _matrix = (_job(_eco["job"]).get("strategy") or {}).get("matrix") or {}
    _projects = [
        {"project": str(item["project"]), "directory": str(item["directory"])}
        for item in (_matrix.get("include") or [])
        if isinstance(item, dict)
    ]
    ECOSYSTEMS.append({**_eco, "projects": _projects})

ECOSYSTEM_BY_TOOL = {eco["tool"]: eco for eco in ECOSYSTEMS}
ALL_PROJECT_FILES = [
    path
    for eco in ECOSYSTEMS
    for entry in eco["projects"]
    for path in _project_files(eco, entry["directory"])
]

MULTI_ECOSYSTEM_GROUPS: dict[str, Any] = DEPENDABOT_DATA.get("multi-ecosystem-groups") or {}
UPDATES: list[dict[str, Any]] = [
    entry for entry in (DEPENDABOT_DATA.get("updates") or []) if isinstance(entry, dict)
]


def _multi_ecosystem_group(name: str) -> dict[str, Any]:
    group = MULTI_ECOSYSTEM_GROUPS.get(name)
    if not isinstance(group, dict):
        raise AssertionError(f"multi-ecosystem group {name} exists")
    return group


def _git(cwd: Path, *args: str) -> str:
    run = subprocess.run(
        [
            "git",
            "-c",
            "user.name=xor",
            "-c",
            "user.email=127287135+xormania@users.noreply.github.com",
            "-c",
            "commit.gpgSign=false",
            "-c",
            "tag.gpgSign=false",
            *args,
        ],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if run.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {run.stderr}")
    return run.stdout.strip()


def _shell(script: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        cwd=cwd,
        text=True,
        capture_output=True,
        env={"PATH": os.environ.get("PATH", ""), **env},
        timeout=10,
        check=False,
    )


def _holds(condition: str | None, *, event: str, files: str = "", failed: bool = False) -> bool:
    """Only the event, changed-output and status conditions used by this workflow; reject anything unrecognized."""
    if not condition:
        raise AssertionError("an explicit audit guard exists")

    def atom(text: str) -> bool:
        trimmed = text.strip()
        comparison = re.fullmatch(r"github\.event_name (==|!=) '([^']+)'", trimmed)
        if comparison:
            return event == comparison.group(2) if comparison.group(1) == "==" else event != comparison.group(2)
        if trimmed == "steps.changed.outputs.files":
            return bool(files)
        if trimmed == "failure()":
            return failed
        raise AssertionError(f"unsupported audit condition: {text}")

    return any(atom(term) for term in re.split(r"\s*\|\|\s*", condition))


class DependencyAuditTest(unittest.TestCase):
    def _scratch(self) -> Path:
        return Path(self.enterContext(tempfile.TemporaryDirectory(prefix="dependency-audit-")))

    def _assert_tracked_locks_and_dependabot(self, ecosystem: dict[str, Any]) -> None:
        tool = ecosystem["tool"]
        projects = ecosystem["projects"]
        lock = ecosystem["lock"]

        tracked_locks = [line for line in _git(REPO_ROOT, "ls-files", f"*{lock}").split("\n") if line]
        directories = sorted(posixpath.dirname(path) or "." for path in tracked_locks)
        self.assertGreater(len(directories), 0)
        self.assertEqual(len({p["project"] for p in projects}), len(projects), "unique project labels")
        self.assertEqual(sorted(p["directory"] for p in projects), directories, "no unaudited or duplicate lock directories")

        entries = [entry for entry in UPDATES if entry.get("package-ecosystem") == tool]
        entry_dirs = sorted(
            re.sub(r"^/", "", re.sub(r"^/$", ".", str(entry.get("directory") or "")))
            for entry in entries
        )
        self.assertEqual(entry_dirs, directories)
        for entry in entries:
            group_name = entry.get("multi-ecosystem-group")
            self.assertTrue(group_name, "ecosystem entry joins a multi-ecosystem group")
            assert isinstance(group_name, str)
            group = _multi_ecosystem_group(group_name)
            self.assertEqual(group.get("target-branch"), "dev")
            self.assertEqual((group.get("schedule") or {}).get("interval"), "monthly")
            self.assertEqual(str(group.get("open-pull-requests-limit")), "1")
            self.assertEqual(entry.get("patterns"), ["*"])
            self.assertEqual(entry.get("rebase-strategy"), "disabled")
            self.assertEqual(str((entry.get("cooldown") or {}).get("default-days")), "7")
            for group_only in ("target-branch", "schedule", "commit-message"):
                self.assertNotIn(group_only, entry, f"{group_only} belongs on the multi-ecosystem group")

        pr_paths = ((WORKFLOW_DATA.get("on") or {}).get("pull_request") or {}).get("paths") or []
        expected_paths = [
            path
            for p in projects
            for path in _project_files(ecosystem, p["directory"])
        ] + [WORKFLOW_PATH]
        for path in expected_paths:
            self.assertIn(path, pr_paths, f"pull requests changing {path} start the workflow")

    def _assert_git_guard_selects_affected_projects(self, ecosystem: dict[str, Any]) -> None:
        job = ecosystem["job"]
        projects = ecosystem["projects"]
        directory = self._scratch()

        for rel_path in [*ALL_PROJECT_FILES, WORKFLOW_PATH, "unrelated.txt"]:
            target = directory / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(WORKFLOW if rel_path == WORKFLOW_PATH else "{}\n", encoding="utf-8")

        _git(directory, "init", "-q", "--initial-branch=main")
        _git(directory, "add", ".")
        _git(directory, "commit", "-qm", "test: initial audit inputs")
        base = _git(directory, "rev-parse", "HEAD")

        changed = step_in(WORKFLOW, job, "changed")
        self.assertIsNotNone(changed)
        assert changed is not None and isinstance(changed["run"], str)
        self.assertEqual((_step(job, "changed").get("env") or {}).get("AUDIT_DIRECTORY"), "${{ matrix.directory }}")
        checkout_step = next(
            (s for s in _steps(job) if str(s.get("uses") or "").startswith("actions/checkout@")),
            None,
        )
        self.assertIsNotNone(checkout_step, "checkout step exists")
        assert checkout_step is not None
        self.assertEqual(
            str((checkout_step.get("with") or {}).get("fetch-depth")),
            "2",
            "checkout includes the base parent used by the guard",
        )

        for rel_path in [*ALL_PROJECT_FILES, WORKFLOW_PATH, "unrelated.txt"]:
            _git(directory, "reset", "--hard", "-q", base)
            target = directory / rel_path
            target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            _git(directory, "commit", "-qam", "test: change one audit input")
            selected: list[str] = []
            for entry in projects:
                output = directory / "output"
                output.write_text("", encoding="utf-8")
                run = _shell(changed["run"], directory, {"AUDIT_DIRECTORY": entry["directory"], "GITHUB_OUTPUT": str(output)})
                self.assertEqual(run.returncode, 0, f"{rel_path}/{entry['project']}: {run.stdout}{run.stderr}")
                value = output.read_text(encoding="utf-8")
                self.assertIn(value, ("", "files=true\n"), f"only the documented output is emitted: {value}")
                if value:
                    selected.append(entry["project"])
            expected = [
                entry["project"]
                for entry in projects
                if rel_path == WORKFLOW_PATH or rel_path in _project_files(ecosystem, entry["directory"])
            ]
            self.assertEqual(selected, expected, rel_path)

    def _assert_manual_and_project_selection_guards(self, ecosystem: dict[str, Any]) -> None:
        tool = ecosystem["tool"]
        job = ecosystem["job"]
        audit_guard = _step(job, "audit").get("if")
        change_guard = _step(job, "changed").get("if")
        guarded = [audit_guard]
        if tool == "composer":
            setup = next((step for step in _steps(job) if str(step.get("uses") or "").startswith("shivammathur/setup-php@")), None)
            self.assertIsNotNone(setup, "Composer setup exists")
            assert setup is not None
            guarded.append(setup.get("if"))
        for event in ("workflow_dispatch", "pull_request"):
            for files in ("", "true"):
                self.assertEqual(_holds(change_guard, event=event, files=files), event == "pull_request")
                for condition in guarded:
                    self.assertEqual(
                        _holds(condition, event=event, files=files),
                        event == "workflow_dispatch" or bool(files),
                        f"{event}/{files or 'unchanged'}",
                    )

    def _assert_lanes_fail_independently(self, ecosystem: dict[str, Any]) -> None:
        job = ecosystem["job"]
        self.assertEqual(str((_job(job).get("strategy") or {}).get("fail-fast")), "false")
        audit = _step(job, "audit")
        self.assertNotEqual(str(audit.get("continue-on-error") or ""), "true")
        self.assertEqual(audit.get("working-directory"), "${{ matrix.directory }}")

    def _assert_audit_shell_reads_only_lock_and_preserves_failure(self, ecosystem: dict[str, Any]) -> None:
        tool = ecosystem["tool"]
        job = ecosystem["job"]
        projects = ecosystem["projects"]
        lock = ecosystem["lock"]

        directory = self._scratch()
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        stub = bin_dir / tool
        stub.write_text(
            f"""#!{sys.executable}
import json, os, sys
with open(os.environ["CALLS"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"args": sys.argv[1:], "cwd": os.getcwd()}}, allow_nan=False) + "\\n")
print("audit stdout: " + os.environ["PROJECT"])
print("audit stderr: " + os.environ["PROJECT"], file=sys.stderr)
raise SystemExit(int(os.environ["AUDIT_STATUS"]))
""",
            encoding="utf-8",
        )
        os.chmod(stub, 0o755)

        audit = step_in(WORKFLOW, job, "audit")
        self.assertIsNotNone(audit)
        assert audit is not None and isinstance(audit["run"], str)

        for entry in projects:
            project = entry["project"]
            cwd = (directory / "repo" / entry["directory"]).resolve()
            cwd.mkdir(parents=True, exist_ok=True)
            (cwd / lock).write_text("{}\n", encoding="utf-8")
            for status in (0, 17):
                runner = directory / f"{project}-{status}"
                runner.mkdir()
                calls = runner / "calls.jsonl"
                run = _shell(
                    audit["run"],
                    cwd,
                    {
                        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                        "RUNNER_TEMP": str(runner),
                        "CALLS": str(calls),
                        "PROJECT": project,
                        "AUDIT_STATUS": str(status),
                    },
                )
                self.assertEqual(run.returncode, status, f"{project}: {run.stdout}{run.stderr}")
                invocations = [
                    _loads_strict_json(line)
                    for line in calls.read_text(encoding="utf-8").strip().split("\n")
                    if line
                ]
                self.assertEqual(
                    invocations,
                    [{"args": ecosystem["args"], "cwd": str(cwd)}],
                    "one locked audit, no install or dependency resolution",
                )
                self.assertEqual(run.stdout, f"audit stdout: {project}\n")
                self.assertEqual(run.stderr, f"audit stderr: {project}\n")
                self.assertFalse((cwd / ecosystem["installed"]).exists())

    def test_composer_tracked_locks_and_dependabot(self) -> None:
        self._assert_tracked_locks_and_dependabot(ECOSYSTEM_BY_TOOL["composer"])

    def test_composer_git_guard_selects_affected_project(self) -> None:
        self._assert_git_guard_selects_affected_projects(ECOSYSTEM_BY_TOOL["composer"])

    def test_composer_manual_runs_and_project_selection_guards(self) -> None:
        self._assert_manual_and_project_selection_guards(ECOSYSTEM_BY_TOOL["composer"])

    def test_composer_lanes_fail_independently(self) -> None:
        self._assert_lanes_fail_independently(ECOSYSTEM_BY_TOOL["composer"])

    def test_composer_audit_shell_reads_only_lock_and_preserves_failure(self) -> None:
        self._assert_audit_shell_reads_only_lock_and_preserves_failure(ECOSYSTEM_BY_TOOL["composer"])

    def test_npm_tracked_locks_and_dependabot(self) -> None:
        self._assert_tracked_locks_and_dependabot(ECOSYSTEM_BY_TOOL["npm"])

    def test_npm_git_guard_selects_affected_project(self) -> None:
        self._assert_git_guard_selects_affected_projects(ECOSYSTEM_BY_TOOL["npm"])

    def test_npm_manual_runs_and_project_selection_guards(self) -> None:
        self._assert_manual_and_project_selection_guards(ECOSYSTEM_BY_TOOL["npm"])

    def test_npm_lanes_fail_independently(self) -> None:
        self._assert_lanes_fail_independently(ECOSYSTEM_BY_TOOL["npm"])

    def test_npm_audit_shell_reads_only_lock_and_preserves_failure(self) -> None:
        self._assert_audit_shell_reads_only_lock_and_preserves_failure(ECOSYSTEM_BY_TOOL["npm"])

    def test_scheduled_runs_only_dispatch_to_dev_and_leave_matrices_to_dispatched_run(self) -> None:
        start_job = _job("start")
        start_steps = _steps("start")
        self.assertTrue(
            any(str(s.get("run") or "").strip() == 'gh workflow run audit.yml --repo "$REPO" --ref dev' for s in start_steps)
        )
        self.assertFalse(any("actions/checkout" in str(s.get("uses") or "") for s in start_steps))
        start_if = start_job.get("if")
        for event in ("schedule", "workflow_dispatch", "pull_request"):
            self.assertEqual(_holds(start_if, event=event), event == "schedule")
            for eco in ECOSYSTEMS:
                self.assertEqual(
                    _holds(_job(eco["job"]).get("if"), event=event),
                    event != "schedule",
                    f"{event}/{eco['job']}",
                )

    def test_dependabot_leaves_playwright_pins_to_coordinated_updater(self) -> None:
        npm_entries = [entry for entry in UPDATES if entry.get("package-ecosystem") == "npm"]
        tests_entry = next((entry for entry in npm_entries if entry.get("directory") == "/"), None)
        self.assertIsNotNone(tests_entry)
        assert tests_entry is not None
        ignored = tests_entry.get("ignore") or []
        self.assertTrue(
            any(isinstance(item, dict) and item.get("dependency-name") == "@playwright/test" for item in ignored),
            f"expected @playwright/test in Dependabot ignore list: {ignored!r}",
        )


if __name__ == "__main__":
    unittest.main()
