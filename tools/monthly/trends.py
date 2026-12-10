#!/usr/bin/env python3
"""The monthly job's trends (docs/TESTING.md, *Monthly job*).

Gathers this run's numbers from the reports into one monthly.json, kept as the run's
`monthly-trends` artifact, and compares them with the previous successful run's monthly.json,
which the workflow downloads when there is one. A report that is missing (its job failed) is
shown as such, never as 0; so is one last month's monthly.json did not have yet.

Usage: python3 tools/monthly/trends.py --out <dir> [--php php-coverage.json] [--infection infection-summary.json]
           [--js js-coverage.json] [--timings timings.json] [--screenshots screenshots.json]
           [--previous monthly.json] [--previous-note <why there is none>]
           [--ref <ref>] [--commit <sha>] [--run <url>]
Writes <dir>/monthly.json and <dir>/trends.md (also appended to $GITHUB_STEP_SUMMARY). Exit
status 0, or 64 on bad usage or an unreadable input.
"""

from datetime import datetime, timezone
import math
import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.monthly.strict_json import dumps_strict, load_strict  # noqa: E402


def _clean_num(value: int | float) -> int | float:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _round_tenths(value: float) -> int | float:
    scaled = math.floor(value * 10 + 0.5)
    if scaled % 10 == 0:
        return scaled // 10
    return scaled / 10


def _read_json(file_path: str | None) -> dict | None:
    if not file_path or not os.path.exists(file_path):
        return None
    data = load_strict(file_path)
    if not isinstance(data, dict):
        raise ValueError(f"{file_path} must contain a JSON object")
    return data


def collect(reports: dict, meta: dict) -> dict:
    """Gather the numbers kept from each monthly report into one monthly.json structure."""
    php = reports.get("php")
    infection = reports.get("infection")
    js = reports.get("js")
    timings = reports.get("timings")
    screenshots = reports.get("screenshots")

    return {
        "version": 1,
        **meta,
        "php": (
            {
                "lines": php["totals"]["lines"],
                "methods": php["totals"]["methods"],
                "files": {file: value["lines"]["pct"] for file, value in php["files"].items()},
                "neverRun": {file: value["neverRun"] for file, value in php["files"].items() if value["neverRun"]},
            }
            if php
            else None
        ),
        "infection": ({**infection["stats"], "byFile": infection["byFile"]} if infection else None),
        "js": (
            {
                "lines": js["totals"]["lines"],
                "methods": js["totals"]["methods"],
                "controllers": {file: value["lines"]["pct"] for file, value in js["controllers"].items()},
                "neverRun": {file: value["neverRun"] for file, value in js["controllers"].items() if value["neverRun"]},
            }
            if js
            else None
        ),
        "timings": timings["steps"] if timings else None,
        "screenshots": screenshots if screenshots is not None else None,
    }


def _screenshot_count(browser: str, status: str):
    def pick(monthly: dict):
        shots = monthly.get("screenshots")
        tests = shots.get(browser) if isinstance(shots, dict) else None
        if tests is None:
            return None
        return sum(1 for t in tests.values() if t.get("status") == status)

    return pick


def _screenshot_total(browser: str):
    return lambda monthly: f"/{len(monthly['screenshots'][browser])}"


_METRICS = (
    ("PHP lines", lambda m: m["php"]["lines"]["pct"] if m.get("php") else None, "%"),
    ("PHP methods run", lambda m: m["php"]["methods"]["run"] if m.get("php") else None, lambda m: f"/{m['php']['methods']['total']}"),
    ("Infection MSI", lambda m: m["infection"]["msi"] if m.get("infection") else None, "%"),
    ("Infection covered code MSI", lambda m: m["infection"]["coveredMsi"] if m.get("infection") else None, "%"),
    (
        "Surviving mutants (escaped + not covered)",
        lambda m: (m["infection"]["escaped"] + m["infection"]["notCovered"]) if m.get("infection") else None,
        lambda m: f" of {m['infection']['total']}",
    ),
    ("JS controller lines", lambda m: m["js"]["lines"]["pct"] if m.get("js") else None, "%"),
    ("JS controller methods run", lambda m: m["js"]["methods"]["run"] if m.get("js") else None, lambda m: f"/{m['js']['methods']['total']}"),
    ("Firefox screenshots differing from the Chromium baselines", _screenshot_count("firefox", "differs"), _screenshot_total("firefox")),
    ("Firefox screenshot errors (failed other than by a difference)", _screenshot_count("firefox", "error"), _screenshot_total("firefox")),
    ("WebKit screenshots differing from the Chromium baselines", _screenshot_count("webkit", "differs"), _screenshot_total("webkit")),
    ("WebKit screenshot errors (failed other than by a difference)", _screenshot_count("webkit", "error"), _screenshot_total("webkit")),
)


