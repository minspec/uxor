#!/usr/bin/env python3
"""The release checks' timings (tier 3; docs/TESTING.md, *Release checks*), report only.

Reads the Playwright JSON report of a release run, where each timed step left a `timing`
annotation (tests/e2e/counts.ts, `time`), gathers per step the median of its runs
(tools/monthly/timings.py, `gather`) and prints each metric against the baseline
(config/tests/perf-baseline.json): the median now, the baseline's, the change and the baseline's
spread. It never fails on a timing: tolerances come later.

With --record <file>, it also writes the run as a new baseline: per step and metric, the median
and the spread of the runs, with the commit, the date and the timing harness (HARNESS); a
baseline of another harness is not compared with, the report says to record it again. The
baseline changes only through a pull request that shows the old and new numbers (this report,
run with --baseline on the old file).

Usage: python3 tools/ci/release_timings.py [--baseline config/tests/perf-baseline.json] [--record <file>] [--min-runs 5] [--commit <sha>]
           [--date <ISO date>] [--out <dir>] <results.json>...
Writes <dir>/release-timings.md when --out is given; appends the report to $GITHUB_STEP_SUMMARY
and prints it. Exit status 0 (whatever the numbers); 1 when no step was timed (no report, never
an empty one); 2 when --record refuses a partial run (a step with fewer than --min-runs runs, 5
by default, or a step of the baseline, of any harness, left out), writing no baseline; 64 on bad
usage or an unreadable report or baseline.
Test: python3 -m unittest tools/tests/test_release_timings.py
"""

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.monthly.strict_json import dumps_strict, load_strict  # noqa: E402
from tools.monthly.timings import clean_num, gather, round_tenths  # noqa: E402

# The version of the timing harness (tests/e2e/counts.ts, `measure`): a baseline recorded with
# another one measured something else and is not compared with. 1: the duration ended when the
# action's update landed; 2: at the frame presented after it. Raise it with any change to what a
# metric measures.
HARNESS = 2

_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$", re.ASCII)
_VALUE_FLAGS = frozenset({"--baseline", "--record", "--commit", "--date", "--out", "--min-runs"})


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def metrics_of(step: dict) -> dict:
    """Return a step's metrics by name ({ median, spread, runs }): duration, INP, extra metrics."""
    out: dict[str, dict] = {
        "durationMs": {"median": step["medianMs"], "spread": step["spreadMs"], "runs": step["runs"]},
    }
    if step.get("inpMedianMs") is not None:
        out["inpMs"] = {
            "median": step["inpMedianMs"],
            "spread": step.get("inpSpreadMs"),
            "runs": step["inpRuns"],
        }
    for name, value in (step.get("metrics") or {}).items():
        out[name] = {"median": value["median"], "spread": value["spread"], "runs": value["runs"]}
    return out


def baseline(gathered: dict, meta: dict) -> dict:
    """Build a baseline file's content from gathered steps."""
    steps = gathered["steps"]
    return {
        "commit": meta["commit"],
        "date": meta["date"],
        "harness": HARNESS,
        "note": "Medians of the release checks' timed steps (tools/ci/release_timings.py --record). Report only until tolerances are set.",
        "steps": {name: metrics_of(step) for name, step in steps.items()},
    }


def _fmt(ms) -> str:
    return "—" if ms is None else f"{clean_num(ms)} ms"


def _change(now, before) -> str:
    """Return the change from `before` to `now` in ms and percent; '—' when either is missing."""
    if now is None or before is None:
        return "—"
    delta = round_tenths(now - before)
    sign = "+" if delta > 0 else ""
    percent = "" if before == 0 else f" ({sign}{_js_round((delta / before) * 100)}%)"
    return f"{sign}{delta} ms{percent}"


