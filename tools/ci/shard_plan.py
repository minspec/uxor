#!/usr/bin/env python3
"""CI's browser shards split by recorded test time instead of test count.

Playwright's --shard=N/M gives each shard the same number of tests, so the shard holding the slow
ones (the axe scans, the value matrix) sets CI's critical path. This plans each browser's split from
config/ci/shard-timings.json: every test Playwright lists for the job's projects, with its recorded time
(an untimed one at its file's mean), assigned longest first to the least loaded shard (greedy LPT,
ties to the lowest shard, the same plan from the same inputs in every shard job), and gives the
shard its own list with Playwright's --test-list. Three commands:

  plan     in each browser shard, before the tests: reads the job's test list (`npx playwright test
           --list --reporter=json` with the job's projects and filters) and the timings, writes
           shard-<n>.txt for every shard and plan.json to --out, and `args` (`--test-list <file>`,
           or `--shard=N/M`), `mode` and `list` to $GITHUB_OUTPUT, with a short section on the job's
           summary.
  verify   after plan: reads what Playwright lists with `--test-list shard-<n>.txt` and checks it is
           exactly the shard's planned tests (none dropped, none of another shard's), exit 1 otherwise.
  timings  refreshes the timings: every shard's durations.json (tools/ci/playwright_summary.py), one
           directory per shard artifact (playwright-results-<browser>-<shard>), merged over --previous.

Usage: python3 tools/ci/shard_plan.py plan --list <list.json> --shard <n> --shards <m> --out <dir> [--timings <file>] [--force-list]
       python3 tools/ci/shard_plan.py verify --plan <plan.json> --shard <n> --list <listed.json>
       python3 tools/ci/shard_plan.py timings --shards <dir> --out <file> [--previous <file>]
Exit status: 0 done (a fallback to --shard included), 1 a plan or list that would not run every test once, 64 bad usage.
Test: python3 -m unittest tools/tests/test_shard_plan.py
"""

from collections.abc import Iterable, Mapping
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA = 1
# Below this share of the listed tests timed, the estimates outweigh the timings: split by count instead.
MIN_COVERAGE = 0.5
# Below this, the plan still balances but the summary asks for a refresh.
REFRESH_BELOW = 0.9
DEFAULT_MS = 1000
_SERIAL_RE = re.compile(r"""\bdescribe\.serial\b|\bmode:\s*['"](?:serial|default)['"]""")
_GENERATED_RE = re.compile(r"^tests/e2e/examples/recipes/([a-z0-9-]+)\.(.+\.spec\.ts)$")
_LINE_COL_SUFFIX_RE = re.compile(r"(:\d+)?(:\d+)?$")
_KEY_PROJECT_RE = re.compile(r"^\[([^\]]*)\]")
_SHARD_LABEL_RE = re.compile(r"^(\S+) (\d+)/(\d+)$")
_ARTIFACT_DIR_RE = re.compile(r"^playwright-results-(.+)-(\d+)$")
_INT_RE = re.compile(r"^-?\d+$", re.ASCII)


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _seconds(ms: int | float) -> str:
    tenths = _js_round((ms / 1000.0) * 10)
    return f"{tenths / 10:.1f} s"


def _committed(file_path: str | None) -> str | None:
    match = _GENERATED_RE.match(file_path or "")
    return f"{match.group(1)}/tests/{match.group(2)}" if match else file_path


def test_key(project: str, file_path: str | None, title: str) -> str:
    return f"[{project}] › {_committed(file_path)} › {title}"


