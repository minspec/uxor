"""Fail-closed allowlist and mutation tests for tools/check_kit_archive.py.

Run: python3 -B -m unittest tools/tests/test_check_kit_archive.py
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from tools.check_kit_archive import (
    ALLOWED_ROOT_FILES,
    check_repository_archive,
    verify_kit_archive,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class _FixtureRepo:
    def __init__(self, directory: Path) -> None:
        self.dir = directory

    def write(self, rel: str, content: str) -> None:
        full = self.dir / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)

    def git(self, *args: str) -> str:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(self.dir),
                "-c",
                "user.name=Local Test",
                "-c",
                "user.email=test@example.invalid",
                *args,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout


class CheckKitArchiveTest(unittest.TestCase):
    def _make_repo(self) -> _FixtureRepo:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-kit-archive-test-")
        self.addCleanup(tmp.cleanup)
        repo = _FixtureRepo(Path(tmp.name))
        repo.git("init", "-q")
        repo.write(
            ".gitattributes",
            "\n".join(
                [
                    "/.github export-ignore",
                    "/.agents export-ignore",
                    "/docs export-ignore",
                    "/tools export-ignore",
                    "/*/tests export-ignore",
                    "/.gitattributes export-ignore",
                ]
            )
            + "\n",
        )
        repo.write("manifest.json", json.dumps({"name": "Fixture", "homepage": "https://github.com/example/kit"}))
        repo.write("README.md", "# Fixture\n")
        repo.write("INSTALL.md", "# Install\n")
        repo.write("LICENSE", "MIT\n")
        repo.write("NOTICE", "Notice\n")
        repo.write("icon.svg", "<svg></svg>\n")
        repo.write("kit.css", "/* css */\n")
        repo.write("kit.js", "// js\n")
        repo.write(
            "button/manifest.json",
            json.dumps(
                {
                    "type": "component",
                    "name": "Button",
                    "copy-files": {"templates/": "templates/"},
                }
            ),
        )
        repo.write("button/README.md", "# Button\n")
        repo.write("button/templates/components/Button.html.twig", "<button></button>\n")
        repo.write("button/tests/button.spec.ts", "// ignored recipe test\n")
        repo.write("tools/helper.py", "# ignored tool\n")
        repo.write(".agents/skills/test-host/SKILL.md", "# ignored agent skill\n")
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "initial fixture")
        return repo

    def test_real_uxor_repository_archive_passes_fail_closed_allowlist(self) -> None:
        result = check_repository_archive(REPO_ROOT, "HEAD")
        self.assertEqual(result["problems"], [])
        self.assertGreaterEqual(
            result["recipeCount"],
            60,
            f"expected full recipe catalog, got {result['recipeCount']}",
        )
        self.assertGreater(result["fileCount"], result["recipeCount"] * 2)

        cli = subprocess.run(
            [sys.executable, "-I", "-B", "tools/check_kit_archive.py"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertRegex(cli.stdout, r"Kit archive verified:")

    def test_clean_minimal_kit_fixture_passes(self) -> None:
        repo = self._make_repo()
        result = check_repository_archive(repo.dir, "HEAD")
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["recipeCount"], 1)
        self.assertEqual(result["fileCount"], len(ALLOWED_ROOT_FILES) + 3)

    def test_rejects_unexpected_root_executable_or_metadata_file(self) -> None:
        repo = self._make_repo()
        repo.write("agent-status", "#!/bin/sh\necho leak\n")
        os.chmod(repo.dir / "agent-status", 0o755)
        repo.write(".env", "APP_SECRET=not-for-export\n")
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "add stray root files")

        result = check_repository_archive(repo.dir, "HEAD")
        joined = "\n".join(result["problems"])
        self.assertIn("Unexpected root file exported in kit archive: agent-status", joined)
        self.assertIn("Unexpected root file exported in kit archive: .env", joined)

    def test_rejects_unrelated_files_inside_recipe_directory_outside_copy_files(self) -> None:
        repo = self._make_repo()
        repo.write("button/maintainer-notes.txt", "internal scratch note\n")
        repo.write("button/notes/todo.md", "# not part of recipe payload\n")
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "add stray files inside recipe")

        result = check_repository_archive(repo.dir, "HEAD")
        joined = "\n".join(result["problems"])
        self.assertRegex(
            joined,
            r"Unexpected file inside recipe directory exported in kit archive: button/maintainer-notes\.txt",
        )
        self.assertRegex(
            joined,
            r"Unexpected file inside recipe directory exported in kit archive: button/notes/todo\.md",
        )

    def test_rejects_unignored_agent_tool_or_recipe_test_directories(self) -> None:
        repo = self._make_repo()
        repo.write(".gitattributes", "/.gitattributes export-ignore\n")
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "drop directory export-ignore rules")

        result = check_repository_archive(repo.dir, "HEAD")
        joined = "\n".join(result["problems"])
        self.assertRegex(joined, r"Unexpected top-level directory exported in kit archive: \.agents/")
        self.assertRegex(joined, r"Unexpected top-level directory exported in kit archive: tools/")
        self.assertRegex(joined, r"Recipe test path must be export-ignored: button/tests/button\.spec\.ts")

    def test_rejects_symlinks_exported_inside_recipe_or_root(self) -> None:
        repo = self._make_repo()
        os.symlink("../LICENSE", repo.dir / "button/LINK")
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "add symlink inside recipe")

        result = check_repository_archive(repo.dir, "HEAD")
        self.assertTrue(
            any("symlink" in p and "button/LINK" in p for p in result["problems"]),
            "\n".join(result["problems"]),
        )

    def test_rejects_missing_required_root_or_recipe_payload(self) -> None:
        repo = self._make_repo()
        repo.write(
            ".gitattributes",
            "\n".join(
                [
                    "/.github export-ignore",
                    "/.agents export-ignore",
                    "/docs export-ignore",
                    "/tools export-ignore",
                    "/*/tests export-ignore",
                    "/.gitattributes export-ignore",
                    "/INSTALL.md export-ignore",
                    "/button/README.md export-ignore",
                ]
            )
            + "\n",
        )
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "export-ignore required kit files")

        result = check_repository_archive(repo.dir, "HEAD")
        joined = "\n".join(result["problems"])
        self.assertRegex(joined, r"Required root kit file missing from archive: INSTALL\.md")
        self.assertRegex(joined, r"Required recipe file missing from archive: button/README\.md")

    def test_rejects_hardlinks_non_regular_entries_and_path_traversal_in_tar_entries(self) -> None:
        base_entries = [
            {
                "name": name,
                "typeflag": "0",
                "content": (
                    json.dumps({"name": "Fixture", "homepage": "https://github.com/example/kit"}).encode("utf-8")
                    if name == "manifest.json"
                    else b"ok\n"
                ),
            }
            for name in sorted(ALLOWED_ROOT_FILES)
        ] + [
            {"name": "button/", "typeflag": "5", "content": None},
            {"name": "button/manifest.json", "typeflag": "0", "content": b"{}"},
            {"name": "button/README.md", "typeflag": "0", "content": b"# Button\n"},
            {"name": "button/hardlink", "typeflag": "1", "linkname": "LICENSE", "content": None},
            {"name": "button/fifo", "typeflag": "6", "content": None},
            {"name": "../escape.txt", "typeflag": "0", "content": b"x"},
            {"name": "/etc/passwd", "typeflag": "0", "content": b"x"},
        ]
        result = verify_kit_archive(
            base_entries,
            {
                "recipes": ["button"],
                "expectedRecipeFiles": ["button/manifest.json", "button/README.md"],
            },
        )
        joined = "\n".join(result["problems"])
        self.assertRegex(joined, re.compile(r"hardlink.*button/hardlink"))
        self.assertRegex(joined, re.compile(r"type=6.*button/fifo"))
        self.assertRegex(joined, re.compile(r"Unsafe traversal.*\.\./escape\.txt"))
        self.assertRegex(joined, re.compile(r"Unsafe absolute.*/etc/passwd"))


if __name__ == "__main__":
    unittest.main()
