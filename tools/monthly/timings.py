#!/usr/bin/env python3
"""The monthly job's timings (docs/TESTING.md, *Monthly job*), report-only.

Reads the Playwright JSON reports of the interaction-count specs run with PW_TIMINGS set and
repeated, where each counted step left a `timing` annotation ({ step, durationMs, inpMs,
metrics? }, tests/e2e/counts.ts), and gives per step the median, the spread (25th to 75th
percentile), min and max over every passed run, the median INP and its spread, and for a step
that recorded them (the release checks' timings), the same for each of its `metrics`
(tools/ci/release_timings.py). A failed run's timings are left out: its step may not have
completed. With `--repeats <n>`, every spec and every timed step must have exactly `n` clean
passed runs (no failures, retries or unexecuted attempts); with `--expect-steps <a,b,...>`,
every named step must be present. No threshold: they come later, from the measured spread.

Usage: python3 tools/monthly/timings.py --out <dir> [--repeats <n>] [--expect-steps <step,...>] <results.json>...
Writes <dir>/timings.json and <dir>/timings.md (also appended to $GITHUB_STEP_SUMMARY). Exit
status 0; 1 when no step was timed or completeness checks fail (never a partial report); 64 on
bad usage or an unreadable report.
"""

from collections.abc import Iterator
import math
import os
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.monthly.strict_json import dumps_strict, is_finite_number, load_strict, loads_strict  # noqa: E402

_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$", re.ASCII)


