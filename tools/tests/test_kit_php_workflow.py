"""Kit PHP's order in ci.yml: deterministic checks before PHPUnit, independent PHPUnit/PHPStan, and Mate guidance.

Run: python3 -B -m unittest tools/tests/test_kit_php_workflow.py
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
WORKFLOW = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
JOB = next(
    (
        text
        for text in re.split(r"\n(?= {4}[a-z0-9-]+:\n)", WORKFLOW)
        if re.search(r"^ {4}php:\n {8}name: Kit PHP and Runtime export$", text, re.MULTILINE)
    ),
    None,
)
if JOB is None:
    raise AssertionError("ci.yml has a Kit PHP and Runtime export job")
STEPS = re.split(r"\n(?= {12}- )", JOB)[1:]

BROKEN = "<?php\nfunction (\n"


def _named(name: str) -> dict[str, Any]:
    index = next((i for i, step in enumerate(STEPS) if f"- name: {name}\n" in step), -1)
    if index < 0:
        raise AssertionError(f"Kit PHP has a step named {name}")
    match = re.search(r"^ {14}if: (.+)$", STEPS[index], re.MULTILINE)
    return {"index": index, "text": STEPS[index], "if": match.group(1) if match else ""}


def _run(script: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        cwd=cwd,
        text=True,
        capture_output=True,
        env={**os.environ, **(env or {})},
        check=False,
    )


def _linted(output: str, rel_path: str) -> bool:
    """Whether PHP's lint reported a parse error in `rel_path` (as given, or with ./ before it)."""
    return any(line in (f"Errors parsing {rel_path}", f"Errors parsing ./{rel_path}") for line in output.split("\n"))


def _script(step: dict[str, Any]) -> str:
    match = re.search(r"^ {14}run: \|\n([\s\S]*)\Z", step["text"], re.MULTILINE)
    if not match:
        raise AssertionError("step has a block run script")
    return re.sub(r"^ {18}", "", match.group(1), flags=re.MULTILINE)