def listed_tests(report: Any) -> list[dict[str, Any]]:
    """Every test of a Playwright JSON report (`--list --reporter=json`)."""
    if not isinstance(report, Mapping) or not isinstance(report.get("suites"), list):
        raise ValueError("not a Playwright JSON report (no suites)")
    tests: list[dict[str, Any]] = []

    def walk(suite: Mapping[str, Any], titles: list[str], loads: str | None) -> None:
        for spec in suite.get("specs") or []:
            for test in spec.get("tests") or []:
                project = test.get("projectName")
                if project is None:
                    project = test.get("projectId")
                if project is None:
                    project = ""
                title_path = [*titles, spec["title"]]
                joined_title = " › ".join(title_path)
                entry: dict[str, Any] = {
                    "project": project,
                    "file": spec["file"],
                    "loads": loads,
                    "titlePath": title_path,
                    "line": f"[{project}] › {spec['file']} › {joined_title}",
                    "key": test_key(project, spec["file"], joined_title),
                }
                if loads != spec["file"]:
                    entry["loader"] = f"[{project}] › {loads} › {joined_title}"
                tests.append(entry)
        for child in suite.get("suites") or []:
            # an anonymous describe is no part of a title (Playwright's titlePath() leaves it out)
            child_title = child.get("title")
            walk(child, [*titles, child_title] if child_title else titles, loads)

    # a top-level suite is the file itself, the spec Playwright loads: its title is not part of a test's name
    for file_suite in report["suites"]:
        loads = file_suite.get("file") if file_suite.get("file") is not None else file_suite.get("title")
        walk(file_suite, [], loads)
    return tests


def _nameable(title_path: list[str]) -> bool:
    """Whether Playwright's --test-list can name this test by its title path (it splits on '›' and trims each part)."""
    return all(title != "" and "›" not in title and title == title.strip() for title in title_path)


def _splittable(group: list[dict[str, Any]]) -> bool:
    """A file's tests can each be named on their own: nameable titles, unique, none a prefix of another's."""
    if not all(_nameable(test["titlePath"]) for test in group):
        return False
    paths = ["\x00".join(test["titlePath"]) for test in group]
    if len(set(paths)) != len(paths):
        return False
    sorted_paths = sorted(paths)
    for i in range(1, len(sorted_paths)):
        if sorted_paths[i].startswith(f"{sorted_paths[i - 1]}\x00"):
            return False
    return True


