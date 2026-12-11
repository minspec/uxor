"""The cases of tools/ci/plan_lanes.py: CI lane planning and verdict evaluation.

Run: python3 -m unittest tools/tests/test_plan_lanes.py
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from tools.ci.plan_lanes import LANES, evaluate_verdict, parse_selection, plan_lanes  # noqa: E402

NONE_SELECTED = {lane: False for lane in LANES if lane != "engines"}


class PlanLanesTest(unittest.TestCase):
    def test_release_branches_main_pushes_and_prs_targeting_main_run_every_lane_fresh(self) -> None:
        for params in (
            {"ref": "refs/heads/main", "event": "push", "selection": NONE_SELECTED},
            {"ref": "refs/heads/release/0.3.8", "event": "push", "selection": NONE_SELECTED},
            {"ref": "refs/pull/99/merge", "base_ref": "main", "event": "pull_request", "selection": NONE_SELECTED},
        ):
            plan = plan_lanes(**params)
            self.assertTrue(plan["releaseTarget"])
            for lane in LANES:
                if lane == "engines":
                    continue
                self.assertEqual(plan["lanes"][lane], "run", f"{params['ref']}: {lane} must run fresh")
            self.assertEqual(plan["importmap"], "run")
            self.assertEqual(plan["browsers"], "run")
            self.assertNotIn("reuse", plan["lanes"].values(), "no lane is ever reused")

        main_plan = plan_lanes(ref="refs/heads/main", event="push", selection=NONE_SELECTED)
        self.assertEqual(main_plan["lanes"]["engines"], "run", "main push runs Firefox and WebKit fresh")
        self.assertEqual(len(main_plan["browser-matrix"]["label"]), 8 + 3 + 3)

        release_branch_plan = plan_lanes(ref="refs/heads/release/0.3.8", event="push", selection=NONE_SELECTED)
        self.assertEqual(release_branch_plan["lanes"]["test-host"], "run")
        self.assertEqual(len(release_branch_plan["browser-matrix"]["label"]), 8)

    def test_feature_branches_and_dev_run_only_selected_lanes_fresh_with_zero_reuse(self) -> None:
        selection = parse_selection(
            "\n".join(
                [
                    "lint-kit=false",
                    "php=true",
                    "static-site=false",
                    "runtime-export=false",
                    "fresh-install=false",
                    "contrast=true",
                    "test-host=false",
                    "workflows=false",
                    "prod-image=false",
                ]
            )
        )
        plan = plan_lanes(ref="refs/heads/feat/example", event="push", selection=selection)
        self.assertFalse(plan["releaseTarget"])
        self.assertEqual(plan["lanes"]["php"], "run")
        self.assertEqual(plan["lanes"]["contrast"], "run")
        self.assertEqual(plan["lanes"]["test-host"], "skip")
        self.assertEqual(plan["lanes"]["engines"], "skip")
        self.assertEqual(plan["importmap"], "run", "php needs importmap")
        self.assertEqual(plan["browsers"], "skip")
        self.assertEqual(plan["browser-matrix"]["label"], [])

    def test_daily_run_on_dev_and_engines_only_dispatch_select_engines_with_expected_shards(self) -> None:
        daily = plan_lanes(
            ref="refs/heads/dev",
            event="daily",
            selection={**NONE_SELECTED, "fresh-install": True},
        )
        self.assertEqual(daily["lanes"]["fresh-install"], "run")
        self.assertEqual(daily["lanes"]["engines"], "run")
        self.assertEqual(daily["lanes"]["test-host"], "skip")
        self.assertEqual(daily["importmap"], "run")
        self.assertEqual(len(daily["browser-matrix"]["label"]), 6)

        engines_only = plan_lanes(ref="refs/heads/release/0.3.8", event="engines", selection=NONE_SELECTED)
        self.assertEqual(engines_only["lanes"]["engines"], "run")
        self.assertEqual(engines_only["lanes"]["test-host"], "skip")
        self.assertEqual(len(engines_only["browser-matrix"]["label"]), 8)

    def test_verdict_passes_when_selected_lanes_succeeded_and_fails_closed_otherwise(self) -> None:
        plan = plan_lanes(
            ref="refs/heads/feat/example",
            event="push",
            selection={**NONE_SELECTED, "php": True, "contrast": True},
        )
        passing_needs = {
            "changes": {"result": "success"},
            "quick": {"result": "success", "outputs": {"tools": "success", "contrast": "success", "workflows": "skipped"}},
            "importmap": {"result": "success"},
            "lint-kit": {"result": "skipped"},
            "php": {"result": "success"},
            "static-site": {"result": "skipped"},
            "runtime-export": {"result": "skipped"},
            "fresh-install": {"result": "skipped"},
            "docker-install": {"result": "skipped"},
            "prod-image": {"result": "skipped"},
            "test-host": {"result": "skipped"},
        }
        ok = evaluate_verdict(plan=plan, needs=passing_needs, event="push")
        self.assertTrue(ok["ok"], "\n".join(ok["failures"]))

        skipped_selected = evaluate_verdict(
            plan=plan,
            needs={**passing_needs, "php": {"result": "skipped"}},
            event="push",
        )
        self.assertFalse(skipped_selected["ok"])
        self.assertRegex("\n".join(skipped_selected["failures"]), r"Kit PHP expected success, got skipped")

        failed_quick = evaluate_verdict(
            plan=plan,
            needs={
                **passing_needs,
                "quick": {"result": "success", "outputs": {"tools": "success", "contrast": "failure", "workflows": "skipped"}},
            },
            event="push",
        )
        self.assertFalse(failed_quick["ok"])
        self.assertRegex("\n".join(failed_quick["failures"]), r"Contrast expected success, got failure")

    def test_daily_verdict_exports_engines_status_and_report_for_dev_engines_issue(self) -> None:
        plan = plan_lanes(
            ref="refs/heads/dev",
            event="daily",
            selection={**NONE_SELECTED, "fresh-install": True},
        )
        base_needs = {
            "changes": {"result": "success"},
            "quick": {"result": "success", "outputs": {"tools": "success", "contrast": "skipped", "workflows": "skipped"}},
            "importmap": {"result": "success"},
            "lint-kit": {"result": "skipped"},
            "php": {"result": "skipped"},
            "static-site": {"result": "skipped"},
            "runtime-export": {"result": "skipped"},
            "fresh-install": {"result": "success"},
            "docker-install": {"result": "success"},
            "prod-image": {"result": "skipped"},
            "test-host": {"result": "success"},
        }
        passed = evaluate_verdict(plan=plan, needs=base_needs, event="daily")
        self.assertTrue(passed["ok"])
        self.assertEqual(passed["enginesStatus"], "passed")

        failed = evaluate_verdict(
            plan=plan,
            needs={**base_needs, "test-host": {"result": "failure"}},
            event="daily",
        )
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["enginesStatus"], "failed")

    def test_feature_branch_targeted_browser_scope_and_fresh_install_closure_skip(self) -> None:
        selection = {**NONE_SELECTED, "lint-kit": True, "php": True, "test-host": True, "fresh-install": True, "prod-image": True}
        scope = {
            "mode": "targeted",
            "shards": 1,
            "reason": "targeted (recipes=pricing-table; closure=1; preview=1; ~52.4s serial -> 1 shard)",
            "changed_recipes": ["pricing-table"],
            "code_closure": ["pricing-table"],
            "preview_recipes": ["pricing-table"],
            "readme_only_recipes": [],
            "readme_example_recipes": ["pricing-table"],
            "screenshot_recipes": [],
            "direct_specs": [],
            "include_baselines": False,
            "include_smoke": True,
            "skip_fresh_install": True,
            "fresh_install_reason": "only uninstalled recipe implementation/test files changed (pricing-table)",
        }
        plan = plan_lanes(
            ref="refs/heads/feat/pricing-tweak",
            event="push",
            selection=selection,
            browser_scope=scope,
        )
        self.assertFalse(plan["fullSuiteRequired"])
        self.assertEqual(plan["lanes"]["test-host"], "run")
        self.assertEqual(plan["lanes"]["prod-image"], "run", "prod-image stays enabled on recipe PRs")
        self.assertEqual(plan["lanes"]["fresh-install"], "skip", "uninstalled recipe edit skips fresh-install on feature branch")
        self.assertEqual(plan["browser-scope"]["mode"], "targeted")
        self.assertEqual(plan["browser-scope"]["shards"], 1)
        self.assertEqual(plan["browser-matrix"]["label"], ["Toolkit browser verification (chromium 1/1)"])
        self.assertEqual(
            plan["browser-config"]["Toolkit browser verification (chromium 1/1)"]["mode"],
            "targeted",
        )

    def test_dev_main_release_dispatch_and_engines_always_force_full_suite_and_fresh_install(self) -> None:
        selection = {**NONE_SELECTED, "test-host": True, "fresh-install": True}
        targeted_scope = {
            "mode": "targeted",
            "shards": 1,
            "reason": "targeted",
            "changed_recipes": ["pricing-table"],
            "code_closure": ["pricing-table"],
            "preview_recipes": ["pricing-table"],
            "skip_fresh_install": True,
            "fresh_install_reason": "only uninstalled recipe changed",
        }
        for label, params in (
            ("dev push", {"ref": "refs/heads/dev", "event": "push"}),
            ("main push", {"ref": "refs/heads/main", "event": "push"}),
            ("release branch", {"ref": "refs/heads/release/0.4.0", "event": "push"}),
            ("PR to main", {"ref": "refs/pull/42/merge", "base_ref": "main", "event": "pull_request"}),
            ("workflow_dispatch", {"ref": "refs/heads/feat/x", "event": "dispatch"}),
            ("engines requested", {"ref": "refs/heads/feat/x", "event": "push", "engines": True}),
            ("every-push engines", {"ref": "refs/heads/feat/x", "event": "push", "engines_on": "every-push"}),
        ):
            plan = plan_lanes(selection=selection, browser_scope=targeted_scope, **params)
            self.assertTrue(plan["fullSuiteRequired"], label)
            self.assertEqual(plan["lanes"]["fresh-install"], "run", f"{label}: fresh-install must run unconditionally")
            self.assertEqual(plan["browser-scope"]["mode"], "full", f"{label}: browser mode must be full")
            self.assertEqual(plan["browser-scope"]["shards"], 8, f"{label}: full Chromium shards stay at 8")
            chromium_labels = [lbl for lbl in plan["browser-matrix"]["label"] if "(chromium " in lbl]
            self.assertEqual(len(chromium_labels), 8, label)
            for lbl in plan["browser-matrix"]["label"]:
                self.assertEqual(plan["browser-config"][lbl]["mode"], "full", f"{label}: {lbl}")

    def test_invalid_browser_scope_fails_closed_to_full_shards(self) -> None:
        selection = {**NONE_SELECTED, "test-host": True, "fresh-install": True}
        for bad_shards in (True, False, 0, -1, 4, "1", None):
            plan = plan_lanes(
                ref="refs/heads/feat/x",
                event="push",
                selection=selection,
                browser_scope={"mode": "targeted", "shards": bad_shards, "skip_fresh_install": False},
            )
            self.assertEqual(plan["browser-scope"]["mode"], "full", f"shards={bad_shards!r}")
            self.assertEqual(len(plan["browser-matrix"]["label"]), 8, f"shards={bad_shards!r}")

    def test_cli_plan_emits_browser_scope_and_closure_summary(self) -> None:
        with tempfile.TemporaryDirectory(prefix="plan-lanes-") as tmp:
            tmp_dir = Path(tmp)
            sel = tmp_dir / "jobs"
            sel.write_text(
                "\n".join(f"{lane}={'true' if lane in ('test-host', 'fresh-install', 'prod-image') else 'false'}" for lane in LANES if lane != "engines")
                + "\n",
                encoding="utf-8",
            )
            scope = tmp_dir / "scope.json"
            scope.write_text(
                json.dumps(
                    {
                        "mode": "targeted",
                        "shards": 2,
                        "reason": "targeted (recipes=alert; closure=13; preview=13; ~223.2s serial -> 2 shards)",
                        "changed_recipes": ["alert"],
                        "code_closure": ["alert"],
                        "preview_recipes": ["alert"],
                        "skip_fresh_install": True,
                        "fresh_install_reason": "uninstalled test case",
                    }
                ),
                encoding="utf-8",
            )
            gh_out = tmp_dir / "gh_out"
            summary = tmp_dir / "summary.md"
            run = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(REPO_ROOT / "tools/ci/plan_lanes.py"),
                    "plan",
                    "--ref",
                    "refs/heads/feat/alert",
                    "--base-ref",
                    "dev",
                    "--event",
                    "push",
                    "--selection",
                    str(sel),
                    "--browser-scope",
                    str(scope),
                    "--github-output",
                    str(gh_out),
                    "--summary",
                    str(summary),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            out_lines = dict(line.split("=", 1) for line in gh_out.read_text(encoding="utf-8").splitlines() if "=" in line)
            self.assertEqual(out_lines["fresh-install"], "skip")
            self.assertEqual(out_lines["prod-image"], "run")
            parsed_scope = json.loads(out_lines["browser-scope"])
            self.assertEqual(parsed_scope["mode"], "targeted")
            self.assertEqual(parsed_scope["shards"], 2)
            summary_text = summary.read_text(encoding="utf-8")
            self.assertIn("`browser-scope`: `targeted` (2 Chromium shards)", summary_text)
            self.assertIn("`fresh-install-closure`: skipped (closure)", summary_text)

    def test_ci_workflow_runs_base_branch_edits_and_ignores_metadata_only_edits(self) -> None:
        ci_yaml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertRegex(ci_yaml, r"types:\s*\[[^\]]*\bedited\b[^\]]*\]")
        self.assertIn("github.event.action == 'edited' && github.event.changes.base == null && format('ci-metadata-edit-{0}', github.ref)", ci_yaml)
        self.assertIn("github.event.action == 'edited' && github.event.changes.base == null && 'CI result (metadata edit only)'", ci_yaml)
        self.assertEqual(
            ci_yaml.count("(github.event.action != 'edited' || github.event.changes.base != null)"),
            3,
            "changes, quick, and result must all allow base-branch edits and skip metadata-only edits",
        )


if __name__ == "__main__":
    unittest.main()
