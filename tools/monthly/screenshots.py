#!/usr/bin/env python3
"""The monthly job's cross-browser screenshots (docs/TESTING.md, *Monthly job*), report-only.

Reads the Playwright JSON report of a Firefox or WebKit run with PW_SCREENSHOTS=all, which
compares every @screenshot test with the Chromium baselines, and says of each test whether it
matches, differs (with the ratio of different pixels Playwright gives, when it gives one) or
failed another way. A test counts as `differs` only when it ended with status `failed` and every
error in its last attempt is a screenshot comparison diff (including `forms.spec.ts`
`maxChannelDelta` parity assertions); any non-diff error (pageGuard, CSP, crash, timeout)
classifies the test as `error` instead of masking it behind a pixel diff. Unexecuted tests (no
recorded attempt) fail closed. The trends (trends.py) compare that with last month's. Tests are
keyed by project (without the engine's suffix), file and titles, not by line, so a line added
above a test keeps it the same test next month: `examples <file> › <title>`.

Usage: python3 tools/monthly/screenshots.py --browser <firefox|webkit> --shard <n>/<total> --out <dir> <results.json>
       python3 tools/monthly/screenshots.py --merge --browsers firefox,webkit --shards <n> --out <dir> <screenshots-*.json>...
The first writes <dir>/screenshots-<browser>-<n>.json; the second merges the shards into
<dir>/screenshots.json ({ <browser>: { <test>: { status, ratio } } }) and <dir>/screenshots.md
(also appended to $GITHUB_STEP_SUMMARY), only when every shard 1..<n> of every engine named is
there with no duplicates or duplicate test keys: a missing or corrupted shard makes no report,
never partial totals.
Exit status 0 (all tests match or differ by screenshot comparison only); 1 when the report has
top-level Playwright errors, holds no test, has unexecuted tests, or a shard/schema check fails;
2 when diagnostic output was written but one or more tests failed other than by a screenshot
comparison diff (CSP, console/page error, crash, timeout); 64 on bad usage or an unreadable input.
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

from tools.monthly.strict_json import dumps_strict, load_strict  # noqa: E402

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_COMPARISON_RE = re.compile(r"toHaveScreenshot|toMatchSnapshot|Screenshot comparison failed")
_PARITY_SPEC_RE = re.compile(r"(?:^|/)forms\.spec\.ts$")
_PARITY_DIFF_RE = re.compile(r"\bpair\b[\s\S]*\btoBeLessThanOrEqual\b")
_RATIO_RE = re.compile(r"ratio ([\d.]+) of all image pixels")
_ENGINE_SUFFIX_RE = re.compile(r"-(firefox|webkit)$")

VALID_STATUSES = frozenset({"matches", "differs", "error"})
SHARD_PATTERN = re.compile(r"^([1-9]\d*)/([1-9]\d*)$", re.ASCII)
_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$", re.ASCII)


def _strip_ansi(text: object) -> str:
    return _ANSI_RE.sub("", "" if text is None else str(text))


def _clean_num(value: int | float) -> int | float:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _tests_of(suites: list | None = None, titles: tuple[str, ...] = ()) -> Iterator[tuple[str, dict, str]]:
    """Yield every test of the report with its key and spec file, nested suites included."""
    for suite in suites or ():
        title = suite.get("title")
        path = (*titles, title) if title and title != suite.get("file") else titles
        for spec in suite.get("specs") or ():
            spec_file = spec.get("file") or ""
            for test in spec.get("tests") or ():
                project = _ENGINE_SUFFIX_RE.sub("", test.get("projectName") or "")
                full_title = " › ".join((*path, spec.get("title") or ""))
                yield f"{project} {spec_file} › {full_title}", test, spec_file
        yield from _tests_of(suite.get("suites"), path)


def screenshot_results(report: object, browser: str, shard: str | None = None) -> dict:
    """Classify each test in one Playwright JSON report shard."""
    if not isinstance(report, dict) or not isinstance(report.get("suites"), list):
        raise ValueError("Playwright JSON report is missing suites")
    errors = report.get("errors")
    if errors is not None and not isinstance(errors, list):
        raise ValueError("Playwright JSON report has invalid top-level errors")
    if errors:
        first_err = errors[0]
        if isinstance(first_err, dict):
            raw = first_err.get("message")
            if raw is None:
                raw = first_err.get("value")
            if raw is None:
                raw = str(first_err)
        else:
            raw = str(first_err)
        first = _strip_ansi(raw).split("\n")[0]
        plural = "" if len(errors) == 1 else "s"
        raise ValueError(f"Playwright reported {len(errors)} top-level error{plural}: {first}")

    tests: dict[str, dict] = {}
    unexecuted: list[str] = []
    for key, test, spec_file in _tests_of(report["suites"]):
        if key in tests:
            raise ValueError(f"duplicate test key in shard: {key}")
        results = test.get("results") or []
        if not results:
            unexecuted.append(key)
            continue
        last = results[-1]
        if last.get("status") == "passed":
            tests[key] = {"status": "matches", "ratio": None}
            continue
        messages = [
            _strip_ansi(err.get("message") if isinstance(err, dict) else None)
            for err in (last.get("errors") or ())
        ]
        is_parity_spec = bool(_PARITY_SPEC_RE.search(spec_file))

        def is_comparison(text: str) -> bool:
            return bool(_COMPARISON_RE.search(text)) or (is_parity_spec and bool(_PARITY_DIFF_RE.search(text)))

        if last.get("status") == "failed" and messages and all(is_comparison(msg) for msg in messages):
            ratios = [_clean_num(float(match.group(1))) for msg in messages if (match := _RATIO_RE.search(msg))]
            tests[key] = {"status": "differs", "ratio": max(ratios) if ratios else None}
        else:
            tests[key] = {"status": "error", "ratio": None}

    if unexecuted:
        plural = "" if len(unexecuted) == 1 else "s"
        raise ValueError(
            f"{len(unexecuted)} unexecuted test{plural} (no result recorded): {', '.join(unexecuted[:5])}"
        )

    return {"browser": browser, "shard": shard, "tests": tests}


def merge(shards: list, browsers: list[str], expected_shards: int) -> dict:
    """Merge per-shard screenshot results per engine with strict completeness checks."""
    if not isinstance(expected_shards, int) or isinstance(expected_shards, bool) or expected_shards < 1:
        raise ValueError(f"expectedShards must be a positive integer (got {expected_shards})")
    if not isinstance(browsers, list) or not browsers or any(not isinstance(b, str) or not b.strip() for b in browsers):
        raise ValueError("browsers must be a non-empty list of engine names")
    allowed_browsers = set(browsers)
    if len(allowed_browsers) != len(browsers):
        raise ValueError("duplicate browser in --browsers")

    seen_shards: dict[str, set[int]] = {browser: set() for browser in browsers}
    merged: dict[str, dict[str, dict]] = {browser: {} for browser in browsers}

    for index, entry in enumerate(shards):
        if not isinstance(entry, dict):
            raise ValueError(f"shard #{index + 1}: expected JSON object")
        browser = entry.get("browser")
        shard = entry.get("shard")
        tests = entry.get("tests")
        if not isinstance(browser, str) or browser not in allowed_browsers:
            raise ValueError(f'shard #{index + 1}: unexpected browser "{browser}"')
        match = SHARD_PATTERN.fullmatch(shard) if isinstance(shard, str) else None
        if not match:
            raise ValueError(f'{browser}: malformed shard declaration "{shard}"')
        n = int(match.group(1))
        total = int(match.group(2))
        if total != expected_shards:
            raise ValueError(f"{browser}: shard {shard} declares total {total}, expected {expected_shards}")
        if n < 1 or n > expected_shards:
            raise ValueError(f"{browser}: shard {shard} out of range 1..{expected_shards}")
        if not isinstance(tests, dict):
            raise ValueError(f"{browser}: shard {shard} has invalid tests map")
        seen = seen_shards[browser]
        if n in seen:
            raise ValueError(f"{browser}: duplicate shard {n}/{expected_shards}")
        seen.add(n)
        for key, value in tests.items():
            if key in merged[browser]:
                raise ValueError(f'{browser}: duplicate test key "{key}" across shards')
            if not isinstance(value, dict) or value.get("status") not in VALID_STATUSES:
                raise ValueError(f'{browser}: shard {shard} has invalid result for "{key}"')
            ratio = value.get("ratio")
            if ratio is not None and (
                not isinstance(ratio, (int, float))
                or isinstance(ratio, bool)
                or not math.isfinite(ratio)
                or ratio < 0
            ):
                raise ValueError(f'{browser}: shard {shard} has invalid result for "{key}"')
            merged[browser][key] = {"status": value["status"], "ratio": ratio}

    for browser in browsers:
        seen = seen_shards[browser]
        if not seen:
            raise ValueError(f"{browser}: no shard reported")
        for n in range(1, expected_shards + 1):
            if n not in seen:
                raise ValueError(f"{browser}: shard {n}/{expected_shards} missing")
        if not merged[browser]:
            raise ValueError(f"{browser}: no tests recorded")

    return {
        browser: {key: merged[browser][key] for key in sorted(merged[browser])}
        for browser in sorted(merged)
    }


def markdown(merged: dict) -> str:
    """Format the merged cross-browser screenshots report as Markdown."""
    out = [
        "## Screenshots in Firefox and WebKit (report only)",
        "",
        "Every @screenshot test, compared with the Chromium baselines. A difference is expected (another engine renders); what to watch is what changed since last month (*Trends*).",
        "",
        "| Engine | Match | Differ | Other failure |",
        "|---|---:|---:|---:|",
    ]
    for browser, tests in merged.items():
        matches = sum(1 for t in tests.values() if t["status"] == "matches")
        differs = sum(1 for t in tests.values() if t["status"] == "differs")
        errors = sum(1 for t in tests.values() if t["status"] == "error")
        out.append(f"| {browser} | {matches} | {differs} | {errors} |")
    for browser, tests in merged.items():
        errored = [key for key, t in tests.items() if t["status"] == "error"]
        if errored:
            out.extend(["", f"**{browser}, failed other than by a difference:**", *(f"- `{key}`" for key in errored)])

    return "\n".join(out) + "\n"


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def main(argv: list[str]) -> int:
    def opt_value(name: str) -> str | None:
        if name in argv:
            idx = argv.index(name)
            return argv[idx + 1] if idx + 1 < len(argv) else None
        return None

    out = opt_value("--out")
    browser = opt_value("--browser")
    shard = opt_value("--shard")
    shards_raw = opt_value("--shards")
    browsers_raw = opt_value("--browsers")
    browsers = browsers_raw.split(",") if browsers_raw is not None else None
    is_merge = "--merge" in argv
    value_flags = {"--out", "--browser", "--shard", "--shards", "--browsers"}
    files = [
        arg
        for i, arg in enumerate(argv)
        if not arg.startswith("--") and (i == 0 or argv[i - 1] not in value_flags)
    ]
    expected_shards = int(shards_raw) if is_merge and shards_raw and _POSITIVE_INT_RE.fullmatch(shards_raw) else None

    bad_usage = (
        not out
        or not files
        or (not browsers or expected_shards is None if is_merge else not browser or not SHARD_PATTERN.fullmatch(shard or ""))
    )
    if bad_usage:
        print(
            "Usage: screenshots.py --browser <name> --shard <n>/<total> --out <dir> <results.json> | "
            "--merge --browsers <a,b> --shards <n> --out <dir> <screenshots-*.json>...",
            file=sys.stderr,
        )
        return 64

    try:
        inputs = [load_strict(file_path) for file_path in files]
    except (OSError, ValueError) as error:
        print(f"screenshots: unreadable input ({error})", file=sys.stderr)
        return 64

    os.makedirs(out, exist_ok=True)
    if not is_merge:
        try:
            result = screenshot_results(inputs[0], browser, shard)
        except ValueError as error:
            print(f"screenshots: incomplete shard ({error})", file=sys.stderr)
            return 1
        if not result["tests"]:
            print(f"screenshots: no test in {files[0]}: nothing was compared", file=sys.stderr)
            return 1
        shard_num = shard.split("/", 1)[0]
        with open(os.path.join(out, f"screenshots-{browser}-{shard_num}.json"), "w", encoding="utf-8") as fh:
            fh.write(dumps_strict(result) + "\n")
        errored = [key for key, t in result["tests"].items() if t["status"] == "error"]
        if errored:
            plural = "" if len(errored) == 1 else "s"
            print(
                f"screenshots: {browser} shard {shard} had {len(errored)} non-comparison failure{plural}: "
                f"{', '.join(errored[:5])}",
                file=sys.stderr,
            )
            return 2
        return 0

    try:
        merged = merge(inputs, browsers, expected_shards)
    except ValueError as error:
        print(f"screenshots: no report: {error}", file=sys.stderr)
        return 1

    with open(os.path.join(out, "screenshots.json"), "w", encoding="utf-8") as fh:
        fh.write(dumps_strict(merged) + "\n")
    text = markdown(merged)
    with open(os.path.join(out, "screenshots.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    _append_summary(text)
    print(text)

    errored = [
        f"{engine} {key}"
        for engine, tests in merged.items()
        for key, t in tests.items()
        if t["status"] == "error"
    ]
    if errored:
        plural = "" if len(errored) == 1 else "s"
        print(
            f"screenshots: {len(errored)} non-comparison failure{plural} across merged shards: {', '.join(errored[:5])}",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
