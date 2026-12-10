#!/usr/bin/env python3
"""CI lane planning and verdict (no artifact-marker reuse, no cross-run pass borrowing).

Every selected lane runs fresh. Release branches (`refs/heads/release/*`), `refs/heads/main`,
and pull requests targeting `main` run every verification lane unconditionally fresh.

  plan    --ref <ref> --event <push|pull_request|daily|dispatch|engines> [--base-ref <ref>]
          [--engines-on daily|every-push] [--engines true|false] [--chromium-shards <1-20>]
          --selection <file> [--github-output <file>] [--summary <file>]
  verdict --needs <needs.json> --plan <json> --event <push|pull_request|daily|dispatch|engines>
          [--summary <file>] [--github-output <file>]
"""

from collections.abc import Mapping
import json
import re
import sys
from typing import Any

LANES: tuple[str, ...] = (
    "lint-kit",
    "php",
    "static-site",
    "runtime-export",
    "fresh-install",
    "contrast",
    "test-host",
    "workflows",
    "prod-image",
    "engines",
)
DEFAULT_CHROMIUM_SHARDS = 8
_IMPORTMAP_USERS = ("php", "runtime-export", "test-host", "engines")
_ENGINE_BROWSERS = ("firefox", "webkit")
_ENGINE_SHARDS = 3
_ENGINE_DISPATCH_SHARDS = 4
_TOOLKIT_BROWSER_JOB = "Toolkit browser verification"
_CROSS_BROWSER_JOB = "Cross-browser verification"
_RELEASE_REF_RE = re.compile(r"^refs/heads/(?:main|release/.+)$")
_SELECTION_LINE_RE = re.compile(r"^([a-z0-9-]+)=(true|false)$")


class _UsageError(Exception):
    pass


def _parse_options(argv: list[str]) -> dict[str, str]:
    command = argv[0] if argv else ""
    rest = argv[1:]
    opts: dict[str, str] = {"command": command}
    for i in range(0, len(rest), 2):
        if not rest[i].startswith("--") or i + 1 >= len(rest):
            raise _UsageError(f"bad argument {rest[i]}")
        opts[rest[i][2:]] = rest[i + 1]
    return opts


def is_release_target(*, ref: str = "", base_ref: str = "", event: str = "push") -> bool:
    if _RELEASE_REF_RE.match(ref):
        return True
    if event == "pull_request" and base_ref == "main":
        return True
    return False


def parse_selection(text: str) -> dict[str, bool]:
    selected: dict[str, bool] = {}
    for line in text.split("\n"):
        match = _SELECTION_LINE_RE.match(line.strip())
        if match:
            selected[match.group(1)] = match.group(2) == "true"
    return selected


def build_browser_matrix(
    *,
    test_host: str,
    engines: str,
    chromium_shards: int,
    engine_shards: int,
) -> dict[str, Any]:
    labels: list[str] = []
    config: dict[str, dict[str, str]] = {}

    def add(title: str, browser: str, shards: int, projects: str) -> None:
        for shard in range(1, shards + 1):
            label = f"{title} ({browser} {shard}/{shards})"
            labels.append(label)
            config[label] = {
                "artifact-browser": browser,
                "shard": str(shard),
                "shards": str(shards),
                "projects": projects,
            }

    if test_host == "run":
        add(_TOOLKIT_BROWSER_JOB, "chromium", chromium_shards, "--project=smoke --project=examples")
    if engines == "run":
        for browser in _ENGINE_BROWSERS:
            add(_CROSS_BROWSER_JOB, browser, engine_shards, f"--project=smoke-{browser} --project=examples-{browser}")
    return {"matrix": {"label": labels}, "config": config}


