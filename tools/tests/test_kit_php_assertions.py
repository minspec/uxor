"""Kit PHP runs PHP with assertions on, as the test host's dev container does (zend.assertions=1, assert.exception=1).

PHPUnit and the code it tests check their own assert() calls, so a defect the container's run finds (a test leaving
a PCRE limit that makes PHPUnit's own preg_replace fail its assert) fails CI too. The settings go in php.ini through
setup-php: a `php -d` flag would not reach the tests PHPUnit runs in their own processes.
Run: python3 -B -m unittest tools/tests/test_kit_php_assertions.py
"""

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import workflow_jobs  # noqa: E402

WORKFLOW = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
JOBS = workflow_jobs(WORKFLOW, file=".github/workflows/ci.yml")
JOB = JOBS.get("php")


class KitPhpAssertionsTest(unittest.TestCase):
    def test_kit_php_sets_php_up_with_assertions_on_in_php_ini_before_phpunit(self) -> None:
        self.assertIsNotNone(JOB, "a Kit PHP job")
        assert JOB is not None
        self.assertEqual(JOB.get("name"), "Kit PHP and Runtime export")
        steps = [step for step in (JOB.get("steps") or []) if isinstance(step, dict)]
        setup = next((i for i, step in enumerate(steps) if str(step.get("uses") or "").startswith("shivammathur/setup-php@")), -1)
        phpunit = next((i for i, step in enumerate(steps) if step.get("name") == "PHPUnit"), -1)
        self.assertTrue(setup >= 0 and setup < phpunit, "PHP is set up before PHPUnit")
        with_cfg = steps[setup].get("with") or {}
        ini = str(with_cfg.get("ini-values") or "")
        values = {}
        for pair in ini.split(","):
            parts = [part.strip() for part in pair.strip().split("=")]
            if len(parts) == 2:
                values[parts[0]] = parts[1]
        self.assertEqual(values.get("zend.assertions"), "1", f"assertions compiled in and on: {ini or 'no ini-values'}")
        self.assertEqual(values.get("assert.exception"), "1", "a failed assert() throws, as in the container")
        self.assertNotIn(
            "zend.assertions",
            str(steps[phpunit].get("run") or ""),
            "not a -d flag: the tests run in their own processes would not get it",
        )


if __name__ == "__main__":
    unittest.main()
