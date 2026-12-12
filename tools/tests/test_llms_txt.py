"""Run tools/llms_txt.py on a small kit in a scratch Git repository.

Verifies that llms.txt describes the latest release in CHANGELOG.md, never a branch, and once that
release is tagged it is the tag's own copy, so a recipe merged since never appears in it.

Run: python3 -B -m unittest tools/tests/test_llms_txt.py
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.lib.kit import read_utf8, write_utf8

REPO_ROOT = Path(__file__).resolve().parents[2]

UNRELEASED = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- `card`: a card.\n\n## [1.2.0] - 2026-01-01\n"

_COPIED_TOOLS: tuple[str, ...] = (
    "tools/__init__.py",
    "tools/lib/__init__.py",
    "tools/llms_txt.py",
    "tools/kit_identity.py",
    "tools/lib/config.py",
    "tools/lib/kit.py",
    "tools/lib/companions.py",
    "tools/lib/ontology.py",
)


class _ScratchKit:
    def __init__(self, directory: Path) -> None:
        self.dir = directory

    def write(self, rel: str, content: str) -> None:
        write_utf8(self.dir / rel, content)

    def read(self, rel: str) -> str:
        return read_utf8(self.dir / rel)

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "-B", "tools/llms_txt.py", *args],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
        )

    def git(self, *args: str) -> None:
        out = subprocess.run(
            ["git", "-c", "user.name=Local proof", "-c", "user.email=proof@example.invalid", *args],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if out.returncode != 0:
            raise AssertionError(out.stderr)

    def llms(self) -> str:
        return self.read("llms.txt")


class LlmsTxtTest(unittest.TestCase):
    def _kit(self, changelog: str) -> _ScratchKit:
        tmp = tempfile.TemporaryDirectory(prefix="llms-txt-")
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        for tool in _COPIED_TOOLS:
            dest = directory / tool
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / tool, dest)
        k = _ScratchKit(directory)
        k.write(
            "manifest.json",
            json.dumps(
                {
                    "name": "Fixture",
                    "homepage": "https://github.com/example/kit",
                    "description": "A fixture kit.",
                }
            ),
        )
        k.write(
            "website/resources/guides.json",
            json.dumps(
                {
                    "install": {"file": "INSTALL.md", "title": "Install", "description": "Install the kit."},
                    "guide": {"file": "docs/GUIDE.md", "title": "Guide", "description": "Use the kit."},
                    "application-testing": {
                        "file": "docs/APPLICATION-TESTING.md",
                        "title": "Application testing",
                        "description": "Verify an app.",
                    },
                }
            ),
        )
        k.write("CHANGELOG.md", changelog)
        k.write("button/manifest.json", "{}")
        k.write("button/README.md", "# Button\n\nA button.\n\n::: installation\n")
        k.write(
            "docs/RECIPES.md",
            "# Recipes\n\n## Basic\n\n| Install | Description |\n|---|---|\n| [`button`](../button/README.md) | A button. |\n",
        )
        k.write("FOR-AGENTS.md", "# Agents\n\n<!-- recipes:start -->\n<!-- recipes:end -->\n")
        k.write("docs/PROJECT-AGENTS-SNIPPET.md", "# Snippet\n")
        return k

    def test_llms_txt_names_latest_release_never_a_branch_even_with_unreleased_entries(self) -> None:
        k = self._kit(UNRELEASED)
        k.git("init", "-q")
        run = k.run()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        llms = k.llms()
        self.assertRegex(llms, r"--kit=https://github\.com/example/kit:1\.2\.0`")
        self.assertRegex(llms, r"raw\.githubusercontent\.com/example/kit/1\.2\.0/button/README\.md")
        for path in ("INSTALL.md", "docs/GUIDE.md", "docs/APPLICATION-TESTING.md"):
            self.assertIn(f"(https://raw.githubusercontent.com/example/kit/1.2.0/{path})", llms, path)
        self.assertNotRegex(llms, r":dev\b|/dev/")
        self.assertEqual(k.run("--check").returncode, 0)

    def test_source_recipe_notes_follow_kit_identity_and_preserve_recipe_text(self) -> None:
        k = self._kit(UNRELEASED)
        self.assertEqual(k.run().returncode, 0)
        path = "button/README.md"
        doc = k.read(path)
        self.assertTrue(doc.startswith("# Button\n\nA button.\n\n::: installation\n"))
        self.assertIn("(https://example.github.io/kit/?recipe=button#recipes)", doc)
        self.assertIn("(../INSTALL.md#choosing-a-revision)", doc)
        self.assertNotIn("vendor/bin/uxor", doc)
        k.write(path, doc.replace("?recipe=button", "?recipe=old-name"))
        stale = k.run("--check")
        self.assertEqual(stale.returncode, 1)
        self.assertRegex(stale.stderr, r"button/README\.md is stale")
        self.assertEqual(k.run().returncode, 0)
        self.assertEqual(k.read(path), doc)

    def test_recipe_notes_preserve_crlf_source_files_when_generated_and_checked_repeatedly(self) -> None:
        k = self._kit(UNRELEASED)
        path = "button/README.md"
        k.write(path, "# Button\r\n\r\nA button.\r\n\r\n::: installation\r\n\r\n## Usage\r\n")
        self.assertEqual(k.run().returncode, 0)
        generated = k.read(path)
        self.assertEqual(len(generated.split("<!-- recipe-source-note -->")), 2)
        self.assertNotIn("\n", generated.replace("\r\n", ""))
        self.assertTrue(generated.endswith("\r\n\r\n## Usage\r\n"))
        self.assertEqual(k.run("--check").returncode, 0)
        self.assertEqual(k.run().returncode, 0)
        self.assertEqual(k.read(path), generated)

    def test_no_released_version_in_changelog_is_an_error_never_a_branch(self) -> None:
        k = self._kit("# Changelog\n\n## [Unreleased]\n\n- `card`: a card.\n")
        run = k.run()
        self.assertEqual(run.returncode, 1)
        self.assertRegex(run.stderr, r"no `## \[X\.Y\.Z\]` heading")

    def test_once_release_is_tagged_llms_txt_is_tag_copy_and_newer_recipes_stay_out(self) -> None:
        k = self._kit("# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2026-01-01\n")
        k.git("init", "-q")
        self.assertEqual(k.run().returncode, 0)
        k.git("add", "-A")
        k.git("commit", "-q", "-m", "release 1.2.0")
        k.git("tag", "-a", "1.2.0", "-m", "Fixture 1.2.0")
        released = k.llms()

        # a recipe merged after the release, with its unreleased entry
        k.write("CHANGELOG.md", UNRELEASED)
        k.write("card/manifest.json", "{}")
        k.write("card/README.md", "# Card\n\nA card.\n\n::: installation\n")
        k.write("docs/RECIPES.md", f"{k.read('docs/RECIPES.md')}| [`card`](../card/README.md) | A card. |\n")
        run = k.run()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(k.llms(), released, "the tag copy, unchanged")
        self.assertNotRegex(k.llms(), r"card")
        self.assertRegex(k.read("card/README.md"), r"https://example\.github\.io/kit/\?recipe=card#recipes")
        # the agent table of FOR-AGENTS.md still follows the working tree
        self.assertRegex(k.read("FOR-AGENTS.md"), r"`card`")
        self.assertEqual(k.run("--check").returncode, 0)

        # an llms.txt edited by hand differs from the tag copy: --check fails
        k.write("llms.txt", f"{released}\nedited\n")
        check = k.run("--check")
        self.assertEqual(check.returncode, 1)
        self.assertRegex(check.stderr, r"llms\.txt is stale")

    def test_rewrites_tagged_llms_txt_when_repository_homepage_changes_without_leaking_unreleased_entries(self) -> None:
        k = self._kit("# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2026-01-01\n")
        k.git("init", "-q")
        self.assertEqual(k.run().returncode, 0)
        k.git("add", "-A")
        k.git("commit", "-q", "-m", "release 1.2.0")
        k.git("tag", "-a", "1.2.0", "-m", "Fixture 1.2.0")

        # Add an unreleased recipe and unreleased guide after the 1.2.0 tag, and transfer the repository
        # to a new organization while 1.2.0 remains the latest release tag.
        k.write("CHANGELOG.md", UNRELEASED)
        k.write("card/manifest.json", "{}")
        k.write("card/README.md", "# Card\n\nA card.\n\n::: installation\n")
        k.write("docs/RECIPES.md", f"{k.read('docs/RECIPES.md')}| [`card`](../card/README.md) | A card. |\n")
        k.write("docs/NEW-GUIDE.md", "# New guide\n\nAdded after 1.2.0.\n")
        guides = json.loads(k.read("website/resources/guides.json"))
        guides["new-guide"] = {
            "file": "docs/NEW-GUIDE.md",
            "title": "New guide",
            "description": "Added after 1.2.0.",
            "section": "Guides",
        }
        k.write("website/resources/guides.json", json.dumps(guides, indent=2) + "\n")
        k.write(
            "manifest.json",
            json.dumps(
                {
                    "name": "Fixture",
                    "homepage": "https://github.com/neworg/kit",
                    "description": "A fixture kit.",
                }
            ),
        )
        stale = k.run("--check")
        self.assertEqual(stale.returncode, 1)
        self.assertRegex(stale.stderr, r"llms\.txt is stale")

        run = k.run()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        llms = k.llms()
        self.assertRegex(llms, r"--kit=https://github\.com/neworg/kit:1\.2\.0`")
        self.assertRegex(llms, r"raw\.githubusercontent\.com/neworg/kit/1\.2\.0/button/README\.md")
        self.assertNotIn("example/kit", llms)
        self.assertNotIn("example.github.io/kit", llms)
        self.assertNotIn("card", llms, "unreleased recipes added after the tag must stay out of llms.txt")
        self.assertNotIn("NEW-GUIDE.md", llms, "unreleased guides added after the tag must stay out of llms.txt")
        self.assertRegex(k.read("FOR-AGENTS.md"), r"`card`")
        self.assertEqual(k.run("--check").returncode, 0)

    def test_website_category_index_preserves_order_and_fails_checks_on_missing_or_stale_output(self) -> None:
        k = self._kit(UNRELEASED)
        categories = "website/resources/recipe-categories.json"
        k.write("card/manifest.json", "{}")
        k.write("form/manifest.json", "{}")
        k.write("card/README.md", "# Card\n\nA card.\n\n::: installation\n")
        k.write("form/README.md", "# Form\n\nA form.\n\n::: installation\n")
        k.write(
            "docs/RECIPES.md",
            "\n".join(
                [
                    "# Recipes",
                    "## Forms",
                    "| [`form`](../form/README.md) | A form. |",
                    "## Basic",
                    "| [`card`](../card/README.md) | A card. |",
                    "| [`button`](../button/README.md) | A button. |",
                ]
            )
            + "\n",
        )

        self.assertRegex(k.run("--check").stderr, r"website/resources/recipe-categories\.json is stale")
        write = k.run()
        self.assertEqual(write.returncode, 0, write.stderr)
        generated = json.loads(k.read(categories))
        self.assertEqual(
            generated,
            [
                {"title": "Forms", "recipes": ["form"]},
                {"title": "Basic", "recipes": ["card", "button"]},
            ],
        )
        self.assertEqual(k.run("--check").returncode, 0)

        generated[1]["recipes"].reverse()
        k.write(categories, json.dumps(generated, indent=2) + "\n")
        stale = k.run("--check")
        self.assertEqual(stale.returncode, 1)
        self.assertRegex(stale.stderr, r"website/resources/recipe-categories\.json is stale")

    def test_shipped_readme_and_install_repository_links_stay_pinned_to_release_ref(self) -> None:
        k = self._kit(UNRELEASED)
        k.write("README.md", "# Fixture\n\nSee [Guide](https://github.com/example/kit/blob/main/docs/GUIDE.md).\n")
        k.write(
            "INSTALL.md",
            "# Install\n\nSee [Catalog](https://github.com/example/kit/blob/0.9.0/docs/RECIPES.md) and [Agents](https://github.com/example/kit/blob/HEAD/FOR-AGENTS.md).\n",
        )

        before = k.run("--check")
        self.assertEqual(before.returncode, 1)
        self.assertRegex(before.stderr, r"README\.md is stale")
        self.assertRegex(before.stderr, r"INSTALL\.md is stale")

        self.assertEqual(k.run().returncode, 0)
        self.assertRegex(k.read("README.md"), r"https://github\.com/example/kit/blob/1\.2\.0/docs/GUIDE\.md")
        self.assertRegex(k.read("INSTALL.md"), r"https://github\.com/example/kit/blob/1\.2\.0/docs/RECIPES\.md")
        self.assertRegex(k.read("INSTALL.md"), r"https://github\.com/example/kit/blob/1\.2\.0/FOR-AGENTS\.md")
        self.assertEqual(k.run("--check").returncode, 0)

    def test_companions_json_generates_install_and_security_sections_and_fails_check_on_drift(self) -> None:
        k = self._kit(UNRELEASED)
        k.write(
            "config/project/companions.json",
            json.dumps(
                [
                    {
                        "packageName": "example/helper",
                        "title": "Helper",
                        "repo": "example/helper-repo",
                        "docsUrl": "https://example.github.io/helper-repo/",
                        "defaultBranch": "main",
                        "composerType": "library",
                        "requiredComposerPlugins": [],
                        "role": "Dev-only helper library for offline docs.",
                        "boundaries": ["Stays in `require-dev` and disappears with `--no-dev`."],
                        "docsLinks": [{"label": "Install & overview", "path": "install/"}],
                        "installQualifier": "installs no recipes",
                        "testedCompatibility": "PHP 8.4+ and Symfony 7.4 LTS",
                        "installSummary": "Ships offline references and wiring checks. Disappears with `--no-dev`.",
                        "securitySummary": "providing helper references",
                        "boundaryPatterns": ["--no-dev"],
                    }
                ],
                indent=4,
            )
            + "\n",
        )
        k.write("INSTALL.md", "# Install\n\n## Optional companion packages\n\n<!-- companions:start -->\nstale\n<!-- companions:end -->\n")
        k.write("SECURITY.md", "# Security\n\n## Companion packages\n\n<!-- companions:start -->\nstale\n<!-- companions:end -->\n")

        before = k.run("--check")
        self.assertEqual(before.returncode, 1)
        self.assertRegex(before.stderr, r"INSTALL\.md is stale")
        self.assertRegex(before.stderr, r"SECURITY\.md is stale")

        self.assertEqual(k.run().returncode, 0)
        install = k.read("INSTALL.md")
        security = k.read("SECURITY.md")
        llms = k.llms()
        self.assertRegex(
            install,
            r"\| `example/helper` \| \[Docs\]\(https://example\.github\.io/helper-repo/\) · \[example/helper-repo\]\(https://github\.com/example/helper-repo\)",
        )
        self.assertRegex(install, r"\[Install & overview\]\(https://example\.github\.io/helper-repo/install/\)")
        self.assertRegex(install, r"Ships offline references and wiring checks\. Disappears with `--no-dev`\.")
        self.assertRegex(security, r"- \*\*`example/helper`\*\* \(\[`example/helper-repo`\]\(https://github\.com/example/helper-repo\)")
        self.assertRegex(llms, r"## Optional companion packages")
        self.assertRegex(llms, r"\[llms\.txt\]\(https://example\.github\.io/helper-repo/llms\.txt\)")
        self.assertEqual(k.run("--check").returncode, 0)

    def test_contributor_guides_render_under_contributing_section_without_duplicating_optional_link(self) -> None:
        k = self._kit(UNRELEASED)
        k.write(
            "website/resources/guides.json",
            json.dumps(
                {
                    "install": {"section": "Getting started", "file": "INSTALL.md", "title": "Install", "description": "Install."},
                    "contributing": {
                        "section": "Contributing",
                        "audience": "contributor",
                        "file": "CONTRIBUTING.md",
                        "title": "Contributing",
                        "description": "Contribute to the kit.",
                    },
                    "ci": {
                        "section": "Contributing",
                        "audience": "contributor",
                        "file": "docs/CI.md",
                        "title": "CI",
                        "description": "Workflow reference.",
                    },
                }
            ),
        )
        self.assertEqual(k.run().returncode, 0)
        llms = k.llms()
        self.assertIn("## Contributing\n\n- [Contributing](https://raw.githubusercontent.com/example/kit/1.2.0/CONTRIBUTING.md): Contribute to the kit.\n- [CI](https://raw.githubusercontent.com/example/kit/1.2.0/docs/CI.md): Workflow reference.\n", llms)
        self.assertEqual(llms.count("/CONTRIBUTING.md)"), 1, "CONTRIBUTING.md must appear once in llms.txt")
        self.assertNotIn("### Contributing", llms, "contributor guides stay out of consumer Start here section")
        self.assertEqual(k.run("--check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
