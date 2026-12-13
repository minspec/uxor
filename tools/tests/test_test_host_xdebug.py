"""Xdebug in the test host's containers: off unless a developer asks for it.

Its develop mode aborts deep call stacks under the browser tests' concurrent requests and answers 500, so a test host
started with the defaults must not run it:
- test-host/compose.override.yaml: the php service's XDEBUG_MODE resolves to off when the variable is unset, and to
  the developer's value when it is set (an interpolation default, not a hard-coded off);
- every workflow job that starts the test host with `docker compose up` pins XDEBUG_MODE off (ci.yml, monthly.yml and
  release-checks.yml today), so CI does not depend on the override's default.

Run: python3 -B -m unittest tools/tests/test_test_host_xdebug.py
"""

import os
from pathlib import Path
import re
import sys
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import load_yaml, workflow_jobs  # noqa: E402


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def _interpolate(value: str, env: dict[str, str]) -> str:
    """Resolve Compose `${VAR}`, `${VAR:-default}` (unset or empty), `${VAR-default}` (unset) from env."""

    def replace(match: re.Match[str]) -> str:
        name, operator, fallback = match.group(1), match.group(2), match.group(3)
        is_set = name in env
        if operator == ":-":
            return env[name] if is_set and env[name] != "" else (fallback or "")
        if operator == "-":
            return env[name] if is_set else (fallback or "")
        return env[name] if is_set else ""

    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:?-)([^}]*))?\}", replace, value)


def _php_xdebug_modes(rel_path: str) -> list[str]:
    """The XDEBUG_MODE values of a Compose file's php service, read via YAML AST."""
    compose = load_yaml(_read(rel_path), file=rel_path)
    services = compose.get("services")
    if not isinstance(services, dict) or not isinstance(services.get("php"), dict):
        raise AssertionError(f"{rel_path}: no php service")
    env = services["php"].get("environment")
    if isinstance(env, dict):
        return [str(env["XDEBUG_MODE"])] if "XDEBUG_MODE" in env else []
    if isinstance(env, list):
        modes: list[str] = []
        for entry in env:
            if isinstance(entry, str) and entry.startswith("XDEBUG_MODE="):
                modes.append(entry.split("=", 1)[1])
        return modes
    return []


def _collect_xdebug_modes(job_cfg: dict[str, Any]) -> list[str]:
    modes: list[str] = []
    job_env = job_cfg.get("env")
    if isinstance(job_env, dict) and "XDEBUG_MODE" in job_env:
        modes.append(str(job_env["XDEBUG_MODE"]))
    for step in job_cfg.get("steps") or []:
        if not isinstance(step, dict):
            continue
        step_env = step.get("env")
        if isinstance(step_env, dict) and "XDEBUG_MODE" in step_env:
            modes.append(str(step_env["XDEBUG_MODE"]))
    return modes


class TestHostXdebugTest(unittest.TestCase):
    def test_host_starts_with_xdebug_off_unless_set_and_takes_value_set(self) -> None:
        modes = _php_xdebug_modes("test-host/compose.override.yaml")
        self.assertEqual(len(modes), 1, f"test-host/compose.override.yaml: one XDEBUG_MODE for the php service, found {len(modes)}")
        mode = modes[0]
        self.assertEqual(
            _interpolate(mode, {}),
            "off",
            f'test-host/compose.override.yaml: XDEBUG_MODE: "{mode}" with the variable unset',
        )
        self.assertEqual(
            _interpolate(mode, {"XDEBUG_MODE": "debug"}),
            "debug",
            f'test-host/compose.override.yaml: XDEBUG_MODE: "{mode}" ignores a developer\'s XDEBUG_MODE=debug',
        )
        self.assertEqual(_interpolate(mode, {"XDEBUG_MODE": "develop,debug"}), "develop,debug")

    def test_every_workflow_job_starting_test_host_with_docker_compose_up_pins_xdebug_off(self) -> None:
        workflows_dir = REPO_ROOT / ".github/workflows"
        starting: list[str] = []
        with os.scandir(workflows_dir) as entries:
            yaml_entries = sorted(
                (entry for entry in entries if entry.is_file(follow_symlinks=False) and entry.name.endswith((".yml", ".yaml"))),
                key=lambda entry: entry.name,
            )
        for entry in yaml_entries:
            content = Path(entry.path).read_text(encoding="utf-8")
            for job_id, job_cfg in workflow_jobs(content, file=entry.name).items():
                if not isinstance(job_cfg, dict):
                    continue
                runs = [str(s.get("run") or "") for s in (job_cfg.get("steps") or []) if isinstance(s, dict)]
                if not any(re.search(r"docker compose\b[^\n]*\bup\b", run) for run in runs):
                    continue
                starting.append(entry.name)
                modes = _collect_xdebug_modes(job_cfg)
                self.assertGreater(len(modes), 0, f"{entry.name} › {job_id}: starts the test host without setting XDEBUG_MODE")
                for mode in modes:
                    self.assertEqual(_interpolate(mode, {}), "off", f"{entry.name} › {job_id}: XDEBUG_MODE: {mode}")
        # the jobs that start the test host today: a parser that finds none would pass on nothing
        for filename in ("ci.yml", "monthly.yml", "release-checks.yml"):
            self.assertIn(filename, starting, f"{filename}: no job found starting the test host with docker compose up")

    def test_interpolation_reads_compose_defaults_as_compose_does(self) -> None:
        self.assertEqual(_interpolate("${X:-off}", {}), "off")
        self.assertEqual(_interpolate("${X:-off}", {"X": ""}), "off")
        self.assertEqual(_interpolate("${X-off}", {"X": ""}), "")
        self.assertEqual(_interpolate("${X:-off}", {"X": "debug"}), "debug")
        self.assertEqual(_interpolate("${X}", {}), "")
        self.assertEqual(_interpolate("off", {"X": "debug"}), "off")


if __name__ == "__main__":
    unittest.main()
