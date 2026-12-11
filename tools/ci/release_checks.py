#!/usr/bin/env python3
"""The release scheduler's control runner and evidence verifier.

The release scheduler may check out a different revision from its own workflow. Discover that
prepared checkout's Playwright projects before launching the release suite: only the exact project
set below is supported, and a failed discovery or test run never retries a smaller suite.

Run from the target checkout, even when this script comes from a separate immutable control checkout:
  python3 tools/ci/release_checks.py run
  python3 tools/ci/release_checks.py evidence
RELEASE_LANE=release|dark|harsh partitions the three projects for independent hosted jobs. The
release lane has one worker (isolated measurements), dark has two, and harsh has three (throttled
CPU/network tests). Without it, run the whole suite serially.
run records the exact selection before executing; evidence derives its required contract from the
caller's lane, using this control checkout's checker. Missing or unreadable evidence fails.
Exit statuses from Playwright are preserved; an invalid contract exits 1, bad usage 64.
Test: python3 -m unittest tools/tests/test_release_checks.py
"""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
from typing import Any


def _load_sibling(module_name: str):
    """Load a sibling helper from this script's own directory, never from cwd or the target checkout."""
    sibling = Path(__file__).resolve().parent / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(f"_uxor_ci_{module_name}", sibling)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load sibling module {sibling}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_evidence_mod = _load_sibling("release_evidence")
report_gaps = _evidence_mod.evidence
tests_of = _evidence_mod.tests_of

PROJECTS = ["release", "release-dark", "release-harsh"]
SPECS = ["release.timings.spec.ts", "release.long-session.spec.ts", "release.fuzz.spec.ts"]
# Required change-sensitive files per project, independent of the target checkout's Playwright config.
ROSTER: dict[str, list[str]] = {
    "release": SPECS,
    "release-dark": [
        f"{name}.spec.ts"
        for name in (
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
        )
    ],
    "release-harsh": [
        f"{name}.spec.ts"
        for name in (
            "lab.data-table-frame",
            "lab.data-table-live",
            "lab.editor",
            "lab.date-picker",
            "date-picker",
            "lab.autocomplete",
            "chart",
            "lab.chart",
        )
    ],
}
_DIGITS_RE = re.compile(r"^\d+$", re.ASCII)


def _paths() -> tuple[Path, Path, Path, Path]:
    directory = Path("playwright-results").resolve()
    return (
        directory,
        directory / "release-selection.json",
        directory / "results.json",
        Path("node_modules/@playwright/test/cli.js").resolve(),
    )


def _lane() -> str:
    value = os.environ.get("RELEASE_LANE", "all")
    if value not in ("all", "release", "dark", "harsh"):
        raise ValueError(f"unknown release lane: {value}")
    return value


def _selection(part: str = "all") -> dict[str, Any]:
    if part == "all":
        return {"schema": 4, "lane": part, "projects": list(PROJECTS), "specs": list(SPECS)}
    index = ("release", "dark", "harsh").index(part)
    return {
        "schema": 4,
        "lane": part,
        "projects": [PROJECTS[index]],
        "specs": list(SPECS) if part == "release" else [],
    }


def _discover(report: Any) -> dict[str, Any]:
    if (
        not isinstance(report, dict)
        or not isinstance((report.get("config") or {}).get("projects"), list)
        or not isinstance(report.get("suites"), list)
        or report.get("errors")
    ):
        raise ValueError("discovery did not produce a complete Playwright project list")
    names = [project.get("name") if isinstance(project, dict) else None for project in report["config"]["projects"]]
    if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
        raise ValueError("discovery returned invalid or duplicate project names")
    release_names = [name for name in names if "release" in name]
    if len(release_names) == len(PROJECTS) and all(name in release_names for name in PROJECTS):
        return _selection(_lane())
    raise ValueError(f"unknown, partial or mixed release projects: {', '.join(names) or '(none)'}")


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _verify_roster(chosen: dict[str, Any], cases: Any) -> None:
    if (
        not isinstance(cases, list)
        or any(not test.get("key") or test.get("project") not in chosen["projects"] for test in cases)
        or len({test["key"] for test in cases}) != len(cases)
    ):
        raise ValueError("release selection has missing, malformed, duplicate or unexpected case identities")
    for project in chosen["projects"]:
        files = {test["path"] for test in cases if test["project"] == project}
        if not files:
            raise ValueError(f"project {project} selected no tests")
        for name in ROSTER[project]:
            if f"tests/e2e/{name}" not in files:
                raise ValueError(f"project {project} did not select tests/e2e/{name}")


def _read_selection(selection_file: Path) -> dict[str, Any]:
    content = selection_file.read_text(encoding="utf-8")
    digest = os.environ.get("RELEASE_SELECTION_SHA256")
    if (digest is not None or os.environ.get("GITHUB_ACTIONS") == "true") and _sha256(content) != digest:
        raise ValueError("saved release selection differs from the case list recorded before the run")
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("release selection does not match the complete supported contract")
    tests = parsed.get("tests")
    saved = {k: v for k, v in parsed.items() if k != "tests"}
    # The caller's lane is authority: a saved selection cannot narrow the evidence this job must provide.
    expected = _selection(_lane())
    if sorted(saved.keys()) != sorted(expected.keys()) or any(
        json.dumps(saved[key], sort_keys=True) != json.dumps(expected[key], sort_keys=True) for key in expected
    ):
        raise ValueError("release selection does not match the complete supported contract")
    if not isinstance(tests, list):
        raise ValueError("release selection has missing, malformed, duplicate or unexpected case identities")
    cases: list[dict[str, Any]] = []
    for key in tests:
        if not isinstance(key, str):
            raise ValueError("release selection has an invalid case identity")
        parts = json.loads(key)
        if not isinstance(parts, list) or len(parts) < 3 or any(not isinstance(part, str) or not part for part in parts):
            raise ValueError("release selection has an invalid case identity")
        cases.append({"key": key, "project": parts[0], "path": parts[1]})
    _verify_roster(saved, cases)
    return {**saved, "tests": tests}


