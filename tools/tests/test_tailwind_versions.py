"""The Tailwind CSS versions of the repository stay aligned with zero npm Tailwind dependency.

Checks tools/contrast/tailwind-palette.json against test-host's symfonycasts_tailwind binary_version, verifies
package.json stays Playwright-only, and runs tools/build-static.sh against readable and unreadable config fixtures.
Run: python3 -B -m unittest tools/tests/test_tailwind_versions.py
"""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPILERS = ("test-host/config/packages/symfonycasts_tailwind.yaml",)


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _loads_strict_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


class TailwindVersionsTest(unittest.TestCase):
    def _palette_version(self) -> str:
        palette_data = _loads_strict_json(_read("tools/contrast/tailwind-palette.json"))
        version = palette_data.get("version") or ""
        self.assertRegex(version, r"^\d+\.\d+\.\d+\Z", "tools/contrast/tailwind-palette.json records a Tailwind version")
        colors = palette_data.get("colors") or {}
        self.assertGreater(len(colors), 200, "tools/contrast/tailwind-palette.json contains the Tailwind color palette")
        self.assertTrue(
            bool(colors.get("color-white")) and bool(colors.get("color-blue-700")),
            "tools/contrast/tailwind-palette.json includes standard Tailwind colors",
        )
        return version

    def _binary_version(self, rel_path: str) -> str:
        # TailwindBundle puts the value in the release's download URL as written: Tailwind's tags start with v
        match = re.search(r"""^\s*binary_version:\s*['"]?(v?)(\d+\.\d+\.\d+)['"]?\s*(?:#.*)?$""", _read(rel_path), re.MULTILINE)
        self.assertIsNotNone(match, f"{rel_path} pins binary_version")
        assert match is not None
        self.assertEqual(match.group(1), "v", f"{rel_path}: binary_version names Tailwind's release tag, v{match.group(2)}")
        return match.group(2)

    def _build_static_with(self, yaml_content: str) -> tuple[int, str, str]:
        """Run tools/build-static.sh in a scratch root with stand-in php/composer; php exits 42 at tailwind:build."""
        with tempfile.TemporaryDirectory(prefix="build-static-tailwind-") as tmp:
            scratch = Path(tmp)
            os.symlink(REPO_ROOT / "tools", scratch / "tools")
            config_dir = scratch / "test-host/config/packages"
            config_dir.mkdir(parents=True)
            (config_dir / "symfonycasts_tailwind.yaml").write_text(yaml_content, encoding="utf-8")
            calls = scratch / "php-calls.log"
            php = scratch / "php"
            php.write_text(
                f"#!/usr/bin/env bash\necho \"$*\" >> {shlex.quote(str(calls))}\n"
                "case \"$*\" in *tailwind:build*) exit 42 ;; esac\nexit 0\n",
                encoding="utf-8",
            )
            composer = scratch / "composer"
            composer.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            os.chmod(php, 0o755)
            os.chmod(composer, 0o755)

            for git_args in (
                ["git", "init", "-q"],
                [
                    "git",
                    "-c",
                    "user.name=test",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgSign=false",
                    "commit",
                    "-q",
                    "--allow-empty",
                    "-m",
                    "scratch",
                ],
            ):
                git_res = subprocess.run(git_args, cwd=scratch, text=True, capture_output=True, check=False)
                self.assertEqual(git_res.returncode, 0, git_res.stderr)

            result = subprocess.run(
                ["bash", str(scratch / "tools/build-static.sh"), str(scratch / "site")],
                cwd=scratch,
                text=True,
                capture_output=True,
                env={**os.environ, "PHP": str(php), "COMPOSER_BIN": str(composer)},
                timeout=30,
                check=False,
            )
            output = result.stdout + result.stderr
            php_calls = calls.read_text(encoding="utf-8") if calls.exists() else ""
            return result.returncode, output, php_calls

    def _assert_readable_version(self, yaml_content: str, version: str) -> None:
        status, output, php_calls = self._build_static_with(yaml_content)
        self.assertRegex(php_calls, r"bin/console tailwind:build", f"the script reached tailwind:build (exit {status}):\n{output}")
        self.assertEqual(status, 42, "it stopped at the stand-in tailwind:build, not before")
        line = next(
            (text for text in output.split("\n") if re.search(r"tailwind", text, re.IGNORECASE) and re.search(r"\d+\.\d+\.\d+", text)),
            None,
        )
        self.assertIsNotNone(line, f"a line names the Tailwind compiler's version:\n{output}")
        assert line is not None
        found_versions = " ".join(re.findall(r"v?\d+\.\d+\.\d+", line))
        self.assertEqual(found_versions, version, f"it names {version}, the version configured: {line}")
        self.assertNotRegex(output, re.compile(r"unknown", re.IGNORECASE), "no version reported as unknown")

    def _assert_unreadable_version(self, yaml_content: str) -> None:
        status, output, php_calls = self._build_static_with(yaml_content)
        self.assertNotRegex(php_calls, r"tailwind:build", f"tailwind:build never runs:\n{output}")
        self.assertNotEqual(status, 0, "the script fails")
        self.assertNotRegex(output, re.compile(r"unknown", re.IGNORECASE), "no version reported as unknown")
        self.assertRegex(output, r"binary_version", f"the error names binary_version:\n{output}")

    def test_test_host_standalone_cli_matches_tailwind_palette_json(self) -> None:
        palette_version = self._palette_version()
        for rel_path in COMPILERS:
            self.assertEqual(
                self._binary_version(rel_path),
                palette_version,
                f"{rel_path} binary_version against tools/contrast/tailwind-palette.json {palette_version}",
            )

    def test_package_json_keeps_npm_strictly_scoped_to_playwright_e2e(self) -> None:
        pkg = _loads_strict_json(_read("package.json"))
        lock = _loads_strict_json(_read("package-lock.json"))
        self.assertIsNone((pkg.get("devDependencies") or {}).get("tailwindcss"), "package.json does not depend on tailwindcss")
        self.assertIsNone((pkg.get("dependencies") or {}).get("tailwindcss"), "package.json has no tailwindcss dependency")
        self.assertIsNone((lock.get("packages") or {}).get("node_modules/tailwindcss"), "package-lock.json does not install tailwindcss")

    def test_build_static_names_tailwind_compiler_version_before_tailwind_build(self) -> None:
        lines = _read("tools/build-static.sh").split("\n")
        build = next(
            (i for i, line in enumerate(lines) if re.search(r"bin/console tailwind:build\b", line) and not re.match(r"^\s*#", line)),
            -1,
        )
        self.assertGreaterEqual(build, 0, "tools/build-static.sh runs tailwind:build")
        logs = [
            line
            for line in lines[:build]
            if re.match(r"^\s*(?:echo|printf)\b", line) and re.search(r"tailwind", line, re.IGNORECASE)
        ]
        self.assertGreater(len(logs), 0, "a line printed before tailwind:build names the Tailwind compiler")
        # the version printed is the one found at build time, not a literal copied into the script
        self.assertTrue(
            any("$" in line and re.search(r"\d+\.\d+\.\d+", line) is None for line in logs),
            f"the printed Tailwind version comes from a variable or command, not a literal: {' | '.join(logs)}",
        )

    def test_build_static_prints_single_quoted_binary_version_before_tailwind_build(self) -> None:
        self._assert_readable_version("symfonycasts_tailwind:\n    binary_version: 'v4.3.5'\n", "v4.3.5")

    def test_build_static_prints_double_quoted_binary_version_before_tailwind_build(self) -> None:
        self._assert_readable_version('symfonycasts_tailwind:\n    binary_version: "v4.1.12"\n', "v4.1.12")

    def test_build_static_prints_unquoted_binary_version_before_tailwind_build(self) -> None:
        self._assert_readable_version("symfonycasts_tailwind:\n    binary_version: v4.2.0\n", "v4.2.0")

    def test_build_static_prints_single_quoted_commented_binary_version_before_tailwind_build(self) -> None:
        self._assert_readable_version(
            "symfonycasts_tailwind:\n    # the CLI tailwind:build downloads\n    binary_version: 'v4.0.17' # pinned\n",
            "v4.0.17",
        )

    def test_build_static_fails_before_tailwind_build_on_no_binary_version(self) -> None:
        self._assert_unreadable_version("symfonycasts_tailwind:\n    input_css: 'assets/styles/app.css'\n")

    def test_build_static_fails_before_tailwind_build_on_empty_binary_version(self) -> None:
        self._assert_unreadable_version("symfonycasts_tailwind:\n    binary_version: ''\n")

    def test_build_static_fails_before_tailwind_build_on_commented_out_binary_version(self) -> None:
        self._assert_unreadable_version("symfonycasts_tailwind:\n    # binary_version: 'v4.3.5'\n")


if __name__ == "__main__":
    unittest.main()
