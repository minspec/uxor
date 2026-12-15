"""Kit PHP's order in ci.yml: deterministic checks before PHPUnit, independent PHPUnit/PHPStan, and Mate guidance.

Run: python3 -B -m unittest tools/tests/test_kit_php_workflow.py
"""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from typing import Any
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import workflow_jobs  # noqa: E402
from tools.ci.phpstan import compare  # noqa: E402

WORKFLOW = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
JOB = workflow_jobs(WORKFLOW, file=".github/workflows/ci.yml").get("php")
if JOB is None or JOB.get("name") != "Kit PHP and Runtime export":
    raise AssertionError("ci.yml has a Kit PHP and Runtime export job")
STEPS: list[dict[str, Any]] = [step for step in (JOB.get("steps") or []) if isinstance(step, dict)]

BROKEN = "<?php\nfunction (\n"


def _named(name: str) -> dict[str, Any]:
    index = next((i for i, step in enumerate(STEPS) if step.get("name") == name), -1)
    if index < 0:
        raise AssertionError(f"Kit PHP has a step named {name}")
    step = STEPS[index]
    return {
        "index": index,
        "step": step,
        "run": str(step.get("run") or ""),
        "if": str(step.get("if") or ""),
    }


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
    script = step.get("run")
    if not isinstance(script, str) or not script:
        raise AssertionError("step has a run script")
    return script