def screenshot_changes(now: dict | None = None, before: dict | None = None) -> dict:
    """Classify screenshot tests by change since last run, per engine."""
    now = now or {}
    before = before or {}
    newly: list[str] = []
    fixed: list[str] = []
    changed: list[str] = []
    newly_errored: list[str] = []
    recovered: list[str] = []

    def fmt_ratio(r) -> str:
        return "?" if r is None else str(_clean_num(r))

    for browser, tests in now.items():
        before_browser = before.get(browser) if isinstance(before.get(browser), dict) else {}
        for key, current in tests.items():
            was = before_browser.get(key)
            status = current["status"]
            ratio = current.get("ratio")
            if not was:
                if status == "error":
                    newly_errored.append(f"{browser} `{key}` (new → error)")
                continue
            was_status = was["status"]
            was_ratio = was.get("ratio")
            if status == "error" and was_status != "error":
                newly_errored.append(f"{browser} `{key}` ({was_status} → error)")
            elif status != "error" and was_status == "error":
                detail = f", ratio {_clean_num(ratio)}" if status == "differs" and ratio is not None else ""
                recovered.append(f"{browser} `{key}` (error → {status}{detail})")
            elif status == "differs" and was_status == "matches":
                ratio_text = "" if ratio is None else f" (ratio {_clean_num(ratio)})"
                newly.append(f"{browser} `{key}`{ratio_text}")
            elif status == "matches" and was_status == "differs":
                fixed.append(f"{browser} `{key}`")
            elif status == "differs" and was_status == "differs" and ratio != was_ratio:
                changed.append(f"{browser} `{key}` {fmt_ratio(was_ratio)} → {fmt_ratio(ratio)}")

    return {
        "newly": newly,
        "fixed": fixed,
        "changed": changed,
        "newlyErrored": newly_errored,
        "recovered": recovered,
    }


def _change(now, before) -> str:
    if now is None or before is None:
        return ""
    delta = _round_tenths(now - before)
    if delta == 0:
        return "="
    return f"+{delta}" if delta > 0 else f"{delta}"


def _format_metric(value, suffix, monthly: dict) -> str:
    if value is None:
        return "not reported"
    tail = suffix(monthly) if callable(suffix) else suffix
    return f"{_clean_num(value)}{tail}"