def clean_num(value: int | float) -> int | float:
    """Format whole-valued floats as ints to match JavaScript number serialization."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def round_tenths(value: float) -> int | float:
    """Match JavaScript Math.round(value * 10) / 10 (half toward +infinity)."""
    scaled = math.floor(value * 10 + 0.5)
    if scaled % 10 == 0:
        return scaled // 10
    return scaled / 10


def _spec_tests_of(suites: list | None = None, titles: tuple[str, ...] = ()) -> Iterator[tuple[str, dict]]:
    """Yield every test of a Playwright JSON report with its spec key, nested suites included."""
    for suite in suites or ():
        title = suite.get("title")
        path = (*titles, title) if title and title != suite.get("file") else titles
        for spec in suite.get("specs") or ():
            spec_file = spec.get("file") or ""
            full_title = " › ".join((*path, spec.get("title") or ""))
            for test in spec.get("tests") or ():
                project = test.get("projectName") or ""
                yield f"{project} {spec_file} › {full_title}".strip(), test
        yield from _spec_tests_of(suite.get("suites"), path)


def _tests_of(suites: list | None = None) -> Iterator[dict]:
    for _, test in _spec_tests_of(suites):
        yield test


def _timings_of(test: dict) -> Iterator[dict]:
    """Yield the validated timings each passed run recorded."""
    for result in test.get("results") or ():
        if result.get("status") != "passed":
            continue
        for annotation in result.get("annotations") or ():
            if annotation.get("type") == "timing" and annotation.get("description"):
                sample = loads_strict(annotation["description"])
                if not isinstance(sample, dict):
                    raise ValueError("timing annotation payload must be a JSON object")
                step = sample.get("step")
                if not isinstance(step, str) or not step.strip():
                    raise ValueError("timing annotation is missing a non-empty 'step' string")
                duration = sample.get("durationMs")
                if not is_finite_number(duration) or duration < 0:
                    raise ValueError(f"timing annotation for '{step}' has invalid durationMs: {duration!r}")
                inp_ms = sample.get("inpMs")
                if inp_ms is not None and (not is_finite_number(inp_ms) or inp_ms < 0):
                    raise ValueError(f"timing annotation for '{step}' has invalid inpMs: {inp_ms!r}")
                metrics = sample.get("metrics")
                if metrics is not None:
                    if not isinstance(metrics, dict):
                        raise ValueError(f"timing annotation for '{step}' has non-object metrics")
                    for metric_name, metric_value in metrics.items():
                        if metric_value is not None and not is_finite_number(metric_value):
                            raise ValueError(
                                f"timing annotation for '{step}' metric '{metric_name}' is not a finite number: {metric_value!r}"
                            )
                yield sample


def _quantile(sorted_values: list[int | float], p: float) -> int | float:
    """Linearly interpolated quantile at fraction `p`, rounded to tenths."""
    at = (len(sorted_values) - 1) * p
    low = math.floor(at)
    high = min(low + 1, len(sorted_values) - 1)
    value = sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (at - low)
    return round_tenths(value)


def gather(reports: list[dict]) -> dict:
    """Gather per-step duration, INP and extra-metric quantiles from Playwright JSON reports."""
    by_step: dict[str, dict] = {}
    for report in reports:
        for test in _tests_of(report.get("suites")):
            for sample in _timings_of(test):
                step = sample["step"]
                entry = by_step.setdefault(step, {"durations": [], "inps": [], "metrics": {}})
                entry["durations"].append(sample["durationMs"])
                inp_ms = sample.get("inpMs")
                if inp_ms is not None:
                    entry["inps"].append(inp_ms)
                for name, value in (sample.get("metrics") or {}).items():
                    if is_finite_number(value):
                        entry["metrics"].setdefault(name, []).append(value)

    steps: dict[str, dict] = {}
    for step in sorted(by_step):
        data = by_step[step]
        sorted_dur = sorted(data["durations"])
        sorted_inp = sorted(data["inps"])
        p25_ms = _quantile(sorted_dur, 0.25)
        p75_ms = _quantile(sorted_dur, 0.75)
        step_entry: dict = {
            "runs": len(sorted_dur),
            "medianMs": _quantile(sorted_dur, 0.5),
            "p25Ms": p25_ms,
            "p75Ms": p75_ms,
            "spreadMs": round_tenths(p75_ms - p25_ms),
            "minMs": clean_num(sorted_dur[0]),
            "maxMs": clean_num(sorted_dur[-1]),
            "inpMedianMs": _quantile(sorted_inp, 0.5) if sorted_inp else None,
            "inpSpreadMs": (
                round_tenths(_quantile(sorted_inp, 0.75) - _quantile(sorted_inp, 0.25))
                if sorted_inp
                else None
            ),
            "inpRuns": len(sorted_inp),
        }
        if data["metrics"]:
            step_metrics: dict[str, dict] = {}
            for name in sorted(data["metrics"]):
                sorted_vals = sorted(data["metrics"][name])
                p25 = _quantile(sorted_vals, 0.25)
                p75 = _quantile(sorted_vals, 0.75)
                step_metrics[name] = {
                    "runs": len(sorted_vals),
                    "median": _quantile(sorted_vals, 0.5),
                    "p25": p25,
                    "p75": p75,
                    "spread": round_tenths(p75 - p25),
                }
            step_entry["metrics"] = step_metrics
        steps[step] = step_entry

    return {"steps": steps}


def validate_completeness(
    reports: list[dict],
    timings: dict,
    *,
    repeats: int | None = None,
    expected_steps: list[str] | None = None,
) -> list[str]:
    """Validate repeat and step completeness across Playwright JSON reports."""
    problems: list[str] = []
    for report in reports:
        errors = report.get("errors") or []
        if errors:
            plural = "" if len(errors) == 1 else "s"
            problems.append(f"Playwright reported {len(errors)} global error{plural}")

    if repeats is not None:
        specs: dict[str, dict[str, int]] = {}
        for report in reports:
            for spec_key, test in _spec_tests_of(report.get("suites")):
                entry = specs.setdefault(
                    spec_key,
                    {"total": 0, "cleanPassed": 0, "unexecuted": 0, "nonPassing": 0, "retried": 0},
                )
                entry["total"] += 1
                results = test.get("results") or []
                if not results:
                    entry["unexecuted"] += 1
                elif any(r.get("status") != "passed" for r in results):
                    if results[-1].get("status") == "passed":
                        entry["retried"] += 1
                    else:
                        entry["nonPassing"] += 1
                elif len(results) > 1:
                    entry["retried"] += 1
                else:
                    entry["cleanPassed"] += 1

        for spec_key in sorted(specs):
            entry = specs[spec_key]
            if entry["total"] != repeats or entry["cleanPassed"] != repeats:
                details: list[str] = []
                if entry["unexecuted"]:
                    details.append(f"{entry['unexecuted']} unexecuted")
                if entry["nonPassing"]:
                    details.append(f"{entry['nonPassing']} failed/skipped")
                if entry["retried"]:
                    details.append(f"{entry['retried']} retried")
                suffix = f" ({', '.join(details)})" if details else ""
                problems.append(
                    f"{spec_key}: {entry['cleanPassed']} clean passed run(s) of {entry['total']}, expected exactly {repeats}{suffix}"
                )

        for step, value in timings["steps"].items():
            if value["runs"] != repeats:
                problems.append(f'step "{step}": {value["runs"]} run(s), expected exactly {repeats}')

    if expected_steps is not None:
        for step in expected_steps:
            if step not in timings["steps"]:
                problems.append(f'missing expected step "{step}"')

    return problems


def markdown(timings: dict) -> str:
    """Format the timings table as Markdown."""
    out = [
        "## Timings (report only)",
        "",
        "Each step of the interaction-count specs, repeated in Chromium: from the step's action until the update it waits for has landed, Playwright's round trips included, and the longest interaction it caused (INP, Event Timing). No threshold yet.",
        "",
        "| Step | Runs | Median | Spread (p25–p75) | Min–max | INP median |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for step, t in timings["steps"].items():
        inp = "—" if t["inpMedianMs"] is None else f"{clean_num(t['inpMedianMs'])} ms"
        out.append(
            f"| {step} | {t['runs']} | {clean_num(t['medianMs'])} ms | "
            f"{clean_num(t['p25Ms'])}–{clean_num(t['p75Ms'])} ms ({clean_num(t['spreadMs'])}) | "
            f"{clean_num(t['minMs'])}–{clean_num(t['maxMs'])} ms | {inp} |"
        )
    return "\n".join(out) + "\n"


def _parse_args(argv: list[str]) -> dict | None:
    options: dict = {"files": []}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--out", "--repeats", "--expect-steps"):
            if i + 1 >= len(argv):
                return None
            i += 1
            options[arg[2:]] = argv[i]
        elif arg.startswith("--"):
            return None
        else:
            options["files"].append(arg)
        i += 1
    if not options.get("out") or not options["files"]:
        return None
    if "repeats" in options:
        if not _POSITIVE_INT_RE.fullmatch(options["repeats"]):
            return None
        options["repeats"] = int(options["repeats"])
    if "expect-steps" in options:
        expected = [s.strip() for s in options["expect-steps"].split(",") if s.strip()]
        if not expected:
            return None
        options["expectedSteps"] = expected
    return options


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def main(argv: list[str]) -> int:
    options = _parse_args(argv)
    if options is None:
        print(
            "Usage: python3 tools/monthly/timings.py --out <dir> [--repeats <n>] [--expect-steps <step,...>] <results.json>...",
            file=sys.stderr,
        )
        return 64

    try:
        reports = [load_strict(file_path) for file_path in options["files"]]
        timings = gather(reports)
        timings_json = dumps_strict(timings) + "\n"
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"timings: unreadable report ({error})", file=sys.stderr)
        return 64

    if not timings["steps"]:
        print(
            f"timings: no timing in {', '.join(options['files'])}: were the specs run with PW_TIMINGS set, and did any pass?",
            file=sys.stderr,
        )
        return 1

    if "repeats" in options or "expectedSteps" in options:
        problems = validate_completeness(
            reports,
            timings,
            repeats=options.get("repeats"),
            expected_steps=options.get("expectedSteps"),
        )
        if problems:
            detail = "\n".join(f"- {problem}" for problem in problems)
            print(f"timings: incomplete timing run:\n{detail}", file=sys.stderr)
            _append_summary(f"## Timings\n\n**Incomplete timing run:**\n{detail}\n")
            return 1

    os.makedirs(options["out"], exist_ok=True)
    with open(os.path.join(options["out"], "timings.json"), "w", encoding="utf-8") as fh:
        fh.write(timings_json)
    text = markdown(timings)
    with open(os.path.join(options["out"], "timings.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    _append_summary(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
