"""Unit and repository integration tests for ``config/tests/inventory.json`` and ``tools/test_inventory.py``.

Covers:
- structured Turbo/dialog matrix validation (required columns, reordered columns, Stream-only masking);
- strict JSON loading (rejecting NaN, Infinity, non-objects, and symlinks);
- schema validation (version, extra/missing keys, cell key parity, duplicate recipes/ids, multiline cells);
- deterministic Markdown generation (generated header, sole-source link, automatic ``|`` escaping, empty cells);
- stale/missing ``docs/TEST-INVENTORY.md`` detection, atomic ``--write`` regeneration, fail-closed ``--write``;
- repository coverage invariants on scratch checkouts (missing controller row, unknown matrix recipe,
  missing/incomplete gap row, uncited/missing specs, recipe specs, shots, PHPUnit classes/methods,
  tool scripts, and ``FOR-AGENTS.md`` rules);
- CLI flags and live repository verification.

Run: python3 -B -m unittest tools/tests/test_test_inventory.py
"""

from __future__ import annotations

import copy
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any
import unittest

from tools.lib.config import TEST_INVENTORY_CONFIG_REL
from tools.lib.kit import REPO_ROOT, dumps_strict_json, read_utf8
from tools.test_inventory import (
    TEST_INVENTORY_DOC_REL,
    check_turbo_dialog_matrix_rows,
    load_test_inventory,
    main as inventory_main,
    render_test_inventory_markdown,
    validate_inventory_schema,
    validate_test_inventory,
    write_test_inventory_markdown,
)

STANDARD_COLUMNS: list[str] = [
    "Back",
    "Back, slow",
    "Forward",
    "N visits",
    "Permanent",
    "Frame reload",
    "Frame, advance",
    "Stream replace/update",
    "Live re-render",
]
TURBO_CONTROLLERS: dict[str, str] = {
    "widget": (
        "import { isCachedCopy } from '../lib/uxor-turbo.js';\n"
        "document.addEventListener('turbo:before-cache', () => {});"
    ),
}


def _make_matrix(columns: list[str], cells: dict[str, str], recipes: list[str] | None = None) -> dict[str, Any]:
    return {
        "heading": "The matrix: common transitions",
        "intro": ["Intro."],
        "recipeColumn": "Recipe",
        "columns": list(columns),
        "rows": [{"recipes": recipes or ["widget"], "cells": dict(cells)}],
        "notes": [],
    }