def _timings_table(now: dict | None, before: dict | None) -> list[str]:
    if not now:
        return ["", "**Timings:** not reported."]

    def ms(value) -> str:
        return "—" if value is None else f"{_clean_num(value)} ms"

    out = [
        "",
        "**Timings** (median of the runs, report only):",
        "",
        "| Step | Median | Previous | Change | INP median | Previous INP |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for step, t in now.items():
        was = before.get(step) if isinstance(before, dict) else None
        was_median = was.get("medianMs") if isinstance(was, dict) else None
        was_inp = was.get("inpMedianMs") if isinstance(was, dict) else None
        out.append(
            f"| {step} | {ms(t.get('medianMs'))} | {ms(was_median)} | {_change(t.get('medianMs'), was_median)} | "
            f"{ms(t.get('inpMedianMs'))} | {ms(was_inp)} |"
        )
    return out


def _moved(now: dict | None = None, before: dict | None = None) -> list[str]:
    now = now or {}
    before = before or {}
    keys = sorted(set(before) | set(now))
    items: list[str] = []
    for key in keys:
        cur = now.get(key)
        prev = before.get(key)
        if cur != prev:
            prev_text = "new" if prev is None else str(_clean_num(prev))
            cur_text = "gone" if cur is None else str(_clean_num(cur))
            items.append(f"`{key}` {prev_text} → {cur_text}")
    return items


def _newly_never_run(now: dict | None = None, before: dict | None = None) -> list[str]:
    now = now or {}
    before = before or {}
    items: list[str] = []
    for file_path, names in now.items():
        prev_names = before.get(file_path) or []
        for name in names:
            if name not in prev_names:
                items.append(f"`{file_path}` `{name}`")
    return items


def markdown(current: dict, previous: dict | None = None, note: str | None = None) -> str:
    """Format the monthly trends summary as Markdown."""

    def short(monthly: dict) -> str:
        date = monthly.get("date")
        commit = monthly.get("commit")
        date_str = date[:10] if isinstance(date, str) and date else "?"
        commit_str = commit[:7] if isinstance(commit, str) and commit else "?"
        return f"{date_str}, `{commit_str}`"

    out = ["## Trends", "", f"This run: {short(current)} on `{current.get('ref')}`."]
    if previous:
        run_link = f" ([run]({previous['run']}))" if previous.get("run") else ""
        out.append(f"Previous successful monthly run: {short(previous)}{run_link}.")
    else:
        reason = f": {note}" if note else ""
        out.append(f"**No previous run** to compare with{reason}.")

    out.extend(["", "| Metric | This run | Previous | Change |", "|---|---:|---:|---:|"])
    for label, pick, suffix in _METRICS:
        now = pick(current)
        before = pick(previous) if previous else None
        prev_cell = _format_metric(before, suffix, previous) if previous else "—"
        out.append(f"| {label} | {_format_metric(now, suffix, current)} | {prev_cell} | {_change(now, before)} |")

    if previous:
        shots = screenshot_changes(current.get("screenshots") or {}, previous.get("screenshots") or {})
        sections = [
            (
                "PHP files whose line coverage changed (%)",
                _moved(
                    current["php"]["files"] if current.get("php") else None,
                    previous["php"]["files"] if previous.get("php") else None,
                ),
            ),
            (
                "Files whose surviving mutants changed (count)",
                _moved(
                    current["infection"]["byFile"] if current.get("infection") else None,
                    previous["infection"]["byFile"] if previous.get("infection") else None,
                ),
            ),
            (
                "Controllers whose line coverage changed (%)",
                _moved(
                    current["js"]["controllers"] if current.get("js") else None,
                    previous["js"]["controllers"] if previous.get("js") else None,
                ),
            ),
            (
                "Controller methods never run that ran, or were not there, last time",
                _newly_never_run(current["js"]["neverRun"], previous["js"]["neverRun"])
                if current.get("js") and previous.get("js")
                else [],
            ),
            (
                "PHP methods no test runs that were run, or not there, last time",
                _newly_never_run(current["php"]["neverRun"], previous["php"]["neverRun"])
                if current.get("php") and previous.get("php")
                else [],
            ),
            ("Screenshots that error now (failed other than by a difference)", shots["newlyErrored"]),
            ("Screenshots that stopped erroring", shots["recovered"]),
            ("Screenshots that differ now and matched last time", shots["newly"]),
            ("Screenshots that match now and differed last time", shots["fixed"]),
            ("Screenshots whose difference changed", shots["changed"]),
        ]
        for title, items in sections:
            out.extend(["", f"**{title}:** {'' if items else 'none.'}"])
            out.extend(f"- {item}" for item in items)

    out.extend(_timings_table(current.get("timings"), previous.get("timings") if previous else None))
    return "\n".join(out) + "\n"


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def main(argv: list[str]) -> int:
    args: dict[str, str] = {}
    for i in range(0, len(argv), 2):
        if not argv[i].startswith("--") or i + 1 >= len(argv):
            print(f"trends: bad argument {argv[i]}", file=sys.stderr)
            return 64
        args[argv[i][2:]] = argv[i + 1]

    if not args.get("out"):
        print(
            "Usage: python3 tools/monthly/trends.py --out <dir> [--php …] [--infection …] [--js …] [--previous …]",
            file=sys.stderr,
        )
        return 64

    try:
        iso_now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        current = collect(
            {
                "php": _read_json(args.get("php")),
                "infection": _read_json(args.get("infection")),
                "js": _read_json(args.get("js")),
                "timings": _read_json(args.get("timings")),
                "screenshots": _read_json(args.get("screenshots")),
            },
            {
                "ref": args.get("ref"),
                "commit": args.get("commit"),
                "run": args.get("run"),
                "date": iso_now,
            },
        )
        previous = _read_json(args.get("previous"))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"trends: unreadable input ({error})", file=sys.stderr)
        return 64

    previous_note = args.get("previous-note")
    if previous is not None and previous.get("version") != 1:
        previous_note = f"the previous run's monthly.json has version {previous.get('version')}, not 1"
        previous = None

    try:
        monthly_json = dumps_strict(current) + "\n"
    except ValueError as error:
        print(f"trends: invalid output ({error})", file=sys.stderr)
        return 64
    os.makedirs(args["out"], exist_ok=True)
    with open(os.path.join(args["out"], "monthly.json"), "w", encoding="utf-8") as fh:
        fh.write(monthly_json)
    text = markdown(current, previous, previous_note)
    with open(os.path.join(args["out"], "trends.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    _append_summary(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
