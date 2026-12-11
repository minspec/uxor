"""Tests for tools/test_inventory.py: proves Turbo/dialog matrix column lookup reads the header
row rather than hardcoded cell offsets (so a Stream replace/update entry cannot mask missing Back,
Permanent, and Frame, advance coverage), fails closed when required columns are missing, and
validates the real repository inventory.

Run: python3 -B -m unittest tools/tests/test_test_inventory.py
"""

import unittest

from tools.lib.kit import REPO_ROOT
from tools.test_inventory import check_turbo_dialog_matrix_rows, validate_test_inventory

STANDARD_HEADER = (
    "| Recipe | Back | Back, slow | Forward | N visits | Permanent | Frame reload | "
    "Frame, advance | Stream replace/update | Live re-render |"
)
SEPARATOR = "|---|---|---|---|---|---|---|---|---|---|"
TURBO_CONTROLLERS = {
    "widget": (
        "import { isCachedCopy } from '../lib/uxor-turbo.js';\n"
        "document.addEventListener('turbo:before-cache', () => {});"
    ),
}


class TestInventoryTest(unittest.TestCase):
    def test_rejects_turbo_dialog_recipe_lacking_back_permanent_and_frame_advance_when_stream_filled(self) -> None:
        matrix = "\n".join(
            [
                STANDARD_HEADER,
                SEPARATOR,
                "| widget | · | · | · | · | · | · | · | lab.stream | · |",
            ]
        )
        errors = check_turbo_dialog_matrix_rows(matrix, TURBO_CONTROLLERS)
        self.assertEqual(len(errors), 1)
        self.assertRegex(errors[0], r'widget.*cannot mark Back, Permanent, and Frame, advance all as "·"')

    def test_accepts_turbo_dialog_recipe_when_permanent_is_covered(self) -> None:
        matrix = "\n".join(
            [
                STANDARD_HEADER,
                SEPARATOR,
                "| widget | · | · | · | · | lab.permanent | · | · | · | · |",
            ]
        )
        self.assertEqual(check_turbo_dialog_matrix_rows(matrix, TURBO_CONTROLLERS), [])

    def test_derives_column_indices_from_header_row_even_when_matrix_columns_are_reordered(self) -> None:
        reordered = "\n".join(
            [
                "| Recipe | Stream replace/update | Frame, advance | Permanent | Back |",
                "|---|---|---|---|---|",
                "| widget | lab.stream | · | · | · |",
            ]
        )
        fail_errors = check_turbo_dialog_matrix_rows(reordered, TURBO_CONTROLLERS)
        self.assertEqual(len(fail_errors), 1)
        self.assertRegex(fail_errors[0], r"widget")

        pass_reordered = "\n".join(
            [
                "| Recipe | Stream replace/update | Frame, advance | Permanent | Back |",
                "|---|---|---|---|---|",
                "| widget | · | · | lab.permanent | · |",
            ]
        )
        self.assertEqual(check_turbo_dialog_matrix_rows(pass_reordered, TURBO_CONTROLLERS), [])

    def test_fails_closed_when_required_turbo_coverage_column_is_missing_from_matrix_header(self) -> None:
        missing_permanent = "\n".join(
            [
                "| Recipe | Back | Frame, advance | Stream replace/update |",
                "|---|---|---|---|",
                "| widget | lab.back | · | · |",
            ]
        )
        errors = check_turbo_dialog_matrix_rows(missing_permanent, TURBO_CONTROLLERS)
        self.assertEqual(len(errors), 1)
        self.assertRegex(errors[0], r'missing required column "Permanent"')

    def test_real_repository_test_inventory_passes_all_checks(self) -> None:
        result = validate_test_inventory(REPO_ROOT)
        self.assertEqual(result["errors"], [])


if __name__ == "__main__":
    unittest.main()