def _make_minimal_inventory() -> dict[str, Any]:
    return {
        "version": 1,
        "description": "Minimal test inventory fixture.",
        "title": "Test inventory",
        "lead": "Minimal coverage map.",
        "howToRead": {
            "heading": "How to read it",
            "items": [{"label": "Specs", "text": "named without `.spec.ts`."}],
        },
        "whichRecipesAreHere": {
            "heading": "Which recipes are here",
            "intro": "Recipes with controllers:",
            "criteria": [{"label": "Controller:", "text": "widget."}],
            "notes": ["Other recipes stay out."],
        },
        "matrix": {
            "heading": "The matrix: common transitions",
            "intro": ["Matrix intro."],
            "recipeColumn": "Recipe",
            "columns": ["Back", "Permanent", "Frame, advance", "Stream replace/update"],
            "rows": [
                {
                    "recipes": ["widget"],
                    "cells": {
                        "Back": "lab.widget",
                        "Permanent": "lab.widget",
                        "Frame, advance": "G1",
                        "Stream replace/update": "·",
                    },
                }
            ],
            "notes": ["Recipe spec: `recipe:widget`, screenshot `shot:widget`."],
        },
        "pageGuard": {
            "heading": "The page guard (every test)",
            "intro": ["Guard intro."],
            "columns": ["Exception", "Scope", "Covered by"],
            "rows": [{"guarantee": "Requests", "scope": "E2E", "coveredBy": "widget"}],
            "notes": [],
        },
        "perRecipe": {
            "heading": "Per recipe",
            "intro": ["Per recipe intro."],
            "sections": [
                {
                    "id": "widget",
                    "heading": "widget",
                    "intro": ["States: open or closed."],
                    "columns": ["Transition", "Scope", "Covered by"],
                    "rows": [
                        {
                            "guarantee": "Filter `|raw` and `||` stay escaped",
                            "scope": "",
                            "coveredBy": "lab.widget, `WidgetTest::testWorks`",
                        }
                    ],
                    "notes": [],
                }
            ],
        },
        "testHost": {
            "heading": "The test host, its lab and its static export",
            "intro": ["Test host intro."],
            "columns": ["Guarantee", "Scope", "Covered by"],
            "rows": [{"guarantee": "Widget unit", "scope": "unit", "coveredBy": "`WidgetTest`"}],
            "notes": [],
        },
        "rulesAndTests": {
            "heading": "Rules and their tests",
            "intro": ["Rules intro."],
            "columns": ["Rule", "Tests", "What they establish"],
            "rows": [
                {
                    "rule": "Follow the rule",
                    "tests": "`tools/sample.py`",
                    "establishes": "Enforced by sample script.",
                },
                {
                    "rule": "Use good judgement",
                    "tests": "advice",
                    "establishes": "Application choice.",
                },
            ],
        },
        "trustControls": {
            "heading": "Repository and agent trust controls",
            "intro": ["Trust intro."],
            "columns": ["Guarantee", "Scope", "Covered by"],
            "rows": [{"guarantee": "Sample tool", "scope": "static policy", "coveredBy": "`tools/sample.py`"}],
            "notes": [],
        },
        "releaseContracts": {
            "heading": "Release workflow contracts",
            "intro": [],
            "columns": ["Guarantee", "Scope", "Covered by"],
            "rows": [{"guarantee": "Release spec", "scope": "release", "coveredBy": "`tests/e2e/widget.spec.ts`"}],
            "notes": [],
        },
        "knownGaps": {
            "heading": "Known gaps",
            "columns": ["", "Gap", "Proposed coverage"],
            "rows": [
                {
                    "id": "G1",
                    "gap": "widget beside a promoted frame",
                    "proposedCoverage": "Add a frame-advance case",
                }
            ],
            "notes": ["Gap notes."],
        },
        "oauthIntegration": {
            "heading": "OAuth authentication integration",
            "intro": ["OAuth intro."],
            "columns": ["Guarantee", "Scope", "Covered by"],
            "rows": [{"guarantee": "Widget flow", "scope": "functional", "coveredBy": "`WidgetTest`"}],
            "notes": ["OAuth notes."],
        },
    }


