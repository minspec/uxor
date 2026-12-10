#!/usr/bin/env python3
"""Reads one shard's Playwright JSON report (playwright-results/results.json) and says what it holds.

Reports the counts (passed, failed, flaky = passed on retry, skipped), each failed and flaky test
with the first lines of its error, the tested commit, shard, projects and runtime versions. It never
decides pass or fail: Playwright's exit status does. It writes:
  - the summary, in Markdown, to $GITHUB_STEP_SUMMARY (the job's summary page) and to summary.md next to the report
    (printed last in the job log; printed here when $GITHUB_STEP_SUMMARY is not set);
  - an ::error annotation per failed test and a ::warning per flaky one, at the line that failed;
  - failed-attempts.json next to the report: every failed attempt, retry-recovered ones included (test id, file,
    title, project, shard, retry, status, error, duration), for a later step that reads each one;
  - durations.json next to the report, and a Durations section in the summary: the run's wall time, the summed time
    of every attempt, the workers, the 10 slowest tests and each file's total, so runs can be compared. Report-only:
    no threshold, and a report it cannot time is still read (the durations say why they are missing);
  - status, passed, failed, flaky and skipped to $GITHUB_OUTPUT.

Usage: python3 tools/ci/playwright_summary.py [playwright-results/results.json]
Exit status: 0 the report was read (whatever its tests did), 2 no report (tests not reached or report not
written), 3 the report does not parse or is not a Playwright report, 4 tests not reached (a setup step failed or
the Playwright step did not run), 1 this script failed.
Test: python3 -m unittest tools/tests/test_playwright_summary.py
"""

from collections.abc import Mapping
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any


def _load_sibling(module_name: str):
    """Load a sibling helper from this script's own directory, independent of cwd or sparse checkouts."""
    sibling = Path(__file__).resolve().parent / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(f"_uxor_ci_{module_name}", sibling)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load sibling module {sibling}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run_provenance = _load_sibling("run_provenance").run_provenance

