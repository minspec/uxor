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
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def _scalar(raw: str) -> str:
    """Value YAML gives a single-line scalar: unquoted, or single/double quoted, trailing comment dropped."""
    text = raw.strip()
    quoted = re.fullmatch(r"""(['"])(.*?)\1(?:\s+#.*)?""", text)
    if quoted:
        return quoted.group(2)
    return re.sub(r"\s+#.*$", "", text)


def _php_xdebug_modes(rel_path: str) -> list[str]:
    """The XDEBUG_MODE values of a Compose file's php service, as written."""
    text = _read(rel_path)
    service = re.search(r"^ {2}php:\n((?:^(?: {4}.*)?\n)*)", text, re.MULTILINE)
    if not service:
        raise AssertionError(f"{rel_path}: no php service")
    return [_scalar(match.group(1)) for match in re.finditer(r"^\s+XDEBUG_MODE:\s*(.+)$", service.group(1), re.MULTILINE)]


def _jobs(text: str) -> dict[str, str]:
    """The jobs of a workflow, by name, as their text (the lines under `jobs:` indented once)."""
    parts = re.split(r"^jobs:\s*$", text, maxsplit=1, flags=re.MULTILINE)
    body = parts[1] if len(parts) > 1 else ""
    found: dict[str, str] = {}
    name: str | None = None
    for line in body.split("\n"):
        header = re.fullmatch(r" {4}([\w-]+):\s*", line)
        if header:
            name = header.group(1)
            found[name] = ""
        elif name is not None and (line.startswith("     ") or line.strip() == ""):
            found[name] += line + "\n"
        elif line and not line[0].isspace():
            name = None
    return found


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
                (entry for entry in entries if entry.is_file(follow_symlinks=False) and re.search(r"\.ya?ml\Z", entry.name)),
                key=lambda entry: entry.name,
            )
        for entry in yaml_entries:
            content = Path(entry.path).read_text(encoding="utf-8")
            for job, text in _jobs(content).items():
                if not re.search(r"docker compose\b[^\n]*\bup\b", text):
                    continue
                starting.append(entry.name)
                modes = [_scalar(match.group(1)) for match in re.finditer(r"^\s+XDEBUG_MODE:\s*(.+)$", text, re.MULTILINE)]
                self.assertGreater(len(modes), 0, f"{entry.name} › {job}: starts the test host without setting XDEBUG_MODE")
                for mode in modes:
                    self.assertEqual(_interpolate(mode, {}), "off", f"{entry.name} › {job}: XDEBUG_MODE: {mode}")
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
        self.assertEqual(_scalar("'off' # a comment"), "off")
        self.assertEqual(_scalar('"${XDEBUG_MODE:-develop}"'), "${XDEBUG_MODE:-develop}")


if __name__ == "__main__":
    unittest.main()
