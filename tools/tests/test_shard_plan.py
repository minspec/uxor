"""The cases of tools/ci/shard_plan.py: CI's browser shards split by recorded test time.

Run: python3 -m unittest tools/tests/test_shard_plan.py
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from tools.ci.shard_plan import check_partition, listed_tests, merge_timings, plan_shards, test_list_matches  # noqa: E402

SCRIPT = REPO_ROOT / "tools/ci/shard_plan.py"


def _suite(file_name: str, entries: dict) -> dict:
    specs = []
    suites = []
    line = 1
    for title, value in entries.items():
        if isinstance(value, list):
            specs.append(
                {
                    "title": title,
                    "file": file_name,
                    "line": line,
                    "column": 5,
                    "id": f"{file_name}-{title}",
                    "tests": [{"projectName": project, "projectId": project, "results": []} for project in value],
                }
            )
            line += 1
        else:
            suites.append({"title": title, "file": file_name, "line": line, "column": 1, **_suite(file_name, value)})
            line += 1
    return {"specs": specs, "suites": suites}


def _report(files: dict) -> dict:
    return {
        "config": {"rootDir": "/runner/work/uxor/uxor", "version": "1.58.2"},
        "suites": [
            {"title": file_name, "file": file_name, "line": 0, "column": 0, **_suite(file_name, entries)}
            for file_name, entries in files.items()
        ],
        "errors": [],
    }


def _key(project: str, file_name: str, *titles: str) -> str:
    return f"[{project}] › {file_name} › {' › '.join(titles)}"


def _timed_tests(times: list[int], file_name: str = "tests/e2e/a.spec.ts") -> tuple[list[dict], dict]:
    tests = listed_tests(_report({file_name: {f"t{i}": ["smoke"] for i in range(len(times))}}))
    timings = {"schema": 1, "tests": {_key("smoke", file_name, f"t{i}"): ms for i, ms in enumerate(times)}}
    return tests, timings


def _helper_report() -> dict:
    helper = "tests/e2e/examples/fixtures.ts"

    def spec(file_name: str, describe: str, own: list[str], declared: list[str]) -> dict:
        return {
            "title": file_name,
            "file": file_name,
            "line": 0,
            "column": 0,
            "specs": [],
            "suites": [
                {
                    "title": describe,
                    "file": file_name,
                    "line": 1,
                    "column": 1,
                    "suites": [],
                    "specs": [
                        *(
                            {
                                "title": title,
                                "file": file_name,
                                "line": 10 + i,
                                "column": 5,
                                "id": f"{file_name}-{title}",
                                "tests": [{"projectName": "examples", "projectId": "examples", "results": []}],
                            }
                            for i, title in enumerate(own)
                        ),
                        *(
                            {
                                "title": title,
                                "file": helper,
                                "line": 109,
                                "column": 9,
                                "id": f"{file_name}-{title}",
                                "tests": [{"projectName": "examples", "projectId": "examples", "results": []}],
                            }
                            for title in declared
                        ),
                    ],
                }
            ],
        }

    return {
        "config": {"rootDir": "/runner/work/uxor/uxor", "version": "1.65.1"},
        "suites": [
            spec("tests/e2e/examples/recipes/tabs.tabs.spec.ts", "uxor/tabs", ["switches tab"], ["selects a pill on click (light)"]),
            spec("tests/e2e/examples/recipes/modal.modal.spec.ts", "uxor/modal", [], ["opens on click (light)", "opens on click (dark)"]),
            spec("tests/e2e/examples/recipes/alert.alert.spec.ts", "uxor/alert", ["shows a message", "hides on close"], []),
        ],
        "errors": [],
    }


class ShardPlanTest(unittest.TestCase):
    def scratch(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="shard-plan-"))
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def cli(self, args: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> dict:
        directory = cwd or self.scratch()
        output = directory / "github-output"
        summary = directory / "step-summary.md"
        output.write_text("", encoding="utf-8")
        summary.write_text("", encoding="utf-8")
        run = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=directory,
            capture_output=True,
            text=True,
            env={
                "PATH": os.environ.get("PATH", ""),
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(summary),
                **(env or {}),
            },
            check=False,
        )
        return {
            "code": run.returncode,
            "stdout": run.stdout,
            "stderr": run.stderr,
            "output": output.read_text(encoding="utf-8"),
            "summary": summary.read_text(encoding="utf-8"),
            "dir": directory,
        }

    def workspace(self) -> tuple[Path, dict]:
        directory = self.scratch()
        files = {
            "tests/e2e/a.spec.ts": {"slow": ["smoke"], "quick": ["smoke"], "medium": ["smoke"]},
            "tests/e2e/b.spec.ts": {"one": ["smoke"], "two": ["smoke"], "three": ["smoke"]},
        }
        (directory / "list.json").write_text(json.dumps(_report(files)), encoding="utf-8")
        (directory / "tests/e2e").mkdir(parents=True, exist_ok=True)
        (directory / "tests/e2e/a.spec.ts").write_text("test('slow', () => {});\n", encoding="utf-8")
        (directory / "tests/e2e/b.spec.ts").write_text("test.describe.configure({ mode: 'serial' });\n", encoding="utf-8")
        (directory / "timings.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "tests": {
                        _key("smoke", "tests/e2e/a.spec.ts", "slow"): 9000,
                        _key("smoke", "tests/e2e/a.spec.ts", "quick"): 1000,
                        _key("smoke", "tests/e2e/a.spec.ts", "medium"): 3000,
                        _key("smoke", "tests/e2e/b.spec.ts", "one"): 2000,
                        _key("smoke", "tests/e2e/b.spec.ts", "two"): 2000,
                        _key("smoke", "tests/e2e/b.spec.ts", "three"): 2000,
                    },
                }
            ),
            encoding="utf-8",
        )
        return directory, files

    def test_listed_tests_reads_every_test_keyed_as_durations_names_it(self) -> None:
        tests = listed_tests(
            _report(
                {
                    "tests/e2e/menu.spec.ts": {
                        "opens": ["smoke", "smoke-firefox"],
                        "keyboard": {"arrow keys move": ["smoke"], "nested": {"deep": ["smoke"]}},
                    },
                    "tests/e2e/examples/recipes/tabs.tabs.spec.ts": {"switches tab": ["examples"]},
                }
            )
        )
        self.assertEqual(
            sorted(t["key"] for t in tests),
            [
                _key("examples", "tabs/tests/tabs.spec.ts", "switches tab"),
                _key("smoke-firefox", "tests/e2e/menu.spec.ts", "opens"),
                _key("smoke", "tests/e2e/menu.spec.ts", "keyboard", "arrow keys move"),
                _key("smoke", "tests/e2e/menu.spec.ts", "keyboard", "nested", "deep"),
                _key("smoke", "tests/e2e/menu.spec.ts", "opens"),
            ],
        )
        tabs = next(t for t in tests if t["project"] == "examples")
        self.assertEqual(tabs["file"], "tests/e2e/examples/recipes/tabs.tabs.spec.ts")
        self.assertEqual(tabs["line"], "[examples] › tests/e2e/examples/recipes/tabs.tabs.spec.ts › switches tab")

    def test_longest_tests_go_first_balancing_by_time_not_count(self) -> None:
        tests, timings = _timed_tests([8000, 7000, 6000, 5000, 4000, 3000, 2000, 1000, 500, 500])
        plan = plan_shards(tests=tests, timings=timings, shards=2)
        self.assertEqual(plan["mode"], "timings")
        self.assertEqual([s["predictedMs"] for s in plan["shards"]], [18500, 18500])
        self.assertLess(max(s["predictedMs"] for s in plan["shards"]), 30000)

    def test_plan_is_deterministic_independent_of_input_order(self) -> None:
        tests, timings = _timed_tests([3000, 3000, 2000, 2000, 1000, 1000, 1000, 700, 300])
        a = plan_shards(tests=tests, timings=timings, shards=3)
        b = plan_shards(tests=list(reversed(tests)), timings=timings, shards=3)
        self.assertEqual([s["ids"] for s in a["shards"]], [s["ids"] for s in b["shards"]])

    def test_every_listed_test_lands_once_and_untimed_uses_file_mean(self) -> None:
        tests = listed_tests(
            _report(
                {
                    "tests/e2e/a.spec.ts": {"one": ["smoke"], "two": ["smoke"], "new test": ["smoke"]},
                    "tests/e2e/b.spec.ts": {"three": ["smoke", "smoke-webkit"], "also new": ["smoke"]},
                }
            )
        )
        timings = {
            "schema": 1,
            "tests": {
                _key("smoke", "tests/e2e/a.spec.ts", "one"): 1000,
                _key("smoke", "tests/e2e/a.spec.ts", "two"): 3000,
                _key("smoke", "tests/e2e/b.spec.ts", "three"): 5000,
                _key("smoke-webkit", "tests/e2e/b.spec.ts", "three"): 7000,
                _key("smoke", "tests/e2e/gone.spec.ts", "deleted"): 9000,
            },
        }
        plan = plan_shards(tests=tests, timings=timings, shards=2)
        self.assertEqual(plan["mode"], "timings")
        self.assertEqual(plan["timed"], 4)
        self.assertEqual(plan["tests"], 6)
        self.assertEqual(
            check_partition([t["key"] for t in tests], [s["ids"] for s in plan["shards"]]),
            {"ok": True, "missing": [], "duplicated": [], "unknown": []},
        )
        self.assertEqual(plan["estimates"][_key("smoke", "tests/e2e/a.spec.ts", "new test")], 2000)
        self.assertEqual(plan["estimates"][_key("smoke", "tests/e2e/b.spec.ts", "also new")], 5000)

    def test_completeness_check_names_dropped_duplicated_and_unlisted(self) -> None:
        all_ids = ["[smoke] › a › one", "[smoke] › a › two", "[smoke] › a › three"]
        self.assertEqual(
            check_partition(all_ids, [["[smoke] › a › one"], ["[smoke] › a › three"]]),
            {"ok": False, "missing": ["[smoke] › a › two"], "duplicated": [], "unknown": []},
        )
        self.assertEqual(
            check_partition(
                all_ids,
                [
                    ["[smoke] › a › one", "[smoke] › a › two"],
                    ["[smoke] › a › two", "[smoke] › a › three", "[smoke] › a › four"],
                ],
            ),
            {"ok": False, "missing": [], "duplicated": ["[smoke] › a › two"], "unknown": ["[smoke] › a › four"]},
        )

    def test_falls_back_to_count_without_usable_timings(self) -> None:
        tests, timings = _timed_tests([1000, 1000, 1000, 1000])
        self.assertEqual(plan_shards(tests=tests, timings=None, shards=2)["mode"], "count")
        self.assertRegex(plan_shards(tests=tests, timings=None, shards=2)["reason"], r"no timings")
        self.assertRegex(plan_shards(tests=tests, timings={"schema": 2, "tests": {}}, shards=2)["reason"], r"schema")
        stale = {"schema": 1, "tests": {tests[0]["key"]: 1000}}
        plan = plan_shards(tests=tests, timings=stale, shards=2)
        self.assertEqual(plan["mode"], "count")
        self.assertRegex(plan["reason"], r"1 of 4 listed tests timed \(25%\)")
        self.assertEqual(plan_shards(tests=tests, timings=timings, shards=1)["mode"], "count")

    def test_unsplittable_files_go_whole_to_one_shard(self) -> None:
        tests = listed_tests(
            _report(
                {
                    "tests/e2e/serial.spec.ts": {"first": ["smoke"], "second": ["smoke"], "third": ["smoke"]},
                    "tests/e2e/arrow.spec.ts": {"a › b": ["smoke"], "plain": ["smoke"]},
                    "tests/e2e/space.spec.ts": {" padded": ["smoke"], "fine": ["smoke"]},
                    "tests/e2e/free.spec.ts": {"a": ["smoke"], "b": ["smoke"], "c": ["smoke"], "d": ["smoke"]},
                }
            )
        )
        prefix = listed_tests(_report({"tests/e2e/same.spec.ts": {"open": ["smoke"], "other": ["smoke"]}}))
        nested = listed_tests(_report({"tests/e2e/same.spec.ts": {"open": {"inner": ["smoke"]}}}))
        combined = [*tests, *prefix, *nested]
        timings = {"schema": 1, "tests": {t["key"]: 1000 for t in combined}}
        plan = plan_shards(tests=combined, timings=timings, shards=3, serial_files={"tests/e2e/serial.spec.ts"})
        lines = [line for s in plan["shards"] for line in s["lines"]]
        for file_name in ("serial", "arrow", "space", "same"):
            self.assertIn(f"[smoke] › tests/e2e/{file_name}.spec.ts", lines, f"{file_name}.spec.ts listed whole")
            self.assertEqual(
                len([line for line in lines if f"/{file_name}.spec.ts" in line]),
                1,
                f"{file_name}.spec.ts in one shard",
            )
        self.assertIn("[smoke] › tests/e2e/free.spec.ts › a", lines, "a free file is split by test")
        self.assertTrue(check_partition([t["key"] for t in combined], [s["ids"] for s in plan["shards"]])["ok"])

    def test_each_shards_lines_select_exact_tests_as_playwright_reads_test_list(self) -> None:
        tests = listed_tests(
            _report(
                {
                    "tests/e2e/a.spec.ts": {"one": ["smoke", "smoke-webkit"], "group": {"two": ["smoke"], "three": ["smoke"]}},
                    "tests/e2e/arrow.spec.ts": {"x › y": ["smoke"]},
                }
            )
        )
        timings = {"schema": 1, "tests": {t["key"]: 1000 * (i + 1) for i, t in enumerate(tests)}}
        plan = plan_shards(tests=tests, timings=timings, shards=2)
        for shard in plan["shards"]:
            selected = sorted(t["key"] for t in tests if test_list_matches(shard["lines"], t))
            self.assertEqual(selected, sorted(shard["ids"]))

    def test_helper_declared_test_requires_spec_loader_line_for_playwright_1_65(self) -> None:
        tests = listed_tests(_helper_report())
        pill = next(t for t in tests if t["titlePath"][-1] == "selects a pill on click (light)")
        own = next(t for t in tests if t["titlePath"][-1] == "switches tab")
        location = "[examples] › tests/e2e/examples/fixtures.ts › uxor/tabs › selects a pill on click (light)"
        loader = "[examples] › tests/e2e/examples/recipes/tabs.tabs.spec.ts › uxor/tabs › selects a pill on click (light)"
        self.assertFalse(test_list_matches([location], pill), "its spec file is not loaded")
        self.assertTrue(test_list_matches([location, loader], pill), "its location matches it and its spec file is loaded")
        self.assertFalse(test_list_matches([loader], pill))
        self.assertFalse(test_list_matches([loader], own))
        timings = {"schema": 1, "tests": {t["key"]: 1000 * (i + 1) for i, t in enumerate(tests)}}
        for shards in (2, 3, 6):
            plan = plan_shards(tests=tests, timings=timings, shards=shards)
            if shards == 6:
                self.assertTrue(
                    any(len(shard["ids"]) == 1 and shard["ids"][0] == pill["key"] for shard in plan["shards"]),
                    "a helper's test alone in its shard",
                )
            for shard in plan["shards"]:
                selected = sorted(t["key"] for t in tests if test_list_matches(shard["lines"], t))
                self.assertEqual(selected, sorted(shard["ids"]), f"{shards} shards, shard {shard['shard']}")

    def test_merge_timings_replaces_whole_browser_keeps_partial_and_failed(self) -> None:
        previous = {
            "schema": 1,
            "tests": {
                "[smoke] › a › kept on failure": 1000,
                "[smoke] › a › deleted test": 1000,
                "[smoke] › a › updated": 1000,
                "[smoke-firefox] › a › unseen shard": 4000,
                "[smoke-webkit] › a › other browser": 5000,
            },
        }
        shards = [
            {
                "browser": "chromium",
                "shard": 1,
                "shards": 2,
                "status": "valid",
                "tests": [
                    {"project": "smoke", "file": "a", "title": "kept on failure", "outcome": "failed", "attemptMs": [30000, 30000]},
                    {"project": "smoke", "file": "a", "title": "updated", "outcome": "flaky", "attemptMs": [9000, 2345]},
                ],
            },
            {
                "browser": "chromium",
                "shard": 2,
                "shards": 2,
                "status": "valid",
                "tests": [
                    {"project": "examples", "file": "b", "title": "new", "outcome": "passed", "attemptMs": [1260]},
                    {"project": "examples", "file": "b", "title": "skipped", "outcome": "skipped", "attemptMs": [0]},
                ],
            },
            # firefox: shard 2 of 2 missing
            {
                "browser": "firefox",
                "shard": 1,
                "shards": 2,
                "status": "valid",
                "tests": [
                    {"project": "smoke-firefox", "file": "a", "title": "seen", "outcome": "passed", "attemptMs": [3000]},
                ],
            },
        ]
        merged = merge_timings(shards, previous)
        self.assertEqual(
            merged["tests"],
            {
                "[examples] › b › new": 1300,
                "[examples] › b › skipped": 0,
                "[smoke-firefox] › a › seen": 3000,
                "[smoke-firefox] › a › unseen shard": 4000,
                "[smoke-webkit] › a › other browser": 5000,
                "[smoke] › a › kept on failure": 1000,
                "[smoke] › a › updated": 2300,
            },
        )
        self.assertEqual(list(merged["tests"].keys()), sorted(merged["tests"].keys()))

    def test_cli_plan_writes_shard_lists_plan_json_and_outputs(self) -> None:
        directory, _ = self.workspace()
        run = self.cli(
            ["plan", "--list", "list.json", "--timings", "timings.json", "--shard", "2", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        self.assertEqual(run["code"], 0, run["stderr"])
        plan = json.loads((directory / "plan/plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["mode"], "timings")
        self.assertEqual([s["predictedMs"] for s in plan["shards"]], [10000, 9000])
        second = (directory / "plan/shard-2.txt").read_text(encoding="utf-8")
        self.assertRegex(second, r"(?m)^\[smoke\] › tests/e2e/b\.spec\.ts$")
        expected_list = re.escape(str((directory / "plan/shard-2.txt").resolve()))
        self.assertRegex(run["output"], rf"(?m)^args=--test-list {expected_list}$")
        self.assertRegex(run["output"], r"(?m)^mode=timings$")
        self.assertRegex(run["summary"], r"by recorded test time")
        self.assertRegex(run["summary"], r"6 of 6 listed tests timed")

    def test_cli_plan_falls_back_to_shard_when_timings_missing(self) -> None:
        directory, _ = self.workspace()
        run = self.cli(
            ["plan", "--list", "list.json", "--timings", "missing.json", "--shard", "1", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        self.assertEqual(run["code"], 0, run["stderr"])
        self.assertRegex(run["output"], r"(?m)^args=--shard=1/2$")
        self.assertRegex(run["output"], r"(?m)^mode=count$")
        self.assertRegex(run["summary"], r"(?s)by test count.*no timings")

    def test_cli_plan_refuses_unreadable_errored_or_empty_list(self) -> None:
        directory, _ = self.workspace()
        (directory / "broken.json").write_text('{"suites": ', encoding="utf-8")
        run = self.cli(
            ["plan", "--list", "broken.json", "--timings", "timings.json", "--shard", "1", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        self.assertEqual(run["code"], 1)
        self.assertRegex(run["stderr"], r"broken\.json")
        self.assertEqual(run["output"], "")

        partial = _report({"tests/e2e/a.spec.ts": {"slow": ["smoke"]}})
        partial["errors"] = [{"message": "Error: Cannot find module ./gone\n    at tests/e2e/b.spec.ts:1"}]
        (directory / "partial.json").write_text(json.dumps(partial), encoding="utf-8")
        errors = self.cli(
            ["plan", "--list", "partial.json", "--timings", "timings.json", "--shard", "1", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        self.assertEqual(errors["code"], 1)
        self.assertRegex(errors["stderr"], r"1 error while listing: Error: Cannot find module \./gone")

        (directory / "empty.json").write_text(json.dumps(_report({})), encoding="utf-8")
        empty = self.cli(
            ["plan", "--list", "empty.json", "--timings", "timings.json", "--shard", "1", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        self.assertEqual(empty["code"], 1)
        self.assertRegex(empty["stderr"], r"lists no test")

    def test_cli_verify_checks_exact_match_and_names_dropped_or_extra(self) -> None:
        directory, files = self.workspace()
        self.cli(
            ["plan", "--list", "list.json", "--timings", "timings.json", "--shard", "1", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        plan = json.loads((directory / "plan/plan.json").read_text(encoding="utf-8"))
        mine = set(plan["shards"][0]["ids"])

        def only(keep) -> dict:
            return {
                file_name: {title: projs for title, projs in entries.items() if keep(_key("smoke", file_name, title))}
                for file_name, entries in files.items()
            }

        (directory / "listed.json").write_text(json.dumps(_report(only(lambda k: k in mine))), encoding="utf-8")
        ok = self.cli(["verify", "--plan", "plan/plan.json", "--shard", "1", "--list", "listed.json"], cwd=directory)
        self.assertEqual(ok["code"], 0, ok["stderr"])
        self.assertRegex(ok["stdout"], r"shard 1/2: Playwright selects exactly the planned 2 tests")

        dropped = next(iter(mine))
        (directory / "dropped.json").write_text(json.dumps(_report(only(lambda k: k in mine and k != dropped))), encoding="utf-8")
        missing = self.cli(["verify", "--plan", "plan/plan.json", "--shard", "1", "--list", "dropped.json"], cwd=directory)
        self.assertEqual(missing["code"], 1)
        self.assertIn("::error title=Shard plan::shard 1/2: Playwright does not select 1 planned test", missing["stdout"])
        self.assertIn(dropped, missing["stdout"])

        (directory / "extra.json").write_text(json.dumps(_report(files)), encoding="utf-8")
        extra = self.cli(["verify", "--plan", "plan/plan.json", "--shard", "1", "--list", "extra.json"], cwd=directory)
        self.assertEqual(extra["code"], 1)
        self.assertRegex(extra["stdout"], r"selects 4 tests the plan gives other shards")

    def test_cli_timings_reads_durations_and_plan_reads_it_back(self) -> None:
        directory = self.scratch()

        def write_durations(browser: str, n: int, m: int, tests: list[dict]) -> None:
            shard_dir = directory / "shards" / f"playwright-results-{browser}-{n}"
            shard_dir.mkdir(parents=True, exist_ok=True)
            (shard_dir / "durations.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "status": "valid",
                        "shard": f"{browser} {n}/{m}",
                        "sha": "abc",
                        "runId": "7",
                        "runUrl": "https://github.com/o/r/actions/runs/7",
                        "tests": tests,
                    }
                ),
                encoding="utf-8",
            )

        write_durations("chromium", 1, 2, [{"project": "smoke", "file": "tests/e2e/a.spec.ts", "title": "slow", "outcome": "passed", "attemptMs": [8960]}])
        write_durations("chromium", 2, 2, [{"project": "examples", "file": "tabs/tests/tabs.spec.ts", "title": "switches", "outcome": "passed", "attemptMs": [1040]}])
        run = self.cli(["timings", "--shards", "shards", "--out", "config/ci/shard-timings.json"], cwd=directory)
        self.assertEqual(run["code"], 0, run["stderr"])
        timings = json.loads((directory / "config/ci/shard-timings.json").read_text(encoding="utf-8"))
        self.assertEqual(timings["schema"], 1)
        self.assertEqual(
            timings["tests"],
            {"[examples] › tabs/tests/tabs.spec.ts › switches": 1000, "[smoke] › tests/e2e/a.spec.ts › slow": 9000},
        )
        self.assertEqual(
            timings["sources"],
            [{"runUrl": "https://github.com/o/r/actions/runs/7", "sha": "abc", "shards": ["chromium 1/2", "chromium 2/2"]}],
        )
        self.assertRegex(run["stdout"], r"2 tests timed")

        (directory / "list.json").write_text(
            json.dumps(
                _report(
                    {
                        "tests/e2e/a.spec.ts": {"slow": ["smoke"]},
                        "tests/e2e/examples/recipes/tabs.tabs.spec.ts": {"switches": ["examples"]},
                    }
                )
            ),
            encoding="utf-8",
        )
        plan = self.cli(
            ["plan", "--list", "list.json", "--timings", "config/ci/shard-timings.json", "--shard", "1", "--shards", "2", "--out", "plan"],
            cwd=directory,
        )
        self.assertEqual(plan["code"], 0, plan["stderr"])
        self.assertEqual(
            [s["predictedMs"] for s in json.loads((directory / "plan/plan.json").read_text(encoding="utf-8"))["shards"]],
            [9000, 1000],
        )

    def test_cli_timings_leaves_output_unwritten_when_shards_missing(self) -> None:
        directory, _ = self.workspace()
        run = self.cli(
            ["timings", "--shards", "shards", "--previous", "timings.json", "--out", "out/shard-timings.json"],
            cwd=directory,
        )
        self.assertEqual(run["code"], 0, run["stderr"])
        self.assertRegex(run["stdout"], r"timings are unchanged")
        self.assertFalse((directory / "out/shard-timings.json").exists())

    def test_force_list_emits_shard_1_test_list_and_verifies_targeted_runs(self) -> None:
        directory, files = self.workspace()

        # 1-shard targeted run with timings writes shard-1.txt and emits --test-list.
        run = self.cli(
            [
                "plan",
                "--list",
                "list.json",
                "--timings",
                "timings.json",
                "--shard",
                "1",
                "--shards",
                "1",
                "--out",
                "plan-one",
                "--force-list",
            ],
            cwd=directory,
        )
        self.assertEqual(run["code"], 0, run["stderr"])
        plan = json.loads((directory / "plan-one/plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["mode"], "timings")
        self.assertEqual(plan["shardCount"], 1)
        self.assertEqual(len(plan["shards"]), 1)
        self.assertEqual(plan["shards"][0]["tests"], 6)
        shard_file = directory / "plan-one/shard-1.txt"
        self.assertTrue(shard_file.is_file())
        expected_list = re.escape(str(shard_file.resolve()))
        self.assertRegex(run["output"], rf"(?m)^args=--test-list {expected_list}$")
        self.assertRegex(run["output"], r"(?m)^mode=timings$")

        verify = self.cli(["verify", "--plan", "plan-one/plan.json", "--shard", "1", "--list", "list.json"], cwd=directory)
        self.assertEqual(verify["code"], 0, verify["stdout"] + verify["stderr"])
        self.assertRegex(verify["stdout"], r"shard 1/1: Playwright selects exactly the planned 6 tests")

        # Missing timings with --force-list never falls back to --shard=1/1 (would drop targeted filtering).
        no_timings = self.cli(
            [
                "plan",
                "--list",
                "list.json",
                "--timings",
                "missing.json",
                "--shard",
                "1",
                "--shards",
                "1",
                "--out",
                "plan-untimed",
                "--force-list",
            ],
            cwd=directory,
        )
        self.assertEqual(no_timings["code"], 0, no_timings["stderr"])
        untimed_plan = json.loads((directory / "plan-untimed/plan.json").read_text(encoding="utf-8"))
        self.assertEqual(untimed_plan["mode"], "list")
        self.assertEqual(len(untimed_plan["shards"]), 1)
        untimed_file = directory / "plan-untimed/shard-1.txt"
        self.assertTrue(untimed_file.is_file())
        self.assertRegex(no_timings["output"], rf"(?m)^args=--test-list {re.escape(str(untimed_file.resolve()))}$")
        self.assertRegex(no_timings["output"], r"(?m)^mode=list$")

        verify_untimed = self.cli(
            ["verify", "--plan", "plan-untimed/plan.json", "--shard", "1", "--list", "list.json"],
            cwd=directory,
        )
        self.assertEqual(verify_untimed["code"], 0, verify_untimed["stdout"] + verify_untimed["stderr"])
        self.assertRegex(verify_untimed["stdout"], r"shard 1/1: Playwright selects exactly the planned 6 tests")

        # Helper-declared testState() tests keep their spec loader lines on 1-shard forced lists too.
        helper_tests = listed_tests(_helper_report())
        helper_plan = plan_shards(tests=helper_tests, timings=None, shards=1, force_list=True)
        self.assertEqual(helper_plan["mode"], "list")
        selected = sorted(t["key"] for t in helper_tests if test_list_matches(helper_plan["shards"][0]["lines"], t))
        self.assertEqual(selected, sorted(helper_plan["shards"][0]["ids"]))

    def test_bad_usage_exits_64(self) -> None:
        self.assertEqual(self.cli(["plan", "--list"])["code"], 64)
        self.assertEqual(self.cli(["nonsense"])["code"], 64)
        self.assertEqual(self.cli(["plan", "--list", "x", "--shard", "3", "--shards", "2", "--out", "o"])["code"], 64)


if __name__ == "__main__":
    unittest.main()