EXIT_CODES: dict[str, int] = {"valid": 0, "missing": 2, "invalid": 3, "not-reached": 4}
ERROR_LINES = 6
SLOWEST = 10
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_CALL_LOG_RE = re.compile(r"^\s*Call log:")
_GENERATED_RE = re.compile(r"^tests/e2e/examples/recipes/([a-z0-9-]+)\.(.+\.spec\.ts)$")


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _node_version(env: Mapping[str, str]) -> str | None:
    try:
        proc = subprocess.run(
            ["node", "-v"],
            capture_output=True,
            text=True,
            timeout=5,
            env={"PATH": env.get("PATH", "")},
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    version = proc.stdout.strip()
    return version if proc.returncode == 0 and version else None


def _pairs(text: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (text or "").split("\n"):
        at = line.find("=")
        if at > 0:
            key = line[:at].strip()
            value = line[at + 1 :].strip()
            if value != "":
                out[key] = value
    return out


def _clean(text: Any) -> str:
    return _ANSI_RE.sub("", str(text))


def _first_lines(text: str) -> str:
    lines: list[str] = []
    for line in text.split("\n"):
        if _CALL_LOG_RE.match(line) or len(lines) == ERROR_LINES:
            break
        if line.strip() == "" and (not lines or lines[-1] == ""):
            continue
        lines.append(f"{line[:300]}…" if len(line) > 300 else line)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _fence(text: str, indent: str = "") -> str:
    return "\n".join(f"{indent}{line}" for line in ["```", *text.split("\n"), "```"])


def _seconds(ms: int | float | None) -> str:
    if ms is None:
        return "unknown time"
    tenths = _js_round((ms / 1000.0) * 10)
    return f"{tenths / 10:.1f} s"


def _message(text: Any) -> str:
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _property(text: Any) -> str:
    return _message(text).replace(":", "%3A").replace(",", "%2C")


def _cell(text: Any) -> str:
    """Text for a Markdown table cell: a backslash of its own first, so it can't escape the \\| that follows."""
    return str(text).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _at_least(item: Mapping[str, Any]) -> str:
    """A test's or a file's time: a lower bound (≥), never a total, when an attempt in it has no time."""
    prefix = "≥ " if item["untimedAttempts"] else ""
    return f"{prefix}{_seconds(item['durationMs'])}"


def _headline_of(status: str) -> str:
    return {"missing": "no test evidence", "invalid": "report invalid", "not-reached": "tests not reached"}[status]


def _committed(file_path: str | None, line: int | None) -> dict[str, Any]:
    """Map a generated recipe spec copy back to its committed <recipe>/tests/<name>.spec.ts file and line."""
    match = _GENERATED_RE.match(file_path or "")
    if match:
        return {"file": f"{match.group(1)}/tests/{match.group(2)}", "line": max(1, (line if line is not None else 1) - 1)}
    return {"file": file_path, "line": line}


def _in_repository(location: Mapping[str, Any], root: str) -> dict[str, Any] | None:
    loc_file = location.get("file") or ""
    rel = os.path.relpath(loc_file, root) if os.path.isabs(loc_file) else loc_file
    if rel.startswith("..") or os.path.isabs(rel):
        return None
    committed = _committed(rel, location.get("line"))
    return {**committed, "column": location.get("column")}


def _revision(rev: Mapping[str, Any], unknown: str) -> str:
    sha = rev.get("sha")
    ref = rev.get("ref")
    return f"`{sha}`{f' ({ref})' if ref else ''}" if sha else unknown


def _describe(
    spec: Mapping[str, Any],
    test: Mapping[str, Any],
    title_path: list[str],
    root: str,
    shard: str | None,
) -> dict[str, Any]:
    at = _committed(spec.get("file"), spec.get("line"))
    results = test.get("results") or []
    status_map = {"expected": "passed", "unexpected": "failed", "flaky": "flaky", "skipped": "skipped"}
    outcome = status_map.get(test.get("status"))
    if outcome is None:
        outcome = "skipped" if all(result.get("status") == "skipped" for result in results) else "failed"
    expected_status = test.get("expectedStatus") if test.get("expectedStatus") is not None else "passed"
    failed = [result for result in results if result.get("status") != expected_status and result.get("status") != "skipped"]
    project = test.get("projectName") or test.get("projectId") or ""
    title = " › ".join(title_path)
    passed_on_retry = None
    if outcome == "flaky":
        for result in reversed(results):
            if result.get("status") == "passed":
                passed_on_retry = result.get("retry")
                break
    failed_attempts: list[dict[str, Any]] = []
    for result in failed:
        location = result.get("errorLocation")
        if location is None:
            for err in result.get("errors") or []:
                if isinstance(err, dict) and err.get("location"):
                    location = err["location"]
                    break
        error_obj = result.get("error")
        if isinstance(error_obj, dict) and error_obj.get("message") is not None:
            raw_error = error_obj["message"]
        elif isinstance(result.get("errors"), list):
            raw_error = "\n\n".join(str(err.get("message", "")) for err in result["errors"] if isinstance(err, dict))
        else:
            raw_error = ""
        failed_attempts.append(
            {
                "testId": f"{spec.get('id')}@{project}",
                "specId": spec.get("id"),
                "project": project,
                "file": at["file"],
                "line": at["line"],
                "title": title,
                "titlePath": title_path,
                "shard": shard,
                "retry": result.get("retry") if result.get("retry") is not None else 0,
                "status": result.get("status"),
                "outcome": outcome,
                "durationMs": result.get("duration"),
                "startTime": result.get("startTime"),
                "workerIndex": result.get("workerIndex"),
                "error": _clean(raw_error),
                "errorLocation": _in_repository(location, root) if isinstance(location, Mapping) else None,
            }
        )
    return {
        "project": project,
        "title": title,
        "file": at["file"],
        "line": at["line"],
        "outcome": outcome,
        "attempts": len(results),
        "attemptMs": [result.get("duration") for result in results],
        "passedOnRetry": passed_on_retry,
        "failedAttempts": failed_attempts,
    }


def _collect(report: Mapping[str, Any], env: Mapping[str, str]) -> dict[str, Any]:
    config = report["config"]
    root = config.get("rootDir") if config.get("rootDir") is not None else os.getcwd()
    shard_info = config.get("shard")
    raw_shard = f"{shard_info['current']}/{shard_info['total']}" if isinstance(shard_info, Mapping) else env.get("SHARD")
    shard = f"{env['BROWSER']} {raw_shard}" if raw_shard and env.get("BROWSER") else raw_shard

    tests: list[dict[str, Any]] = []

    def walk(suite: Mapping[str, Any], titles: list[str]) -> None:
        for spec in suite.get("specs") or []:
            for test in spec.get("tests") or []:
                tests.append(_describe(spec, test, [*titles, spec["title"]], root, shard))
        for child in suite.get("suites") or []:
            walk(child, [*titles, child["title"]])

    # A top-level suite is the file itself: its title is not part of a test's name
    for file_suite in report["suites"]:
        walk(file_suite, [])

    def count(outcome: str) -> int:
        return sum(1 for test in tests if test["outcome"] == outcome)

    projects = list(dict.fromkeys(test["project"] for test in tests))
    if not projects:
        projects = [project.get("name") for project in (config.get("projects") or []) if isinstance(project, Mapping)]
    stats = report.get("stats") if isinstance(report.get("stats"), Mapping) else {}
    metadata = config.get("metadata") if isinstance(config.get("metadata"), Mapping) else {}

    global_errors: list[str] = []
    for err in report.get("errors") or []:
        if isinstance(err, Mapping):
            raw = err.get("message")
            if raw is None:
                raw = err.get("value")
            if raw is None:
                raw = str(err)
        else:
            raw = str(err)
        global_errors.append(_clean(raw))

    return {
        "shard": shard,
        "tests": tests,
        "counts": {
            "passed": count("passed"),
            "failed": count("failed"),
            "flaky": count("flaky"),
            "skipped": count("skipped"),
        },
        "projects": projects,
        "playwright": config.get("version"),
        "durationMs": stats.get("duration"),
        "workers": {"configured": config.get("workers"), "actual": metadata.get("actualWorkers")},
        "globalErrors": global_errors,
    }


def _durations(data: Mapping[str, Any] | None) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "wallMs": None,
        "summedTestMs": None,
        "attempts": 0,
        "untimedAttempts": 0,
        "workers": None,
        "slowest": [],
        "files": [],
        "tests": [],
    }
    if not data:
        return {**empty, "unavailable": "no report"}
    try:
        def ms(value: Any) -> int | None:
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                return _js_round(value)
            return None

        tests: list[dict[str, Any]] = []
        for test in data["tests"]:
            attempts = [ms(value) for value in test["attemptMs"]]
            timed = [value for value in attempts if value is not None]
            tests.append(
                {
                    "project": test["project"],
                    "file": test["file"],
                    "line": test["line"],
                    "title": test["title"],
                    "outcome": test["outcome"],
                    "durationMs": sum(timed) if timed else None,
                    "untimedAttempts": len(attempts) - len(timed),
                    "attemptMs": attempts,
                }
            )
        all_attempts = [value for test in tests for value in test["attemptMs"]]
        files: dict[Any, dict[str, Any]] = {}
        for test in tests:
            file_key = test["file"]
            entry = files.get(file_key)
            if entry is None:
                entry = {"file": file_key, "tests": 0, "durationMs": 0, "untimedAttempts": 0}
                files[file_key] = entry
            entry["tests"] += 1
            entry["durationMs"] += test["durationMs"] if test["durationMs"] is not None else 0
            entry["untimedAttempts"] += test["untimedAttempts"]
        slowest = sorted(
            (test for test in tests if test["durationMs"] is not None),
            key=lambda item: item["durationMs"],
            reverse=True,
        )[:SLOWEST]
        sorted_files = sorted(
            files.values(),
            key=lambda item: item["durationMs"] if item["durationMs"] is not None else -1,
            reverse=True,
        )
        return {
            "wallMs": ms(data["durationMs"]),
            "summedTestMs": sum(value for value in all_attempts if value is not None),
            "attempts": len(all_attempts),
            "untimedAttempts": sum(1 for value in all_attempts if value is None),
            "workers": data["workers"],
            "slowest": slowest,
            "files": sorted_files,
            "tests": tests,
        }
    except Exception as error:  # noqa: BLE001
        return {**empty, "unavailable": f"durations not read: {error}"}


def main(argv: list[str], env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    report_path = Path(argv[0] if argv else "playwright-results/results.json").resolve()
    out_dir = report_path.parent
    rel_shown = os.path.relpath(str(report_path), os.getcwd())
    shown_path = str(report_path) if rel_shown == "." else rel_shown

    source = run_provenance(env)
    provenance = source["provenance"]
    run_id = env.get("GITHUB_RUN_ID")
    repository = env.get("GITHUB_REPOSITORY")
    run_attempt = env.get("GITHUB_RUN_ATTEMPT")
    run_info: dict[str, Any] = {
        **source,
        "runUrl": (
            f"{env.get('GITHUB_SERVER_URL') or 'https://github.com'}/{repository}/actions/runs/{run_id}"
            if run_id and repository
            else None
        ),
        "runAttempt": int(run_attempt) if run_attempt else None,
    }
    node_ver = _node_version(env)
    runtime: dict[str, str] = {**({"Node": node_ver} if node_ver else {}), **_pairs(env.get("RUNTIME"))}

    def label(shard: str | None) -> str | None:
        return f"{env['BROWSER']} {shard}" if shard and env.get("BROWSER") else shard

    def kept_in(file_name: str) -> str:
        artifact = env.get("RESULTS_ARTIFACT")
        if artifact:
            return f"`{file_name}` in the `{artifact}` artifact"
        return f"`{file_name}` next to the report (`{out_dir.name}/`)"

    def context_block(shard: str | None, projects: list[str], data: Mapping[str, Any] | None = None) -> str:
        versions = {**runtime, **({"Playwright": data["playwright"]} if data and data.get("playwright") else {})}
        projects_part = f"; projects: {', '.join(projects)}" if projects else ""
        duration_part = f"; {_seconds(data['durationMs'])}" if data and data.get("durationMs") is not None else ""
        lines = [
            f"- Tested commit: {_revision(provenance['checkout'], 'unknown (TESTED_SHA not supplied)')}",
            f"- Resolved target: {_revision(provenance['resolved'], 'unknown (RESOLVED_SHA not supplied)')}",
            f"- Event commit: {_revision(provenance['event'], 'unknown (GITHUB_SHA not set)')}",
            f"- Workflow definition: {_revision(provenance['workflow'], 'unknown (GITHUB_WORKFLOW_SHA not set)')}",
            f"- Shard: {shard if shard is not None else 'unknown'}{projects_part}{duration_part}",
            f"- Runtime: {', '.join(f'{name} {version}' for name, version in versions.items())}",
        ]
        if run_info["runUrl"]:
            attempt_part = f" (attempt {run_info['runAttempt']})" if run_info["runAttempt"] else ""
            lines.append(f"- Run: {run_info['runUrl']}{attempt_part}")
        return "\n".join(lines) + "\n"

    def summary_markdown(data: Mapping[str, Any]) -> str:
        counts = data["counts"]
        total = counts["passed"] + counts["failed"] + counts["flaky"] + counts["skipped"]
        parts: list[str] = []
        if total == 0:
            parts.append("no tests ran")
        elif counts["failed"] + counts["flaky"] + counts["skipped"] == 0:
            parts.append(f"all {counts['passed']} passed")
        else:
            if counts["failed"]:
                parts.append(f"{counts['failed']} failed")
            if counts["flaky"]:
                parts.append(f"{counts['flaky']} flaky (passed on retry)")
            parts.append(f"{counts['passed']} passed")
            if counts["skipped"]:
                parts.append(f"{counts['skipped']} skipped")
        if data["globalErrors"]:
            plural = "s" if len(data["globalErrors"]) > 1 else ""
            parts.insert(0, f"{len(data['globalErrors'])} error{plural} outside tests")
        shard_part = f", shard {data['shard']}" if data["shard"] else ""
        lines = [
            f"## Playwright{shard_part}: {', '.join(parts)}",
            "",
            "| Passed | Failed | Flaky (passed on retry) | Skipped |",
            "|---:|---:|---:|---:|",
            f"| {counts['passed']} | {counts['failed']} | {counts['flaky']} | {counts['skipped']} |",
            "",
            context_block(data["shard"], data["projects"], data),
        ]
        if data["globalErrors"]:
            lines.extend([f"## Errors outside tests ({len(data['globalErrors'])})", ""])
            for error in data["globalErrors"]:
                lines.extend([_fence(_first_lines(error)), ""])

        def add_section(outcome: str, heading: str) -> None:
            matching = [test for test in data["tests"] if test["outcome"] == outcome]
            if not matching:
                return
            lines.extend([f"## {heading} ({len(matching)})", ""])
            for test in matching:
                if outcome == "flaky":
                    note = f"failed {len(test['failedAttempts'])} of {test['attempts']} attempts, passed on retry {test['passedOnRetry']}"
                else:
                    plural = "s" if test["attempts"] > 1 else ""
                    note = f"{test['attempts']} attempt{plural}, all failed"
                lines.extend([f"- **[{test['project']}] {test['file']}:{test['line']} › {test['title']}** ({note})", ""])
                previous: str | None = None
                for attempt in test["failedAttempts"]:
                    error_text = _first_lines(attempt["error"])
                    loc = attempt["errorLocation"]
                    where = f" at {loc['file']}:{loc['line']}" if loc else ""
                    same = " the same error" if error_text == previous else ""
                    lines.extend(
                        [
                            f"  Attempt {attempt['retry'] + 1} (retry {attempt['retry']}), {attempt['status']}{where}, {_seconds(attempt['durationMs'])}:{same}",
                            "",
                        ]
                    )
                    if error_text != previous:
                        lines.extend([_fence(error_text, "  "), ""])
                    previous = error_text

        add_section("failed", "Failed")
        add_section("flaky", "Flaky: failed, then passed on retry")
        if any(test["outcome"] in ("failed", "flaky") for test in data["tests"]):
            report_artifact = env.get("REPORT_ARTIFACT")
            report_part = f"; traces and the HTML report in `{report_artifact}`" if report_artifact else ""
            lines.extend(
                [f"Every failed attempt, retry-recovered ones included: {kept_in('failed-attempts.json')}{report_part}.", ""]
            )
        return "\n".join(lines)

    def durations_section(timing: Mapping[str, Any]) -> str:
        lines = ["", "## Durations (report only)", ""]
        if timing.get("unavailable"):
            lines.extend([timing["unavailable"], ""])
            return "\n".join(lines)
        workers_info = timing.get("workers") or {}
        workers = workers_info.get("actual") if workers_info.get("actual") is not None else workers_info.get("configured")
        workers_part = f", {workers} worker{'' if workers == 1 else 's'}" if workers is not None else ""
        attempts_plural = "" if timing["attempts"] == 1 else "s"
        untimed_part = f" ({timing['untimedAttempts']} without a time)" if timing["untimedAttempts"] else ""
        lines.extend(
            [
                f"- Wall time: {_seconds(timing['wallMs'])}{workers_part}",
                f"- Summed test time: {_seconds(timing['summedTestMs'])} over {timing['attempts']} attempt{attempts_plural}{untimed_part}; workers run tests side by side, so it is not the wall time",
                "",
            ]
        )
        if timing["slowest"]:
            lines.extend([f"### Slowest {len(timing['slowest'])} tests", "", "| Time | Attempts | Test |", "|---:|---:|---|"])
            for test in timing["slowest"]:
                test_desc = f"{test['file']}:{test['line']} › {test['title']}"
                lines.append(
                    f"| {_at_least(test)} | {len(test['attemptMs'])} | [{_cell(test['project'])}] {_cell(test_desc)} |"
                )
            lines.append("")
        if timing["files"]:
            lines.extend(["### Per file", "", "| Time | Tests | File |", "|---:|---:|---|"])
            for file_entry in timing["files"]:
                file_label = file_entry["file"] if file_entry["file"] is not None else "unknown"
                lines.append(f"| {_at_least(file_entry)} | {file_entry['tests']} | {_cell(file_label)} |")
            lines.append("")
        lines.extend([f"The same numbers, each test included: {kept_in('durations.json')}.", ""])
        return "\n".join(lines)

    def annotate(test: Mapping[str, Any]) -> None:
        attempt = test["failedAttempts"][0] if test["failedAttempts"] else None
        at = (
            attempt["errorLocation"]
            if attempt and attempt.get("errorLocation")
            else {"file": test["file"], "line": test["line"], "column": None}
        )
        kind = "error" if test["outcome"] == "failed" else "warning"
        if test["outcome"] == "failed":
            plural = "s" if test["attempts"] > 1 else ""
            note = f"failed in {test['attempts']} attempt{plural}"
        else:
            note = f"flaky - passed on retry {test['passedOnRetry']}"
        title_text = f"[{test['project']}] {test['title']} ({note})"
        props = [
            f"file={_property(at['file'])}",
            f"line={at['line'] if at['line'] is not None else 1}",
            *([f"col={at['column']}"] if at.get("column") else []),
            f"title={_property(title_text)}",
        ]
        err_text = attempt["error"] if attempt and attempt.get("error") is not None else ""
        print(f"::{kind} {','.join(props)}::{_message(_first_lines(err_text))}")

    def read_verdict() -> dict[str, Any]:
        setup = list(_pairs(env.get("SETUP_STEPS")).items())
        failed_step = next(((name, outcome) for name, outcome in setup if outcome == "failure"), None)
        if failed_step:
            return {"status": "not-reached", "reason": f"tests not reached: setup failed at {failed_step[0]}"}
        if env.get("TESTS_OUTCOME") == "skipped":
            return {
                "status": "not-reached",
                "reason": "tests not reached: the Playwright step did not run (an earlier step failed or was skipped)",
            }
        if not report_path.exists():
            return {
                "status": "missing",
                "reason": f"no test evidence: tests not reached or report not written ({shown_path} is missing)",
            }
        def _reject_non_finite(token: str) -> None:
            raise ValueError(f"non-finite JSON constant: {token}")

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)
        except (OSError, ValueError) as error:
            return {"status": "invalid", "reason": f"report invalid: {shown_path} does not parse ({error})"}
        if (
            not isinstance(report, dict)
            or not isinstance(report.get("suites"), list)
            or not isinstance(report.get("config"), dict)
        ):
            return {
                "status": "invalid",
                "reason": f"report invalid: {shown_path} is not a Playwright JSON report (no config or suites)",
            }
        return {"status": "valid", **_collect(report, env)}

    verdict = read_verdict()
    status = verdict["status"]
    if status != "valid":
        reason = verdict["reason"]
        shard = label(env.get("SHARD"))
        data = None
    else:
        reason = None
        shard = verdict["shard"]
        data = verdict

    timing = _durations(data)
    if data:
        markdown = summary_markdown(data) + durations_section(timing)
    else:
        shard_part = f", shard {shard}" if shard else ""
        markdown = f"## Playwright{shard_part}: {_headline_of(status)}\n\n{reason}\n\n{context_block(shard, [])}"

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.md").write_text(markdown, encoding="utf-8")
    step_summary = env.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(markdown)
    else:
        print(markdown)

    notable_tests = [test for test in (data["tests"] if data else []) if test["outcome"] in ("failed", "flaky")]
    runtime_with_pw = {**runtime, **({"Playwright": data["playwright"]} if data and data.get("playwright") else {})}
    (out_dir / "failed-attempts.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "status": status,
                "reason": reason,
                **run_info,
                "shard": shard,
                "projects": data["projects"] if data else [],
                "runtime": runtime_with_pw,
                "counts": data["counts"] if data else None,
                "tests": [{k: v for k, v in test.items() if k != "failedAttempts"} for test in notable_tests],
                "attempts": [attempt for test in notable_tests for attempt in test["failedAttempts"]],
                "globalErrors": data["globalErrors"] if data else [],
            },
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (out_dir / "durations.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "status": status,
                **run_info,
                "shard": shard,
                "projects": data["projects"] if data else [],
                "runtime": runtime_with_pw,
                **timing,
            },
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )

    if data:
        for test in notable_tests:
            annotate(test)
        for error in data["globalErrors"]:
            title = _property(f"Playwright{f' shard {shard}' if shard else ''}: error outside tests")
            print(f"::error title={title}::{_message(_first_lines(error))}")
    else:
        title = _property(f"Playwright{f' shard {shard}' if shard else ''}")
        print(f"::error title={title}::{_message(reason)}")

    if step_summary:
        print(re.sub(r"^## ", "", markdown.split("\n", 1)[0]))

    outputs: dict[str, Any] = {"status": status, **data["counts"]} if data else {"status": status}
    github_output = env.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write("".join(f"{key}={value}\n" for key, value in outputs.items()))

    return EXIT_CODES[status]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
