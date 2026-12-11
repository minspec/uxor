"""The cases of tools/name_check.py, on scratch kits: repository URLs matching manifest.json's homepage vs. miscased repository slugs.

Run: python3 -B -m unittest tools/tests/test_name_check.py
"""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

CHECK_SCRIPT = Path(__file__).resolve().parent.parent / "name_check.py"
MANIFEST = {
    "name": "Kit",
    "description": "A kit.",
    "license": "MIT",
    "homepage": "https://github.com/acme/kit",
}


class NameCheckTest(unittest.TestCase):
    def _run(self, files: dict[str, str], homepage: str = MANIFEST["homepage"]) -> tuple[int, str]:
        with tempfile.TemporaryDirectory(prefix="name-check-") as tmp:
            root = Path(tmp)
            (root / "manifest.json").write_text(json.dumps({**MANIFEST, "homepage": homepage}), encoding="utf-8")
            for rel, content in files.items():
                full = root / rel
                full.parent.mkdir(parents=True, exist_ok=True)
                full.write_text(content, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(CHECK_SCRIPT), "--root", str(root)],
                capture_output=True,
                text=True,
                check=False,
            )
            return result.returncode, result.stdout + result.stderr

    def test_passes_the_homepage_and_its_paths(self) -> None:
        status, output = self._run(
            {"README.md": "See <https://github.com/acme/kit> and [SECURITY.md](https://github.com/acme/kit/blob/main/SECURITY.md).\n"}
        )
        self.assertEqual(status, 0, output)

    def test_passes_an_install_command_with_a_version(self) -> None:
        status, output = self._run(
            {"README.md": "`php bin/console ux:install button --kit=https://github.com/acme/kit:0.2.0`\n"}
        )
        self.assertEqual(status, 0, output)

    def test_passes_the_owner_in_another_case(self) -> None:
        status, output = self._run({"README.md": "https://github.com/ACME/kit/issues\n"})
        self.assertEqual(status, 0, output)

    def test_passes_the_website(self) -> None:
        status, output = self._run({"README.md": "Website: <https://acme.github.io/kit/>.\n"})
        self.assertEqual(status, 0, output)

    def test_passes_a_raw_file(self) -> None:
        status, output = self._run({"README.md": "https://raw.githubusercontent.com/acme/kit/dev/FOR-AGENTS.md\n"})
        self.assertEqual(status, 0, output)

    def test_passes_a_clone_url(self) -> None:
        status, output = self._run({"README.md": "git clone https://github.com/acme/kit.git\n"})
        self.assertEqual(status, 0, output)

    def test_passes_another_project(self) -> None:
        status, output = self._run(
            {"README.md": "Built on https://github.com/example/other-kit and https://github.com/symfony/ux.\n"}
        )
        self.assertEqual(status, 0, output)

    def test_passes_the_owner_alone(self) -> None:
        status, output = self._run({"README.md": "Maintained by https://github.com/acme.\n"})
        self.assertEqual(status, 0, output)

    def test_passes_a_sibling_repository_of_the_owner(self) -> None:
        status, output = self._run(
            {"README.md": "The runner: https://github.com/acme/another-project and https://acme.github.io/another-project/.\n"}
        )
        self.assertEqual(status, 0, output)

    def test_passes_another_owners_repository_of_the_same_name(self) -> None:
        status, output = self._run({"README.md": "Not to be confused with https://github.com/someone/kit.\n"})
        self.assertEqual(status, 0, output)

    def test_fails_a_repository_name_in_another_case(self) -> None:
        status, output = self._run({"README.md": "Intro.\nhttps://github.com/acme/Kit\n"})
        self.assertEqual(status, 1, output)
        self.assertRegex(output, re.compile(r"README\.md:2: "))

    def test_fails_a_miscased_website_url(self) -> None:
        status, output = self._run({"docs/guide.md": "Intro.\nWebsite: <https://acme.github.io/Kit/>.\n"})
        self.assertEqual(status, 1, output)
        self.assertRegex(output, re.compile(r"docs/guide\.md:2: "))

    def test_fails_a_miscased_raw_url(self) -> None:
        status, output = self._run({"FOR-AGENTS.md": "Intro.\nhttps://raw.githubusercontent.com/acme/KIT/main/FOR-AGENTS.md\n"})
        self.assertEqual(status, 1, output)
        self.assertRegex(output, re.compile(r"FOR-AGENTS\.md:2: "))

    def test_fails_a_template_with_a_miscased_slug(self) -> None:
        status, output = self._run(
            {"test-host/templates/base.html.twig": "Intro.\n{% set repository = 'https://github.com/acme/Kit' %}\n"}
        )
        self.assertEqual(status, 1, output)
        self.assertRegex(output, re.compile(r"test-host/templates/base\.html\.twig:2: "))

    def test_fails_a_workflow_with_a_miscased_slug(self) -> None:
        status, output = self._run({".github/workflows/ci.yml": "Intro.\nrun: echo https://github.com/acme/Kit\n"})
        self.assertEqual(status, 1, output)
        self.assertRegex(output, re.compile(r"\.github/workflows/ci\.yml:2: "))

    def test_reads_changelog_released_sections_as_history_and_checks_link_references(self) -> None:
        changelog = "\n".join(
            [
                "# Changelog",
                "",
                "## [Unreleased]",
                "",
                "- Updated: the kit is at <https://github.com/acme/kit>.",
                "",
                "## [0.1.0] - 2026-10-06",
                "",
                "- Install with `--kit=https://github.com/acme/Kit`.",
                "",
                "[Unreleased]: https://github.com/acme/kit/compare/0.1.0...HEAD",
                "[0.1.0]: https://github.com/acme/kit/releases/tag/0.1.0",
                "",
            ]
        )
        status, output = self._run({"CHANGELOG.md": changelog})
        self.assertEqual(status, 0, output)

        stale_status, stale_output = self._run(
            {"CHANGELOG.md": changelog.replace("[0.1.0]: https://github.com/acme/kit/", "[0.1.0]: https://github.com/acme/Kit/")}
        )
        self.assertEqual(stale_status, 1, stale_output)
        self.assertRegex(stale_output, r"CHANGELOG\.md:12: ")

        unreleased_status, unreleased_output = self._run(
            {"CHANGELOG.md": changelog.replace("<https://github.com/acme/kit>", "<https://github.com/acme/Kit>")}
        )
        self.assertEqual(unreleased_status, 1, unreleased_output)
        self.assertRegex(unreleased_output, r"CHANGELOG\.md:5: ")

    def test_skips_dependencies_and_build_output(self) -> None:
        status, output = self._run(
            {
                "node_modules/x/README.md": "https://github.com/acme/Kit",
                "test-host/vendor/x/README.md": "https://github.com/acme/Kit",
                "README.md": "https://github.com/acme/kit",
            }
        )
        self.assertEqual(status, 0, output)

    def test_fails_on_a_manifest_whose_homepage_is_not_a_github_repository(self) -> None:
        status, output = self._run({}, "https://example.com/kit")
        self.assertEqual(status, 1)
        self.assertRegex(output, r"homepage")


if __name__ == "__main__":
    unittest.main()
