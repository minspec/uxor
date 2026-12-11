#!/usr/bin/env python3
"""The release checks' structural evidence (docs/TESTING.md, *Release checks*).

A Playwright run can exit 0 having run only part of the suite (a project left out, a release spec
skipped), so the release job checks, from the JSON report, that each required project ran at least
one test and each release spec skipped none. The release runner also supplies its discovered
selection, in which every case must appear exactly once with a passed attempt.

Usage: python3 tools/ci/release_evidence.py --project <name>... --spec <file>... <results.json>
Exit status 0 when complete; 1 naming each gap, or when the report is missing or unreadable; 64 on bad usage.
Test: python3 -m unittest tools/tests/test_release_evidence.py
"""

from collections.abc import Iterable
import json
import os
import sys
from typing import Any


def tests_of(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The project, source file and nested title identify the same case in discovery and execution."""
    tests: list[dict[str, Any]] = []

    def walk(suite: dict[str, Any], titles: list[str]) -> None:
        for spec in suite.get("specs") or []:
            for test in spec.get("tests") or []:
                project = test.get("projectName")
                project = "" if project is None else project
                path = spec.get("file")
                if path is None:
                    path = suite.get("file")
                path = "" if path is None else path
                title = spec.get("title")
                key = (
                    json.dumps([project, path, *titles, title], separators=(",", ":"), ensure_ascii=False)
                    if project and path and isinstance(title, str) and title
                    else None
                )
                results = test.get("results")
                passed = isinstance(results, list) and any(
                    isinstance(attempt, dict) and attempt.get("status") == "passed" for attempt in results
                )
                tests.append(
                    {
                        "project": project,
                        "path": path,
                        "file": os.path.basename(path),
                        "status": test.get("status"),
                        "key": key,
                        "passed": passed,
                    }
                )
        for child in suite.get("suites") or []:
            child_title = child.get("title")
            walk(child, [*titles, child_title] if child_title else titles)

    for suite in report.get("suites") or []:
        walk(suite, [])
    return tests


def evidence(
    report: dict[str, Any],
    *,
    projects: Iterable[str] = (),
    specs: Iterable[str] = (),
    selection: Iterable[str] | None = None,
) -> list[str]:
    """The gaps in the evidence, in words; none when every required project and release spec ran as asked."""
    tests = tests_of(report)
    ran = lambda test: test["status"] != "skipped"
    gaps: list[str] = []

    for project in projects:
        if not any(test["project"] == project and ran(test) for test in tests):
            gaps.append(f"project {project} ran no test")

    for spec in specs:
        own = [test for test in tests if test["file"] == spec]
        skipped = sum(1 for test in own if not ran(test))
        if not any(ran(test) for test in own):
            gaps.append(f"{spec} ran no test")
        elif skipped:
            gaps.append(f"{spec} skipped {skipped} test{'' if skipped == 1 else 's'}")

    if selection is not None:
        expected = dict.fromkeys(selection)
        executed: dict[Any, dict[str, Any]] = {}
        for test in tests:
            key = test["key"]
            if key not in expected:
                gaps.append(f"unexpected case: {key if key is not None else test['path']}")
            elif key in executed:
                gaps.append(f"duplicate case: {key}")
            executed[key] = test
        for key in expected:
            test = executed.get(key)
            if test is None:
                gaps.append(f"missing case: {key}")
            elif not test["passed"] or test["status"] not in ("expected", "flaky"):
                gaps.append(f"case did not complete successfully: {key}")

    return gaps


def main(argv: list[str]) -> int:
    projects: list[str] = []
    specs: list[str] = []
    file_path: str | None = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--project", "--spec") and i + 1 < len(argv):
            i += 1
            if arg == "--project":
                projects.append(argv[i])
            else:
                specs.append(argv[i])
        elif not arg.startswith("--") and file_path is None:
            file_path = arg
        else:
            print(
                "Usage: python3 tools/ci/release_evidence.py --project <name>... --spec <file>... <results.json>",
                file=sys.stderr,
            )
            return 64
        i += 1

    if file_path is None:
        print(
            "Usage: python3 tools/ci/release_evidence.py --project <name>... --spec <file>... <results.json>",
            file=sys.stderr,
        )
        return 64

    try:
        with open(file_path, "r", encoding="utf-8") as fh:
            report = json.load(fh)
    except (OSError, json.JSONDecodeError) as error:
        print(f"::error::No release evidence: {file_path} is missing or unreadable ({error})")
        return 1

    gaps = evidence(report, projects=projects, specs=specs)
    for gap in gaps:
        print(f"::error::Incomplete release checks: {gap}")
    if not gaps:
        print(
            f"Release evidence complete: {', '.join(projects)} ran, "
            f"and {', '.join(specs)} ran without a skip"
        )
    return 1 if gaps else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
