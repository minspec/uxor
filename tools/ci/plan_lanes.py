#!/usr/bin/env python3
"""CI lane planning and verdict.

Every selected lane runs fresh. Release branches (`refs/heads/release/*`), `refs/heads/main`,
and pull requests targeting `main` run every verification lane unconditionally fresh.

  feature --repo <owner/repo> --branch <branch> --base <sha> --before <sha>
          --chromium-shards <count> --selection <file> --summary <file>
  plan    --ref <ref> --event <push|pull_request|daily|dispatch|engines> [--base-ref <ref>]
          [--engines-on daily|every-push] [--engines true|false] [--chromium-shards <1-20>]
          --selection <file> [--browser-scope <file>] [--github-output <file>] [--summary <file>]
  verdict --needs <needs.json> --plan <json> --event <push|pull_request|daily|dispatch|engines>
          [--summary <file>] [--github-output <file>]
"""

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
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
    "engines",
)
def _load_default_chromium_shards() -> int:
    cfg = Path(__file__).resolve().parents[2] / "config" / "ci" / "browser-scope.json"
    if cfg.is_file() and not cfg.is_symlink():
        try:
            raw = json.loads(cfg.read_text(encoding="utf-8"))
            shards = raw.get("chromiumShards") if isinstance(raw, dict) else None
            if isinstance(shards, int) and not isinstance(shards, bool) and 1 <= shards <= 20:
                return shards
        except (OSError, UnicodeDecodeError, ValueError):
            pass
    return 8


DEFAULT_CHROMIUM_SHARDS = _load_default_chromium_shards()
_IMPORTMAP_USERS = ("php", "runtime-export", "test-host", "engines")
_ENGINE_BROWSERS = ("firefox", "webkit")
_ENGINE_SHARDS = 6
_ENGINE_DISPATCH_SHARDS = 6
_TOOLKIT_BROWSER_JOB = "Toolkit browser verification"
_CROSS_BROWSER_JOB = "Cross-browser verification"
_RELEASE_REF_RE = re.compile(r"^refs/heads/(?:main|release/.+)$")
_SELECTION_LINE_RE = re.compile(r"^([a-z0-9-]+)=(true|false)$")
MAX_TARGETED_SHARDS = 3


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def _is_valid_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _str_list_map(value: Any) -> dict[str, list[str]]:
    if not isinstance(value, Mapping):
        return {}
    return {
        key: _str_list(items)
        for key, items in value.items()
        if isinstance(key, str)
    }


def _default_full_scope(shards: int, reason: str = "full suite") -> dict[str, Any]:
    return {
        "mode": "full",
        "shards": shards,
        "reason": reason,
        "changed_recipes": [],
        "changed_recipe_closures": {},
        "code_closure": [],
        "preview_recipes": [],
        "readme_only_recipes": [],
        "readme_example_recipes": [],
        "screenshot_recipes": [],
        "direct_specs": [],
        "include_baselines": False,
        "include_smoke": False,
    }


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


def is_full_suite_required(
    *,
    ref: str = "",
    base_ref: str = "",
    event: str = "push",
    engines_run: bool = False,
) -> bool:
    if is_release_target(ref=ref, base_ref=base_ref, event=event):
        return True
    if event in ("daily", "dispatch", "engines", "schedule"):
        return True
    return bool(engines_run)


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
    chromium_mode: str = "full",
) -> dict[str, Any]:
    labels: list[str] = []
    config: dict[str, dict[str, str]] = {}

    def add(title: str, browser: str, shards: int, projects: str, mode: str) -> None:
        for shard in range(1, shards + 1):
            label = f"{title} ({browser} {shard}/{shards})"
            labels.append(label)
            config[label] = {
                "artifact-browser": browser,
                "shard": str(shard),
                "shards": str(shards),
                "projects": projects,
                "mode": mode,
            }

    if test_host == "run":
        add(_TOOLKIT_BROWSER_JOB, "chromium", chromium_shards, "--project=smoke --project=examples", chromium_mode)
    if engines == "run":
        for browser in _ENGINE_BROWSERS:
            add(_CROSS_BROWSER_JOB, browser, engine_shards, f"--project=smoke-{browser} --project=examples-{browser}", "full")
    return {"matrix": {"label": labels}, "config": config}


def _passed(item: Mapping[str, Any]) -> bool:
    return item.get("status") == "completed" and item.get("conclusion") == "success"