def markdown(current: dict, base: dict | None = None, *, baseline_note: str = "") -> str:
    """Format each step's metrics against the baseline as Markdown."""
    out = [
        "## Release checks: timings (report only)",
        "",
        "Per step, the median of its runs in Chromium, against `config/tests/perf-baseline.json`. Duration: from the step's action until the frame presented after the update it waits for (Playwright's round trips included); INP: its longest interaction (Event Timing); TBT: long tasks' time over 50 ms; style, layout, script: Chromium's renderer counters over the step. No tolerance yet: nothing here fails the run.",
        "",
    ]
    if base:
        commit = str(base.get("commit") if base.get("commit") is not None else "?")[:12]
        date = base.get("date") if base.get("date") is not None else "undated"
        out.extend([f"Baseline: commit `{commit}`, {date}.", ""])
    else:
        suffix = f" ({baseline_note})" if baseline_note else ""
        out.extend([f"No baseline to compare with{suffix}.", ""])

    out.extend(
        [
            "| Step | Metric | Runs | Median | Baseline | Change | Baseline spread (p25–p75) |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    base_steps = (base.get("steps") or {}) if isinstance(base, dict) else {}
    for name, step in current["steps"].items():
        before = base_steps.get(name) or {}
        for metric, now in metrics_of(step).items():
            then = before.get(metric)
            then_median = then.get("median") if isinstance(then, dict) else None
            then_spread = then.get("spread") if isinstance(then, dict) else None
            label = re.sub(r"Ms$", "", metric)
            out.append(
                f"| {name} | {label} | {now['runs']} | {_fmt(now['median'])} | {_fmt(then_median)} | "
                f"{_change(now['median'], then_median)} | {_fmt(then_spread)} |"
            )

    gone = [name for name in base_steps if name not in current["steps"]]
    if gone:
        out.extend(["", f"In the baseline, not timed in this run: {', '.join(gone)}."])

    return "\n".join(out) + "\n"


def _parse_args(argv: list[str]) -> dict | None:
    options: dict = {"files": []}
    i = 0
    while i < len(argv):
        flag = argv[i]
        if flag in _VALUE_FLAGS:
            if i + 1 >= len(argv):
                return None
            i += 1
            options[flag[2:]] = argv[i]
        elif flag.startswith("--"):
            return None
        else:
            options["files"].append(flag)
        i += 1

    if "min-runs" in options and not _POSITIVE_INT_RE.fullmatch(options["min-runs"]):
        return None

    return options if options["files"] else None


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def main(argv: list[str]) -> int:
    options = _parse_args(argv)
    if options is None:
        print(
            "Usage: python3 tools/ci/release_timings.py [--baseline <file>] [--record <file>] [--min-runs <n>] "
            "[--commit <sha>] [--date <date>] [--out <dir>] <results.json>...",
            file=sys.stderr,
        )
        return 64

    base = None
    # The baseline's step names, whatever harness recorded it: a recording never leaves one out.
    base_steps: dict = {}
    baseline_note = ""
    try:
        reports = [load_strict(file_path) for file_path in options["files"]]
        current = gather(reports)
        baseline_file = options.get("baseline")
        if baseline_file and os.path.exists(baseline_file):
            base = load_strict(baseline_file)
            if not isinstance(base, dict):
                raise ValueError(f"{baseline_file} must contain a JSON object")
            base_steps = base.get("steps") or {}
            if base.get("harness") != HARNESS:
                harness_label = base.get("harness") if base.get("harness") is not None else "unknown"
                baseline_note = (
                    f"{baseline_file} was recorded with timing harness {harness_label}, "
                    f"this run uses {HARNESS}: record it again"
                )
                base = None
        elif baseline_file:
            baseline_note = f"{baseline_file} does not exist"
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"release-timings: unreadable report or baseline ({error})", file=sys.stderr)
        return 64

    if not current["steps"]:
        print(
            f"release-timings: no timing in {', '.join(options['files'])}: "
            "did the timed specs (tests/e2e/release.timings.spec.ts) run and pass?",
            file=sys.stderr,
        )
        return 1

    text = markdown(current, base, baseline_note=baseline_note)
    if options.get("out"):
        os.makedirs(options["out"], exist_ok=True)
        with open(os.path.join(options["out"], "release-timings.md"), "w", encoding="utf-8") as fh:
            fh.write(text)

    if options.get("record"):
        min_runs = int(options.get("min-runs", "5"))
        gaps = [
            *(
                f"{name}: {metrics_of(step)['durationMs']['runs']} runs of durationMs, {min_runs} needed"
                for name, step in current["steps"].items()
                if metrics_of(step)["durationMs"]["runs"] < min_runs
            ),
            *(
                f"{name}: in the baseline, not timed in this run"
                for name in base_steps
                if name not in current["steps"]
            ),
        ]
        if gaps:
            bullets = "\n".join(f"- {gap}" for gap in gaps)
            print(f"release-timings: no baseline recorded, the run is partial:\n{bullets}", file=sys.stderr)
            _append_summary(text)
            print(text)
            return 2

        record_path = Path(options["record"])
        record_path.parent.mkdir(parents=True, exist_ok=True)
        date = options.get("date") or datetime.now(timezone.utc).date().isoformat()
        recorded = baseline(current, {"commit": options.get("commit"), "date": date})
        with open(record_path, "w", encoding="utf-8") as fh:
            fh.write(dumps_strict(recorded) + "\n")

    _append_summary(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