def plan_shards(
    *,
    tests: list[dict[str, Any]],
    timings: Mapping[str, Any] | None,
    shards: int,
    serial_files: set[str] | Iterable[str] = (),
    min_coverage: float = MIN_COVERAGE,
    force_list: bool = False,
) -> dict[str, Any]:
    """Plan the shards for one job's test list."""
    serial_set = set(serial_files)
    base: dict[str, Any] = {"tests": len(tests), "shards": shards}
    if not force_list and shards < 2:
        return {**base, "mode": "count", "reason": "one shard: nothing to balance", "timed": 0, "coverage": None}

    timings_usable = True
    fallback_reason = ""
    timings_tests: Mapping[str, Any] = {}
    if not timings:
        timings_usable = False
        fallback_reason = "no timings"
    else:
        raw_tests = timings.get("tests") if isinstance(timings, Mapping) else None
        if timings.get("schema") != SCHEMA or not isinstance(raw_tests, Mapping):
            timings_usable = False
            fallback_reason = f"timings of an unknown schema ({timings.get('schema')}, expected {SCHEMA})"
        else:
            timings_tests = raw_tests

    if not timings_usable and not force_list:
        return {**base, "mode": "count", "reason": fallback_reason, "timed": 0, "coverage": None}

    def recorded(test: Mapping[str, Any]) -> int | float | None:
        if not timings_usable:
            return None
        ms = timings_tests.get(test["key"])
        if isinstance(ms, (int, float)) and not isinstance(ms, bool) and math.isfinite(ms) and ms >= 0:
            return ms
        return None

    timed = sum(1 for test in tests if recorded(test) is not None)
    coverage = (timed / len(tests) if tests else 0.0) if timings_usable else None
    share = (
        f"{timed} of {len(tests)} listed tests timed ({math.floor(coverage * 100)}%)"
        if coverage is not None
        else fallback_reason
    )
    use_timings_mode = timings_usable and coverage is not None and coverage >= min_coverage
    if not use_timings_mode and not force_list:
        return {
            **base,
            "mode": "count",
            "reason": f"{share}, below {_js_round(min_coverage * 100)}%: the timings are stale",
            "timed": timed,
            "coverage": coverage,
        }

    # an untimed test: its file's mean in its project, else its project's, else the run's
    means: dict[str, list[float]] = {}

    def add_mean(key: str, ms: int | float) -> None:
        entry = means.get(key)
        if entry is None:
            means[key] = [float(ms), 1]
        else:
            entry[0] += ms
            entry[1] += 1

    for test in tests:
        ms = recorded(test)
        if ms is None:
            continue
        add_mean(f"{test['project']}\x00{test['file']}", ms)
        add_mean(test["project"], ms)
        add_mean("", ms)

    def mean_of(key: str) -> int | None:
        entry = means.get(key)
        return _js_round(entry[0] / entry[1]) if entry is not None else None

    estimates: dict[str, int | float] = {}
    for test in tests:
        est = recorded(test)
        if est is None:
            est = mean_of(f"{test['project']}\x00{test['file']}")
        if est is None:
            est = mean_of(test["project"])
        if est is None:
            est = mean_of("")
        if est is None:
            est = DEFAULT_MS
        estimates[test["key"]] = est

    # the units: a test, or a whole file (per project) that cannot be split by test
    by_file: dict[str, list[dict[str, Any]]] = {}
    for test in tests:
        file_id = f"{test['project']}\x00{test['file']}"
        by_file.setdefault(file_id, []).append(test)

    units: list[dict[str, Any]] = []
    for group in by_file.values():
        project = group[0]["project"]
        file_path = group[0]["file"]

        def loaders(unit_tests: list[dict[str, Any]]) -> list[str]:
            return list(dict.fromkeys(t["loader"] for t in unit_tests if t.get("loader")))

        if file_path in serial_set or not _splittable(group):
            unit_id = f"[{project}] › {file_path}"
            units.append(
                {
                    "id": unit_id,
                    "lines": [unit_id, *loaders(group)],
                    "tests": group,
                    "ms": sum(estimates[t["key"]] for t in group),
                }
            )
        else:
            for test in group:
                units.append(
                    {
                        "id": test["line"],
                        "lines": [test["line"], *loaders([test])],
                        "tests": [test],
                        "ms": estimates[test["key"]],
                    }
                )

    units.sort(key=lambda unit: (-unit["ms"], unit["id"]))
    out: list[dict[str, Any]] = [{"shard": i + 1, "predictedMs": 0, "lines": [], "ids": []} for i in range(shards)]
    for unit in units:
        target = min(out, key=lambda shard_entry: shard_entry["predictedMs"])
        target["predictedMs"] += unit["ms"]
        target["lines"].extend(unit["lines"])
        target["ids"].extend(t["key"] for t in unit["tests"])

    for shard_entry in out:
        shard_entry["lines"].sort()
        shard_entry["ids"].sort()
        shard_entry["tests"] = len(shard_entry["ids"])

    mode = "timings" if use_timings_mode else "list"
    reason = share if use_timings_mode else (
        f"{share}, below {_js_round(min_coverage * 100)}%: using explicit test list"
        if timings_usable and coverage is not None
        else f"{fallback_reason}: using explicit test list"
    )
    return {
        **base,
        "mode": mode,
        "reason": reason,
        "timed": timed,
        "coverage": coverage,
        "shards": out,
        "estimates": estimates,
    }