def _covered_lanes(run: dict, attempt: dict, shards: int) -> set[str]:
    """A green verdict alone can include skipped jobs, conditional steps or a targeted browser run."""
    jobs = attempt["jobs"]
    if not isinstance(jobs, list) or len(jobs) != attempt["total_count"]:
        raise ValueError("incomplete attempt")
    successful = {}
    names = set()
    for job in jobs:
        name = job["name"]
        if (name in names or job["run_id"] != run["id"] or job["run_attempt"] != run["run_attempt"]
                or job["head_sha"] != run["head_sha"] or job["head_branch"] != run["head_branch"]):
            raise ValueError("ambiguous job identity")
        names.add(name)
        if _passed(job):
            successful[name] = {step["name"] for step in job["steps"] if _passed(step)}
    if not {"Changes", "Quick checks", "CI result"} <= successful.keys():
        raise ValueError("missing verification jobs")

    covered = set()
    if {"Lint (locked Toolkit)", "Lint (minimum Toolkit)"} <= successful.get("Lint kit", set()):
        covered.add("lint-kit")
    php = successful.get("Kit PHP and Runtime export", set())
    if {"Syntax", "PHPUnit", "PHPStan"} <= php:
        covered.add("php")
    if "Build and check the runtime export" in php:
        covered.add("runtime-export")
    if {"Build the website", "Check website navigation in Chromium"} <= successful.get("Static site", set()):
        covered.add("static-site")
    native = successful.get("Fresh install", set())
    docker = successful.get("Fresh install (Symfony Docker, from GitHub)", set())
    if ("ux:install dashboard-home on a fresh Symfony skeleton" in native
            and "ux:install from GitHub in a fresh Symfony Docker project" in docker):
        covered.add("fresh-install")

    # Only a full run can produce this matrix while targeted runs have a smaller cap.
    if MAX_TARGETED_SHARDS < shards <= 20:
        full = build_browser_matrix(test_host="run", engines="skip", chromium_shards=shards, engine_shards=0)
        steps = [successful.get(f"Browser checks ({label})", set()) for label in full["matrix"]["label"]]
        required = {"Playwright (selected projects)", "Read the results"}
        if "Playwright helper unit tests" in steps[0] and all(required <= shard for shard in steps):
            covered.add("test-host")
    return covered


def _command(*args: str, stdin: str | None = None) -> str:
    return subprocess.run(args, input=stdin, capture_output=True, check=True, text=True, timeout=10).stdout


def _feature_selection(opts: dict[str, str]) -> None:
    """Filter the integration diff only with direct evidence for unchanged inputs on this branch."""
    path = Path(opts["selection"])
    selection = parse_selection(path.read_text(encoding="utf-8"))
    pending = {key for key, selected in selection.items() if selected} - {"contrast", "workflows"}
    before, base = opts["before"], opts["base"]
    if not pending or not re.fullmatch("[0-9a-f]{40}", before):
        return
    # A sync merge can put dev on the other side of the merge from the previous feature push.
    history = _command("git", "rev-list", "--first-parent", "--max-count=101", "HEAD", "--not", base).splitlines()
    if before not in history[1:]:
        return
    ancestors = history[history.index(before):]
    controls = (".github/workflows/ci.yml", "tools/ci-changes.sh", "tools/ci", "tools/lib/workflow_yaml.py", "config/ci")
    if _command("git", "diff", "--name-only", base, "HEAD", "--", *controls):
        return
    repo, branch = opts["repo"], opts["branch"]
    actions = f"repos/{repo}/actions"
    response = _loads_strict_json(_command(
        "gh", "api", "-X", "GET", f"{actions}/workflows/ci.yml/runs", "-f", "event=push",
        "-f", f"branch={branch}", "-f", "per_page=4",
    ))
    # The current run can already be listed. Never look past a failed, missing or unfinished previous push.
    runs = [run for run in response["workflow_runs"] if run["head_sha"] != history[0]]
    if not runs or runs[0]["head_sha"] != before:
        return
    notes = []
    for run in runs[:3]:
        sha = run["head_sha"]
        if (sha not in ancestors or not _passed(run) or run["event"] != "push"
                or run["path"] != ".github/workflows/ci.yml" or run["head_branch"] != branch
                or run["repository"]["full_name"] != repo or run["head_repository"]["full_name"] != repo
                or not all(_is_valid_int(run[k]) and run[k] > 0 for k in ("id", "run_attempt"))):
            break
        ancestors = ancestors[ancestors.index(sha) + 1:]
        age = datetime.now(timezone.utc) - datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
        if not timedelta() <= age <= timedelta(days=7) or _command("git", "diff", "--name-only", base, sha, "--", *controls):
            break
        # The feature commit supplies content for comparison only. Run the exact same trusted classifier both times.
        changed = _command("git", "diff", "--name-only", "--no-renames", sha, "HEAD")
        delta = parse_selection(_command("bash", str(path.with_name("ci-changes.sh")), sha, "HEAD", stdin=changed))
        unchanged = {lane for lane in pending if delta.get(lane) is False}
        if not unchanged:
            continue
        attempt = f"{run['id']}/attempts/{run['run_attempt']}"
        jobs = _loads_strict_json(_command("gh", "api", f"{actions}/runs/{attempt}/jobs?per_page=100"))
        verified = unchanged & _covered_lanes(run, jobs, int(opts["chromium-shards"]))
        if verified:
            pending -= verified
            selection.update(dict.fromkeys(verified, False))
            notes.append(f"- Unchanged since `{sha}` (run {attempt}) — {', '.join(sorted(verified))}")
        if not pending:
            break
    if notes:
        with open(opts["summary"], "a", encoding="utf-8") as summary:
            print("### Skipped after verified feature checks", "", *notes, "", sep="\n", file=summary)
        for lane, selected in selection.items():
            print(f"{lane}={'true' if selected else 'false'}")


