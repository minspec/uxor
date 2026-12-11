"""The Symfony UX Toolkit versions ci.yml installs to lint and install the kit.

Checks that one lane installs the version test-host/composer.lock holds (pinned or read from the lock at run time),
one lane installs the minimum supported version (3.8.0) labelled minimum, matrix lane conditions stay aligned, and a
change to test-host/composer.lock alone selects the job reading it.
Run: python3 -B -m unittest tools/tests/test_toolkit_pin.py
"""

import json
from pathlib import Path
import re
import subprocess
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = ".github/workflows/ci.yml"
LINES = (REPO_ROOT / WORKFLOW_PATH).read_text(encoding="utf-8").split("\n")
MINIMUM = "3.8.0"


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def _lock_version() -> str:
    lock = _loads_strict_json((REPO_ROOT / "test-host/composer.lock").read_text(encoding="utf-8"))
    packages = [*lock["packages"], *(lock.get("packages-dev") or [])]
    toolkit = next((pkg for pkg in packages if pkg.get("name") == "symfony/ux-toolkit"), None)
    if toolkit is None:
        raise AssertionError("test-host/composer.lock holds symfony/ux-toolkit")
    return re.sub(r"^v", "", toolkit["version"])


LOCK_VERSION = _lock_version()


def _required_versions() -> list[dict[str, str]]:
    """What the `composer require … symfony/ux-toolkit:<version>` lines of ci.yml take their version from."""
    sources: list[dict[str, str]] = []
    for line in LINES:
        at = line.find("symfony/ux-toolkit:")
        if "composer require" not in line or at < 0:
            continue
        version = line[at + len("symfony/ux-toolkit:") :]
        output = re.match(r"\$\{\{\s*steps\.([A-Za-z_][\w-]*)\.outputs\.([A-Za-z_][\w-]*)\s*\}\}", version, re.ASCII)
        if output:
            sources.append({"step": output.group(1), "output": output.group(2)})
            continue
        match = re.match(r"\$\{\{\s*(?:env|matrix)\.([A-Za-z_][\w-]*)\s*\}\}|\$\{?([A-Za-z_]\w*)\}?", version, re.ASCII)
        if not match:
            raise AssertionError(
                f"the toolkit version of a composer require is a variable or a step output, not a literal: {line.strip()}"
            )
        sources.append({"name": match.group(1) or match.group(2)})
    return sources


def _required_variables() -> set[str]:
    return {src["name"] for src in _required_versions() if "name" in src}


def _steps_of(text: str) -> list[str]:
    """The steps of a workflow's text (steps at 12 spaces), their comment lines left out."""
    return [
        "\n".join(line for line in step.split("\n") if not re.match(r"^\s*#", line))
        for step in re.split(r"^ {12}- ", text, flags=re.MULTILINE)[1:]
    ]


STEPS = _steps_of("\n".join(LINES))


def _reads_lock(step: str) -> bool:
    return "test-host/composer.lock" in step


def _set_from_lock(source: dict[str, str], step_list: list[str] = STEPS) -> bool:
    """Whether a step sets source at run time from test-host/composer.lock to $GITHUB_ENV or $GITHUB_OUTPUT."""
    if "step" in source:
        step_pat = re.compile(rf"^(?:id: {re.escape(source['step'])}| {{14}}id: {re.escape(source['step'])})\s*$", re.MULTILINE)
        step = next((text for text in step_list if step_pat.search(text)), None)
        return (
            step is not None
            and _reads_lock(step)
            and re.search(rf"\b{re.escape(source['output'])}=", step) is not None
            and re.search(r"\$\{?GITHUB_OUTPUT\}?", step) is not None
        )
    return any(
        _reads_lock(step)
        and re.search(rf"\b{re.escape(source['name'])}=", step) is not None
        and re.search(r"\$\{?GITHUB_(?:ENV|OUTPUT)\}?", step) is not None
        for step in step_list
    )


def _definitions(name: str) -> list[dict[str, Any]]:
    """Each definition of `name` in ci.yml (an env value, or a matrix value or list), with its line and comments."""
    found: list[dict[str, Any]] = []
    line_re = re.compile(rf"^\s*-?\s*{re.escape(name)}:\s*(.+?)\s*(?:#.*)?\Z")
    for index, line in enumerate(LINES):
        match = line_re.match(line)
        if not match:
            continue
        comment: list[str] = []
        above = index - 1
        while above >= 0 and re.match(r"^\s*#", LINES[above]):
            comment.insert(0, LINES[above].strip())
            above -= 1
        trailing_match = re.search(r"#(.*)$", re.sub(r"'[^']*'|\"[^\"]*\"", "", line))
        trailing = trailing_match.group(1) if trailing_match else ""
        values = [m.group(1) for m in re.finditer(r"""['"]?(\d+\.\d+\.\d+)['"]?""", match.group(1))]
        for version in values:
            found.append({"version": version, "line": index + 1, "comment": " ".join([*comment, trailing])})
    return found


def _installed_lanes() -> list[dict[str, Any]]:
    if not _required_versions():
        raise AssertionError(f"{WORKFLOW_PATH} installs symfony/ux-toolkit")
    return [defn for name in _required_variables() for defn in _definitions(name)]


