"""The cases of tools/icon_lint.py, on scratch templates: the names a Twig expression may choose, and the ones it fails.

Run: python3 -B -m unittest tools/tests/test_icon_lint.py
"""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LINT_SCRIPT = Path(__file__).resolve().parent.parent / "icon_lint.py"


class IconLintTest(unittest.TestCase):
    def _run(self, body: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory(prefix="icon-lint-") as tmp:
            file_path = Path(tmp) / "case.html.twig"
            file_path.write_text(body, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(LINT_SCRIPT), str(file_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            return result.returncode, result.stdout + result.stderr

    def test_passes_literal(self) -> None:
        status, output = self._run("{{ ux_icon('lucide:search') }}")
        self.assertEqual(status, 0, output)

    def test_passes_ternary_between_names_with_compared_string(self) -> None:
        status, output = self._run(
            "<twig:ux:icon :name=\"query.direction == 'asc' ? 'lucide:arrow-up' : 'lucide:arrow-down'\" />"
        )
        self.assertEqual(status, 0, output)

    def test_passes_map_of_names_looked_up_by_key(self) -> None:
        status, output = self._run(
            "<twig:ux:icon :name=\"{up: 'lucide:arrow-up', 'down': 'lucide:arrow-down'}[trend]\" />"
        )
        self.assertEqual(status, 0, output)

    def test_passes_lookup_by_quoted_key(self) -> None:
        status, output = self._run("{% set icons = {info: 'lucide:info'} %}{{ ux_icon(icons['info']) }}")
        self.assertEqual(status, 0, output)

    def test_passes_default_that_is_a_name(self) -> None:
        status, output = self._run("{{ ux_icon(icon|default('lucide:search')) }}")
        self.assertEqual(status, 0, output)

    def test_fails_filter_that_transforms_a_name(self) -> None:
        status, output = self._run("{{ ux_icon('lucide:search'|upper) }}")
        self.assertEqual(status, 1, output)

    def test_fails_filter_on_a_chosen_name(self) -> None:
        status, output = self._run(
            "<twig:ux:icon :name=\"(flag ? 'lucide:arrow-up' : 'lucide:arrow-down')|lower\" />"
        )
        self.assertEqual(status, 1, output)

    def test_fails_unqualified_alternative(self) -> None:
        status, output = self._run("{{ ux_icon(flag ? 'lucide:search' : 'search') }}")
        self.assertEqual(status, 1, output)

    def test_fails_unqualified_default(self) -> None:
        status, output = self._run("{{ ux_icon(icon|default('search')) }}")
        self.assertEqual(status, 1, output)

    def test_fails_unqualified_map_value(self) -> None:
        status, output = self._run(
            "<twig:ux:icon :name=\"{up: 'lucide:arrow-up', down: 'arrow-down'}[trend]\" />"
        )
        self.assertEqual(status, 1, output)

    def test_fails_another_set_as_an_alternative(self) -> None:
        status, output = self._run("{{ ux_icon(icon ?? 'tabler:search') }}")
        self.assertEqual(status, 1, output)


if __name__ == "__main__":
    unittest.main()
