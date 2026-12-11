#!/usr/bin/env python3
"""Describes the first failed release step without inventing browser counts or replay seeds.

The workflow's verdict remains authoritative; advisory steps have a successful conclusion.
"""

import json
import math
import os
from pathlib import Path
import sys
from typing import Any

NAMES: dict[str, str] = {
    "checkout": "Check out the target",
    "control": "Check out the workflow tools",
    "provenance": "Verify the tested revision",
    "node": "Set up Node",
    "cache": "Name the build cache",
    "dev-image": "Pull prebuilt test host image",
    "buildx": "Set up Buildx",
    "pull": "Start pulling the Playwright image",
    "image": "Build the test host image",
    "start": "Start the test host (composer install on first start)",
    "sync": "Sync recipes into the test host",
    "install": "Install Playwright",
    "prepare": "Prepare the tests",
    "browser-server": "Start the browser server",
    "tests": "Playwright (release checks)",
    "evidence": "Release evidence",
    "properties": "PHPUnit properties (random seed)",
    "results": "Read the results",
}


def _to_number(value: Any) -> float:
    if value is None:
        return math.nan
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return 0.0
        try:
            return float(stripped)
        except ValueError:
            return math.nan
    return math.nan


def classify_failure(steps: dict[str, Any], report_status: str | None = None) -> dict[str, str]:
    failed = next(
        (
            step_id
            for step_id in NAMES
            if isinstance(steps.get(step_id), dict) and steps[step_id].get("conclusion") == "failure"
        ),
        None,
    )
    if not failed:
        return {"category": "", "step": ""}
    category = "setup failure"
    if failed == "tests":
        results_step = steps.get("results")
        outputs = results_step.get("outputs") if isinstance(results_step, dict) else None
        failed_tests = _to_number(outputs.get("failed") if isinstance(outputs, dict) else None)
        if report_status != "valid":
            category = "Playwright invocation failure (report unavailable)"
        elif math.isfinite(failed_tests) and failed_tests > 0:
            category = "browser test failure"
        else:
            category = "Playwright run failure (no failed test reported)"
    if failed == "evidence":
        category = "incomplete release evidence"
    if failed == "properties":
        category = "PHP property failure"
    if failed == "results":
        category = "missing or invalid browser evidence"
    return {"category": category, "step": NAMES[failed]}


def main() -> int:
    raw = os.environ.get("RELEASE_STEPS")
    steps = json.loads("{}" if raw is None else raw)
    if not isinstance(steps, dict):
        raise ValueError("RELEASE_STEPS must be a step outcome object")
    failure = classify_failure(steps, os.environ.get("REPORT_STATUS"))
    out_dir = Path("playwright-results")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "release-failure.json").write_text(
        json.dumps(failure, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"category={failure['category']}\nstep={failure['step']}\n")
    print(f"{failure['category']}: {failure['step']}" if failure["category"] else "No failed release step")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:  # noqa: BLE001
        print(f"release-failure: {error}", file=sys.stderr)
        raise SystemExit(1)