def check_partition(all_ids: list[str], shard_ids: list[list[str]]) -> dict[str, Any]:
    """Every listed test in exactly one shard: the dropped, duplicated and unlisted ones otherwise."""
    listed = set(all_ids)
    seen: dict[str, int] = {}
    for ids in shard_ids:
        for test_id in ids:
            seen[test_id] = seen.get(test_id, 0) + 1
    missing = [test_id for test_id in all_ids if test_id not in seen]
    duplicated = [test_id for test_id, count in seen.items() if count > 1]
    unknown = [test_id for test_id in seen if test_id not in listed]
    return {"ok": not missing and not duplicated and not unknown, "missing": missing, "duplicated": duplicated, "unknown": unknown}


def test_list_matches(lines: list[str], test: Mapping[str, Any]) -> bool:
    """Whether a --test-list's lines select this test, read as Playwright 1.65 reads them (loadTestList)."""
    parsed: list[dict[str, Any]] = []
    for line in lines:
        sep = "›" if "›" in line else ">"
        tokens = [token.strip() for token in line.split(sep)]
        project: str | None = None
        if tokens and tokens[0].startswith("["):
            project = tokens.pop(0)[1:-1]
        file_token = _LINE_COL_SUFFIX_RE.sub("", tokens.pop(0)) if tokens else ""
        parsed.append({"project": project, "file": file_token, "titles": tokens})
    loads = test.get("loads") if test.get("loads") is not None else test["file"]
    loaded = any(entry["file"] == loads for entry in parsed)
    title_path = test["titlePath"]
    return loaded and any(
        (entry["project"] is None or entry["project"] == test["project"])
        and entry["file"] == test["file"]
        and len(entry["titles"]) <= len(title_path)
        and all(title == title_path[i] for i, title in enumerate(entry["titles"]))
        for entry in parsed
    )