class ComparisonTest(unittest.TestCase):
    def test_scope_requires_evidence_for_every_file(self) -> None:
        files = {"test-host/bin/console", "test-host/src/Kernel.php"}
        compare.check_scope("trace", files, files)
        for actual in (set(), {"test-host/src/Kernel.php"}, files | {"other.php"}):
            with self.assertRaises(ValueError):
                compare.check_scope("trace", files, actual)
        with self.assertRaises(ValueError):
            compare.check_scope("trace", set(), set())

    def test_failed_tool_cannot_report_a_clean_run(self) -> None:
        failed = subprocess.CompletedProcess(["tool"], 1)
        with self.assertRaises(ValueError):
            compare.validate(failed, {"a.php"}, [])
        with self.assertRaises(ValueError):
            compare.validate(failed, {"a.php"}, [dict(file="b.php", rule="test", level="Error")])

    def test_mago_requires_an_issue_list_and_one_primary_location(self) -> None:
        location = {"kind": "Primary", "span": {"file_id": {"name": "a.php"}, "start": {"line": 1}}}
        issue = {"level": "Warning", "code": "test", "annotations": [location, location]}
        with patch.object(compare, "run") as run:
            for issues in ({}, "", [issue]):
                run.return_value = subprocess.CompletedProcess([], 0, json.dumps({"issues": issues}).encode())
                with self.subTest(issues=issues), self.assertRaises(ValueError):
                    compare.mago("analyze", {"a.php"})
            run.return_value = subprocess.CompletedProcess([], 0, b'{"issues":[]}')
            self.assertEqual(compare.mago("analyze", {"a.php"}), [])

    def test_diagnostics_require_a_rule_and_positive_source_line(self) -> None:
        for rule, line in (("test", None), ("test", True), ("test", 0), (" ", 1), (42, 1)):
            row = dict(file="a.php", rule=rule, line=line, level="Warning")
            with self.subTest(row=row), self.assertRaises(ValueError):
                compare.validate(subprocess.CompletedProcess([], 0), {"a.php"}, [row])

    def test_phpstan_per_file_counts_must_agree_with_messages(self) -> None:
        path = str(Path.cwd() / "a.php")
        for count, messages in ((1, []), (0, {}), (False, [])):
            report = {"errors": [], "totals": {"errors": 0, "file_errors": 0},
                      "files": {path: {"errors": count, "messages": messages}}}
            result = subprocess.CompletedProcess([], 0, f"{path}\n{json.dumps(report)}".encode())
            with self.subTest(report=report), patch.object(compare, "run", return_value=result), self.assertRaises(ValueError):
                compare.phpstan("phpstan", {"a.php"})

    def test_controls_require_runtime_completion_and_both_editor_types(self) -> None:
        editor = str(compare.FIXTURES / "editor_data.php")
        first = dict(file=editor, rule="phpstan.dumpType", message="Dumped type: string|null", line=15)
        second = dict(first, line=16)
        # Isolate the positive controls from the deliberate errors checked below.
        with (patch.object(compare, "run") as run, patch.object(compare, "phpstan") as stan,
              patch.object(compare, "mago", return_value=[]), patch.object(compare, "evaluated_lines"),
              patch.object(compare, "score", return_value={})):
            run.return_value = subprocess.CompletedProcess([], 0, b"")
            stan.return_value = [first, second]
            with self.assertRaisesRegex(ValueError, "positive PHP controls"):
                compare.controls("phpstan")
            run.return_value = subprocess.CompletedProcess([], 0, b"OK\n")
            for rows in ([], [first], [first, first], [first, dict(second, message="Dumped type: mixed")]):
                stan.return_value = rows
                with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "both editor fields"):
                    compare.controls("phpstan")
            stan.return_value = [first, second]
            compare.controls("phpstan")

    def test_controls_require_the_intended_error_at_the_marked_statement(self) -> None:
        lines = {str(compare.FIXTURES / case / "bad.php"): 11 for case in compare.CONTROLS}
        errors = [
            dict(file=path, line=11, level="Error", rule=rules[1])
            for path, rules in zip(lines, compare.CONTROLS.values(), strict=True)
        ]
        self.assertTrue(all(compare.score("Mago", errors, lines).values()))
        errors[-1]["rule"] = "unrelated"
        self.assertFalse(compare.score("Mago", errors, lines)["symfony_argument"])
        errors[0]["line"] = 20
        with self.assertRaises(ValueError):
            compare.score("Mago", errors, lines)
        errors[0]["file"] = "good.php"
        with self.assertRaisesRegex(ValueError, "valid control"):
            compare.score("Mago", errors, lines)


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
        source = _named("Install PHPStan")["run"]
        for extension in ("json", "lock"):
            self.assertIn(
                f'git show "$GITHUB_SHA:tools/ci/phpstan/composer.{extension}" > "$RUNNER_TEMP/phpstan/composer.{extension}"',
                source,
            )
        self.assertIn('composer install --working-dir="$RUNNER_TEMP/phpstan"', source)

    def test_comparison_keeps_phpstan_independent_and_reports_missing_evidence(self) -> None:
        comparison = _named("Compare PHP diagnostics")
        self.assertEqual(comparison["if"], _named("PHPStan")["if"])
        self.assertLess(_named("PHPStan")["index"], comparison["index"])
        self.assertIn("tools/ci/phpstan/compare.py", comparison["run"])
        upload = _named("Upload PHP comparison")
        self.assertIn("steps.php-compare.outcome == 'success'", upload["if"])
        self.assertEqual(upload["step"]["with"]["if-no-files-found"], "error")

    def test_checks_tracked_php_outside_website_including_extensionless_scripts_before_phpunit(self) -> None:
        syntax = _named("Syntax")
        self.assertIn("git ls-files -z '*.php' ':(exclude)website/**'", syntax["run"])
        for script_path in ("test-host/bin/console", "test-host/bin/phpunit"):
            self.assertIn(script_path, syntax["run"], f"{script_path} (PHP without an extension)")
        self.assertRegex(syntax["run"], r"php -l")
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
        self.assertEqual(install["step"].get("id"), "php-test-host-install")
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
        setup = next((i for i, step in enumerate(STEPS) if str(step.get("uses") or "").startswith("shivammathur/setup-php@")), -1)
        self.assertGreaterEqual(setup, 0, "Kit PHP sets PHP up")
        self.assertEqual(STEPS[setup].get("id"), "setup-php")
        download = next(
            (i for i, step in enumerate(STEPS) if isinstance(step.get("with"), dict) and step["with"].get("name") == "importmap-packages"),
            -1,
        )
        self.assertGreaterEqual(download, 0, "Kit PHP downloads importmap packages")
        for what, step_dict in (
            ("the importmap packages' download", STEPS[download]),
            ("Install the test host", _named("Install the test host")["step"]),
            ("Build and check the runtime export", _named("Build and check the runtime export")["step"]),
        ):
            condition = str(step_dict.get("if") or "")
            self.assertRegex(condition, r"steps\.setup-php\.outcome == 'success'", f"{what} runs only after the PHP setup passed")

    def test_phpstan_reads_paths_in_its_own_step_not_from_shared_file(self) -> None:
        phpstan = _named("PHPStan")
        self.assertRegex(phpstan["run"], r"\*/manifest\.json", "it finds the recipes' src directories itself")
        self.assertNotIn("php-dirs", json.dumps(JOB), "no file of paths passed between steps")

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

    def test_validates_composer_before_phpunit(self) -> None:
        composer = _named("The test host's composer.json and composer.lock are valid")
        self.assertEqual(composer["step"].get("working-directory"), "test-host")
        self.assertIn("composer validate --no-check-publish --strict", composer["run"])
        self.assertRegex(composer["if"], r"!cancelled\(\)")
        self.assertRegex(composer["if"], r"steps\.setup-php\.outcome == 'success'")
        self.assertLess(composer["index"], _named("PHPUnit")["index"], "before PHPUnit")

    def test_mate_guidance_check_compares_committed_extensions_list_with_discovery(self) -> None:
        step = _named("Check the test host's Mate guidance")
        self.assertEqual(step["step"].get("working-directory"), "test-host", "the step runs in test-host/")
        lines = [line.strip() for line in step["run"].split("\n")]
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
                ".gitignore": "/test-host/vendor/\n/test-host/var/\n/test-host/assets/vendor/\n",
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

        # Clean tree (including expected gitignored build outputs) passes the guard and runs build-static.sh.
        for ignored_rel in ("test-host/vendor/autoload.php", "test-host/var/cache/dev.php", "test-host/assets/vendor/installed.php"):
            ignored_file = directory / ignored_rel
            ignored_file.parent.mkdir(parents=True, exist_ok=True)
            ignored_file.write_text("<?php\n", encoding="utf-8")
        clean = _run(script, directory, {"GITHUB_REPOSITORY": "minspec/uxor"})
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertIn("RAN_BUILD_STATIC", clean.stdout)

        # Tracked mutation left by a prior PHP step fails closed before build-static.sh runs.
        (directory / "button/templates/components/Button.html.twig").write_text("<button>mutated</button>\n", encoding="utf-8")
        dirty = _run(script, directory, {"GITHUB_REPOSITORY": "minspec/uxor"})
        self.assertNotEqual(dirty.returncode, 0)
        self.assertNotIn("RAN_BUILD_STATIC", dirty.stdout)
        self.assertIn("working tree is not clean before Runtime export", dirty.stdout + dirty.stderr)

        # Restore tracked file and leave a stray untracked file -> also fails closed before build-static.sh runs.
        (directory / "button/templates/components/Button.html.twig").write_text("<button>ok</button>\n", encoding="utf-8")
        (directory / "stray-artifact.txt").write_text("untracked\n", encoding="utf-8")
        untracked = _run(script, directory, {"GITHUB_REPOSITORY": "minspec/uxor"})
        self.assertNotEqual(untracked.returncode, 0)
        self.assertNotIn("RAN_BUILD_STATIC", untracked.stdout)
        self.assertIn("working tree is not clean before Runtime export", untracked.stdout + untracked.stderr)


if __name__ == "__main__":
    unittest.main()