def plan_lanes(
    *,
    ref: str = "",
    base_ref: str = "",
    event: str = "push",
    engines_on: str = "daily",
    engines: bool = False,
    chromium_shards: int = DEFAULT_CHROMIUM_SHARDS,
    selection: Mapping[str, bool] | None = None,
    browser_scope: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if not _is_valid_int(chromium_shards) or chromium_shards < 1 or chromium_shards > 20:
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

    full_suite_required = is_full_suite_required(
        ref=ref,
        base_ref=base_ref,
        event=event,
        engines_run=(lanes["engines"] == "run"),
    )

    # Fresh-install closure scoping on feature branches, non-main PRs, and dev pushes; never skip on main/release/PR-to-main/dispatch/schedule/engines.
    fresh_install_note = ""
    if (
        not full_suite_required
        and lanes["fresh-install"] == "run"
        and isinstance(browser_scope, Mapping)
        and browser_scope.get("skip_fresh_install") is True
    ):
        lanes["fresh-install"] = "skip"
        fresh_install_note = str(
            browser_scope.get("fresh_install_reason")
            or "uninstalled recipe files outside fresh-install transitive closure"
        )
    elif lanes["fresh-install"] == "run":
        if full_suite_required:
            fresh_install_note = "unconditional (full-suite target)"
        elif isinstance(browser_scope, Mapping) and isinstance(browser_scope.get("fresh_install_reason"), str):
            fresh_install_note = browser_scope["fresh_install_reason"]

    # Targeted browser selection: on feature branches, non-main PRs, and dev pushes when test-host runs and scope validates cleanly.
    chromium_mode = "full"
    effective_chromium_shards = chromium_shards
    scope_reason = "full suite"
    if full_suite_required:
        scope_reason = "full suite required for branch/event"
    elif isinstance(browser_scope, Mapping) and isinstance(browser_scope.get("reason"), str) and browser_scope["reason"]:
        scope_reason = browser_scope["reason"]
    effective_scope = _default_full_scope(chromium_shards, reason=scope_reason)

    if (
        not full_suite_required
        and lanes["test-host"] == "run"
        and isinstance(browser_scope, Mapping)
        and browser_scope.get("mode") == "targeted"
    ):
        raw_shards = browser_scope.get("shards")
        if _is_valid_int(raw_shards) and 1 <= raw_shards <= min(MAX_TARGETED_SHARDS, chromium_shards):
            chromium_mode = "targeted"
            effective_chromium_shards = raw_shards
            effective_scope = {
                "mode": "targeted",
                "shards": raw_shards,
                "reason": str(browser_scope.get("reason") or "targeted"),
                "changed_recipes": _str_list(browser_scope.get("changed_recipes")),
                "changed_recipe_closures": _str_list_map(browser_scope.get("changed_recipe_closures")),
                "code_closure": _str_list(browser_scope.get("code_closure")),
                "preview_recipes": _str_list(browser_scope.get("preview_recipes")),
                "readme_only_recipes": _str_list(browser_scope.get("readme_only_recipes")),
                "readme_example_recipes": _str_list(browser_scope.get("readme_example_recipes")),
                "screenshot_recipes": _str_list(browser_scope.get("screenshot_recipes")),
                "direct_specs": _str_list(browser_scope.get("direct_specs")),
                "include_baselines": bool(browser_scope.get("include_baselines")),
                "include_smoke": bool(browser_scope.get("include_smoke")),
            }

    importmap = "run" if any(lanes[lane] == "run" for lane in _IMPORTMAP_USERS) else "skip"
    browsers = "run" if lanes["test-host"] == "run" or lanes["engines"] == "run" else "skip"
    engine_shards = _ENGINE_DISPATCH_SHARDS if event == "engines" else _ENGINE_SHARDS
    built = build_browser_matrix(
        test_host=lanes["test-host"],
        engines=lanes["engines"],
        chromium_shards=effective_chromium_shards,
        engine_shards=engine_shards,
        chromium_mode=chromium_mode,
    )

    return {
        "event": event,
        "ref": ref,
        "releaseTarget": release_target,
        "fullSuiteRequired": full_suite_required,
        "lanes": lanes,
        "importmap": importmap,
        "browsers": browsers,
        "browser-matrix": built["matrix"],
        "browser-config": built["config"],
        "browser-scope": effective_scope,
        "freshInstallNote": fresh_install_note,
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
    php_runner = "run" if lanes["php"] == "run" or lanes["runtime-export"] == "run" else "skip"
    if php_runner == "skip":
        check_job("Kit PHP and Runtime export", "skip", job_result("php"))
        check_job("Kit PHP", "skip", job_result("php"))
        check_job("Runtime export", "skip", job_result("php"))
    else:
        php_result = job_result("php")
        check_job("Kit PHP and Runtime export", "run", php_result)
        php_entry = needs.get("php")
        php_out = (
            php_entry.get("outputs")
            if isinstance(php_entry, Mapping) and isinstance(php_entry.get("outputs"), Mapping)
            else {}
        )
        check_job("Kit PHP", lanes["php"], "skipped" if php_result == "skipped" else php_out.get("php"))
        check_job(
            "Runtime export",
            lanes["runtime-export"],
            "skipped" if php_result == "skipped" else php_out.get("runtime-export"),
        )
    check_job("Static site", lanes["static-site"], job_result("static-site"))
    check_job("Fresh install", lanes["fresh-install"], job_result("fresh-install"))
    check_job("Fresh install (Symfony Docker)", lanes["fresh-install"], job_result("docker-install"))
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
    if command == "feature":
        try:
            _feature_selection(opts)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
            print("Feature history unavailable, keeping the full selection", file=sys.stderr)
            return 1
        return 0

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
        browser_scope: Mapping[str, Any] | None = None
        scope_path = opts.get("browser-scope")
        if scope_path:
            try:
                with open(scope_path, "r", encoding="utf-8") as fh:
                    parsed_scope = _loads_strict_json(fh.read())
                if isinstance(parsed_scope, Mapping):
                    browser_scope = parsed_scope
                else:
                    print(f"plan-lanes: ignoring non-object browser-scope {scope_path} (falling back to full)", file=sys.stderr)
            except (OSError, UnicodeDecodeError, ValueError) as error:
                print(f"plan-lanes: ignoring unreadable browser-scope {scope_path}: {error} (falling back to full)", file=sys.stderr)
        plan = plan_lanes(
            ref=opts.get("ref", ""),
            base_ref=opts.get("base-ref", ""),
            event=opts.get("event", "push"),
            engines_on=opts.get("engines-on", "daily"),
            engines=opts.get("engines") == "true",
            chromium_shards=chromium_shards,
            selection=selection,
            browser_scope=browser_scope,
        )
        outputs = {
            **plan["lanes"],
            "importmap": plan["importmap"],
            "browsers": plan["browsers"],
            "browser-matrix": _compact_json(plan["browser-matrix"]),
            "browser-config": _compact_json(plan["browser-config"]),
            "browser-scope": _compact_json(plan["browser-scope"]),
            "plan": _compact_json(
                {"lanes": plan["lanes"], "importmap": plan["importmap"], "browsers": plan["browsers"]}
            ),
        }
        _write_output(opts.get("github-output"), outputs)
        summary_path = opts.get("summary")
        if summary_path:
            summary_lines = [
                "### Planned lanes (fresh)",
                "",
                *(f"- `{key}`: {value}" for key, value in plan["lanes"].items()),
                f"- `importmap`: {plan['importmap']}",
            ]
            if plan["lanes"]["test-host"] == "run":
                scope_out = plan["browser-scope"]
                shard_word = "shard" if scope_out["shards"] == 1 else "shards"
                summary_lines.append(
                    f"- `browser-scope`: `{scope_out['mode']}` ({scope_out['shards']} Chromium {shard_word}) — {scope_out['reason']}"
                )
            if plan["freshInstallNote"]:
                fi_state = "skipped (closure)" if plan["lanes"]["fresh-install"] == "skip" else "run"
                summary_lines.append(f"- `fresh-install-closure`: {fi_state} — {plan['freshInstallNote']}")
            summary_lines.append("")
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write("\n".join(summary_lines))
        return 0

    if command == "verdict":
        needs_path = opts.get("needs")
        if not needs_path:
            print("plan-lanes: verdict needs --needs", file=sys.stderr)
            return 2
        with open(needs_path, "r", encoding="utf-8") as fh:
            needs = _loads_strict_json(fh.read())
        changes = needs.get("changes") if isinstance(needs, dict) else None
        changes_result = changes.get("result") if isinstance(changes, dict) else None
        raw_plan = opts.get("plan")
        if changes_result != "success" or not raw_plan:
            print(
                f"::error::Changes ended with {changes_result or 'missing'}: no lane plan, no verdict",
                file=sys.stderr,
            )
            return 1
        plan = _loads_strict_json(raw_plan)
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