def plan_lanes(
    *,
    ref: str = "",
    base_ref: str = "",
    event: str = "push",
    engines_on: str = "daily",
    engines: bool = False,
    chromium_shards: int = DEFAULT_CHROMIUM_SHARDS,
    selection: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    if not isinstance(chromium_shards, int) or isinstance(chromium_shards, bool) or chromium_shards < 1 or chromium_shards > 20:
        raise ValueError(f"chromium-shards must be an integer 1-20, got {chromium_shards}")
    selected = selection or {}
    release_target = is_release_target(ref=ref, base_ref=base_ref, event=event)
    lanes: dict[str, str] = {}

    for lane in LANES:
        if lane == "engines":
            continue
        if event == "engines":
            lanes[lane] = "skip"
        elif release_target:
            lanes[lane] = "run"
        else:
            lanes[lane] = "skip" if selected.get(lane) is False else "run"

    want_engines = (
        event == "engines"
        or bool(engines)
        or ref == "refs/heads/main"
        or (event == "pull_request" and base_ref == "main")
        or (event == "daily" and ref == "refs/heads/dev")
        or (engines_on == "every-push" and lanes["test-host"] == "run")
    )
    lanes["engines"] = "run" if want_engines else "skip"

    importmap = "run" if any(lanes[lane] == "run" for lane in _IMPORTMAP_USERS) else "skip"
    browsers = "run" if lanes["test-host"] == "run" or lanes["engines"] == "run" else "skip"
    engine_shards = _ENGINE_DISPATCH_SHARDS if event == "engines" else _ENGINE_SHARDS
    built = build_browser_matrix(
        test_host=lanes["test-host"],
        engines=lanes["engines"],
        chromium_shards=chromium_shards,
        engine_shards=engine_shards,
    )

    return {
        "event": event,
        "ref": ref,
        "releaseTarget": release_target,
        "lanes": lanes,
        "importmap": importmap,
        "browsers": browsers,
        "browser-matrix": built["matrix"],
        "browser-config": built["config"],
    }


def evaluate_verdict(
    *,
    plan: Mapping[str, Any],
    needs: Mapping[str, Any],
    event: str = "push",
) -> dict[str, Any]:
    failures: list[str] = []
    rows: list[list[str]] = []

    def check_job(label: str, expected: str, actual: Any) -> None:
        if expected == "run":
            if actual == "success":
                rows.append([label, "passed"])
            else:
                shown = actual or "missing"
                rows.append([label, shown])
                failures.append(f"{label} expected success, got {shown}")
        elif actual == "skipped" or actual is None:
            rows.append([label, "skipped"])
        else:
            rows.append([label, actual])
            failures.append(f"{label} was not selected (skip), got {actual}")

    def job_result(job_id: str) -> Any:
        entry = needs.get(job_id)
        return entry.get("result") if isinstance(entry, Mapping) else None

    check_job("Changes", "run", job_result("changes"))

    if event == "engines":
        check_job("Quick checks", "skip", job_result("quick"))
    else:
        check_job("Quick checks", "run", job_result("quick"))
        quick = needs.get("quick")
        quick_out = quick.get("outputs") if isinstance(quick, Mapping) and isinstance(quick.get("outputs"), Mapping) else {}
        check_job("Tool tests", "run", quick_out.get("tools"))
        check_job("Contrast", plan["lanes"]["contrast"], quick_out.get("contrast"))
        check_job("Workflows", plan["lanes"]["workflows"], quick_out.get("workflows"))

    lanes = plan["lanes"]
    check_job("Importmap packages", plan["importmap"], job_result("importmap"))
    check_job("Lint kit", lanes["lint-kit"], job_result("lint-kit"))
    check_job("Kit PHP", lanes["php"], job_result("php"))
    check_job("Static site", lanes["static-site"], job_result("static-site"))
    check_job("Runtime export", lanes["runtime-export"], job_result("runtime-export"))
    check_job("Fresh install", lanes["fresh-install"], job_result("fresh-install"))
    check_job("Fresh install (Symfony Docker)", lanes["fresh-install"], job_result("docker-install"))
    check_job("Production image", lanes["prod-image"], job_result("prod-image"))
    check_job("Browser checks", plan["browsers"], job_result("test-host"))

    summary = "\n".join(
        [
            "### CI result",
            "",
            "| Lane | Result |",
            "|---|---|",
            *(f"| {label} | {status} |" for label, status in rows),
            "",
        ]
    )

    engines_status = ""
    engines_report = ""
    if event == "daily" and lanes["engines"] == "run":
        test_host_result = job_result("test-host")
        if test_host_result == "success":
            engines_status = "passed"
            engines_report = "Daily Firefox and WebKit browser checks passed on dev"
        else:
            engines_status = "failed"
            engines_report = f"Daily Firefox and WebKit browser checks ended with {test_host_result or 'missing'} on dev"

    return {
        "ok": len(failures) == 0,
        "failures": failures,
        "rows": rows,
        "summary": summary,
        "enginesStatus": engines_status,
        "enginesReport": engines_report,
    }


def _write_output(file_path: str | None, pairs: Mapping[str, str]) -> None:
    if not file_path:
        return
    lines = "\n".join(f"{key}={value}" for key, value in pairs.items()) + "\n"
    with open(file_path, "a", encoding="utf-8") as fh:
        fh.write(lines)


def _compact_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def main(argv: list[str]) -> int:
    try:
        opts = _parse_options(argv)
    except _UsageError as error:
        print(f"plan-lanes: {error}", file=sys.stderr)
        return 2

    command = opts["command"]
    if command == "plan":
        selection_path = opts.get("selection")
        if not selection_path:
            print("plan-lanes: plan needs --selection", file=sys.stderr)
            return 2
        with open(selection_path, "r", encoding="utf-8") as fh:
            selection = parse_selection(fh.read())
        raw_shards = opts.get("chromium-shards")
        if raw_shards:
            try:
                chromium_shards = int(raw_shards)
            except ValueError as error:
                raise ValueError(f"chromium-shards must be an integer 1-20, got {raw_shards}") from error
        else:
            chromium_shards = DEFAULT_CHROMIUM_SHARDS
        plan = plan_lanes(
            ref=opts.get("ref", ""),
            base_ref=opts.get("base-ref", ""),
            event=opts.get("event", "push"),
            engines_on=opts.get("engines-on", "daily"),
            engines=opts.get("engines") == "true",
            chromium_shards=chromium_shards,
            selection=selection,
        )
        outputs = {
            **plan["lanes"],
            "importmap": plan["importmap"],
            "browsers": plan["browsers"],
            "browser-matrix": _compact_json(plan["browser-matrix"]),
            "browser-config": _compact_json(plan["browser-config"]),
            "plan": _compact_json(
                {"lanes": plan["lanes"], "importmap": plan["importmap"], "browsers": plan["browsers"]}
            ),
        }
        _write_output(opts.get("github-output"), outputs)
        summary_path = opts.get("summary")
        if summary_path:
            summary = "\n".join(
                [
                    "### Planned lanes (fresh)",
                    "",
                    *(f"- `{key}`: {value}" for key, value in plan["lanes"].items()),
                    f"- `importmap`: {plan['importmap']}",
                    "",
                ]
            )
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(summary)
        return 0

    if command == "verdict":
        needs_path = opts.get("needs")
        if not needs_path:
            print("plan-lanes: verdict needs --needs", file=sys.stderr)
            return 2
        with open(needs_path, "r", encoding="utf-8") as fh:
            needs = json.load(fh)
        changes = needs.get("changes") if isinstance(needs, dict) else None
        changes_result = changes.get("result") if isinstance(changes, dict) else None
        raw_plan = opts.get("plan")
        if changes_result != "success" or not raw_plan:
            print(
                f"::error::Changes ended with {changes_result or 'missing'}: no lane plan, no verdict",
                file=sys.stderr,
            )
            return 1
        plan = json.loads(raw_plan)
        result = evaluate_verdict(plan=plan, needs=needs, event=opts.get("event", "push"))
        summary_path = opts.get("summary")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(result["summary"])
        _write_output(
            opts.get("github-output"),
            {
                "engines-status": result["enginesStatus"],
                "engines-report": result["enginesReport"],
            },
        )
        if not result["ok"]:
            for failure in result["failures"]:
                print(f"::error::{failure}", file=sys.stderr)
            return 1
        return 0

    print(f"plan-lanes: unknown command {command or '(none)'}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
