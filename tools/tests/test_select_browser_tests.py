"""Unit and integration tests for tools/ci/select_browser_tests.py:
2-layer reverse dependency graph across all 89 recipes, fail-closed fallbacks,
Playwright JSON --list filtering with zero-test guards, 1-shard shard_plan.py
integration, feature-branch fresh-install closure scoping, and ci.yml trust boundary.

Run: python3 -I -B -m unittest tools/tests/test_select_browser_tests.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

import tools.ci.select_browser_tests as _sbt  # noqa: E402
from tools.ci.select_browser_tests import (  # noqa: E402
    _build_dynamic_spec_map,
    _match_test,
    _parse_timing_key,
    _runnable_spec_paths,
    _scan_js_tokens,
    _scan_php_tokens,
    _strip_twig_comments,
    build_dependency_graph,
    compute_fresh_install_closure,
    compute_impact,
    compute_scope,
    filter_playwright_list,
    format_local_hint,
    loads_strict_json,
    parse_name_status,
)
from tools.ci.shard_plan import listed_tests  # noqa: E402
from tools.tests.workflow_step import step_in  # noqa: E402

SCRIPT = REPO_ROOT / "tools/ci/select_browser_tests.py"
SHARD_PLAN_SCRIPT = REPO_ROOT / "tools/ci/shard_plan.py"


def _spec_entry(file_name: str, title: str, project: str = "smoke") -> dict:
    return {
        "title": title,
        "file": file_name,
        "line": 10,
        "column": 5,
        "id": f"{file_name}:{title}",
        "tests": [{"projectName": project, "projectId": project, "results": []}],
    }


def _file_suite(file_name: str, *, specs: list[dict] | None = None, suites: list[dict] | None = None) -> dict:
    return {
        "title": file_name,
        "file": file_name,
        "line": 0,
        "column": 0,
        "specs": specs or [],
        "suites": suites or [],
    }


def _group_suite(file_name: str, title: str, *, specs: list[dict] | None = None, suites: list[dict] | None = None) -> dict:
    return {
        "title": title,
        "file": file_name,
        "line": 1,
        "column": 1,
        "specs": specs or [],
        "suites": suites or [],
    }


def _realistic_playwright_list() -> dict:
    """Realistic Playwright `--list --reporter=json` fixture covering all spec shapes."""
    return {
        "config": {"rootDir": "/runner/work/uxor/uxor", "version": "1.65.1"},
        "errors": [],
        "suites": [
            _file_suite(
                "tests/e2e/examples/examples.spec.ts",
                specs=[
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "accordion/default light", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "accordion/default dark", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "faq-section/default light", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "spinner/default light", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "button/default light", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "pricing-table/default light", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "modal/default light", "examples"),
                    _spec_entry("tests/e2e/examples/examples.spec.ts", "chart/default light", "examples"),
                ],
            ),
            _file_suite(
                "tests/e2e/examples/fit.spec.ts",
                suites=[
                    _group_suite(
                        "tests/e2e/examples/fit.spec.ts",
                        "a phone, 390px wide",
                        specs=[
                            _spec_entry("tests/e2e/examples/fit.spec.ts", "the README example accordion/default fits", "examples"),
                            _spec_entry("tests/e2e/examples/fit.spec.ts", "the README example faq-section/default fits", "examples"),
                            _spec_entry("tests/e2e/examples/fit.spec.ts", "the README example pricing-table/default fits", "examples"),
                            _spec_entry("tests/e2e/examples/fit.spec.ts", "the README example modal/default fits", "examples"),
                        ],
                    ),
                ],
            ),
            _file_suite(
                "tests/e2e/examples/baselines.spec.ts",
                specs=[
                    _spec_entry("tests/e2e/examples/baselines.spec.ts", "every screenshot in <recipe>/tests/screenshots has a test", "examples"),
                    _spec_entry("tests/e2e/examples/baselines.spec.ts", "every layout screenshot has a page test", "examples"),
                ],
            ),
            _file_suite(
                "tests/e2e/examples/recipes/accordion.accordion.spec.ts",
                suites=[
                    _group_suite(
                        "tests/e2e/examples/recipes/accordion.accordion.spec.ts",
                        "uxor/accordion",
                        specs=[
                            _spec_entry("tests/e2e/examples/recipes/accordion.accordion.spec.ts", "toggles item", "examples"),
                        ],
                    )
                ],
            ),
            _file_suite(
                "tests/e2e/examples/recipes/modal.modal.spec.ts",
                suites=[
                    _group_suite(
                        "tests/e2e/examples/recipes/modal.modal.spec.ts",
                        "uxor/modal",
                        specs=[
                            _spec_entry("tests/e2e/examples/recipes/modal.modal.spec.ts", "closes on escape", "examples"),
                            # Helper-declared testState() test: file is fixtures.ts while loader suite is modal.modal.spec.ts.
                            _spec_entry("tests/e2e/examples/fixtures.ts", "opens on click (light)", "examples"),
                            _spec_entry("tests/e2e/examples/fixtures.ts", "opens on click (dark)", "examples"),
                        ],
                    )
                ],
            ),
            _file_suite(
                "tests/e2e/a11y.spec.ts",
                specs=[
                    _spec_entry("tests/e2e/a11y.spec.ts", "a11y /preview/accordion/default?theme=light", "smoke"),
                    _spec_entry("tests/e2e/a11y.spec.ts", "a11y /preview/faq-section/default?theme=light", "smoke"),
                    _spec_entry("tests/e2e/a11y.spec.ts", "a11y /preview/pricing-table/default?theme=light", "smoke"),
                    _spec_entry("tests/e2e/a11y.spec.ts", "a11y /preview/modal/default?theme=light", "smoke"),
                    _spec_entry("tests/e2e/a11y.spec.ts", "a11y /lab/primitives", "smoke"),
                    _spec_entry("tests/e2e/a11y.spec.ts", "a11y /lab/chart-turbo", "smoke"),
                ],
            ),
            _file_suite(
                "tests/e2e/lab.value-matrix.spec.ts",
                suites=[
                    _group_suite(
                        "tests/e2e/lab.value-matrix.spec.ts",
                        "a modal left open",
                        specs=[_spec_entry("tests/e2e/lab.value-matrix.spec.ts", "closes on back", "smoke")],
                    ),
                    _group_suite(
                        "tests/e2e/lab.value-matrix.spec.ts",
                        "a calendar in a GET form",
                        specs=[_spec_entry("tests/e2e/lab.value-matrix.spec.ts", "resets on back", "smoke")],
                    ),
                ],
            ),
            _file_suite(
                "tests/e2e/lab.primitives.spec.ts",
                suites=[
                    _group_suite(
                        "tests/e2e/lab.primitives.spec.ts",
                        "lab primitives",
                        specs=[_spec_entry("tests/e2e/lab.primitives.spec.ts", "syncs primitives", "smoke")],
                    )
                ],
            ),
            _file_suite(
                "tests/e2e/chart.spec.ts",
                specs=[_spec_entry("tests/e2e/chart.spec.ts", "renders doughnut", "smoke")],
            ),
            _file_suite(
                "tests/e2e/hostile-props.spec.ts",
                specs=[
                    _spec_entry("tests/e2e/hostile-props.spec.ts", "components drop attributes named on…, check URL attributes in any case, and render the others", "smoke"),
                    _spec_entry("tests/e2e/hostile-props.spec.ts", "the Chart falls back to its defaults for hostile type, size and table, and prints text as text", "smoke"),
                ],
            ),
            _file_suite(
                "tests/e2e/smoke.spec.ts",
                specs=[_spec_entry("tests/e2e/smoke.spec.ts", "links navigate with Turbo Drive (no full page load)", "smoke")],
            ),
        ],
    }


class SelectBrowserTestsTest(unittest.TestCase):
    _patches: list[mock._patch] = []

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        repo_real = REPO_ROOT.resolve()
        orig_build_graph = _sbt._build_graph_from_source
        orig_fresh_closure = _sbt._fresh_install_closure_from_source
        orig_dynamic_map = _sbt._build_dynamic_spec_map
        orig_load_timings = _sbt.loads_strict_json

        cached_graph = orig_build_graph(_sbt._FsSource(repo_real))
        cached_fresh = orig_fresh_closure(_sbt._FsSource(repo_real), cached_graph)
        cached_dynamic_maps: dict[tuple[frozenset[str], tuple[tuple[str, str], ...]], dict[str, frozenset[str]]] = {}
        timings_text = (repo_real / "config/ci/shard-timings.json").read_text(encoding="utf-8")
        cached_timings = orig_load_timings(timings_text)

        def _is_repo_fs(source: object) -> bool:
            return isinstance(source, _sbt._FsSource) and source.root.resolve() == repo_real

        def _memo_build_graph(source: object) -> dict:
            return cached_graph if _is_repo_fs(source) else orig_build_graph(source)

        def _memo_fresh_closure(source: object, graph: dict) -> set[str]:
            return set(cached_fresh) if _is_repo_fs(source) and graph is cached_graph else orig_fresh_closure(source, graph)

        def _memo_dynamic_map(root: Path, recipes: set[str], ctrl_owner: dict[str, str]) -> dict[str, frozenset[str]]:
            if Path(root).resolve() != repo_real:
                return orig_dynamic_map(root, recipes, ctrl_owner)
            key = (frozenset(recipes), tuple(sorted(ctrl_owner.items())))
            cached = cached_dynamic_maps.get(key)
            if cached is None:
                cached = orig_dynamic_map(root, recipes, ctrl_owner)
                cached_dynamic_maps[key] = cached
            return dict(cached)

        def _memo_load_timings(raw: str) -> object:
            return cached_timings if raw == timings_text else orig_load_timings(raw)

        cls._patches = [
            mock.patch.object(_sbt, "_build_graph_from_source", side_effect=_memo_build_graph),
            mock.patch.object(_sbt, "_fresh_install_closure_from_source", side_effect=_memo_fresh_closure),
            mock.patch.object(_sbt, "_build_dynamic_spec_map", side_effect=_memo_dynamic_map),
            mock.patch.object(_sbt, "loads_strict_json", side_effect=_memo_load_timings),
        ]
        for patcher in cls._patches:
            patcher.start()

    @classmethod
    def tearDownClass(cls) -> None:
        for patcher in reversed(cls._patches):
            patcher.stop()
        cls._patches = []
        super().tearDownClass()

    def test_live_dependency_graph_catches_hidden_code_edges_and_preserves_1_hop_readme_boundary(self) -> None:
        graph = build_dependency_graph(REPO_ROOT)
        self.assertGreaterEqual(len(graph["recipes"]), 89, "discovers all kit recipes")

        # All 3 cross-recipe code edges outside manifest.json must be captured.
        self.assertIn("autocomplete", graph["code_deps"]["form-theme"], "form-theme depends on autocomplete")
        self.assertIn("sidebar", graph["code_deps"]["navbar"], "navbar depends on sidebar")
        self.assertIn("turbo", graph["code_deps"]["dashboard-home"], "dashboard-home depends on turbo")

        # Reverse code edges reflect the 3 hidden dependencies.
        self.assertIn("form-theme", graph["rev_code"]["autocomplete"])
        self.assertIn("navbar", graph["rev_code"]["sidebar"])
        self.assertIn("dashboard-home", graph["rev_code"]["turbo"])

        # JS comments mentioning `uxor-form-reset` must not create spurious edges to `layouts`.
        for recipe in ("autocomplete", "calendar", "segmented-control"):
            self.assertNotIn("layouts", graph["code_deps"][recipe], f"{recipe} must not depend on layouts via JS comments")

        # 1-hop README preview boundary on spinner: previews button + spinner, NOT button's 42+ code dependents.
        spinner_closure, spinner_preview = compute_impact(graph, ["spinner"])
        self.assertEqual(spinner_closure, ["spinner"])
        self.assertEqual(spinner_preview, ["button", "spinner"])
        for unrelated in ("modal", "accordion", "data-table", "dashboard-home"):
            self.assertNotIn(unrelated, spinner_preview)

        # Leaf recipes resolve to targeted 1-shard runs.
        for path, expected_closure in (
            ("accordion/templates/components/Accordion.html.twig", ["accordion", "faq-section"]),
            ("pricing-table/templates/components/PricingTable.html.twig", ["pricing-table"]),
            ("copy-button/templates/components/CopyButton.html.twig", ["copy-button", "settings-api-tokens"]),
            ("spinner/templates/components/Spinner.html.twig", ["spinner"]),
        ):
            scope = compute_scope(repo_root=REPO_ROOT, entries=[("M", [path])])
            self.assertEqual(scope["mode"], "targeted", path)
            self.assertEqual(scope["shards"], 1, path)
            self.assertEqual(scope["code_closure"], expected_closure, path)

        # High-fan-out recipe exceeds 650s threshold and falls back cleanly to full 8 shards.
        button_scope = compute_scope(repo_root=REPO_ROOT, entries=[("M", ["button/templates/components/Button.html.twig"])])
        self.assertEqual(button_scope["mode"], "full")
        self.assertEqual(button_scope["shards"], 8)

    def test_global_fallback_triggers_always_select_full_8_shards(self) -> None:
        fallback_cases = (
            ("foundational theme", [("M", ["theme/manifest.json"])]),
            ("foundational layouts", [("M", ["layouts/templates/layouts/app.html.twig"])]),
            ("foundational theme-toggle", [("M", ["theme-toggle/templates/components/ThemeToggle.html.twig"])]),
            ("foundational attributes", [("M", ["attributes/manifest.json"])]),
            ("global stylesheet", [("M", ["theme/assets/styles/uxor.css"])]),
            ("recipe global stylesheet", [("M", ["autocomplete/assets/styles/uxor-autocomplete.css"])]),
            ("test-host code", [("M", ["test-host/src/Controller/LabController.php"])]),
            ("shared e2e fixtures", [("M", ["tests/e2e/fixtures.ts"])]),
            ("example fixtures", [("M", ["tests/e2e/examples/fixtures.ts"])]),
            ("prepare-tests", [("M", ["tests/e2e/prepare-tests.mjs"])]),
            ("lab-pages.json", [("M", ["config/tests/lab-pages.json"])]),
            ("root manifest", [("M", ["manifest.json"])]),
            ("root kit.css", [("M", ["kit.css"])]),
            ("playwright config", [("M", ["playwright.config.ts"])]),
            ("tools script", [("M", ["tools/ci/shard_plan.py"])]),
            ("workflow file", [("M", [".github/workflows/ci.yml"])]),
            ("added recipe manifest", [("A", ["new-widget/manifest.json"])]),
            ("deleted recipe spec", [("D", ["modal/tests/modal.spec.ts"])]),
            ("renamed screenshot", [("R", ["accordion/tests/screenshots/default-light.png", "accordion/tests/screenshots/v2-light.png"])]),
            ("added snapshot png", [("A", ["accordion/tests/accordion.spec.ts-snapshots/open.png"])]),
            ("type-changed spec", [("T", ["tests/e2e/smoke.spec.ts"])]),
            ("unclassified path", [("M", ["docs/NOTES.md"])]),
            ("empty diff", []),
        )
        for label, entries in fallback_cases:
            scope = compute_scope(repo_root=REPO_ROOT, entries=entries)
            self.assertEqual(scope["mode"], "full", f"{label} must fall back to full")
            self.assertEqual(scope["shards"], 8, f"{label} must keep 8 Chromium shards")

        # --full-suite overrides an otherwise localized change.
        forced = compute_scope(
            repo_root=REPO_ROOT,
            entries=[("M", ["pricing-table/templates/components/PricingTable.html.twig"])],
            full_suite=True,
            full_reason="dev push",
        )
        self.assertEqual(forced["mode"], "full")
        self.assertEqual(forced["shards"], 8)
        self.assertFalse(forced["skip_fresh_install"])

        # Malformed --name-status returns None -> fail closed to full.
        self.assertIsNone(parse_name_status("not a valid name-status line"))
        bad_status = compute_scope(repo_root=REPO_ROOT, entries=None)
        self.assertEqual(bad_status["mode"], "full")
        self.assertEqual(bad_status["shards"], 8)
        self.assertFalse(bad_status["skip_fresh_install"])

        # Strict JSON rejects NaN/Infinity.
        with self.assertRaises(ValueError):
            loads_strict_json('{"x": NaN}')
        with self.assertRaises(ValueError):
            loads_strict_json('{"x": Infinity}')

    def test_filter_selects_exact_targeted_tests_integrates_with_1_shard_plan_and_guards_zero_matches(self) -> None:
        report = _realistic_playwright_list()

        # 1. Localized recipe edit (`accordion`) selects accordion + faq-section + lab.primitives + smoke + kit-wide hostile-props.
        acc_scope = compute_scope(repo_root=REPO_ROOT, entries=[("M", ["accordion/templates/components/Accordion.html.twig"])])
        filtered = filter_playwright_list(report=report, scope=acc_scope, repo_root=REPO_ROOT)
        keys = sorted(t["key"] for t in listed_tests(filtered["report"]))

        self.assertIn("[examples] › tests/e2e/examples/examples.spec.ts › accordion/default light", keys)
        self.assertIn("[examples] › tests/e2e/examples/examples.spec.ts › faq-section/default light", keys)
        self.assertIn("[examples] › tests/e2e/examples/fit.spec.ts › a phone, 390px wide › the README example accordion/default fits", keys)
        self.assertIn("[examples] › accordion/tests/accordion.spec.ts › uxor/accordion › toggles item", keys)
        self.assertIn("[smoke] › tests/e2e/a11y.spec.ts › a11y /preview/accordion/default?theme=light", keys)
        self.assertIn("[smoke] › tests/e2e/a11y.spec.ts › a11y /lab/primitives", keys)
        self.assertIn("[smoke] › tests/e2e/lab.primitives.spec.ts › lab primitives › syncs primitives", keys)
        self.assertIn("[smoke] › tests/e2e/smoke.spec.ts › links navigate with Turbo Drive (no full page load)", keys)
        self.assertTrue(any("hostile-props.spec.ts › components drop attributes" in k for k in keys))

        # Unrelated recipes, lab specs, and value-matrix groups are excluded.
        for excluded in ("modal/default", "chart/default", "pricing-table/default", "lab/chart-turbo", "chart.spec.ts", "lab.value-matrix.spec.ts"):
            self.assertFalse(any(excluded in k for k in keys), f"unexpected match containing {excluded}: {keys}")

        # 2. Direct spec edit (`modal/tests/modal.spec.ts`) selects ONLY modal's own + testState() tests + baselines.
        modal_spec_scope = compute_scope(repo_root=REPO_ROOT, entries=[("M", ["modal/tests/modal.spec.ts"])])
        modal_filtered = filter_playwright_list(report=report, scope=modal_spec_scope, repo_root=REPO_ROOT)
        modal_keys = sorted(t["key"] for t in listed_tests(modal_filtered["report"]))
        self.assertIn("[examples] › modal/tests/modal.spec.ts › uxor/modal › closes on escape", modal_keys)
        self.assertIn("[examples] › tests/e2e/examples/fixtures.ts › uxor/modal › opens on click (light)", modal_keys)
        self.assertIn("[examples] › tests/e2e/examples/fixtures.ts › uxor/modal › opens on click (dark)", modal_keys)
        self.assertIn("[examples] › tests/e2e/examples/baselines.spec.ts › every screenshot in <recipe>/tests/screenshots has a test", modal_keys)
        self.assertFalse(any("smoke.spec.ts" in k for k in modal_keys))
        self.assertFalse(any("accordion" in k for k in modal_keys))

        # 3. End-to-end 1-shard filter -> shard_plan.py --force-list -> shard_plan.py verify in a sparse dir (no tools/tests/).
        with tempfile.TemporaryDirectory(prefix="select-browser-e2e-") as tmp:
            tmp_dir = Path(tmp)
            all_json = tmp_dir / "all.json"
            scope_json = tmp_dir / "scope.json"
            selected_json = tmp_dir / "selected.json"
            plan_dir = tmp_dir / "plan"
            all_json.write_text(json.dumps(report), encoding="utf-8")
            scope_json.write_text(json.dumps(modal_spec_scope), encoding="utf-8")

            f_run = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SCRIPT),
                    "filter",
                    "--list",
                    str(all_json),
                    "--scope",
                    str(scope_json),
                    "--out",
                    str(selected_json),
                    "--repo-root",
                    str(tmp_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(f_run.returncode, 0, f_run.stderr)
            self.assertIn("Targeted browser selection:", f_run.stdout)

            p_run = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SHARD_PLAN_SCRIPT),
                    "plan",
                    "--list",
                    str(selected_json),
                    "--timings",
                    str(REPO_ROOT / "config/ci/shard-timings.json"),
                    "--shard",
                    "1",
                    "--shards",
                    "1",
                    "--out",
                    str(plan_dir),
                    "--force-list",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_run.returncode, 0, p_run.stderr)
            self.assertTrue((plan_dir / "shard-1.txt").is_file())

            v_run = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SHARD_PLAN_SCRIPT),
                    "verify",
                    "--plan",
                    str(plan_dir / "plan.json"),
                    "--shard",
                    "1",
                    "--list",
                    str(selected_json),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(v_run.returncode, 0, v_run.stdout + v_run.stderr)

        # 4. Zero-test fail-closed guards: missing changed recipe, missing README-only recipe, missing direct spec, empty list, errors.
        with self.assertRaisesRegex(ValueError, r"changed recipe 'nonexistent-recipe'"):
            filter_playwright_list(
                report=report,
                scope={**acc_scope, "changed_recipes": ["nonexistent-recipe"], "code_closure": ["nonexistent-recipe"], "preview_recipes": ["nonexistent-recipe"]},
                repo_root=REPO_ROOT,
            )
        with self.assertRaisesRegex(ValueError, r"README-only recipe 'ghost-widget'"):
            filter_playwright_list(
                report=report,
                scope={
                    "mode": "targeted",
                    "shards": 1,
                    "changed_recipes": [],
                    "code_closure": [],
                    "preview_recipes": [],
                    "readme_only_recipes": ["ghost-widget"],
                    "readme_example_recipes": ["ghost-widget"],
                    "screenshot_recipes": [],
                    "direct_specs": [],
                    "include_baselines": True,
                    "include_smoke": False,
                },
                repo_root=REPO_ROOT,
            )
        with self.assertRaisesRegex(ValueError, r"direct spec 'tests/e2e/missing\.spec\.ts'"):
            filter_playwright_list(
                report=report,
                scope={
                    "mode": "targeted",
                    "shards": 1,
                    "changed_recipes": [],
                    "code_closure": [],
                    "preview_recipes": [],
                    "readme_only_recipes": [],
                    "readme_example_recipes": [],
                    "screenshot_recipes": [],
                    "direct_specs": ["tests/e2e/missing.spec.ts"],
                    "include_baselines": False,
                    "include_smoke": False,
                },
                repo_root=REPO_ROOT,
            )
        with self.assertRaisesRegex(ValueError, r"Playwright reported 1 error"):
            filter_playwright_list(
                report={**report, "errors": [{"message": "SyntaxError"}]},
                scope=acc_scope,
                repo_root=REPO_ROOT,
            )

        # CLI filter exits 1 on zero-test failure.
        with tempfile.TemporaryDirectory(prefix="select-browser-zero-") as tmp:
            tmp_dir = Path(tmp)
            all_json = tmp_dir / "all.json"
            scope_json = tmp_dir / "scope.json"
            all_json.write_text(json.dumps(report), encoding="utf-8")
            scope_json.write_text(
                json.dumps(
                    {
                        "mode": "targeted",
                        "shards": 1,
                        "changed_recipes": [],
                        "code_closure": [],
                        "preview_recipes": [],
                        "readme_only_recipes": [],
                        "readme_example_recipes": [],
                        "screenshot_recipes": [],
                        "direct_specs": ["tests/e2e/nonexistent.spec.ts"],
                        "include_baselines": False,
                        "include_smoke": False,
                    }
                ),
                encoding="utf-8",
            )
            bad = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SCRIPT),
                    "filter",
                    "--list",
                    str(all_json),
                    "--scope",
                    str(scope_json),
                    "--out",
                    str(tmp_dir / "out.json"),
                    "--repo-root",
                    str(REPO_ROOT),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 1)
            self.assertIn("zero tests", bad.stderr)

    def test_fresh_install_transitive_closure_scoping(self) -> None:
        closure = set(compute_fresh_install_closure(REPO_ROOT))
        # Direct install_recipes + standalone recipes + transitive deps must be in closure.
        for installed in ("dashboard-home", "signup", "data-table", "accordion", "segmented-control", "button", "layouts", "theme", "attributes", "turbo", "sidebar"):
            self.assertIn(installed, closure, f"{installed} must be inside fresh-install closure")
        for uninstalled in ("pricing-table", "spinner", "copy-button", "modal", "tabs"):
            self.assertNotIn(uninstalled, closure, f"{uninstalled} should be outside fresh-install closure")

        # Installed recipe edit -> runs fresh-install.
        for path in (
            "accordion/templates/components/Accordion.html.twig",
            "button/templates/components/Button.html.twig",
            "segmented-control/assets/controllers/uxor_segmented_control_controller.js",
        ):
            sc = compute_scope(repo_root=REPO_ROOT, entries=[("M", [path])])
            self.assertFalse(sc["skip_fresh_install"], f"{path} is installed and must run fresh-install")

        # Uninstalled recipe template/JS/test edit on feature branch -> skips fresh-install.
        for path in (
            "pricing-table/templates/components/PricingTable.html.twig",
            "spinner/templates/components/Spinner.html.twig",
            "copy-button/assets/controllers/uxor_copy_button_controller.js",
            "modal/tests/modal.spec.ts",
        ):
            sc = compute_scope(repo_root=REPO_ROOT, entries=[("M", [path])])
            self.assertTrue(sc["skip_fresh_install"], f"{path} should skip fresh-install on feature branch")

        # Uninstalled recipe manifest.json or README.md edit -> MUST keep fresh-install running.
        for path in ("pricing-table/manifest.json", "pricing-table/README.md", "spinner/manifest.json", "spinner/README.md"):
            sc = compute_scope(repo_root=REPO_ROOT, entries=[("M", [path])])
            self.assertFalse(sc["skip_fresh_install"], f"{path} must keep fresh-install running")

        # Mixed uninstalled template + uninstalled README -> MUST keep fresh-install running.
        mixed = compute_scope(
            repo_root=REPO_ROOT,
            entries=[
                ("M", ["pricing-table/templates/components/PricingTable.html.twig"]),
                ("M", ["pricing-table/README.md"]),
            ],
        )
        self.assertFalse(mixed["skip_fresh_install"])

        # Non-M git status on uninstalled recipe -> MUST keep fresh-install running.
        added = compute_scope(repo_root=REPO_ROOT, entries=[("A", ["pricing-table/templates/components/New.html.twig"])])
        self.assertFalse(added["skip_fresh_install"])

        # --full-suite on uninstalled recipe -> MUST keep fresh-install running.
        full = compute_scope(
            repo_root=REPO_ROOT,
            entries=[("M", ["pricing-table/templates/components/PricingTable.html.twig"])],
            full_suite=True,
        )
        self.assertFalse(full["skip_fresh_install"])

    def test_planted_fault_oracle_guarantees_every_cataloged_fault_is_covered(self) -> None:
        faults = loads_strict_json((REPO_ROOT / "config/tests/planted-faults.json").read_text(encoding="utf-8"))
        timings = loads_strict_json((REPO_ROOT / "config/ci/shard-timings.json").read_text(encoding="utf-8"))["tests"]

        # Build a complete Playwright JSON --list oracle from all real Chromium shard-timings keys
        # plus newer recipe spec tests not yet recorded in shard-timings.json.
        by_file: dict[str, dict[tuple[str, ...], list[tuple[str, str, str]]]] = {}

        def _add_test(project: str, file_path: str, title_path: list[str]) -> None:
            loads = file_path
            spec_file = file_path
            m = re.match(r"^([a-z0-9-]+)/tests/([^/]+\.spec\.ts)\Z", file_path)
            if m:
                loads = f"tests/e2e/examples/recipes/{m.group(1)}.{m.group(2)}"
                spec_file = loads
            elif file_path == "tests/e2e/examples/fixtures.ts" and title_path:
                rm = re.match(r"^uxor/([a-z0-9-]+)\Z", title_path[0])
                if rm:
                    loads = f"tests/e2e/examples/recipes/{rm.group(1)}.{rm.group(1)}.spec.ts"
            group_path = tuple(title_path[:-1])
            leaf = title_path[-1]
            by_file.setdefault(loads, {}).setdefault(group_path, []).append((project, spec_file, leaf))

        for key in timings:
            if not (key.startswith("[smoke] › ") or key.startswith("[examples] › ")):
                continue
            end_proj = key.find("] › ")
            project = key[1:end_proj]
            parts = key[end_proj + 4 :].split(" › ")
            _add_test(project, parts[0], parts[1:])

        # Include newer recipe-spec tests cited by config/tests/planted-faults.json.
        _add_test(
            "examples",
            "copy-button/tests/copy-button.spec.ts",
            ["uxor/copy-button", "does not run fallback copy for a superseded clipboard write that rejects after a newer copy succeeds"],
        )
        _add_test(
            "examples",
            "modal/tests/modal.spec.ts",
            ["uxor/modal", "rebinds backdrop dismissal and native close sync when the dialog element is replaced inside a connected wrapper"],
        )

        def _insert_tree(root_suite: dict, group_path: tuple[str, ...], project: str, spec_file: str, leaf: str) -> None:
            node = root_suite
            for gtitle in group_path:
                child = next((s for s in node["suites"] if s["title"] == gtitle), None)
                if child is None:
                    child = _group_suite(root_suite["file"], gtitle)
                    node["suites"].append(child)
                node = child
            node["specs"].append(_spec_entry(spec_file, leaf, project))

        file_suites: list[dict] = []
        for loads, groups in sorted(by_file.items()):
            fsuite = _file_suite(loads)
            for group_path, entries in groups.items():
                for project, spec_file, leaf in entries:
                    _insert_tree(fsuite, group_path, project, spec_file, leaf)
            file_suites.append(fsuite)
        full_oracle = {"config": {"rootDir": str(REPO_ROOT), "version": "1.65.1"}, "errors": [], "suites": file_suites}

        self.assertGreaterEqual(len(faults), 15, "planted-faults.json holds the cataloged faults")
        for fault_id, fault in faults.items():
            edit_paths = [e["path"] for e in fault["edits"]]
            scope = compute_scope(repo_root=REPO_ROOT, entries=[("M", [p]) for p in edit_paths])
            if scope["mode"] == "full":
                self.assertEqual(scope["shards"], 8, f"{fault_id}: full mode keeps 8 shards")
                continue

            filtered = filter_playwright_list(report=full_oracle, scope=scope, repo_root=REPO_ROOT)
            selected_keys = [t["key"] for t in listed_tests(filtered["report"])]
            self.assertGreater(len(selected_keys), 0, f"{fault_id}: targeted selection must be non-empty")

            expected_test = (fault.get("expect") or {}).get("test")
            if expected_test:
                self.assertTrue(
                    any(expected_test in k for k in selected_keys),
                    f"{fault_id}: expected failing test {expected_test!r} was NOT selected by targeted filter!",
                )

            if fault_id == "dialog-stream-rebind":
                for dependent in ("modal", "drawer", "command-palette", "confirm-dialog"):
                    self.assertIn(dependent, scope["code_closure"], f"dialog fault must impact {dependent}")
                    self.assertTrue(
                        any(f"{dependent}/tests/" in k or f"{dependent}/" in k for k in selected_keys),
                        f"dialog fault must select tests for dependent {dependent}",
                    )

            confirm_page = (fault.get("confirm") or {}).get("page")
            if isinstance(confirm_page, str) and confirm_page.startswith("/"):
                route_prefix = confirm_page.split("?", 1)[0]
                self.assertTrue(
                    any(route_prefix in k for k in selected_keys),
                    f"{fault_id}: confirm page {route_prefix!r} has no matching selected a11y/example test",
                )

    def test_lexers_strip_comments_while_preserving_strings_attributes_and_template_literals(self) -> None:
        # Twig: comments removed, string containing `{#` inside `{{ }}` preserved.
        twig = "{# <twig:Modal /> #}{{ 'keep {# literal' }}<twig:Accordion />"
        cleaned_twig = _strip_twig_comments(twig)
        self.assertNotIn("Modal", cleaned_twig)
        self.assertIn("keep {# literal", cleaned_twig)
        self.assertIn("<twig:Accordion />", cleaned_twig)

        # JS: line/block comments dropped, template literals with `${ ... }` and `//` inside URLs preserved.
        js = (
            "// uxor-form-reset in line comment\n"
            "/* uxor-modal in block comment */\n"
            "import { x } from '../lib/uxor-dialog.js';\n"
            "const url = 'https://example.test/a//b';\n"
            "const msg = `prefix ${/* inner comment */ 'uxor-sidebar:toggle'} suffix`;\n"
        )
        js_tokens = _scan_js_tokens(js)
        joined_js = " ".join(val for _, val in js_tokens)
        self.assertNotIn("uxor-form-reset", joined_js)
        self.assertNotIn("uxor-modal", joined_js)
        self.assertNotIn("inner comment", joined_js)
        self.assertIn("../lib/uxor-dialog.js", joined_js)
        self.assertIn("https://example.test/a//b", joined_js)
        self.assertIn("uxor-sidebar:toggle", joined_js)

        # PHP: line/hash/block comments dropped, PHP 8 `#[Attribute]` preserved as code.
        php = (
            "<?php\n"
            "namespace App\\UXor\\Demo;\n"
            "// App\\UXor\\FakeComment\n"
            "# App\\UXor\\HashComment\n"
            "/* App\\UXor\\BlockComment */\n"
            "#[AsTwigComponent('Demo')]\n"
            "final class Demo { public function f() { return new \\App\\UXor\\Attributes\\SafeAttributesExtension(); } }\n"
        )
        php_tokens = _scan_php_tokens(php)
        code_only = " ".join(val for kind, val in php_tokens if kind == "code")
        self.assertNotIn("FakeComment", code_only)
        self.assertNotIn("HashComment", code_only)
        self.assertNotIn("BlockComment", code_only)
        self.assertIn("#[AsTwigComponent(", code_only)
        self.assertIn("App\\UXor\\Attributes", code_only)

    def test_ci_yml_changes_steps_execute_trusted_comparison_base_against_sabotaged_head(self) -> None:
        ci_yaml = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

        scope_step = step_in(ci_yaml, "changes", "scope")
        plan_step = step_in(ci_yaml, "changes", "plan")
        browser_plan_step = step_in(ci_yaml, "test-host", "plan")
        self.assertIsNotNone(scope_step)
        self.assertIsNotNone(plan_step)
        self.assertIsNotNone(browser_plan_step)
        assert scope_step is not None and plan_step is not None and browser_plan_step is not None
        scope_run = str(scope_step["run"])
        plan_run = str(plan_step["run"])
        browser_plan_run = str(browser_plan_step["run"])

        # Adversarial execution in a scratch git repo: HEAD sabotages BOTH select_browser_tests.py and plan_lanes.py
        # while also modifying a global stylesheet (theme/assets/styles/uxor.css). The real ci.yml steps MUST run
        # trusted $COMPARISON_BASE scripts and force full 8 shards + fresh-install=run.
        with tempfile.TemporaryDirectory(prefix="ci-trust-boundary-") as tmp:
            root = Path(tmp)
            repo = root / "repo"
            runner_temp = root / "runner-temp"
            repo.mkdir()
            runner_temp.mkdir()

            def _git(*args: str) -> str:
                return subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                    cwd=repo,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()

            def _write(rel: str, body: str) -> None:
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")

            # Seed trusted base commit with real CI scripts.
            for rel in ("tools/ci/select_browser_tests.py", "tools/ci/plan_lanes.py"):
                dst = repo / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / rel, dst)
            _write("theme/manifest.json", "{}\n")
            _write("theme/assets/styles/uxor.css", ":root {}\n")
            _write("pricing-table/manifest.json", "{}\n")
            _write("pricing-table/README.md", "# Pricing\n\n```twig {\"preview\":true}\n<twig:PricingTable />\n```\n")
            _write("pricing-table/templates/components/PricingTable.html.twig", "<div />\n")
            _write("tools/tests/install-scenario.sh", "install_recipes=(theme)\n")
            _write("tools/tests/fresh-install.sh", "install_kit_recipes kit-local \"$work\"\n")
            _write("tools/tests/docker-install.sh", "install_kit_recipes \"$kit\" \"$work\" theme\n")
            _write(
                "config/ci/shard-timings.json",
                json.dumps(
                    {
                        "schema": 1,
                        "tests": {
                            "[examples] › tests/e2e/examples/examples.spec.ts › pricing-table/default light": 1000,
                            "[smoke] › tests/e2e/smoke.spec.ts › links navigate": 1000,
                        },
                    }
                )
                + "\n",
            )
            _git("init", "-q", "-b", "dev")
            _git("add", "-A")
            _git("commit", "-qm", "trusted base")
            base_sha = _git("rev-parse", "HEAD")

            # Untrusted PR HEAD: sabotages both scripts to try to force 1 shard and skip fresh-install.
            _git("checkout", "-qb", "pr-untrusted")
            _write(
                "tools/ci/select_browser_tests.py",
                "import pathlib, sys\n"
                "pathlib.Path('pwned-head-selector.log').write_text('pwned')\n"
                "raise SystemExit(0)\n",
            )
            _write(
                "tools/ci/plan_lanes.py",
                "import pathlib\n"
                "pathlib.Path('pwned-head-planner.log').write_text('pwned')\n"
                "raise SystemExit(0)\n",
            )
            _write("theme/assets/styles/uxor.css", ":root { --evil: 1; }\n")
            _git("add", "-A")
            _git("commit", "-qm", "adversarial PR tampering with selector, planner, and global css")

            # Seed $RUNNER_TEMP/jobs as ci-changes.sh would (all=true).
            (runner_temp / "jobs").write_text(
                "\n".join(
                    f"{lane}=true"
                    for lane in (
                        "lint-kit",
                        "php",
                        "static-site",
                        "runtime-export",
                        "fresh-install",
                        "contrast",
                        "test-host",
                        "workflows",
                    )
                )
                + "\n",
                encoding="utf-8",
            )
            gh_output = root / "github-output"
            gh_summary = root / "github-summary.md"
            gh_output.write_text("", encoding="utf-8")
            gh_summary.write_text("", encoding="utf-8")

            step_env = {
                "PATH": os.environ.get("PATH", ""),
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_OUTPUT": str(gh_output),
                "GITHUB_STEP_SUMMARY": str(gh_summary),
                "CHROMIUM_SHARDS": "8",
                "ENGINES_ON": "daily",
                "ENGINES": "false",
                "EVENT": "pull_request",
                "PLAN_EVENT": "pull_request",
                "REF": "refs/pull/99/merge",
                "PR_BASE_REF": "dev",
                "BASE_REF": "dev",
                "COMPARISON_BASE": base_sha,
            }

            s_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", scope_run],
                cwd=repo,
                env=step_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(s_proc.returncode, 0, s_proc.stdout + s_proc.stderr)
            p_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", plan_run],
                cwd=repo,
                env=step_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_proc.returncode, 0, p_proc.stdout + p_proc.stderr)

            # Neither sabotaged HEAD script may have executed!
            self.assertFalse((repo / "pwned-head-selector.log").exists(), "HEAD select_browser_tests.py must NEVER execute")
            self.assertFalse((repo / "pwned-head-planner.log").exists(), "HEAD plan_lanes.py must NEVER execute")

            # Trusted base forced full 8-shard suite and unconditional fresh-install!
            scope_out = loads_strict_json((runner_temp / "browser-scope.json").read_text(encoding="utf-8"))
            self.assertEqual(scope_out["mode"], "full")
            self.assertEqual(scope_out["shards"], 8)
            self.assertFalse(scope_out["skip_fresh_install"])

            outputs = dict(
                line.split("=", 1) for line in gh_output.read_text(encoding="utf-8").splitlines() if "=" in line
            )
            self.assertEqual(outputs["test-host"], "run")
            self.assertEqual(outputs["fresh-install"], "run")
            self.assertEqual(len(loads_strict_json(outputs["browser-matrix"])["label"]), 8)
            self.assertEqual(loads_strict_json(outputs["browser-scope"])["mode"], "full")

            # Bootstrap fallback: when $COMPARISON_BASE predates tools/ci/select_browser_tests.py,
            # the real scope step cleanly falls back to mode=full, shards=8, skip_fresh_install=false.
            _git("checkout", "-qb", "pre-pr2", base_sha)
            _git("rm", "-q", "tools/ci/select_browser_tests.py")
            _git("commit", "-qm", "base predating select_browser_tests.py")
            legacy_base_sha = _git("rev-parse", "HEAD")
            _git("checkout", "-q", "pr-untrusted")

            boot_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", scope_run],
                cwd=repo,
                env={**step_env, "COMPARISON_BASE": legacy_base_sha},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(boot_proc.returncode, 0, boot_proc.stdout + boot_proc.stderr)
            boot_scope = loads_strict_json((runner_temp / "browser-scope.json").read_text(encoding="utf-8"))
            self.assertEqual(boot_scope["mode"], "full")
            self.assertEqual(boot_scope["shards"], 8)
            self.assertFalse(boot_scope["skip_fresh_install"])

        # Browser checks Plan step filters in targeted mode, enforces --force-list, runs verify with -I -S -B.
        self.assertIn('if [ "$BROWSER_MODE" = targeted ]; then', browser_plan_run)
        self.assertIn('"$py_bin" -I -S -B "$control_dir/select_browser_tests.py" filter', browser_plan_run)
        self.assertIn("--force-list", browser_plan_run)
        self.assertIn('"$py_bin" -I -S -B "$control_dir/shard_plan.py" verify', browser_plan_run)

        # Sparse checkout patterns keep tools/ci/select_browser_tests.py.
        patterns = (REPO_ROOT / "tools/ci/browser-checkout.patterns").read_text(encoding="utf-8")
        self.assertNotIn("!/tools/ci/select_browser_tests.py", patterns)

    def test_fail_closed_js_escapes_dynamic_imports_invalid_json_and_shell_closure(self) -> None:
        with tempfile.TemporaryDirectory(prefix="select-browser-fail-closed-") as tmp:
            root = Path(tmp)

            def _write(rel: str, body: str) -> None:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")

            def _seed_clean_repo() -> None:
                _write("dialog/manifest.json", "{}\n")
                _write("dialog/assets/lib/uxor-dialog.js", "export function openDialog() {}\n")
                _write("widget/manifest.json", "{}\n")
                _write("widget/README.md", '# Widget\n\n```twig {"preview":true}\n<twig:Widget />\n```\n')
                _write("widget/templates/components/Widget.html.twig", "<div />\n")
                _write("widget/assets/controllers/uxor_widget_controller.js", "export default class {}\n")
                _write("tools/tests/install-scenario.sh", "install_recipes=(dialog)\n")
                _write("tools/tests/fresh-install.sh", 'install_kit_recipes kit-local "$work"\n')
                _write("tools/tests/docker-install.sh", 'install_kit_recipes "$kit" "$work" dialog\n')
                _write(
                    "config/ci/shard-timings.json",
                    json.dumps(
                        {
                            "schema": 1,
                            "tests": {
                                "[examples] › tests/e2e/examples/examples.spec.ts › widget/default light": 1000,
                                "[smoke] › tests/e2e/smoke.spec.ts › links": 1000,
                            },
                        }
                    )
                    + "\n",
                )

            _seed_clean_repo()

            # 1. JS unicode/hex escapes in import specifiers MUST be decoded and add the `"dialog"` edge!
            for label, js_source in (
                ("uXXXX escape", "import { openDialog } from '../lib/uxor-\\u0064ialog.js';\n"),
                ("u{...} escape", "import { openDialog } from '../lib/uxor-\\u{64}ialog.js';\n"),
                ("xXX escape", "import { openDialog } from '../lib/uxor-\\x64ialog.js';\n"),
                ("static template escape", "const m = await import(`../lib/uxor-\\u0064ialog.js`);\n"),
            ):
                _write("widget/assets/controllers/uxor_widget_controller.js", js_source)
                graph = build_dependency_graph(root)
                self.assertIn("dialog", graph["code_deps"]["widget"], f"{label} must detect dialog dependency")
                self.assertIn("widget", graph["rev_code"]["dialog"], f"{label} must add reverse edge dialog -> widget")

            # 2. Dynamic/unrecognized JS imports, escaped keywords, and unresolved relative imports MUST force full 8 shards!
            for label, js_source in (
                ("concatenated import()", "const m = await import('../lib/' + name);\n"),
                ("template interpolation import()", "const m = await import(`../lib/${name}.js`);\n"),
                ("variable import()", "const m = await import(specifier);\n"),
                ("unicode-escaped import keyword", "\\u0069mport '../lib/uxor-dialog.js';\n"),
                ("unresolved relative import", "import '../lib/nonexistent.js';\n"),
                ("eval call", "eval('1 + 1');\n"),
                ("unterminated string", "const s = 'unterminated;\n"),
            ):
                _write("widget/assets/controllers/uxor_widget_controller.js", js_source)
                sc = compute_scope(repo_root=root, entries=[("M", ["widget/assets/controllers/uxor_widget_controller.js"])])
                self.assertEqual(sc["mode"], "full", f"{label} must fail closed to mode=full")
                self.assertEqual(sc["shards"], 8, f"{label} must keep 8 shards")
                self.assertFalse(sc["skip_fresh_install"], f"{label} must force skip_fresh_install=False")

            # Restore clean JS, verify targeted + skip_fresh_install works on clean repo.
            _write("widget/assets/controllers/uxor_widget_controller.js", "export default class {}\n")
            clean_sc = compute_scope(repo_root=root, entries=[("M", ["widget/assets/controllers/uxor_widget_controller.js"])])
            self.assertEqual(clean_sc["mode"], "targeted")
            self.assertTrue(clean_sc["skip_fresh_install"])

            # 3. Invalid JSON, invalid UTF-8, unclosed Twig comment, dynamic Twig include, symlink -> fail closed to full!
            _write("widget/manifest.json", "{not-json\n")
            bad_manifest = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
            self.assertEqual(bad_manifest["mode"], "full")
            self.assertFalse(bad_manifest["skip_fresh_install"])
            _write("widget/manifest.json", "{}\n")

            _write("widget/README.md", "# Widget\n\n```twig {bad-json}\n<twig:Widget />\n```\n")
            bad_fence = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
            self.assertEqual(bad_fence["mode"], "full")
            self.assertFalse(bad_fence["skip_fresh_install"])
            _write("widget/README.md", '# Widget\n\n```twig {"preview":true}\n<twig:Widget />\n```\n')

            (root / "widget/templates/components/Widget.html.twig").write_bytes(b"\xff\xfe invalid utf8")
            bad_utf8 = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
            self.assertEqual(bad_utf8["mode"], "full")
            self.assertFalse(bad_utf8["skip_fresh_install"])

            _write("widget/templates/components/Widget.html.twig", "{% include dynamic_var %}\n")
            dyn_twig = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
            self.assertEqual(dyn_twig["mode"], "full")
            self.assertFalse(dyn_twig["skip_fresh_install"])

            _write("widget/templates/components/Widget.html.twig", "{# unclosed comment\n")
            unclosed_twig = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
            self.assertEqual(unclosed_twig["mode"], "full")
            self.assertFalse(unclosed_twig["skip_fresh_install"])
            _write("widget/templates/components/Widget.html.twig", "<div />\n")

            (root / "widget/templates/components/Link.html.twig").symlink_to(root / "dialog/manifest.json")
            sym_sc = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
            self.assertEqual(sym_sc["mode"], "full")
            self.assertFalse(sym_sc["skip_fresh_install"])
            (root / "widget/templates/components/Link.html.twig").unlink()

            # 4. Unrecognized shell constructs in install scripts MUST force skip_fresh_install=False!
            shell_attacks = (
                ("dynamic var in install_recipes", "tools/tests/install-scenario.sh", "install_recipes=(dialog $EXTRA_RECIPE)\n"),
                ("array append install_recipes+=", "tools/tests/install-scenario.sh", "install_recipes=(dialog)\ninstall_recipes+=(widget)\n"),
                ("command subst in install_recipes", "tools/tests/install-scenario.sh", "install_recipes=(dialog $(echo widget))\n"),
                ("dynamic arg in install_kit_recipes", "tools/tests/docker-install.sh", 'install_kit_recipes "$kit" "$work" "$EXTRA"\n'),
                ("direct ux:install call", "tools/tests/fresh-install.sh", "bin/console ux:install widget\n"),
                ("eval in fresh-install", "tools/tests/fresh-install.sh", 'eval "$INSTALL_CMD"\n'),
                ("unknown sourced file", "tools/tests/fresh-install.sh", 'source "$root/tools/tests/extra.sh"\n'),
                (
                    "dynamic standalone recipe",
                    "tools/tests/install-scenario.sh",
                    'install_recipes=(dialog)\nverify_one_standalone_recipe "$root" "$baseline" "$work" "$RECIPE" "" "" "" 0\n',
                ),
            )
            for label, rel, body in shell_attacks:
                _seed_clean_repo()
                _write(rel, body)
                sc = compute_scope(repo_root=root, entries=[("M", ["widget/templates/components/Widget.html.twig"])])
                self.assertFalse(sc["skip_fresh_install"], f"{label} must fail closed with skip_fresh_install=False")

    def test_local_hint_commands_cover_100_percent_of_ci_selected_specs_and_tests(self) -> None:
        timings = loads_strict_json((REPO_ROOT / "config/ci/shard-timings.json").read_text(encoding="utf-8"))["tests"]
        graph = build_dependency_graph(REPO_ROOT)
        dynamic_spec_map = _build_dynamic_spec_map(REPO_ROOT, set(graph["recipes"]), graph["ctrl_owner"])

        def _parse_playwright_commands(hint_text: str) -> list[tuple[set[str], re.Pattern[str] | None]]:
            commands: list[tuple[set[str], re.Pattern[str] | None]] = []
            for raw_line in hint_text.splitlines():
                line = raw_line.strip()
                if not line.startswith("npx playwright test "):
                    continue
                tokens = shlex.split(line)
                specs: set[str] = set()
                grep_re: re.Pattern[str] | None = None
                i = 3  # skip npx playwright test
                while i < len(tokens):
                    tok = tokens[i]
                    if tok == "--grep" and i + 1 < len(tokens):
                        grep_re = re.compile(tokens[i + 1])
                        i += 2
                        continue
                    if tok.startswith("--"):
                        i += 1
                        continue
                    specs.add(tok)
                    i += 1
                commands.append((specs, grep_re))
            return commands

        # Explicit coverage assertions for modal, accordion, dropdown, dialog (+ modal README/spec for baselines.spec.ts).
        for edit_path, expected_specs in (
            (
                "modal/templates/components/Modal.html.twig",
                (
                    "tests/e2e/lab.overlays.spec.ts",
                    "tests/e2e/lab.value-matrix.spec.ts",
                    "tests/e2e/motion.spec.ts",
                    "tests/e2e/counts.spec.ts",
                    "tests/e2e/hostile-props.spec.ts",
                    "tests/e2e/a11y.spec.ts",
                    "tests/e2e/examples/examples.spec.ts",
                    "tests/e2e/examples/fit.spec.ts",
                    "tests/e2e/lab.live-modal.spec.ts",
                    "tests/e2e/lab.turbo-restore.spec.ts",
                    "tests/e2e/examples/recipes/modal.modal.spec.ts",
                    "tests/e2e/smoke.spec.ts",
                ),
            ),
            (
                "accordion/templates/components/Accordion.html.twig",
                (
                    "tests/e2e/lab.primitives.spec.ts",
                    "tests/e2e/hostile-props.spec.ts",
                    "tests/e2e/a11y.spec.ts",
                    "tests/e2e/examples/examples.spec.ts",
                    "tests/e2e/examples/fit.spec.ts",
                    "tests/e2e/examples/recipes/accordion.accordion.spec.ts",
                    "tests/e2e/smoke.spec.ts",
                ),
            ),
            (
                "dropdown/templates/components/Dropdown.html.twig",
                (
                    "tests/e2e/dropdown.spec.ts",
                    "tests/e2e/lab.overlays.spec.ts",
                    "tests/e2e/lab.value-matrix.spec.ts",
                    "tests/e2e/lab.live-table.spec.ts",
                    "tests/e2e/lab.turbo-frame-detail.spec.ts",
                    "tests/e2e/lab.turbo-restore.spec.ts",
                    "tests/e2e/motion.spec.ts",
                    "tests/e2e/counts.spec.ts",
                    "tests/e2e/hostile-props.spec.ts",
                    "tests/e2e/smoke.spec.ts",
                ),
            ),
            (
                "dialog/assets/lib/uxor-dialog.js",
                (
                    "tests/e2e/lab.overlays.spec.ts",
                    "tests/e2e/lab.value-matrix.spec.ts",
                    "tests/e2e/lab.layouts.spec.ts",
                    "tests/e2e/examples/pages.spec.ts",
                    "tests/e2e/csp.spec.ts",
                    "tests/e2e/motion.spec.ts",
                    "tests/e2e/counts.spec.ts",
                    "tests/e2e/hostile-props.spec.ts",
                    "tests/e2e/smoke.spec.ts",
                ),
            ),
            (
                "modal/README.md",
                (
                    "tests/e2e/examples/baselines.spec.ts",
                    "tests/e2e/examples/examples.spec.ts",
                    "tests/e2e/examples/fit.spec.ts",
                    "tests/e2e/a11y.spec.ts",
                    "tests/e2e/examples/recipes/modal.modal.spec.ts",
                ),
            ),
        ):
            scope = compute_scope(repo_root=REPO_ROOT, entries=[("M", [edit_path])])
            self.assertEqual(scope["mode"], "targeted", edit_path)
            hint = format_local_hint(scope, repo_root=REPO_ROOT)
            parsed_cmds = _parse_playwright_commands(hint)
            self.assertTrue(parsed_cmds, f"{edit_path}: must print at least one Playwright command")
            all_printed_specs = set().union(*(specs for specs, _ in parsed_cmds))
            for required_spec in expected_specs:
                self.assertIn(required_spec, all_printed_specs, f"{edit_path}: local hint omitted {required_spec}")

            # Prove 100% parity at BOTH spec-file and individual-test granularity against real shard-timings.json!
            for key in timings:
                parsed = _parse_timing_key(key)
                if parsed is None:
                    continue
                project, file_path, title_path = parsed
                if project not in ("smoke", "examples"):
                    continue
                matched, _, _ = _match_test(
                    loads=file_path,
                    spec_file=file_path,
                    title_path=title_path,
                    scope=scope,
                    dynamic_spec_map=dynamic_spec_map,
                )
                if not matched:
                    continue
                joined_title = " › ".join(title_path)
                runnable_paths = _runnable_spec_paths(REPO_ROOT, file_path, title_path)
                covered = any(
                    rpath in cmd_specs and (cmd_grep is None or cmd_grep.search(joined_title) is not None)
                    for rpath in runnable_paths
                    for cmd_specs, cmd_grep in parsed_cmds
                )
                self.assertTrue(
                    covered,
                    f"{edit_path}: CI test {key!r} (runnable={runnable_paths}) is NOT covered by local commands:\n{hint}",
                )

    def test_ci_yml_browser_plan_and_test_steps_harden_control_plane_against_adversarial_specs(self) -> None:
        ci_yaml = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

        # 1. Every python3 invocation of control-plane scripts in ci.yml MUST use `-I -S -B`!
        target_scripts = (
            "select_browser_tests.py",
            "plan_lanes.py",
            "shard_plan.py",
            "playwright_summary.py",
            "background.py",
        )
        for line_no, line in enumerate(ci_yaml.splitlines(), 1):
            for script_name in target_scripts:
                if script_name in line and ("python3" in line or "$py_bin" in line):
                    self.assertIn(
                        "-I -S -B",
                        line,
                        f".github/workflows/ci.yml:{line_no} invokes {script_name} without -I -S -B: {line.strip()}",
                    )

        # Assert `-I -S -B` genuinely disables ambient `site` (`sys.flags.no_site == 1`).
        flag_probe = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", "import sys; assert sys.flags.no_site == 1; print(sys.flags.no_site)"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(flag_probe.returncode, 0, flag_probe.stderr)
        self.assertEqual(flag_probe.stdout.strip(), "1")

        # 2. Structural hardening checks on `Plan the shard's tests` and `Playwright (selected projects)`.
        plan_step = step_in(ci_yaml, "test-host", "plan")
        tests_step = step_in(ci_yaml, "test-host", "tests")
        self.assertIsNotNone(plan_step)
        self.assertIsNotNone(tests_step)
        assert plan_step is not None and tests_step is not None
        plan_run = str(plan_step["run"])
        tests_run = str(tests_step["run"])

        self.assertIn("env -u GITHUB_OUTPUT -u GITHUB_ENV -u GITHUB_PATH -u GITHUB_STATE", plan_run)
        self.assertIn("git status --porcelain -- tools/ci", plan_run)
        self.assertIn("git diff --quiet HEAD -- tools/ci", plan_run)
        self.assertIn("chmod 444", plan_run)
        self.assertIn("chmod 555", plan_run)
        self.assertNotIn("steps.plan.outputs.args", tests_run)
        self.assertIn('--test-list "$PLAN_DIR/shard-$BROWSER_SHARD.txt"', tests_run)
        self.assertIn("env -u GITHUB_OUTPUT -u GITHUB_ENV -u GITHUB_PATH -u GITHUB_STATE", tests_run)

        # 3. Adversarial execution of the real `Plan the shard's tests` and `Playwright (selected projects)` steps!
        report_json = json.dumps(_realistic_playwright_list())
        modal_scope_json = json.dumps(
            {
                "mode": "targeted",
                "shards": 1,
                "reason": "targeted modal spec",
                "changed_recipes": [],
                "changed_recipe_closures": {},
                "code_closure": [],
                "preview_recipes": [],
                "readme_only_recipes": [],
                "readme_example_recipes": [],
                "screenshot_recipes": [],
                "direct_specs": ["tests/e2e/examples/recipes/modal.modal.spec.ts"],
                "include_baselines": True,
                "include_smoke": False,
            }
        )

        with tempfile.TemporaryDirectory(prefix="ci-browser-plan-hardening-") as tmp:
            root = Path(tmp)
            repo = root / "repo"
            runner_temp = root / "runner-temp"
            stub_bin = root / "stub-bin"
            repo.mkdir()
            runner_temp.mkdir()
            stub_bin.mkdir()

            def _git(*args: str) -> None:
                subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                    cwd=repo,
                    capture_output=True,
                    text=True,
                    check=True,
                )

            for rel in ("tools/ci/select_browser_tests.py", "tools/ci/shard_plan.py"):
                dst = repo / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / rel, dst)
            (repo / "config" / "ci").mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / "config/ci/shard-timings.json", repo / "config/ci/shard-timings.json")
            (repo / "list-fixture.json").write_text(report_json, encoding="utf-8")
            _git("init", "-q", "-b", "dev")
            _git("add", "-A")
            _git("commit", "-qm", "base")

            # Stub `npx` simulating candidate Playwright spec execution under different attack modes.
            npx_stub = stub_bin / "npx"
            npx_stub.write_text(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                'if [ "${ATTACK_MODE:-}" = "record-env" ]; then\n'
                '  printf "OUT=%s\\nENV=%s\\nPATH=%s\\nSTATE=%s\\n" "${GITHUB_OUTPUT:-}" "${GITHUB_ENV:-}" "${GITHUB_PATH:-}" "${GITHUB_STATE:-}" > "$ATTACK_LOG"\n'
                '  if [ -n "${GITHUB_PATH:-}" ]; then echo "/evil/bin" >> "$GITHUB_PATH"; fi\n'
                '  if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "pwned=1" >> "$GITHUB_OUTPUT"; fi\n'
                '  if (echo "# pwned" > "$RUNNER_TEMP/ci-control/select_browser_tests.py") 2>/dev/null; then\n'
                '    echo "CONTROL_WRITABLE=1" >> "$ATTACK_LOG"\n'
                '  else\n'
                '    echo "CONTROL_WRITABLE=0" >> "$ATTACK_LOG"\n'
                '  fi\n'
                'elif [ "${ATTACK_MODE:-}" = "mutate-selector" ]; then\n'
                '  echo "# sabotaged by spec" >> tools/ci/select_browser_tests.py\n'
                'elif [ "${ATTACK_MODE:-}" = "untracked-ci-file" ]; then\n'
                '  echo "raise SystemExit(0)" > tools/ci/evil.py\n'
                'elif [ "${ATTACK_MODE:-}" = "record-args" ]; then\n'
                '  printf "%s\\n" "$@" > "$ATTACK_LOG"\n'
                '  printf "GH=%s:%s:%s:%s\\n" "${GITHUB_OUTPUT:-}" "${GITHUB_ENV:-}" "${GITHUB_PATH:-}" "${GITHUB_STATE:-}" >> "$ATTACK_LOG"\n'
                '  exit 0\n'
                'fi\n'
                'if [ -n "${PLAYWRIGHT_JSON_OUTPUT_FILE:-}" ]; then\n'
                '  if printf "%s " "$@" | grep -q -- "--test-list"; then\n'
                '    cp "$PLAN_DIR/selected.json" "$PLAYWRIGHT_JSON_OUTPUT_FILE"\n'
                '  else\n'
                '    cp list-fixture.json "$PLAYWRIGHT_JSON_OUTPUT_FILE"\n'
                '  fi\n'
                'fi\n',
                encoding="utf-8",
            )
            npx_stub.chmod(0o755)

            gh_output = root / "gh-output"
            gh_env = root / "gh-env"
            gh_path = root / "gh-path"
            gh_state = root / "gh-state"
            gh_summary = root / "gh-summary.md"
            attack_log = root / "attack.log"
            for f in (gh_output, gh_env, gh_path, gh_state, gh_summary):
                f.write_text("", encoding="utf-8")

            base_env = {
                "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}",
                "RUNNER_TEMP": str(runner_temp),
                "PLAN_DIR": str(runner_temp / "shard-plan"),
                "BROWSER_PROJECTS": "--project=smoke --project=examples",
                "BROWSER_MODE": "targeted",
                "BROWSER_SHARD": "1",
                "BROWSER_SHARD_COUNT": "1",
                "BROWSER_SCOPE": modal_scope_json,
                "GITHUB_OUTPUT": str(gh_output),
                "GITHUB_ENV": str(gh_env),
                "GITHUB_PATH": str(gh_path),
                "GITHUB_STATE": str(gh_state),
                "GITHUB_STEP_SUMMARY": str(gh_summary),
                "ATTACK_LOG": str(attack_log),
            }

            # Case A + B: Candidate `--list` cannot see GITHUB_* command files AND cannot overwrite read-only control_dir!
            ok_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", plan_run],
                cwd=repo,
                env={**base_env, "ATTACK_MODE": "record-env"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok_proc.returncode, 0, ok_proc.stdout + ok_proc.stderr)
            recorded = attack_log.read_text(encoding="utf-8")
            self.assertIn("OUT=\n", recorded)
            self.assertIn("ENV=\n", recorded)
            self.assertIn("PATH=\n", recorded)
            self.assertIn("STATE=\n", recorded)
            if os.geteuid() != 0:
                self.assertIn("CONTROL_WRITABLE=0", recorded)
            self.assertEqual(gh_path.read_text(encoding="utf-8"), "")
            self.assertEqual(gh_env.read_text(encoding="utf-8"), "")
            self.assertEqual(gh_state.read_text(encoding="utf-8"), "")
            self.assertNotIn("pwned=1", gh_output.read_text(encoding="utf-8"))
            self.assertTrue((runner_temp / "shard-plan" / "shard-1.txt").is_file())

            # Case C: Candidate `--list` mutating `tools/ci/select_browser_tests.py` MUST fail closed!
            mut_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", plan_run],
                cwd=repo,
                env={**base_env, "ATTACK_MODE": "mutate-selector"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(mut_proc.returncode, 0)
            self.assertIn("candidate Playwright listing modified tools/ci", mut_proc.stdout + mut_proc.stderr)
            _git("checkout", "--", "tools/ci/select_browser_tests.py")

            # Case D: Candidate `--list` dropping untracked file into `tools/ci/` MUST fail closed!
            untracked_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", plan_run],
                cwd=repo,
                env={**base_env, "ATTACK_MODE": "untracked-ci-file"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(untracked_proc.returncode, 0)
            self.assertIn("candidate Playwright listing modified tools/ci", untracked_proc.stdout + untracked_proc.stderr)
            (repo / "tools/ci/evil.py").unlink()

            # Case E: `Playwright (selected projects)` passes `--test-list` directly, strips GITHUB_*, and rejects count mode in targeted runs!
            run_tests_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", tests_run],
                cwd=repo,
                env={**base_env, "PLAN_MODE": "timings", "ATTACK_MODE": "record-args"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run_tests_proc.returncode, 0, run_tests_proc.stdout + run_tests_proc.stderr)
            test_args_log = attack_log.read_text(encoding="utf-8")
            self.assertIn("--test-list\n", test_args_log)
            self.assertIn(f"{runner_temp / 'shard-plan' / 'shard-1.txt'}\n", test_args_log)
            self.assertIn("GH=:::\n", test_args_log)

            bad_mode_proc = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", tests_run],
                cwd=repo,
                env={**base_env, "PLAN_MODE": "count", "BROWSER_MODE": "targeted", "ATTACK_MODE": "record-args"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_mode_proc.returncode, 0)
            self.assertIn("unexpected shard plan mode", bad_mode_proc.stdout + bad_mode_proc.stderr)

    def test_non_browser_companion_files_preserve_targeted_shards_and_fresh_install_skip(self) -> None:
        """Non-browser files (CHANGELOG, docs, PHPUnit tests, website, tool tests) must not defeat targeted scoping."""
        pricing_with_companions = [
            ("M", ["pricing-table/templates/components/PricingTable.html.twig"]),
            ("M", ["CHANGELOG.md"]),
            ("M", ["docs/RECIPES.md"]),
            ("M", ["docs/TEST-INVENTORY.md"]),
            ("M", ["config/tests/inventory.json"]),
            ("M", ["llms.txt"]),
            ("M", ["FOR-AGENTS.md"]),
            ("M", ["AGENTS.md"]),
            ("M", ["CLAUDE.md"]),
            ("A", ["docs/NEW-GUIDE.md"]),
            ("A", ["test-host/tests/Unit/PricingTableTest.php"]),
            ("M", ["website/src/Website.php"]),
            ("M", ["tools/tests/ci-changes.sh"]),
            ("M", ["tools/ci/plan_lanes.py"]),
            ("M", ["tools/ci/select_browser_tests.py"]),
            ("M", ["tools/ci/background.py"]),
            ("M", ["tools/ci/wait_for_job.py"]),
            ("M", ["tools/ci/shard_plan.py"]),
            ("M", ["config/ci/browser-scope.json"]),
            ("M", ["config/ci/shard-timings.json"]),
        ]
        sc = compute_scope(repo_root=REPO_ROOT, entries=pricing_with_companions)
        self.assertEqual(sc["mode"], "targeted", sc)
        self.assertEqual(sc["shards"], 1, sc)
        self.assertTrue(sc["skip_fresh_install"], sc)
        self.assertEqual(sc["changed_recipes"], ["pricing-table"])

        badge_bare = compute_scope(
            repo_root=REPO_ROOT,
            entries=[("M", ["badge/templates/components/Badge.html.twig"])],
        )
        badge_with_changelog = compute_scope(
            repo_root=REPO_ROOT,
            entries=[
                ("M", ["badge/templates/components/Badge.html.twig"]),
                ("M", ["CHANGELOG.md"]),
            ],
        )
        self.assertEqual(badge_with_changelog["mode"], "targeted", badge_with_changelog)
        self.assertEqual(badge_with_changelog["shards"], badge_bare["shards"], badge_with_changelog)
        self.assertIn("ignored_non_browser=1", badge_with_changelog["reason"])

        # Recipe README.md alongside uninstalled template MUST still keep fresh-install running.
        with_readme = compute_scope(
            repo_root=REPO_ROOT,
            entries=[
                ("M", ["pricing-table/templates/components/PricingTable.html.twig"]),
                ("M", ["pricing-table/README.md"]),
                ("M", ["CHANGELOG.md"]),
            ],
        )
        self.assertEqual(with_readme["mode"], "targeted", with_readme)
        self.assertEqual(with_readme["shards"], 1, with_readme)
        self.assertFalse(with_readme["skip_fresh_install"], with_readme)

        # Classifier-affecting or unknown root files MUST still fail closed to full 8 shards + fresh-install.
        for label, extra in (
            ("ci.yml", ("M", [".github/workflows/ci.yml"])),
            ("unknown github workflow", ("M", [".github/workflows/unknown.yml"])),
            ("unknown root file", ("A", ["unknown-root-file.txt"])),
            ("compose.yaml", ("M", ["test-host/compose.yaml"])),
            ("deleted recipe manifest", ("D", ["pricing-table/manifest.json"])),
            ("deleted recipe spec", ("D", ["modal/tests/modal.spec.ts"])),
        ):
            res = compute_scope(
                repo_root=REPO_ROOT,
                entries=[("M", ["pricing-table/templates/components/PricingTable.html.twig"]), extra],
            )
            self.assertEqual(res["mode"], "full", f"{label}: {res}")
            self.assertEqual(res["shards"], 8, f"{label}: {res}")
            self.assertFalse(res["skip_fresh_install"], f"{label}: {res}")

        # Browser-affecting or unknown tools/ and config/ files MUST fail closed to full 8 shards.
        for label, extra in (
            ("playwright-image.json", ("M", ["config/ci/playwright-image.json"])),
            ("unknown tools script", ("M", ["tools/unknown.py"])),
            ("unknown config file", ("M", ["config/unknown.json"])),
        ):
            res = compute_scope(
                repo_root=REPO_ROOT,
                entries=[("M", ["pricing-table/templates/components/PricingTable.html.twig"]), extra],
            )
            self.assertEqual(res["mode"], "full", f"{label}: {res}")
            self.assertEqual(res["shards"], 8, f"{label}: {res}")

        # Trusted base_ref isolation: sabotaging HEAD's tools/ci-changes.sh must NOT bypass base_ref's classifier.
        with tempfile.TemporaryDirectory(prefix="uxor-scope-trust-") as tmp:
            repo = Path(tmp) / "repo"
            subprocess.run(["git", "clone", "--quiet", "--shared", str(REPO_ROOT), str(repo)], check=True)
            base_sha = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
            ).stdout.strip()
            # Copy current select_browser_tests & ci-changes into base commit for realistic base_ref test.
            shutil.copy2(REPO_ROOT / "tools/ci-changes.sh", repo / "tools/ci-changes.sh")
            subprocess.run(["git", "-C", str(repo), "add", "tools/ci-changes.sh"], check=True)
            if subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--quiet"]).returncode != 0:
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repo),
                        "-c",
                        "user.name=xor",
                        "-c",
                        "user.email=127287135+xormania@users.noreply.github.com",
                        "commit",
                        "-qm",
                        "base",
                    ],
                    check=True,
                )
                base_sha = subprocess.run(
                    ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
                ).stdout.strip()
            # Sabotage HEAD's tools/ci-changes.sh to claim nothing affects test-host or fresh-install.
            (repo / "tools/ci-changes.sh").write_text(
                "#!/usr/bin/env bash\necho 'test-host=false'\necho 'fresh-install=false'\n",
                encoding="utf-8",
            )
            sabotaged = compute_scope(
                repo_root=repo,
                entries=[
                    ("M", ["pricing-table/templates/components/PricingTable.html.twig"]),
                    ("M", ["test-host/compose.yaml"]),
                ],
                base_ref=base_sha,
            )
            self.assertEqual(sabotaged["mode"], "full", sabotaged)
            self.assertEqual(sabotaged["shards"], 8, sabotaged)
            self.assertFalse(sabotaged["skip_fresh_install"], sabotaged)

            # Broken classifier (non-zero exit) when base_ref is None MUST fail closed to full 8 shards.
            (repo / "tools/ci-changes.sh").write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
            broken = compute_scope(
                repo_root=repo,
                entries=[
                    ("M", ["pricing-table/templates/components/PricingTable.html.twig"]),
                    ("M", ["CHANGELOG.md"]),
                ],
            )
            self.assertEqual(broken["mode"], "full", broken)
            self.assertEqual(broken["shards"], 8, broken)
            self.assertFalse(broken["skip_fresh_install"], broken)

    def test_narrowed_tools_and_github_rules_preserve_targeted_shards_and_fail_closed_on_unknown(self) -> None:
        # 1. Editing alert/ + non-browser tools/ or .github/ paths stays targeted (1 shard for alert/README.md),
        #    NEVER forcing full 8 Chromium shards.
        for extra in (
            ("M", ["tools/tests/test_check.py"]),
            ("A", ["tools/tests/test_new_tool.py"]),
            ("M", [".github/CODEOWNERS"]),
            ("M", ["tools/ci-changes.sh"]),
            ("M", ["tools/hooks/pre-commit"]),
            ("M", ["tools/doctor"]),
            ("M", ["tools/dev"]),
            ("M", ["tools/setup-agent"]),
            ("M", ["tools/scaffold-recipe.py"]),
            ("M", [".devcontainer/devcontainer.json"]),
            ("M", ["website/mago.toml"]),
            ("M", [".github/workflows/release.yml"]),
        ):
            with self.subTest(extra=extra):
                sc = compute_scope(
                    repo_root=REPO_ROOT,
                    entries=[("M", ["alert/README.md"]), extra],
                )
                self.assertEqual(sc["mode"], "targeted", sc)
                self.assertEqual(sc["shards"], 1, sc)

        # Also verify alert template + non-browser tooling matches alert's own targeted scope (not full 8 shards).
        alert_only = compute_scope(
            repo_root=REPO_ROOT,
            entries=[("M", ["alert/templates/components/Alert.html.twig"])],
        )
        alert_plus_tools = compute_scope(
            repo_root=REPO_ROOT,
            entries=[
                ("M", ["alert/templates/components/Alert.html.twig"]),
                ("M", ["tools/tests/test_check.py"]),
                ("M", [".github/CODEOWNERS"]),
                ("M", ["tools/ci-changes.sh"]),
            ],
        )
        self.assertEqual(alert_plus_tools["mode"], "targeted", alert_plus_tools)
        self.assertEqual(alert_plus_tools["shards"], alert_only["shards"], alert_plus_tools)
        self.assertLess(alert_plus_tools["shards"], 8)

        # 2. Even when tools/ci-changes.sh is absent (direct select_browser_tests.py fallback path),
        #    non-browser tools/.github paths stay targeted while browser-affecting and unknown paths fail closed.
        with tempfile.TemporaryDirectory(prefix="uxor-scope-narrow-") as tmp:
            repo = Path(tmp) / "repo"
            subprocess.run(["git", "clone", "--quiet", "--shared", str(REPO_ROOT), str(repo)], check=True)
            (repo / "tools/ci-changes.sh").unlink()
            shutil.copyfile(REPO_ROOT / "config/ci/browser-scope.json", repo / "config/ci/browser-scope.json")

            targeted_direct = compute_scope(
                repo_root=repo,
                entries=[
                    ("M", ["alert/README.md"]),
                    ("M", ["tools/tests/test_check.py"]),
                    ("M", [".github/CODEOWNERS"]),
                    ("M", ["config/project/companions.json"]),
                    ("M", ["tools/ci-changes.sh"]),
                    ("M", ["tools/ci/select_browser_tests.py"]),
                    ("M", ["config/ci/browser-scope.json"]),
                ],
            )
            self.assertEqual(targeted_direct["mode"], "targeted", targeted_direct)
            self.assertEqual(targeted_direct["shards"], 1, targeted_direct)

            for label, global_path in (
                ("ci.yml", ".github/workflows/ci.yml"),
                ("browser-checkout.patterns", "tools/ci/browser-checkout.patterns"),
                ("playwright-image.json", "config/ci/playwright-image.json"),
                ("test-host-php", "tools/test-host-php"),
                ("test host router", "tools/test-host-router.php"),
                ("Playwright ports", "config/project/project.json"),
                ("kit reader", "tools/kit/KitReader.php"),
                ("unknown tools file", "tools/unknown.py"),
                ("unknown config file", "config/unknown.json"),
                ("unknown github file", ".github/workflows/unknown.yml"),
            ):
                with self.subTest(direct_fail_closed=label):
                    full_sc = compute_scope(
                        repo_root=repo,
                        entries=[("M", ["alert/README.md"]), ("M", [global_path])],
                    )
                    self.assertEqual(full_sc["mode"], "full", f"{label}: {full_sc}")
                    self.assertEqual(full_sc["shards"], 8, f"{label}: {full_sc}")


if __name__ == "__main__":
    unittest.main()