class KitPhpWorkflowTest(unittest.TestCase):
    def _repository(self, files: dict[str, str]) -> tuple[Path, Path]:
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="kit-php-dash-")))
        for rel_path, text in files.items():
            target = directory / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=directory, check=True)
        subprocess.run(["git", "add", "--", *files.keys()], cwd=directory, check=True)
        temp = directory / ".runner-temp"
        temp.mkdir()
        return directory, temp

    def test_installs_analyzer_and_extensions_from_committed_lock(self) -> None:
        source = _named("Install PHPStan")["text"]
        for extension in ("json", "lock"):
            self.assertIn(
                f'git show "$GITHUB_SHA:tools/ci/phpstan/composer.{extension}" > "$RUNNER_TEMP/phpstan/composer.{extension}"',
                source,
            )
        self.assertIn('composer install --working-dir="$RUNNER_TEMP/phpstan"', source)

    def test_checks_tracked_php_outside_website_including_extensionless_scripts_before_phpunit(self) -> None:
        syntax = _named("Syntax")
        self.assertIn("git ls-files -z '*.php' ':(exclude)website/**'", syntax["text"])
        for script_path in ("test-host/bin/console", "tools/sync-test-host"):
            self.assertIn(script_path, syntax["text"], f"{script_path} (PHP without an extension)")
        self.assertRegex(syntax["text"], r"php -l")
        self.assertLess(syntax["index"], _named("PHPUnit")["index"], "before PHPUnit")

    def test_compiles_every_template_before_phpunit_even_when_syntax_failed(self) -> None:
        twig = _named("Twig syntax")
        self.assertLess(twig["index"], _named("PHPUnit")["index"], "before PHPUnit")
        self.assertRegex(twig["if"], r"!cancelled\(\)", "it runs after a failed step before it")
        self.assertRegex(
            twig["if"],
            r"steps\.php-test-host-install\.outcome == 'success'",
            "only once the test host is installed: it boots the test host's Twig",
        )

    def test_phpunit_and_phpstan_each_run_once_test_host_is_installed_independently(self) -> None:
        install = _named("Install the test host")
        self.assertRegex(install["text"], re.compile(r"^ {14}id: php-test-host-install$", re.MULTILINE))
        self.assertRegex(
            install["if"],
            r"!cancelled\(\)",
            "the install runs after a failed syntax check, so the checks after it still report",
        )
        for name in ("PHPUnit", "Install PHPStan", "PHPStan"):
            step = _named(name)
            self.assertRegex(step["if"], r"!cancelled\(\)", f"{name} runs after a failed step before it")
            self.assertRegex(step["if"], r"steps\.php-test-host-install\.outcome == 'success'", f"{name} needs the installed test host")
            self.assertNotRegex(step["if"], re.compile(r"phpunit", re.IGNORECASE), f"{name} is not conditional on PHPUnit")
        self.assertRegex(_named("PHPStan")["if"], r"steps\.php-phpstan-install\.outcome == 'success'", "PHPStan runs once installed")

    def test_checks_after_php_setup_run_only_on_that_php(self) -> None:
        setup = next((i for i, step in enumerate(STEPS) if "uses: shivammathur/setup-php@" in step), -1)
        self.assertGreaterEqual(setup, 0, "Kit PHP sets PHP up")
        self.assertRegex(STEPS[setup], re.compile(r"^ {14}id: setup-php$", re.MULTILINE))
        download = next((i for i, step in enumerate(STEPS) if "name: importmap-packages" in step), -1)
        self.assertGreaterEqual(download, 0, "Kit PHP downloads importmap packages")
        for what, step_text in (
            ("the importmap packages' download", STEPS[download]),
            ("Install the test host", _named("Install the test host")["text"]),
            ("Build and check the runtime export", _named("Build and check the runtime export")["text"]),
        ):
            match = re.search(r"^ {14}if: (.+)$", step_text, re.MULTILINE)
            condition = match.group(1) if match else ""
            self.assertRegex(condition, r"steps\.setup-php\.outcome == 'success'", f"{what} runs only after the PHP setup passed")

    def test_phpstan_reads_paths_in_its_own_step_not_from_shared_file(self) -> None:
        phpstan = _named("PHPStan")
        self.assertRegex(phpstan["text"], r"\*/manifest\.json", "it finds the recipes' src directories itself")
        self.assertNotRegex(JOB, r"php-dirs", "no file of paths passed between steps")

    def test_syntax_lints_dash_prefixed_tracked_file_as_file_never_as_option(self) -> None:
        directory, temp = self._repository(
            {
                "-n.php": BROKEN,
                "-d/x.php": BROKEN,
                "ok.php": "<?php echo 1;\n",
                "website/src/Site.php": BROKEN,
            }
        )
        result = _run(_script(_named("Syntax")), directory, {"RUNNER_TEMP": str(temp)})
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, f"two syntax errors fail the step:\n{output}")
        for rel_path in ("-n.php", "-d/x.php"):
            self.assertTrue(_linted(output, rel_path), f"{rel_path} is linted:\n{output}")
        self.assertNotRegex(output, r"Standard input|Usage: php", "no path read as an option")
        self.assertFalse(_linted(output, "website/src/Site.php"), "the standalone website owns its PHP syntax")
        self.assertRegex(output, re.compile(r"^1 files without a syntax error$", re.MULTILINE))

    def test_documented_local_commands_lint_dash_prefixed_tracked_file_as_file(self) -> None:
        ci_doc_lines = (REPO_ROOT / "docs/CI.md").read_text(encoding="utf-8").split("\n")
        ci_doc_cmd = next(
            (line.strip() for line in ci_doc_lines if "git ls-files -z '*.php'" in line and "php -l" in line),
            None,
        )
        self.assertIsNotNone(ci_doc_cmd, "docs/CI.md has a dash-safe git ls-files ... php -l command")
        check_lines = (REPO_ROOT / "tools/check").read_text(encoding="utf-8").split("\n")
        check_cmd = next(
            (line.strip() for line in check_lines if "git ls-files -z '*.php'" in line and "php -l" in line),
            None,
        )
        self.assertIsNotNone(check_cmd, "tools/check prints a dash-safe git ls-files ... php -l command")
        assert ci_doc_cmd is not None and check_cmd is not None
        for where, command in (("docs/CI.md", ci_doc_cmd), ("tools/check", check_cmd)):
            for rel_path in ("-d/x.php", "-n.php"):
                directory, _temp = self._repository({rel_path: BROKEN, "ok.php": "<?php echo 1;\n"})
                result = _run(f"{command} || true", directory)
                output = result.stdout + result.stderr
                self.assertTrue(_linted(output, rel_path), f"{where}: {rel_path} is linted:\n{output}")
                self.assertNotRegex(output, r"Standard input|Usage: php|unknown predicate", f"{where}: no path read as an option")

    def test_lints_twig_in_test_host_and_recipes_without_compiling_standalone_website(self) -> None:
        directory, _temp = self._repository(
            {
                "test-host/bin/console": '#!/bin/sh\nprintf "%s\\n" "$@"\n',
                "test-host/templates/home.html.twig": "Runtime",
                "button/manifest.json": "{}",
                "button/templates/Button.html.twig": "Recipe",
                "website/templates/pages/guide.html.twig": "{% website_only_tag %}",
            }
        )
        os.chmod(directory / "test-host/bin/console", 0o755)
        result = _run(_script(_named("Twig syntax")), directory / "test-host")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().split("\n"), ["lint:twig", "templates", "../button/templates"])

    def test_phpstan_receives_dash_prefixed_recipe_directory_as_path_never_option(self) -> None:
        directory, temp = self._repository(
            {
                "-l/manifest.json": "{}",
                "-l/src/A.php": "<?php\n",
                "ok/manifest.json": "{}",
                "ok/src/B.php": "<?php\n",
                "test-host/bin/console": "#!/bin/sh\n",
            }
        )
        os.chmod(directory / "test-host/bin/console", 0o755)
        stub = temp / "phpstan/vendor/bin/phpstan"
        stub.parent.mkdir(parents=True, exist_ok=True)
        args_file = temp / "args"
        stub.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {shlex.quote(str(args_file))}\n", encoding="utf-8")
        os.chmod(stub, 0o755)
        result = _run(_script(_named("PHPStan")), directory, {"RUNNER_TEMP": str(temp)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        args = args_file.read_text(encoding="utf-8").rstrip("\n").split("\n")
        end = args.index("--") if "--" in args else -1
        # as a Symfony Console command reads them: before `--`, an argument starting with a dash is an option
        paths = [
            re.sub(r"^\./", "", arg)
            for index, arg in enumerate(args)
            if (end >= 0 and index > end) or (not arg.startswith("-") and (end < 0 or index < end))
        ]
        for rel_path in ("-l/src", "ok/src", "test-host/src/DataTable", "test-host/tests"):
            self.assertIn(rel_path, paths, f"{rel_path} is a path PHPStan analyses: {json.dumps(args)}")

    def test_validates_composer_and_sync_parity_before_phpunit(self) -> None:
        composer = _named("The test host's composer.json and composer.lock are valid")
        self.assertRegex(composer["text"], re.compile(r"^ {14}working-directory: test-host$", re.MULTILINE))
        self.assertIn("composer validate --no-check-publish --strict", composer["text"])
        self.assertRegex(composer["if"], r"!cancelled\(\)")
        self.assertRegex(composer["if"], r"steps\.setup-php\.outcome == 'success'")
        self.assertLess(composer["index"], _named("PHPUnit")["index"], "before PHPUnit")

        sync_parity = _named("sync-test-host copies what ux:install copies")
        self.assertRegex(sync_parity["text"], re.compile(r"^ {14}working-directory: test-host$", re.MULTILINE))
        self.assertIn("bash ../tools/tests/sync-test-host.sh", sync_parity["text"])
        self.assertRegex(sync_parity["if"], r"!cancelled\(\)")
        self.assertRegex(sync_parity["if"], r"steps\.php-test-host-install\.outcome == 'success'")
        self.assertLess(sync_parity["index"], _named("PHPUnit")["index"], "before PHPUnit")

    def test_mate_guidance_check_compares_committed_extensions_list_with_discovery(self) -> None:
        step = _named("Check the test host's Mate guidance")
        self.assertRegex(step["text"], re.compile(r"^ {14}working-directory: test-host$", re.MULTILINE), "the step runs in test-host/")
        lines = [line.strip() for line in step["text"].split("\n")]
        discover = next((i for i, line in enumerate(lines) if re.search(r"^php vendor/bin/mate discover\b", line)), -1)
        diff = next((i for i, line in enumerate(lines) if line.startswith("git diff --exit-code HEAD -- ")), -1)
        self.assertGreaterEqual(discover, 0, "the step runs discovery")
        self.assertGreater(diff, discover, "then compares the committed files with what discovery wrote")
        compared = re.split(r"\s+", lines[diff][len("git diff --exit-code HEAD -- ") :])
        required = ("AGENTS.md", "CLAUDE.md", "mate/AGENT_INSTRUCTIONS.md", "mate/extensions.php")
        self.assertEqual(
            {path: path in compared for path in required},
            {path: True for path in required},
            "the committed files the step compares after discovery",
        )

    def test_summary_reports_independent_php_and_runtime_export_outcomes(self) -> None:
        summary_script = _script(_named("Summary"))
        ok = {"outcome": "success"}
        fail = {"outcome": "failure"}
        skip = {"outcome": "skipped"}
        all_php_ok = {
            "php-syntax": ok,
            "php-composer-validate": ok,
            "php-test-host-install": ok,
            "php-mate": ok,
            "php-sync-parity": ok,
            "php-twig-syntax": ok,
            "php-phpunit": ok,
            "php-phpstan-install": ok,
            "php-phpstan": ok,
        }
        cases = (
            (
                "both pass",
                "run",
                "run",
                {"setup-php": ok, "setup-importmap": ok, **all_php_ok, "runtime-export-build": ok},
                {"php": "success", "runtime-export": "success"},
                0,
            ),
            (
                "php fails while runtime-export passes",
                "run",
                "run",
                {"setup-php": ok, "setup-importmap": ok, **all_php_ok, "php-phpunit": fail, "runtime-export-build": ok},
                {"php": "failure", "runtime-export": "success"},
                1,
            ),
            (
                "php passes while runtime-export fails",
                "run",
                "run",
                {"setup-php": ok, "setup-importmap": ok, **all_php_ok, "runtime-export-build": fail},
                {"php": "success", "runtime-export": "failure"},
                1,
            ),
            (
                "php only",
                "run",
                "skip",
                {"setup-php": ok, "setup-importmap": ok, **all_php_ok, "runtime-export-build": skip},
                {"php": "success", "runtime-export": "skipped"},
                0,
            ),
            (
                "runtime-export only",
                "skip",
                "run",
                {
                    "setup-php": ok,
                    "setup-importmap": ok,
                    **{key: skip for key in all_php_ok},
                    "runtime-export-build": ok,
                },
                {"php": "skipped", "runtime-export": "success"},
                0,
            ),
            (
                "setup failure leaves selected lanes incomplete",
                "run",
                "run",
                {
                    "setup-php": ok,
                    "setup-importmap": fail,
                    **{key: skip for key in all_php_ok},
                    "runtime-export-build": skip,
                },
                {"php": "incomplete", "runtime-export": "incomplete"},
                1,
            ),
        )
        for label, run_php, run_rt, steps_map, expected_outputs, expected_code in cases:
            with self.subTest(case=label):
                scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="kit-php-summary-")))
                gh_out = scratch / "gh-out"
                gh_sum = scratch / "gh-summary.md"
                gh_out.write_text("", encoding="utf-8")
                gh_sum.write_text("", encoding="utf-8")
                res = _run(
                    summary_script,
                    scratch,
                    {
                        "STEPS": json.dumps(steps_map),
                        "RUN_PHP": run_php,
                        "RUN_RUNTIME_EXPORT": run_rt,
                        "GITHUB_OUTPUT": str(gh_out),
                        "GITHUB_STEP_SUMMARY": str(gh_sum),
                    },
                )
                self.assertEqual(res.returncode, expected_code, f"{label}: {res.stdout}{res.stderr}")
                actual = dict(
                    line.split("=", 1) for line in gh_out.read_text(encoding="utf-8").splitlines() if "=" in line
                )
                self.assertEqual(actual, expected_outputs, label)

    def test_runtime_export_rejects_tracked_mutations_from_prior_php_steps(self) -> None:
        step = _named("Build and check the runtime export")
        script = _script(step)
        self.assertIn('test -z "$(git status --porcelain)"', script)

        directory, _ = self._repository(
            {
                "button/templates/components/Button.html.twig": "<button>ok</button>\n",
                "tools/build-static.sh": "#!/usr/bin/env bash\necho RAN_BUILD_STATIC\n",
            }
        )
        subprocess.run(["chmod", "+x", "tools/build-static.sh"], cwd=directory, check=True)
        subprocess.run(["git", "add", "tools/build-static.sh"], cwd=directory, check=True)
        env_git = {
            **os.environ,
            "GIT_AUTHOR_NAME": "xor",
            "GIT_AUTHOR_EMAIL": "127287135+xormania@users.noreply.github.com",
            "GIT_COMMITTER_NAME": "xor",
            "GIT_COMMITTER_EMAIL": "127287135+xormania@users.noreply.github.com",
        }
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=directory, env=env_git, check=True)

        # Clean tree passes the guard and runs build-static.sh.
        clean = _run(script, directory, {"GITHUB_REPOSITORY": "xormania/uxor"})
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertIn("RAN_BUILD_STATIC", clean.stdout)

        # Tracked mutation left by a prior PHP step fails closed before build-static.sh runs.
        (directory / "button/templates/components/Button.html.twig").write_text("<button>mutated</button>\n", encoding="utf-8")
        dirty = _run(script, directory, {"GITHUB_REPOSITORY": "xormania/uxor"})
        self.assertNotEqual(dirty.returncode, 0)
        self.assertNotIn("RAN_BUILD_STATIC", dirty.stdout)
        self.assertIn("working tree is not clean before Runtime export", dirty.stdout + dirty.stderr)

        # Restore tracked file and leave a stray untracked file -> also fails closed before build-static.sh runs.
        (directory / "button/templates/components/Button.html.twig").write_text("<button>ok</button>\n", encoding="utf-8")
        (directory / "stray-artifact.txt").write_text("untracked\n", encoding="utf-8")
        untracked = _run(script, directory, {"GITHUB_REPOSITORY": "xormania/uxor"})
        self.assertNotEqual(untracked.returncode, 0)
        self.assertNotIn("RAN_BUILD_STATIC", untracked.stdout)
        self.assertIn("working tree is not clean before Runtime export", untracked.stdout + untracked.stderr)


if __name__ == "__main__":
    unittest.main()
