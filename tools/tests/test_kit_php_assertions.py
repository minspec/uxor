"""Kit PHP runs PHP with assertions on, as the test host's dev container does (zend.assertions=1, assert.exception=1).

PHPUnit and the code it tests check their own assert() calls, so a defect the container's run finds (a test leaving
a PCRE limit that makes PHPUnit's own preg_replace fail its assert) fails CI too. The settings go in php.ini through
setup-php: a `php -d` flag would not reach the tests PHPUnit runs in their own processes.
Run: python3 -B -m unittest tools/tests/test_kit_php_assertions.py
"""

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
JOB = next(
    (
        text
        for text in re.split(r"\n(?= {4}[a-z0-9-]+:\n)", WORKFLOW)
        if re.search(r"^ {4}php:\n {8}name: Kit PHP and Runtime export$", text, re.MULTILINE)
    ),
    None,
)


class KitPhpAssertionsTest(unittest.TestCase):
    def test_kit_php_sets_php_up_with_assertions_on_in_php_ini_before_phpunit(self) -> None:
        self.assertIsNotNone(JOB, "a Kit PHP job")
        assert JOB is not None
        steps = re.split(r"\n(?= {12}- )", JOB)[1:]
        setup = next((i for i, step in enumerate(steps) if "uses: shivammathur/setup-php@" in step), -1)
        phpunit = next((i for i, step in enumerate(steps) if "- name: PHPUnit\n" in step), -1)
        self.assertTrue(setup >= 0 and setup < phpunit, "PHP is set up before PHPUnit")
        match = re.search(r"^ {18}ini-values: (.+)$", steps[setup], re.MULTILINE)
        ini = match.group(1) if match else ""
        values = {}
        for pair in ini.split(","):
            parts = [part.strip() for part in pair.strip().split("=")]
            if len(parts) == 2:
                values[parts[0]] = parts[1]
        self.assertEqual(values.get("zend.assertions"), "1", f"assertions compiled in and on: {ini or 'no ini-values'}")
        self.assertEqual(values.get("assert.exception"), "1", "a failed assert() throws, as in the container")
        self.assertNotRegex(
            steps[phpunit],
            r"zend\.assertions",
            "not a -d flag: the tests run in their own processes would not get it",
        )


if __name__ == "__main__":
    unittest.main()