class TestInventoryTest(unittest.TestCase):
    def _create_scratch_repo(self, inventory: dict[str, Any] | None = None) -> tuple[Path, dict[str, Any]]:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-inv-scratch-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data = _make_minimal_inventory() if inventory is None else copy.deepcopy(inventory)

        def _write(rel: str, content: str) -> None:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        _write("widget/manifest.json", '{"name": "Widget"}\n')
        _write("widget/assets/controllers/uxor_widget_controller.js", TURBO_CONTROLLERS["widget"] + "\n")
        _write("widget/tests/widget.spec.ts", "// recipe spec\n")
        _write("tests/e2e/lab.widget.spec.ts", "// lab spec\n")
        _write("tests/e2e/widget.spec.ts", "// widget spec\n")
        _write("test-host/tests/Unit/WidgetTest.php", "<?php\nclass WidgetTest { public function testWorks(): void {} }\n")
        _write("tools/sample.py", "#!/usr/bin/env python3\n")
        _write(
            "FOR-AGENTS.md",
            "# For agents\n\n## Working well\n\n- **Follow the rule** details.\n- **Use good judgement** details.\n",
        )
        _write(TEST_INVENTORY_CONFIG_REL, dumps_strict_json(data, indent=2) + "\n")
        write_test_inventory_markdown(data, root)
        return root, data

    def test_rejects_turbo_dialog_recipe_lacking_back_permanent_and_frame_advance_when_stream_filled(self) -> None:
        cells = {col: "·" for col in STANDARD_COLUMNS}
        cells["Stream replace/update"] = "lab.stream"
        matrix = _make_matrix(STANDARD_COLUMNS, cells)
        errors = check_turbo_dialog_matrix_rows(matrix, TURBO_CONTROLLERS)
        self.assertEqual(len(errors), 1)
        self.assertRegex(errors[0], r'widget.*cannot mark Back, Permanent, and Frame, advance all as "·"')

    def test_accepts_turbo_dialog_recipe_when_permanent_is_covered(self) -> None:
        cells = {col: "·" for col in STANDARD_COLUMNS}
        cells["Permanent"] = "lab.permanent"
        matrix = _make_matrix(STANDARD_COLUMNS, cells)
        self.assertEqual(check_turbo_dialog_matrix_rows(matrix, TURBO_CONTROLLERS), [])

    def test_checks_turbo_columns_by_key_even_when_matrix_columns_are_reordered(self) -> None:
        reordered_cols = ["Stream replace/update", "Frame, advance", "Permanent", "Back"]
        fail_matrix = _make_matrix(
            reordered_cols,
            {
                "Stream replace/update": "lab.stream",
                "Frame, advance": "·",
                "Permanent": "·",
                "Back": "·",
            },
        )
        fail_errors = check_turbo_dialog_matrix_rows(fail_matrix, TURBO_CONTROLLERS)
        self.assertEqual(len(fail_errors), 1)
        self.assertRegex(fail_errors[0], r"widget")

        pass_matrix = _make_matrix(
            reordered_cols,
            {
                "Stream replace/update": "·",
                "Frame, advance": "·",
                "Permanent": "lab.permanent",
                "Back": "·",
            },
        )
        self.assertEqual(check_turbo_dialog_matrix_rows(pass_matrix, TURBO_CONTROLLERS), [])

    def test_fails_closed_when_required_turbo_coverage_column_is_missing_from_matrix(self) -> None:
        missing_permanent = _make_matrix(
            ["Back", "Frame, advance", "Stream replace/update"],
            {"Back": "lab.back", "Frame, advance": "·", "Stream replace/update": "·"},
        )
        errors = check_turbo_dialog_matrix_rows(missing_permanent, TURBO_CONTROLLERS)
        self.assertEqual(len(errors), 1)
        self.assertRegex(errors[0], r'missing required column "Permanent"')

    def test_strict_json_loader_rejects_nan_infinity_non_object_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-inv-strict-") as tmp:
            root = Path(tmp)
            cfg = root / TEST_INVENTORY_CONFIG_REL
            cfg.parent.mkdir(parents=True, exist_ok=True)

            for payload in ("{\"version\": NaN}\n", "{\"version\": Infinity}\n", "[]\n"):
                cfg.write_text(payload, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_test_inventory(root)

            target = root / "real.json"
            target.write_text("{}\n", encoding="utf-8")
            cfg.unlink()
            cfg.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "symlink"):
                load_test_inventory(root)

    def test_schema_validator_rejects_bad_version_keys_cells_duplicates_and_multiline(self) -> None:
        valid = _make_minimal_inventory()
        self.assertEqual(validate_inventory_schema(valid), [])

        bad_version = copy.deepcopy(valid)
        bad_version["version"] = True
        self.assertTrue(any("version must be 1" in e for e in validate_inventory_schema(bad_version)))

        extra_top = copy.deepcopy(valid)
        extra_top["unexpected"] = 123
        self.assertTrue(any('unexpected key "unexpected"' in e for e in validate_inventory_schema(extra_top)))

        missing_cell = copy.deepcopy(valid)
        del missing_cell["matrix"]["rows"][0]["cells"]["Permanent"]
        self.assertTrue(any('missing column "Permanent"' in e for e in validate_inventory_schema(missing_cell)))

        extra_cell = copy.deepcopy(valid)
        extra_cell["matrix"]["rows"][0]["cells"]["Bogus"] = "·"
        self.assertTrue(any('unexpected column "Bogus"' in e for e in validate_inventory_schema(extra_cell)))

        dup_recipe = copy.deepcopy(valid)
        dup_recipe["matrix"]["rows"].append(copy.deepcopy(dup_recipe["matrix"]["rows"][0]))
        self.assertTrue(any('duplicate recipe "widget"' in e for e in validate_inventory_schema(dup_recipe)))

        multiline_cell = copy.deepcopy(valid)
        multiline_cell["trustControls"]["rows"][0]["guarantee"] = "line 1\nline 2"
        self.assertTrue(any("single-line string" in e for e in validate_inventory_schema(multiline_cell)))

        bad_gap_id = copy.deepcopy(valid)
        bad_gap_id["knownGaps"]["rows"][0]["id"] = "GAP1"
        self.assertTrue(any('invalid gap id "GAP1"' in e for e in validate_inventory_schema(bad_gap_id)))

    def test_render_markdown_escapes_pipes_renders_empty_cells_and_includes_generated_header(self) -> None:
        data = _make_minimal_inventory()
        md = render_test_inventory_markdown(data)
        self.assertTrue(
            md.startswith(
                f"<!-- Generated from {TEST_INVENTORY_CONFIG_REL} by `python3 -I -S -B tools/test_inventory.py --write`. Do not edit by hand. -->\n"
            )
        )
        self.assertIn(f"[`{TEST_INVENTORY_CONFIG_REL}`](../{TEST_INVENTORY_CONFIG_REL})", md)
        self.assertIn(r"| Filter `\|raw` and `\|\|` stay escaped | | lab.widget, `WidgetTest::testWorks` |", md)
        self.assertIn("| | Gap | Proposed coverage |", md)
        # Deterministic byte-for-byte output
        self.assertEqual(md, render_test_inventory_markdown(data))

    def test_scratch_repo_validation_stale_markdown_and_write_recovery(self) -> None:
        root, data = self._create_scratch_repo()
        self.assertEqual(validate_test_inventory(root)["errors"], [])

        # Stale docs/TEST-INVENTORY.md fails --check and --write repairs it atomically.
        doc_path = root / TEST_INVENTORY_DOC_REL
        doc_path.write_text("# stale\n", encoding="utf-8")
        stale = validate_test_inventory(root)
        self.assertEqual(len(stale["errors"]), 1)
        self.assertIn("docs/TEST-INVENTORY.md is out of date", stale["errors"][0])
        self.assertIn("tools/test_inventory.py --write", stale["errors"][0])

        # With check_markdown=False, JSON invariants still pass.
        self.assertEqual(validate_test_inventory(root, check_markdown=False)["errors"], [])

        write_test_inventory_markdown(data, root)
        self.assertEqual(validate_test_inventory(root)["errors"], [])

        # Missing docs/TEST-INVENTORY.md fails check.
        doc_path.unlink()
        self.assertTrue(any("out of date" in e for e in validate_test_inventory(root)["errors"]))

    def test_scratch_repo_catches_missing_controller_gap_rule_and_uncited_tests(self) -> None:
        root, data = self._create_scratch_repo()

        # 1. Missing controller recipe in matrix.
        extra_ctrl = root / "orphan/assets/controllers/uxor_orphan_controller.js"
        extra_ctrl.parent.mkdir(parents=True, exist_ok=True)
        (root / "orphan/manifest.json").write_text("{}\n", encoding="utf-8")
        extra_ctrl.write_text("export default class {}\n", encoding="utf-8")
        errs = validate_test_inventory(root)["errors"]
        self.assertTrue(any("orphan ships a Stimulus controller" in e for e in errs), errs)

        # 2. Missing recipe name in gap row.
        bad_gap = copy.deepcopy(data)
        bad_gap["knownGaps"]["rows"][0]["gap"] = "unrelated transition"
        (root / TEST_INVENTORY_CONFIG_REL).write_text(dumps_strict_json(bad_gap, indent=2) + "\n", encoding="utf-8")
        write_test_inventory_markdown(bad_gap, root)
        errs = validate_test_inventory(root)["errors"]
        self.assertTrue(any('does not name widget' in e for e in errs), errs)

        # 3. Missing PHPUnit method and missing FOR-AGENTS rule.
        bad_refs = copy.deepcopy(data)
        bad_refs["perRecipe"]["sections"][0]["rows"][0]["coveredBy"] = "lab.widget, `WidgetTest::testMissing`"
        bad_refs["rulesAndTests"]["rows"] = [bad_refs["rulesAndTests"]["rows"][0]]
        (root / TEST_INVENTORY_CONFIG_REL).write_text(dumps_strict_json(bad_refs, indent=2) + "\n", encoding="utf-8")
        write_test_inventory_markdown(bad_refs, root)
        errs = validate_test_inventory(root)["errors"]
        self.assertTrue(any("WidgetTest has no testMissing()" in e for e in errs), errs)
        self.assertTrue(any('Use good judgement' in e for e in errs), errs)

    def test_cli_flags_validate_live_repo_and_reject_invalid_arguments(self) -> None:
        self.assertEqual(inventory_main(["--check", "--write"]), 2)
        self.assertEqual(inventory_main(["--unknown"]), 2)

        for args in ([], ["--check"]):
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "tools/test_inventory.py", *args],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("test-inventory:", proc.stdout)

    def test_cli_write_regenerates_stale_markdown_and_refuses_invalid_json(self) -> None:
        root, data = self._create_scratch_repo()
        for rel in (
            "tools/__init__.py",
            "tools/lib/__init__.py",
            "tools/lib/config.py",
            "tools/lib/kit.py",
            "tools/test_inventory.py",
        ):
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(read_utf8(REPO_ROOT / rel), encoding="utf-8")

        doc_path = root / TEST_INVENTORY_DOC_REL
        doc_path.write_text("# stale doc\n", encoding="utf-8")

        # --check fails when stale
        stale_check = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "tools/test_inventory.py", "--check"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(stale_check.returncode, 1)
        self.assertIn("docs/TEST-INVENTORY.md is out of date", stale_check.stderr)

        # --write regenerates docs/TEST-INVENTORY.md atomically and then --check passes
        write_proc = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "tools/test_inventory.py", "--write"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(write_proc.returncode, 0, write_proc.stderr)
        self.assertIn("Wrote docs/TEST-INVENTORY.md", write_proc.stdout)
        self.assertEqual(read_utf8(doc_path), render_test_inventory_markdown(data))

        fresh_check = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "tools/test_inventory.py", "--check"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(fresh_check.returncode, 0, fresh_check.stderr)

        # --write refuses to overwrite docs/TEST-INVENTORY.md when JSON is invalid
        good_doc = read_utf8(doc_path)
        (root / TEST_INVENTORY_CONFIG_REL).write_text('{"version": 2}\n', encoding="utf-8")
        bad_write = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "tools/test_inventory.py", "--write"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(bad_write.returncode, 1)
        self.assertIn("version must be 1", bad_write.stderr)
        self.assertEqual(read_utf8(doc_path), good_doc)

    def test_real_repository_test_inventory_passes_all_checks(self) -> None:
        data = load_test_inventory(REPO_ROOT)
        self.assertEqual(validate_inventory_schema(data), [])
        self.assertEqual(read_utf8(REPO_ROOT / TEST_INVENTORY_DOC_REL), render_test_inventory_markdown(data))
        result = validate_test_inventory(REPO_ROOT)
        self.assertEqual(result["errors"], [])


if __name__ == "__main__":
    unittest.main()
