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
from tools.lib.workflow_yaml import (  # noqa: E402
    MappingNode,
    ScalarNode,
    SequenceNode,
    mapping_get,
    parse_workflow_yaml,
)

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
        self.assertEqual(len(main_plan["browser-matrix"]["label"]), 8 + 6 + 6)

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
        self.assertEqual(len(daily["browser-matrix"]["label"]), 12)

        engines_only = plan_lanes(ref="refs/heads/release/0.3.8", event="engines", selection=NONE_SELECTED)
        self.assertEqual(engines_only["lanes"]["engines"], "run")
        self.assertEqual(engines_only["lanes"]["test-host"], "skip")
        self.assertEqual(len(engines_only["browser-matrix"]["label"]), 12)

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
            "php": {"result": "success", "outputs": {"php": "success", "runtime-export": "skipped"}},
            "static-site": {"result": "skipped"},
            "fresh-install": {"result": "skipped"},
            "docker-install": {"result": "skipped"},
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

        missing_php_outputs = evaluate_verdict(
            plan=plan,
            needs={**passing_needs, "php": {"result": "success"}},
            event="push",
        )
        self.assertFalse(missing_php_outputs["ok"])
        self.assertRegex("\n".join(missing_php_outputs["failures"]), r"Kit PHP expected success, got missing")

        both_plan = plan_lanes(
            ref="refs/heads/feat/example",
            event="push",
            selection={**NONE_SELECTED, "php": True, "runtime-export": True},
        )
        both_ok = evaluate_verdict(
            plan=both_plan,
            needs={
                **passing_needs,
                "quick": {"result": "success", "outputs": {"tools": "success", "contrast": "skipped", "workflows": "skipped"}},
                "php": {"result": "success", "outputs": {"php": "success", "runtime-export": "success"}},
            },
            event="push",
        )
        self.assertTrue(both_ok["ok"], "\n".join(both_ok["failures"]))

        rt_failed = evaluate_verdict(
            plan=both_plan,
            needs={
                **passing_needs,
                "quick": {"result": "success", "outputs": {"tools": "success", "contrast": "skipped", "workflows": "skipped"}},
                "php": {"result": "failure", "outputs": {"php": "success", "runtime-export": "failure"}},
            },
            event="push",
        )
        self.assertFalse(rt_failed["ok"])
        self.assertRegex("\n".join(rt_failed["failures"]), r"Runtime export expected success, got failure")

        rt_only_plan = plan_lanes(
            ref="refs/heads/feat/example",
            event="push",
            selection={**NONE_SELECTED, "runtime-export": True},
        )
        rt_only_ok = evaluate_verdict(
            plan=rt_only_plan,
            needs={
                **passing_needs,
                "quick": {"result": "success", "outputs": {"tools": "success", "contrast": "skipped", "workflows": "skipped"}},
                "php": {"result": "success", "outputs": {"php": "skipped", "runtime-export": "success"}},
            },
            event="push",
        )
        self.assertTrue(rt_only_ok["ok"], "\n".join(rt_only_ok["failures"]))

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
            "fresh-install": {"result": "success"},
            "docker-install": {"result": "success"},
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
        selection = {**NONE_SELECTED, "lint-kit": True, "php": True, "test-host": True, "fresh-install": True}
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
        self.assertEqual(plan["lanes"]["fresh-install"], "skip", "uninstalled recipe edit skips fresh-install on feature branch")
        self.assertEqual(plan["browser-scope"]["mode"], "targeted")
        self.assertEqual(plan["browser-scope"]["shards"], 1)
        self.assertEqual(plan["browser-matrix"]["label"], ["Toolkit browser verification (chromium 1/1)"])
        self.assertEqual(
            plan["browser-config"]["Toolkit browser verification (chromium 1/1)"]["mode"],
            "targeted",
        )

        # Targeted scoping and fresh-install closure skip also apply on dev pushes (dev runs full nightly + on release/*).
        dev_plan = plan_lanes(
            ref="refs/heads/dev",
            event="push",
            selection=selection,
            browser_scope=scope,
        )
        self.assertFalse(dev_plan["fullSuiteRequired"])
        self.assertEqual(dev_plan["lanes"]["test-host"], "run")
        self.assertEqual(dev_plan["lanes"]["fresh-install"], "skip")
        self.assertEqual(dev_plan["browser-scope"]["mode"], "targeted")
        self.assertEqual(dev_plan["browser-scope"]["shards"], 1)

    def test_main_release_dispatch_and_engines_always_force_full_suite_and_fresh_install(self) -> None:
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
                "\n".join(f"{lane}={'true' if lane in ('test-host', 'fresh-install') else 'false'}" for lane in LANES if lane != "engines")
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
            parsed_scope = json.loads(out_lines["browser-scope"])
            self.assertEqual(parsed_scope["mode"], "targeted")
            self.assertEqual(parsed_scope["shards"], 2)
            summary_text = summary.read_text(encoding="utf-8")
            self.assertIn("`browser-scope`: `targeted` (2 Chromium shards)", summary_text)
            self.assertIn("`fresh-install-closure`: skipped (closure)", summary_text)

    def test_ci_workflow_runs_base_branch_edits_and_ignores_metadata_only_edits(self) -> None:
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        doc = parse_workflow_yaml(ci_text, file=".github/workflows/ci.yml", allow_aliases=False)
        self.assertFalse(doc.fatal, f"Failed to parse ci.yml: {doc.problems}")
        self.assertIsInstance(doc.root, MappingNode)
        assert isinstance(doc.root, MappingNode)

        def unwrap_expr(raw: str) -> str:
            text = raw.strip()
            if text.startswith("${{") and text.endswith("}}"):
                return text[3:-2].strip()
            return text

        def scalar(mapping: MappingNode, key: str) -> str:
            node = mapping_get(mapping, key)
            self.assertIsInstance(node, ScalarNode, f"missing scalar {key}")
            assert isinstance(node, ScalarNode)
            return unwrap_expr(node.value)

        on_node = mapping_get(doc.root, "on")
        self.assertIsInstance(on_node, MappingNode)
        assert isinstance(on_node, MappingNode)
        pr_node = mapping_get(on_node, "pull_request")
        self.assertIsInstance(pr_node, MappingNode)
        assert isinstance(pr_node, MappingNode)
        pr_types_node = mapping_get(pr_node, "types")
        self.assertIsInstance(pr_types_node, SequenceNode)
        assert isinstance(pr_types_node, SequenceNode)
        pr_types = [item.value for item in pr_types_node.value if isinstance(item, ScalarNode)]
        self.assertIn("edited", pr_types)

        concurrency_node = mapping_get(doc.root, "concurrency")
        self.assertIsInstance(concurrency_node, MappingNode)
        assert isinstance(concurrency_node, MappingNode)
        group_expr = scalar(concurrency_node, "group")

        jobs_node = mapping_get(doc.root, "jobs")
        self.assertIsInstance(jobs_node, MappingNode)
        assert isinstance(jobs_node, MappingNode)

        def job_map(job_id: str) -> MappingNode:
            node = mapping_get(jobs_node, job_id)
            self.assertIsInstance(node, MappingNode, f"missing job {job_id}")
            assert isinstance(node, MappingNode)
            return node

        changes_if = scalar(job_map("changes"), "if")
        quick_if = scalar(job_map("quick"), "if")
        result_job = job_map("result")
        result_if = scalar(result_job, "if")
        result_name = scalar(result_job, "name")

        result_steps_node = mapping_get(result_job, "steps")
        self.assertIsInstance(result_steps_node, SequenceNode)
        assert isinstance(result_steps_node, SequenceNode)
        result_steps = [step for step in result_steps_node.value if isinstance(step, MappingNode)]
        skipped_note_step = next(
            (s for s in result_steps if isinstance(mapping_get(s, "id"), ScalarNode) and mapping_get(s, "id").value == "skipped-note"),
            None,
        )
        checkout_step = next(
            (
                s
                for s in result_steps
                if isinstance(mapping_get(s, "uses"), ScalarNode)
                and mapping_get(s, "uses").value.startswith("actions/checkout@")
            ),
            None,
        )
        finish_step = next(
            (s for s in result_steps if isinstance(mapping_get(s, "id"), ScalarNode) and mapping_get(s, "id").value == "finish"),
            None,
        )
        self.assertIsNotNone(skipped_note_step, "result job must record why skipped pull_request runs exit early")
        self.assertIsNotNone(checkout_step, "result job must contain actions/checkout step")
        self.assertIsNotNone(finish_step, "result job must contain finish step")
        assert skipped_note_step is not None and checkout_step is not None and finish_step is not None
        skipped_note_if = scalar(skipped_note_step, "if")
        checkout_if = scalar(checkout_step, "if")
        finish_if = scalar(finish_step, "if")

        def eval_gha_expr(expr: str, ctx: dict[str, object], *, cancelled: bool = False) -> object:
            tokens: list[tuple[str, str]] = []
            i = 0
            n = len(expr)
            while i < n:
                ch = expr[i]
                if ch.isspace():
                    i += 1
                elif expr[i : i + 2] in ("&&", "||", "==", "!="):
                    tokens.append(("OP", expr[i : i + 2]))
                    i += 2
                elif ch in "()!,":
                    tokens.append((ch, ch))
                    i += 1
                elif ch == "'":
                    j = i + 1
                    buf: list[str] = []
                    while j < n:
                        if expr[j] == "'":
                            if j + 1 < n and expr[j + 1] == "'":
                                buf.append("'")
                                j += 2
                                continue
                            break
                        buf.append(expr[j])
                        j += 1
                    tokens.append(("STR", "".join(buf)))
                    i = j + 1
                else:
                    j = i
                    while j < n and (expr[j].isalnum() or expr[j] in "._-"):
                        j += 1
                    tokens.append(("IDENT", expr[i:j]))
                    i = j

            pos = 0

            def peek() -> tuple[str, str] | None:
                return tokens[pos] if pos < len(tokens) else None

            def consume(expected: str | None = None) -> tuple[str, str]:
                nonlocal pos
                tok = tokens[pos]
                if expected is not None and tok[0] != expected and tok[1] != expected:
                    raise AssertionError(f"expected {expected}, got {tok}")
                pos += 1
                return tok

            def truthy(val: object) -> bool:
                return bool(val)

            def lookup(path: str) -> object:
                if path == "null":
                    return None
                if path == "true":
                    return True
                if path == "false":
                    return False
                cur: object = ctx
                for part in path.split("."):
                    if isinstance(cur, dict) and part in cur:
                        cur = cur[part]
                    else:
                        return None
                return cur

            def parse_or() -> object:
                left = parse_and()
                while peek() == ("OP", "||"):
                    consume()
                    right = parse_and()
                    left = left if truthy(left) else right
                return left

            def parse_and() -> object:
                left = parse_eq()
                while peek() == ("OP", "&&"):
                    consume()
                    right = parse_eq()
                    left = right if truthy(left) else left
                return left

            def parse_eq() -> object:
                left = parse_unary()
                while peek() in (("OP", "=="), ("OP", "!=")):
                    op = consume()[1]
                    right = parse_unary()
                    left = (left == right) if op == "==" else (left != right)
                return left

            def parse_unary() -> object:
                if peek() == ("!", "!"):
                    consume()
                    return not truthy(parse_unary())
                return parse_primary()

            def parse_primary() -> object:
                tok = consume()
                if tok[0] == "(":
                    val = parse_or()
                    consume(")")
                    return val
                if tok[0] == "STR":
                    return tok[1]
                if tok[0] == "IDENT":
                    if peek() == ("(", "("):
                        consume("(")
                        args: list[object] = []
                        if peek() != (")", ")"):
                            args.append(parse_or())
                            while peek() == (",", ","):
                                consume(",")
                                args.append(parse_or())
                        consume(")")
                        if tok[1] == "always":
                            return True
                        if tok[1] == "cancelled":
                            return cancelled
                        if tok[1] == "format":
                            out = str(args[0])
                            for idx, arg in enumerate(args[1:]):
                                out = out.replace(f"{{{idx}}}", "" if arg is None else str(arg))
                            return out
                        raise AssertionError(f"unsupported function {tok[1]}")
                    return lookup(tok[1])
                raise AssertionError(f"unexpected token {tok}")

            val = parse_or()
            self.assertEqual(pos, len(tokens), f"unparsed tokens in {expr!r}")
            return val

        repo = "minspec/uxor"
        cases = (
            # (label, head_repo, action, changes, expected_run, expected_result_name, expected_group)
            ("same-repo opened", repo, "opened", {}, False, "CI result (push runs separately)", "ci-refs/pull/42/merge"),
            ("same-repo synchronize", repo, "synchronize", {}, False, "CI result (push runs separately)", "ci-refs/pull/42/merge"),
            ("same-repo title edit", repo, "edited", {"title": {"from": "old"}}, False, "CI result (metadata edit only)", "ci-metadata-edit-refs/pull/42/merge"),
            ("same-repo body edit", repo, "edited", {"body": {"from": "old"}}, False, "CI result (metadata edit only)", "ci-metadata-edit-refs/pull/42/merge"),
            ("same-repo base edit", repo, "edited", {"base": {"ref": {"from": "dev"}}}, True, "CI result", "ci-refs/pull/42/merge"),
            ("fork opened", "contributor/uxor", "opened", {}, True, "CI result", "ci-refs/pull/42/merge"),
            ("fork synchronize", "contributor/uxor", "synchronize", {}, True, "CI result", "ci-refs/pull/42/merge"),
            ("fork title edit", "contributor/uxor", "edited", {"title": {"from": "old"}}, False, "CI result (metadata edit only)", "ci-metadata-edit-refs/pull/42/merge"),
            ("fork body edit", "contributor/uxor", "edited", {"body": {"from": "old"}}, False, "CI result (metadata edit only)", "ci-metadata-edit-refs/pull/42/merge"),
            ("fork base edit", "contributor/uxor", "edited", {"base": {"ref": {"from": "dev"}}}, True, "CI result", "ci-refs/pull/42/merge"),
        )
        for label, head_repo, action, changes, expected_run, expected_name, expected_group in cases:
            ctx = {
                "github": {
                    "event_name": "pull_request",
                    "repository": repo,
                    "ref": "refs/pull/42/merge",
                    "event": {
                        "action": action,
                        "changes": changes,
                        "pull_request": {"head": {"repo": {"full_name": head_repo}}},
                    },
                },
                "inputs": {"daily": False, "engines": False, "engines_only": False},
            }
            self.assertEqual(bool(eval_gha_expr(changes_if, ctx)), expected_run, f"{label}: changes.if")
            self.assertEqual(bool(eval_gha_expr(quick_if, ctx)), expected_run, f"{label}: quick.if")
            self.assertTrue(
                bool(eval_gha_expr(result_if, ctx)),
                f"{label}: result.if must run so GitHub evaluates result.name instead of showing the raw expression",
            )
            self.assertEqual(bool(eval_gha_expr(skipped_note_if, ctx)), not expected_run, f"{label}: skipped-note.if")
            self.assertFalse(bool(eval_gha_expr(skipped_note_if, ctx, cancelled=True)), f"{label}: skipped-note.if when cancelled")
            self.assertEqual(bool(eval_gha_expr(checkout_if, ctx)), expected_run, f"{label}: checkout.if")
            self.assertEqual(bool(eval_gha_expr(finish_if, ctx)), expected_run, f"{label}: finish.if")
            self.assertEqual(eval_gha_expr(result_name, ctx), expected_name, f"{label}: result.name")
            self.assertEqual(eval_gha_expr(group_expr, ctx), expected_group, f"{label}: concurrency.group")

        non_pr_cases = (
            ("push", "push", "refs/heads/dev", {"daily": False, "engines_only": False}, True, "CI result"),
            ("schedule", "schedule", "refs/heads/main", {"daily": False, "engines_only": False}, False, "CI result"),
            ("dispatch full", "workflow_dispatch", "refs/heads/dev", {"daily": False, "engines_only": False}, True, "CI result"),
            ("dispatch daily on dev", "workflow_dispatch", "refs/heads/dev", {"daily": True, "engines_only": False}, True, "CI result (daily)"),
            ("dispatch engines only", "workflow_dispatch", "refs/heads/dev", {"daily": False, "engines_only": True}, True, "CI result (engines only)"),
        )
        for label, event_name, ref, inputs, expected_result_run, expected_name in non_pr_cases:
            ctx = {
                "github": {"event_name": event_name, "repository": repo, "ref": ref, "event": {}},
                "inputs": inputs,
            }
            self.assertEqual(bool(eval_gha_expr(result_if, ctx)), expected_result_run, f"{label}: result.if")
            self.assertFalse(bool(eval_gha_expr(skipped_note_if, ctx)), f"{label}: skipped-note.if")
            self.assertEqual(bool(eval_gha_expr(checkout_if, ctx)), True, f"{label}: checkout.if")
            self.assertEqual(bool(eval_gha_expr(finish_if, ctx)), True, f"{label}: finish.if")
            self.assertEqual(eval_gha_expr(result_name, ctx), expected_name, f"{label}: result.name")


if __name__ == "__main__":
    unittest.main()
