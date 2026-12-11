"""The cases of tools/ci/release_evidence.py: structural evidence checks on Playwright JSON reports.

Run: python3 -m unittest tools/tests/test_release_evidence.py
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.ci.release_evidence import evidence  # noqa: E402

SCRIPT = REPO_ROOT / "tools/ci/release_evidence.py"


def _report(tests: list[tuple[str, str, str]]) -> dict:
    files = list(dict.fromkeys(file_name for _, file_name, _ in tests))
    return {
        "config": {"projects": []},
        "suites": [
            {
                "title": file_name,
                "file": file_name,
                "specs": [
                    {
                        "title": f"t{i}",
                        "file": file_name,
                        "tests": [
                            {
                                "projectName": project,
                                "status": status,
                                "results": [{"status": "skipped" if status == "skipped" else "passed"}],
                            }
                        ],
                    }
                    for i, (project, _, status) in enumerate(t for t in tests if t[1] == file_name)
                ],
                "suites": [],
            }
            for file_name in files
        ],
    }


REQUIRED = {"projects": ["release", "release-harsh"], "specs": ["release.timings.spec.ts"]}


class ReleaseEvidenceTest(unittest.TestCase):
    def scratch(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="release-evidence-"))
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def test_every_required_project_and_spec_ran_without_skip(self) -> None:
        rep = _report(
            [
                ("release", "release.timings.spec.ts", "expected"),
                ("release-harsh", "chart.spec.ts", "flaky"),
                ("release-harsh", "chart.spec.ts", "skipped"),
            ]
        )
        self.assertEqual(evidence(rep, **REQUIRED), [])

    def test_missing_project_or_spec_or_skipped_spec_each_named(self) -> None:
        rep = _report(
            [
                ("release", "release.timings.spec.ts", "expected"),
                ("release", "release.timings.spec.ts", "skipped"),
                ("release-harsh", "chart.spec.ts", "skipped"),
            ]
        )
        self.assertEqual(
            evidence(rep, projects=REQUIRED["projects"], specs=[*REQUIRED["specs"], "release.fuzz.spec.ts"]),
            [
                "project release-harsh ran no test",
                "release.timings.spec.ts skipped 1 test",
                "release.fuzz.spec.ts ran no test",
            ],
        )

    def test_cli_exit_codes_for_gaps_complete_and_missing_report(self) -> None:
        directory = self.scratch()
        file_path = directory / "results.json"
        args = ["--project", "release", "--project", "release-harsh", "--spec", "release.timings.spec.ts", str(file_path)]

        file_path.write_text(json.dumps(_report([("release", "release.timings.spec.ts", "expected")])), encoding="utf-8")
        gap = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)
        self.assertEqual(gap.returncode, 1)
        self.assertRegex(gap.stdout, r"project release-harsh ran no test")

        file_path.write_text(
            json.dumps(_report([("release", "release.timings.spec.ts", "expected"), ("release-harsh", "x.spec.ts", "expected")])),
            encoding="utf-8",
        )
        ok = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)
        self.assertEqual(ok.returncode, 0)

        missing = subprocess.run(
            [sys.executable, str(SCRIPT), *args[:-1], str(directory / "none.json")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(missing.returncode, 1)


if __name__ == "__main__":
    unittest.main()