def merge_timings(
    shards: list[Mapping[str, Any]],
    previous: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge timings from every shard's durations.json over the previous timings."""
    tests: dict[str, int] = dict(previous["tests"]) if previous and previous.get("schema") == SCHEMA else {}
    for browser in sorted({s["browser"] for s in shards}):
        mine = [s for s in shards if s["browser"] == browser]
        total = max((s.get("shards") or 0) for s in mine)
        reported = {s["shard"] for s in mine if s.get("status") == "valid"}
        whole = total > 0 and all(n in reported for n in range(1, total + 1))
        ran = [t for s in mine if s.get("status") == "valid" for t in (s.get("tests") or [])]
        if whole:
            # every shard reported: a test it no longer lists is gone, but a failed test keeps its old time
            projects = {t["project"] for t in ran}
            failed = {test_key(t["project"], t["file"], t["title"]) for t in ran if t.get("outcome") == "failed"}
            for key in list(tests.keys()):
                match = _KEY_PROJECT_RE.match(key)
                project = match.group(1) if match else None
                if project in projects and key not in failed:
                    del tests[key]
        for test in ran:
            if test.get("outcome") == "failed":
                continue
            attempts = test.get("attemptMs") or []
            last = next(
                (
                    ms
                    for ms in reversed(attempts)
                    if isinstance(ms, (int, float)) and not isinstance(ms, bool) and math.isfinite(ms) and ms >= 0
                ),
                None,
            )
            if last is None:
                continue
            tests[test_key(test["project"], test["file"], test["title"])] = _js_round(last / 100.0) * 100
    sorted_tests = {key: tests[key] for key in sorted(tests.keys())}
    return {"schema": SCHEMA, "tests": sorted_tests}


def _reject_non_finite(token: str) -> None:
    raise ValueError(f"non-finite JSON constant: {token}")


def _read_json(file_path: str | Path) -> Any:
    try:
        with open(file_path, "r", encoding="utf-8") as fh:
            return json.load(fh, parse_constant=_reject_non_finite)
    except (OSError, ValueError):
        return None


def _read_shard_results(directory: str | Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in os.scandir(directory):
        if not entry.is_dir(follow_symlinks=False):
            continue
        durations = _read_json(Path(directory) / entry.name / "durations.json")
        if not isinstance(durations, dict):
            continue
        # the shard as durations.json names it ("chromium 2/4"), else as the artifact does (playwright-results-chromium-2)
        shard_text = durations.get("shard") if isinstance(durations.get("shard"), str) else ""
        match = _SHARD_LABEL_RE.match(shard_text) or _ARTIFACT_DIR_RE.match(entry.name)
        if not match:
            continue
        browser = match.group(1)
        shard_num = int(match.group(2))
        shards_total = int(match.group(3)) if match.lastindex and match.lastindex >= 3 else None
        out.append(
            {
                "browser": browser,
                "shard": shard_num,
                "shards": shards_total,
                "status": durations.get("status"),
                "label": f"{browser} {shard_num}/{shards_total if shards_total is not None else '?'}",
                "sha": durations.get("sha"),
                "runUrl": durations.get("runUrl"),
                "tests": durations.get("tests") or [],
            }
        )
    out.sort(key=lambda item: item["label"])
    return out


_BOOL_FLAGS = frozenset({"--force-list"})


def _options(items: list[str]) -> dict[str, str] | None:
    out: dict[str, str] = {}
    i = 0
    while i < len(items):
        key = items[i]
        if not key.startswith("--"):
            return None
        if key in _BOOL_FLAGS:
            out[key[2:]] = "true"
            i += 1
            continue
        if i + 1 >= len(items):
            return None
        out[key[2:]] = items[i + 1]
        i += 2
    return out


def _output(values: Mapping[str, str]) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write("".join(f"{key}={value}\n" for key, value in values.items()))


def _render(record: Mapping[str, Any], shard: int) -> str:
    if record["mode"] == "timings":
        mode_text = "by recorded test time"
    elif record["mode"] == "list":
        mode_text = "as an explicit test list (--test-list)"
    else:
        mode_text = "by test count (--shard)"
    lines = [f"## Shard {shard}/{record['shardCount']}: split {mode_text}", ""]
    if record["mode"] in ("timings", "list"):
        source_note = f", from {record['timingsFile']}" if record["mode"] == "timings" else ""
        lines.extend(
            [
                f"{record['reason']}{source_note}. Each shard's recorded test time (summed over its tests; two workers share it):",
                "",
                "| Shard | Tests | Recorded test time |",
                "|---|---:|---:|",
            ]
        )
        for s in record["shards"]:
            label = f"**{s['shard']}/{record['shardCount']}**" if s["shard"] == shard else f"{s['shard']}/{record['shardCount']}"
            lines.append(f"| {label} | {s['tests']} | {_seconds(s['predictedMs'])} |")
    else:
        lines.append(f"{record['tests']} listed tests; {record['reason']}.")
    lines.append("")
    return "\n".join(lines) + "\n"


def _cmd_plan(*, list_path: str, timings_file: str | None, shard: int, shards: int, out: str, force_list: bool = False) -> int:
    try:
        with open(list_path, "r", encoding="utf-8") as fh:
            report = json.load(fh, parse_constant=_reject_non_finite)
        tests = listed_tests(report)
        # a file that failed to load lists none of its tests: a plan without them would drop them
        errors = report.get("errors") or []
        if errors:
            first = errors[0]
            first_msg = first.get("message") if isinstance(first, Mapping) and first.get("message") is not None else first
            plural = "s" if len(errors) > 1 else ""
            raise ValueError(f"Playwright reported {len(errors)} error{plural} while listing: {str(first_msg).split(chr(10))[0]}")
        if not tests:
            raise ValueError("it lists no test")
    except Exception as error:  # noqa: BLE001
        print(f"shard plan: the test list {list_path} cannot be read: {error}", file=sys.stderr)
        return 1

    timings_data = None
    unread = None
    if timings_file:
        timings_data = _read_json(timings_file)
        unread = None if timings_data else f"{timings_file} is missing or unreadable"

    serial_files: set[str] = set()
    for file_path in dict.fromkeys(t["file"] for t in tests):
        try:
            with open(file_path, "r", encoding="utf-8") as fh:
                if _SERIAL_RE.search(fh.read()):
                    serial_files.add(file_path)
        except OSError:
            pass  # not readable here: Playwright loaded it, and the verify step reads the lists as Playwright does

    result = plan_shards(tests=tests, timings=timings_data, shards=shards, serial_files=serial_files, force_list=force_list)
    if result["mode"] == "count" and result["reason"] == "no timings" and unread:
        result["reason"] = f"no timings ({unread})"
    elif result["mode"] == "list" and result["reason"].startswith("no timings") and unread:
        result["reason"] = f"no timings ({unread}): using explicit test list"

    out_dir = Path(out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    own = out_dir / f"shard-{shard}.txt"
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "mode": result["mode"],
        "reason": result["reason"],
        "tests": result["tests"],
        "timed": result["timed"],
        "coverage": None if result["coverage"] is None else _js_round(result["coverage"] * 1000) / 1000.0,
        "timingsFile": timings_file,
        "timingsSources": timings_data.get("sources") if isinstance(timings_data, Mapping) else None,
        "shard": shard,
        "shardCount": shards,
        "shards": [],
    }
    uses_list = result["mode"] in ("timings", "list")
    if uses_list:
        check = check_partition([t["key"] for t in tests], [s["ids"] for s in result["shards"]])
        if not check["ok"]:
            def say(what: str, ids: list[str]) -> list[str]:
                return [f"{len(ids)} {what}: {'; '.join(ids[:10])}"] if ids else []

            parts = [*say("dropped", check["missing"]), *say("duplicated", check["duplicated"]), *say("not listed", check["unknown"])]
            print(f"::error title=Shard plan::the plan does not hold every listed test once: {'. '.join(parts)}")
            return 1
        for s in result["shards"]:
            header = f"# shard {s['shard']}/{shards}: {s['tests']} tests, {_seconds(s['predictedMs'])} of recorded test time (tools/ci/shard_plan.py)"
            (out_dir / f"shard-{s['shard']}.txt").write_text("\n".join([header, *s["lines"], ""]), encoding="utf-8")
            record["shards"].append(
                {
                    "shard": s["shard"],
                    "tests": s["tests"],
                    "predictedMs": s["predictedMs"],
                    "lines": len(s["lines"]),
                    "ids": s["ids"],
                }
            )
    (out_dir / "plan.json").write_text(json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    args_value = f"--test-list {own}" if uses_list else f"--shard={shard}/{shards}"
    _output({"mode": result["mode"], "args": args_value, "list": str(own) if uses_list else ""})
    markdown = _render(record, shard)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(markdown)
    print(markdown)
    if result["mode"] == "timings" and result["coverage"] < REFRESH_BELOW:
        print(f"::notice title=Shard plan::{result['reason']}: refresh config/ci/shard-timings.json (docs/TESTING.md, *Shard balance*)")
    return 0


def _cmd_verify(*, plan_file: str, shard: int, list_path: str) -> int:
    record = _read_json(plan_file)
    record_shards = record.get("shards") if isinstance(record, Mapping) else None
    if (
        not isinstance(record, Mapping)
        or record.get("mode") not in ("timings", "list")
        or not isinstance(record_shards, list)
        or shard - 1 >= len(record_shards)
    ):
        print(f"::error title=Shard plan::{plan_file} holds no plan for shard {shard}")
        return 1
    try:
        with open(list_path, "r", encoding="utf-8") as fh:
            listed = [t["key"] for t in listed_tests(json.load(fh, parse_constant=_reject_non_finite))]
    except Exception as error:  # noqa: BLE001
        print(f"::error title=Shard plan::the shard's test list {list_path} cannot be read: {error}")
        return 1

    label = f"shard {shard}/{record['shardCount']}"
    planned = dict.fromkeys(record_shards[shard - 1]["ids"])
    elsewhere = {test_id for s in record_shards if s["shard"] != shard for test_id in s["ids"]}
    got = set(listed)
    dropped = [test_id for test_id in planned if test_id not in got]
    others = [test_id for test_id in listed if test_id in elsewhere]
    unplanned = [test_id for test_id in listed if test_id not in planned and test_id not in elsewhere]
    problems: list[str] = []
    if dropped:
        plural = "s" if len(dropped) > 1 else ""
        problems.append(f"Playwright does not select {len(dropped)} planned test{plural}: {'; '.join(dropped[:10])}")
    if others:
        problems.append(f"Playwright selects {len(others)} tests the plan gives other shards: {'; '.join(others[:10])}")
    if unplanned:
        problems.append(f"Playwright selects {len(unplanned)} tests the plan does not have: {'; '.join(unplanned[:10])}")
    if len(listed) != len(got):
        problems.append(f"Playwright lists {len(listed) - len(got)} tests twice")
    if problems:
        for problem in problems:
            print(f"::error title=Shard plan::{label}: {problem}")
        return 1
    print(f"{label}: Playwright selects exactly the planned {len(planned)} tests")
    return 0


def _cmd_timings(*, shards_dir: str, out: str, previous_file: str | None) -> int:
    shards = _read_shard_results(shards_dir) if os.path.exists(shards_dir) else []
    previous = _read_json(previous_file) if previous_file else None
    if not shards:
        print(f"No durations.json under {shards_dir}: the timings are unchanged")
        return 0
    merged = merge_timings(shards, previous)
    sources: dict[str, dict[str, Any]] = {}
    for s in shards:
        if s.get("status") != "valid":
            continue
        source_id = f"{s.get('runUrl')}\x00{s.get('sha')}"
        entry = sources.get(source_id)
        if entry is None:
            entry = {"runUrl": s.get("runUrl"), "sha": s.get("sha"), "shards": []}
            sources[source_id] = entry
        entry["shards"].append(s["label"])
    record = {
        "schema": SCHEMA,
        "about": "tools/ci/shard_plan.py: each test's recorded time in ms, to split CI's browser shards (docs/TESTING.md, *Shard balance*)",
        "sources": list(sources.values()),
        "tests": merged["tests"],
    }
    out_path = Path(out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=1, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Timings: {len(merged['tests'])} tests timed, from {len(shards)} shards ({out})")
    return 0


def _parse_int(value: str | None) -> int | None:
    if value is None or not _INT_RE.fullmatch(value):
        return None
    return int(value)


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    args = _options(argv[1:])

    def usage() -> int:
        print(
            "\n".join(
                [
                    "Usage: shard_plan.py plan --list <list.json> --shard <n> --shards <m> --out <dir> [--timings <file>] [--force-list]",
                    "       shard_plan.py verify --plan <plan.json> --shard <n> --list <listed.json>",
                    "       shard_plan.py timings --shards <dir> --out <file> [--previous <file>]",
                ]
            ),
            file=sys.stderr,
        )
        return 64

    if args is None:
        return usage()
    if command == "plan":
        shard = _parse_int(args.get("shard"))
        shards = _parse_int(args.get("shards"))
        if not args.get("list") or not args.get("out") or shard is None or shards is None or shard < 1 or shard > shards:
            return usage()
        return _cmd_plan(
            list_path=args["list"],
            timings_file=args.get("timings"),
            shard=shard,
            shards=shards,
            out=args["out"],
            force_list=args.get("force-list") == "true",
        )
    if command == "verify":
        shard = _parse_int(args.get("shard"))
        if not args.get("plan") or not args.get("list") or shard is None or shard < 1:
            return usage()
        return _cmd_verify(plan_file=args["plan"], shard=shard, list_path=args["list"])
    if command == "timings":
        if not args.get("shards") or not args.get("out"):
            return usage()
        return _cmd_timings(shards_dir=args["shards"], out=args["out"], previous_file=args.get("previous"))
    return usage()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