def _jobs() -> list[dict[str, Any]]:
    """The jobs of ci.yml (jobs at 4 spaces), with the steps of each (steps at 12 spaces), comment lines left out."""
    text = "\n".join(LINES)
    body = text[text.index("\njobs:\n") :]
    return [
        {"id": match.group(1), "text": match.group(2), "steps": _steps_of(match.group(2))}
        for match in re.finditer(
            r"^ {4}([a-z][a-z0-9_-]*):\n([\s\S]*?)(?=^ {4}[a-z][a-z0-9_-]*:\n|\Z)",
            body,
            re.MULTILINE,
        )
    ]


def _installs(step: str) -> bool:
    return re.search(r"composer require\b.*symfony/ux-toolkit:", step) is not None


def _matrix_condition(step: str) -> re.Match[str] | None:
    return re.search(r"^ {14}if:\s*matrix\.([A-Za-z_][\w-]*)\s*==\s*'([^']*)'\s*$", step, re.MULTILINE | re.ASCII)


class ToolkitPinTest(unittest.TestCase):
    def test_ci_installs_toolkit_version_from_lock_pinned_or_read_at_runtime(self) -> None:
        versions = [lane["version"] for lane in _installed_lanes()]
        from_lock = [source for source in _required_versions() if _set_from_lock(source)]
        self.assertTrue(
            LOCK_VERSION in versions or len(from_lock) > 0,
            f"a toolkit lane installs {LOCK_VERSION} (test-host/composer.lock), pinned or set at run time from "
            f"test-host/composer.lock; pinned: {', '.join(versions) or 'none'}",
        )

    def test_runtime_version_counts_as_lock_lane_only_when_its_step_reads_composer_lock(self) -> None:
        def make_step(step_id: str | None, reads: bool, line: str) -> str:
            cmd = (
                "jq -r '.packages[] | select(.name == \"symfony/ux-toolkit\") | .version' test-host/composer.lock"
                if reads
                else "echo 3.7.0"
            )
            parts = [
                "            - name: The toolkit version",
                *([f"              id: {step_id}"] if step_id else []),
                "              run: |",
                f"                  version=$({cmd})",
                '                  [ -n "$version" ] || exit 1',
                f"                  {line}",
                "",
            ]
            return "\n".join(parts)

        cases: list[tuple[str, dict[str, str], str, bool]] = [
            ("env, lock read", {"name": "UX_TOOLKIT_VERSION"}, make_step(None, True, 'echo "UX_TOOLKIT_VERSION=$version" >> "$GITHUB_ENV"'), True),
            ("env, lock not read", {"name": "UX_TOOLKIT_VERSION"}, make_step(None, False, 'echo "UX_TOOLKIT_VERSION=$version" >> "$GITHUB_ENV"'), False),
            (
                "env, lock named only in a comment",
                {"name": "UX_TOOLKIT_VERSION"},
                make_step(None, False, '# the version of test-host/composer.lock\n                  echo "UX_TOOLKIT_VERSION=$version" >> "$GITHUB_ENV"'),
                False,
            ),
            ("env, another name written", {"name": "UX_TOOLKIT_VERSION"}, make_step(None, True, 'echo "OTHER=$version" >> "$GITHUB_ENV"'), False),
            ("env, not written to the runner", {"name": "UX_TOOLKIT_VERSION"}, make_step(None, True, "UX_TOOLKIT_VERSION=$version"), False),
            ("step output, lock read", {"step": "toolkit", "output": "version"}, make_step("toolkit", True, 'echo "version=$version" >> "$GITHUB_OUTPUT"'), True),
            ("step output, lock not read", {"step": "toolkit", "output": "version"}, make_step("toolkit", False, 'echo "version=$version" >> "$GITHUB_OUTPUT"'), False),
            (
                "step output, another step reads the lock",
                {"step": "toolkit", "output": "version"},
                make_step("toolkit", False, 'echo "version=$version" >> "$GITHUB_OUTPUT"')
                + make_step("other", True, 'echo "version=$version" >> "$GITHUB_OUTPUT"'),
                False,
            ),
        ]
        for label, source, text, expected in cases:
            self.assertEqual(_set_from_lock(source, _steps_of(text)), expected, label)

    def test_ci_keeps_minimum_supported_toolkit_lane_labelled_minimum(self) -> None:
        minimum = [lane for lane in _installed_lanes() if lane["version"] == MINIMUM]
        self.assertGreater(len(minimum), 0, f"a toolkit lane installs {MINIMUM}")
        for lane in minimum:
            self.assertRegex(
                lane["comment"],
                re.compile(r"minimum", re.IGNORECASE),
                f"{WORKFLOW_PATH}:{lane['line']} labels the {MINIMUM} lane as the minimum supported version",
            )

    def test_no_toolkit_pin_claims_to_be_composer_lock_version_unless_it_is(self) -> None:
        for lane in _installed_lanes():
            if lane["version"] == LOCK_VERSION:
                continue
            self.assertNotRegex(
                lane["comment"],
                r"composer\.lock",
                f"{WORKFLOW_PATH}:{lane['line']} pins {lane['version']} but its comment names test-host/composer.lock ({LOCK_VERSION})",
            )

    def test_each_toolkit_install_step_runs_in_a_lane_its_matrix_has(self) -> None:
        owners = [job for job in _jobs() if any(_installs(step) for step in job["steps"])]
        self.assertGreater(len(owners), 0, f"{WORKFLOW_PATH} installs symfony/ux-toolkit")
        for job in owners:
            for step in [s for s in job["steps"] if _installs(s)]:
                condition = _matrix_condition(step)
                if not condition:
                    continue
                key, value = condition.group(1), condition.group(2)
                list_match = re.search(rf"^ {{16}}{re.escape(key)}:\s*\[([^\]]*)\]", job["text"], re.MULTILINE)
                self.assertIsNotNone(list_match, f"{job['id']}: matrix.{key} is a list")
                assert list_match is not None
                values = [re.sub(r"""^['"]|['"]\Z""", "", item.strip()) for item in list_match.group(1).split(",")]
                self.assertIn(
                    value,
                    values,
                    f"{job['id']}: an install step runs only for matrix.{key} == '{value}', which the matrix ({', '.join(values)}) never takes",
                )

    def test_in_job_with_toolkit_matrix_each_install_names_its_own_lane_and_every_lane_installs_once(self) -> None:
        for job in [candidate for candidate in _jobs() if any(_installs(step) for step in candidate["steps"])]:
            matrix = re.search(r"^ {16}([A-Za-z_][\w-]*):\s*\[([^\]]*)\]", job["text"], re.MULTILINE | re.ASCII)
            install_steps = [s for s in job["steps"] if _installs(s)]
            if not matrix or len(install_steps) < 2:
                continue
            key, raw_list = matrix.group(1), matrix.group(2)
            values = [re.sub(r"""^['"]|['"]\Z""", "", item.strip()) for item in raw_list.split(",")]
            lanes: list[str] = []
            for step in install_steps:
                condition = _matrix_condition(step)
                first_line = step.split("\n", 1)[0]
                self.assertTrue(
                    condition is not None and condition.group(1) == key,
                    f"{job['id']}: an install step runs only in a lane of matrix.{key}: {first_line}",
                )
                assert condition is not None
                lanes.append(condition.group(2))
            self.assertEqual(sorted(lanes), sorted(values), f"{job['id']}: one install step per lane of matrix.{key}")

    def test_locked_and_minimum_installs_each_run_in_a_lane_and_locked_where_version_read(self) -> None:
        for job in [candidate for candidate in _jobs() if any(_installs(step) for step in candidate["steps"])]:
            for step in [s for s in job["steps"] if _installs(s)]:
                output_match = re.search(r"symfony/ux-toolkit:\$\{\{\s*steps\.([A-Za-z_][\w-]*)\.outputs\.", step, re.ASCII)
                if not output_match:
                    continue
                output_id = output_match.group(1)
                reader_pat = re.compile(rf"^(?:id: {re.escape(output_id)}| {{14}}id: {re.escape(output_id)})\s*$", re.MULTILINE)
                reader = next((candidate for candidate in job["steps"] if reader_pat.search(candidate)), None)
                self.assertIsNotNone(reader, f"{job['id']}: the step {output_id}, whose output the install takes, is in the same job")
                assert reader is not None
                needed_match = _matrix_condition(step)
                given_match = _matrix_condition(reader)
                needed = f"{needed_match.group(1)}=={needed_match.group(2)}" if needed_match else None
                given = f"{given_match.group(1)}=={given_match.group(2)}" if given_match else None
                self.assertTrue(
                    given is None or given == needed,
                    f"{job['id']}: the step {output_id} runs in the install's lane ({given} vs {needed})",
                )
        versions = {lane["version"] for lane in _installed_lanes()}
        self.assertIn(MINIMUM, versions, f"a toolkit install takes {MINIMUM}")

    def test_change_to_composer_lock_alone_runs_job_reading_toolkit_version_from_it(self) -> None:
        readers = [
            job
            for job in _jobs()
            if any(_installs(step) or _reads_lock(step) for step in job["steps"]) and any(_reads_lock(step) for step in job["steps"])
        ]
        if not readers:
            return  # a literal lock lane: the lock's version is checked by the first test
        selected = subprocess.run(
            ["bash", "tools/ci-changes.sh"],
            cwd=REPO_ROOT,
            input="test-host/composer.lock\n",
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(selected.returncode, 0, selected.stderr)
        outputs = {line[: -len("=true")] for line in selected.stdout.split("\n") if line.endswith("=true")}
        for job in readers:
            gate_match = re.search(r"^ {8}if:.*\bneeds\.changes\.outputs\.([a-z0-9_-]+)\b", job["text"], re.MULTILINE)
            if not gate_match:
                continue
            gate = gate_match.group(1)
            self.assertIn(
                gate,
                outputs,
                f"{job['id']} reads test-host/composer.lock but tools/ci-changes.sh does not select it ({gate}) for a change to that lock alone",
            )


if __name__ == "__main__":
    unittest.main()
