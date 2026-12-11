"""The cases of tools/readme_versions.py: a recipe README renders its install steps from its manifest.json.

Run: python3 -B -m unittest tools/tests/test_readme_versions.py
"""

import unittest

from tools.readme_versions import check_readme

OK = "# Chart\n\n## Installation\n\n::: installation\n"
VERSION_TABLE = "| Package | Version | Via |\n|---|---|---|\n| `twig/html-extra` | `^3.24.0` | composer |\n"


class ReadmeVersionsTest(unittest.TestCase):
    def test_installation_directive_alone_passes(self) -> None:
        self.assertEqual(check_readme("chart", OK), [])
        self.assertEqual(check_readme("chart", "# Chart\n\n::: installation  \n"), [])

    def test_readme_without_installation_fails(self) -> None:
        self.assertEqual(
            check_readme("chart", "# Chart\n\n## Installation\n\nRun composer require.\n"),
            ['chart/README.md: no "::: installation" line: add one, so the toolkit renders chart/manifest.json\'s dependencies.'],
        )

    def test_installation_inside_fenced_example_is_not_the_directive(self) -> None:
        self.assertRegex(
            check_readme("chart", "# Chart\n\n```markdown\n::: installation\n```\n")[0],
            r'no "::: installation" line',
        )
        self.assertRegex(
            check_readme("chart", "# Chart\n\n~~~\n::: installation\n~~~\n")[0],
            r'no "::: installation" line',
        )

    def test_version_table_written_by_hand_fails_beside_or_without_installation(self) -> None:
        self.assertEqual(
            check_readme("chart", f"{OK}\n{VERSION_TABLE}"),
            ['chart/README.md:7: a table with a Version column: versions come from chart/manifest.json through "::: installation", remove it.'],
        )
        without = check_readme("chart", f"# Chart\n\n{VERSION_TABLE}")
        self.assertEqual(len(without), 2)
        self.assertRegex(without[0], r'no "::: installation" line')
        self.assertRegex(without[1], r"^chart/README\.md:3: a table with a Version column")

    def test_version_column_fails_whatever_other_columns_place_or_case(self) -> None:
        self.assertRegex(
            check_readme("chart", f"{OK}\n| Dependency | version |\n|---|---|\n| x | 1 |\n")[0],
            r":7: a table with a Version column",
        )
        self.assertRegex(
            check_readme("chart", f"{OK}\n| Version | Package |\n| :-- | --- |\n")[0],
            r":7: a table with a Version column",
        )

    def test_other_tables_version_tables_in_code_blocks_and_delimiterless_rows_pass(self) -> None:
        self.assertEqual(
            check_readme("chart", f"{OK}\n| Prop | Type | Default |\n|---|---|---|\n| size | string | md |\n"),
            [],
        )
        self.assertEqual(check_readme("chart", f"{OK}\n```markdown\n{VERSION_TABLE}```\n"), [])
        # a Version header with no delimiter row under it is not a table
        self.assertEqual(check_readme("chart", f"{OK}\n| Version | x |\n"), [])


if __name__ == "__main__":
    unittest.main()
