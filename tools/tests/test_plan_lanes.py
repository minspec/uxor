"""The cases of tools/ci/plan_lanes.py: CI lane planning and verdict evaluation.

Run: python3 -m unittest tools/tests/test_plan_lanes.py
"""

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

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