def _run_node(
    args: list[str],
    *,
    env: dict[str, str],
    capture: bool,
) -> tuple[int, str, str]:
    try:
        if capture:
            proc = subprocess.run(
                ["node", *args],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            stdout, stderr = proc.stdout, proc.stderr
        else:
            sys.stdout.flush()
            sys.stderr.flush()
            proc = subprocess.run(["node", *args], env=env, check=False)
            stdout, stderr = "", ""
    except OSError as error:
        print(f"Release checks could not complete: {error}", file=sys.stderr)
        return 1, "", ""
    if proc.returncode < 0:
        try:
            sig_name = signal.Signals(-proc.returncode).name
        except ValueError:
            sig_name = str(-proc.returncode)
        print(f"Release checks could not complete: terminated by {sig_name}", file=sys.stderr)
        return 1, stdout, stderr
    return proc.returncode, stdout, stderr


def run() -> int:
    directory, selection_file, results_file, playwright = _paths()
    directory.mkdir(parents=True, exist_ok=True)
    selection_file.unlink(missing_ok=True)
    results_file.unlink(missing_ok=True)

    env = {**os.environ, "RELEASE_CHECKS": "1"}
    # Keep the runner's step outputs for the case selection witness, outside Playwright's environment.
    env.pop("GITHUB_OUTPUT", None)
    # Discovery must write JSON to stdout, regardless of the caller's reporter output environment.
    for key in ("PLAYWRIGHT_JSON_OUTPUT_FILE", "PLAYWRIGHT_JSON_OUTPUT_DIR", "PLAYWRIGHT_JSON_OUTPUT_NAME"):
        env.pop(key, None)

    # JSON retains every configured project even with a file filter. Keep discovery to these specs rather than
    # importing the entire behavior inventory; the actual suite launch below has no file filter. Anchor the basename
    # so a checkout directory containing "release" cannot turn this preflight into a full discovery.
    code, stdout, stderr = _run_node(
        [str(playwright), "test", r"/release\.[^/]*\.spec\.ts$", "--list", "--reporter=json"],
        env=env,
        capture=True,
    )
    if stderr:
        sys.stderr.write(stderr)
    if code != 0:
        if stdout:
            sys.stdout.write(stdout)
        return code

    try:
        chosen = _discover(json.loads(stdout))
    except Exception as error:  # noqa: BLE001
        if stdout:
            sys.stdout.write(stdout)
        raise RuntimeError(f"Release discovery failed: {error}") from error

    selected_projects = [f"--project={project}" for project in chosen["projects"]]
    sel_code, sel_stdout, sel_stderr = _run_node(
        [str(playwright), "test", *selected_projects, "--list", "--reporter=json"],
        env=env,
        capture=True,
    )
    if sel_stderr:
        sys.stderr.write(sel_stderr)
    if sel_code != 0:
        if sel_stdout:
            sys.stdout.write(sel_stdout)
        return sel_code

    report = json.loads(sel_stdout)
    if not isinstance(report, dict) or not isinstance(report.get("suites"), list) or report.get("errors"):
        raise RuntimeError("discovery did not produce a complete release test list")
    cases = tests_of(report)
    _verify_roster(chosen, cases)

    content = json.dumps({**chosen, "tests": [test["key"] for test in cases]}, indent=2, ensure_ascii=False) + "\n"
    selection_file.write_text(content, encoding="utf-8")
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"selection-sha256={_sha256(content)}\n")
    print(f"Release selection: {', '.join(chosen['projects'])}, {len(cases)} tests")

    lane = _lane()
    workers = 3 if lane == "harsh" else (2 if lane == "dark" else 1)
    args = ["test", *selected_projects, f"--workers={workers}", "--reporter=list,html,json"]
    run_env = {**env, "PLAYWRIGHT_JSON_OUTPUT_FILE": str(results_file), "PLAYWRIGHT_HTML_OPEN": "never"}
    # Choose the fuzz seed once per release run so Playwright retries replay the exact failing input.
    if "release" in chosen["projects"]:
        existing_seed = run_env.get("SEED")
        if existing_seed and _DIGITS_RE.fullmatch(existing_seed):
            seed = existing_seed
        else:
            seed = str(secrets.randbelow((1 << 31) - 1) + 1)
        run_env["SEED"] = seed
        print(f"Release fuzz seed: SEED={seed}")

    run_code, _, _ = _run_node([str(playwright), *args], env=run_env, capture=False)
    return run_code


def evidence() -> int:
    _, selection_file, results_file, _ = _paths()
    chosen = _read_selection(selection_file)
    try:
        report = json.loads(results_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"::error::No release evidence: {results_file} is missing or unreadable ({error})")
        return 1
    gaps = report_gaps(
        report,
        projects=chosen["projects"],
        specs=chosen["specs"],
        selection=chosen["tests"],
    )
    for gap in gaps:
        print(f"::error::Incomplete release checks: {gap}")
    if not gaps:
        print(f"Release evidence complete: all {len(chosen['tests'])} selected cases ran without a skip")
    return 1 if gaps else 0


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("run", "evidence"):
        print("Usage: python3 tools/ci/release_checks.py <run|evidence> (from the target checkout)", file=sys.stderr)
        return 64
    try:
        return run() if argv[0] == "run" else evidence()
    except Exception as error:  # noqa: BLE001
        print(f"Release checks failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
