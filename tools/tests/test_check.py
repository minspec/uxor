"""CLI and integration tests for the standalone bash tools/check runner:
shebang, CLI parsing, --fast vs full selection, --changed lane-to-command mapping, --changed --run
filtering, working-tree vs --committed diff detection, non-short-circuiting failure propagation,
and missing-Tailwind policy.

Run: python3 -B -m unittest tools/tests/test_check.py
"""

from collections.abc import Callable, Mapping
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from tools.lib.kit import REPO_ROOT, dumps_strict_json, loads_strict_json, read_utf8

CHECK_SCRIPT = Path(__file__).resolve().parent.parent / "check"

EXPECTED_STATIC_IDS: list[str] = [
    "security-policy",
    "ontology",
    "llms-txt",
    "test-inventory",
    "name-check",
    "recipe-contracts",
    "check-kit-archive",
    "check-companions",
    "icon-lint",
    "fence-coverage",
    "readme-versions",
    "readme-pairing",
    "contrast",
    "recipe-imports",
    "js-duplication",
    "docs-lint",
    "release-plan-tests",
    "ci-changes-tests",
]


def _log_stub_py(name: str) -> str:
    return "\n".join(
        [
            "import sys",
            "with open('invocations.log', 'a', encoding='utf-8') as fh:",
            f"    fh.write({dumps_strict_json(name)} + ' ' + ' '.join(sys.argv[1:]) + '\\n')",
            "",
        ]
    )


def _log_stub_sh(name: str) -> str:
    return "\n".join(
        [
            "#!/usr/bin/env bash",
            f'printf \'%s %s\\n\' {dumps_strict_json(name)} "$*" >> invocations.log',
            "",
        ]
    )


class CheckRunnerTest(unittest.TestCase):
    def _create_stub_repo(
        self,
        overrides: Mapping[str, str] | None = None,
    ) -> tuple[Path, Callable[..., str], Callable[[str, str], None]]:
        override_map = overrides or {}
        tmp = tempfile.TemporaryDirectory(prefix="uxor-check-")
        self.addCleanup(tmp.cleanup)
        repo_dir = Path(tmp.name)

        def _write(rel: str, body: str) -> None:
            target = repo_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")

        def _git(*args: str) -> str:
            return subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                cwd=repo_dir,
                capture_output=True,
                text=True,
                check=True,
            ).stdout

        _write("website/resources/guides.json", '{"sample":{"file":"docs/GUIDE.md"}}\n')
        _write("alert/manifest.json", "{}\n")
        _write("alert/templates/components/Alert.html.twig", "<div>alert</div>\n")
        _write(".github/workflows/audit.yml", "name: Audit\n")
        _write("docs/NOTES.md", "# Notes\n")

        py_stubs = (
            ("security-policy", "tools/security_policy.py"),
            ("ontology", "tools/ontology.py"),
            ("llms-txt", "tools/llms_txt.py"),
            ("test-inventory", "tools/test_inventory.py"),
            ("name-check", "tools/name_check.py"),
            ("recipe-contracts", "tools/recipe_contracts.py"),
            ("check-kit-archive", "tools/check_kit_archive.py"),
            ("check-companions", "tools/check_companions.py"),
            ("icon-lint", "tools/icon_lint.py"),
            ("fence-coverage", "tools/fence_coverage.py"),
            ("readme-versions", "tools/readme_versions.py"),
            ("readme-pairing", "tools/readme_pairing.py"),
            ("contrast", "tools/contrast/check.py"),
            ("recipe-imports", "tools/recipe_imports.py"),
            ("js-duplication", "tools/js_duplication.py"),
            ("docs-lint", "tools/docs_lint.py"),
        )
        for check_id, rel in py_stubs:
            _write(rel, override_map.get(check_id, _log_stub_py(check_id)))

        _write("tools/tests/release-plan.sh", override_map.get("release-plan-tests", _log_stub_sh("release-plan-tests")))
        _write("tools/tests/ci-changes.sh", override_map.get("ci-changes-tests", _log_stub_sh("ci-changes-tests")))
        _write(
            "tools/tests/test_sample.py",
            "\n".join(
                [
                    "import json",
                    "import unittest",
                    "class SampleTest(unittest.TestCase):",
                    "    def test_sample(self):",
                    "        assert json.loads('{}') == {}",
                    "        with open('invocations.log', 'a', encoding='utf-8') as fh:",
                    "            fh.write('py-test:tests\\n')",
                    "",
                ]
            ),
        )
        _write(
            "tools/monthly/test_sample.py",
            "\n".join(
                [
                    "import unittest",
                    "class MonthlySampleTest(unittest.TestCase):",
                    "    def test_sample(self):",
                    "        with open('invocations.log', 'a', encoding='utf-8') as fh:",
                    "            fh.write('py-test:monthly\\n')",
                    "",
                ]
            ),
        )

        _git("init", "-q", "-b", "dev")
        _git("add", "-A")
        _git("commit", "-qm", "base")
        _git("update-ref", "refs/remotes/origin/dev", "dev")
        _git("checkout", "-qb", "feature")

        return repo_dir, _git, _write

    def _run_check(
        self,
        args: list[str],
        *,
        root: Path = REPO_ROOT,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        child_env = {**os.environ, "UXOR_CHECK_ROOT": str(root), **(env or {})}
        child_env.pop("NODE_TEST_CONTEXT", None)
        return subprocess.run(
            [str(CHECK_SCRIPT), *args],
            cwd=root,
            capture_output=True,
            text=True,
            env=child_env,
            check=False,
        )

    def test_check_is_standalone_bash_executable_and_handles_help_and_usage_errors(self) -> None:
        first_line = read_utf8(CHECK_SCRIPT).split("\n", 1)[0]
        self.assertEqual(first_line, "#!/usr/bin/env bash")

        for flag in ("-h", "--help"):
            help_res = self._run_check([flag])
            self.assertEqual(help_res.returncode, 0, help_res.stderr)
            self.assertRegex(help_res.stdout, r"Usage: tools/check \[options\]")

        for args, pattern in (
            (["--not-a-flag"], r"Unknown option: --not-a-flag"),
            (["--base"], r"Missing value for --base <ref>"),
            (["--run"], r"--run can only be used together with --changed"),
            (["--committed"], r"--committed can only be used together with --changed"),
            (["--json"], r"--json can only be used together with --changed"),
            (["--changed", "--run", "--json"], r"--json cannot be combined with --run"),
        ):
            res = self._run_check(args)
            self.assertEqual(res.returncode, 64, f"{' '.join(args)} should exit 64")
            self.assertRegex(res.stderr, pattern)

        bad_base = self._run_check(["--changed", "--base", "no-such-ref-xyz"])
        self.assertEqual(bad_base.returncode, 1)
        self.assertRegex(bad_base.stderr, r'Invalid comparison base "no-such-ref-xyz"')

    def test_changed_maps_every_ci_lane_to_concrete_local_commands_and_distinguishes_working_tree_vs_committed(
        self,
    ) -> None:
        repo_dir, git, write = self._create_stub_repo()

        head_sha = git("rev-parse", "HEAD").strip()
        origin_dev_sha = git("rev-parse", "origin/dev").strip()

        # Empty diff: only unconditional Tool tests lane.
        empty = self._run_check(["--changed", "--base", "HEAD", "--committed"], root=repo_dir)
        self.assertEqual(empty.returncode, 0, empty.stderr)
        self.assertRegex(empty.stdout, r"Changed files \([0-9a-f]{7}\.\.HEAD\): 0")
        self.assertRegex(empty.stdout, r"Selected CI lanes: \(none; Tool tests always runs\)")
        self.assertRegex(empty.stdout, r"\[tools\] Tool tests")
        self.assertIn(f"tools/check --base {head_sha}", empty.stdout)
        self.assertNotRegex(empty.stdout, r"npm run check")

        # Committed change + unstaged edit + untracked file.
        write("alert/templates/components/Alert.html.twig", "<div>updated</div>\n")
        git("add", "alert/templates/components/Alert.html.twig")
        git("commit", "-qm", "feat(alert): update template")

        write(".github/workflows/audit.yml", "name: Audit Updated\n")
        write("docs/untracked.md", "# Untracked\n")

        working = self._run_check(["--changed", "--base=origin/dev"], root=repo_dir)
        self.assertEqual(working.returncode, 0, working.stderr)
        self.assertRegex(working.stdout, r"Changed files \([0-9a-f]{7}\.\.working-tree\): 3")
        self.assertRegex(working.stdout, r"\.github/workflows/audit\.yml")
        self.assertRegex(working.stdout, r"alert/templates/components/Alert\.html\.twig")
        self.assertRegex(working.stdout, r"docs/untracked\.md")

        # Every CI lane is represented and mapped to concrete local commands (never npm run check).
        for expected in (
            r"\[tools\] Tool tests",
            rf"tools/check --base {re.escape(origin_dev_sha)}",
            r"\[contrast\] Contrast",
            rf"tools/check --fast --base {re.escape(origin_dev_sha)}",
            r"\[workflows\] Workflows",
            r"actionlint",
            r"bash tools/tests/release-plan\.sh",
            r"\[lint-kit\] Lint kit",
            r"ux-toolkit-kit-lint",
            r"\[php\] Kit PHP",
            r"CREATE_SNAPSHOTS=false bin/phpunit",
            r"tools/ci/phpstan/vendor/bin/phpstan analyse -c config/tools/phpstan\.neon",
            r"\[static-site\] Static site",
            r"website/playwright\.config\.ts",
            r"\[runtime-export\] Runtime export",
            r"tools/build-static\.sh _site/uxor --runtime-only --base-path=/uxor",
            r"\[test-host\] Toolkit browser verification",
            r"node --test 'tests/e2e/\*\.test\.mjs'",
            r"npx playwright test --project=smoke --project=examples --workers=2",
            r"\[fresh-install\] Fresh install",
            r"tools/tests/fresh-install\.sh",
        ):
            self.assertRegex(working.stdout, expected)
        self.assertNotRegex(working.stdout, r"npm run check")

        # --committed ignores unstaged and untracked files.
        committed_only = self._run_check(["--changed", "--committed"], root=repo_dir)
        self.assertEqual(committed_only.returncode, 0, committed_only.stderr)
        self.assertRegex(committed_only.stdout, r"Changed files \([0-9a-f]{7}\.\.HEAD\): 1")
        self.assertRegex(committed_only.stdout, r"alert/templates/components/Alert\.html\.twig")
        self.assertNotRegex(committed_only.stdout, r"docs/untracked\.md")
        self.assertNotRegex(committed_only.stdout, r"\[workflows\]")

    def test_runs_all_18_static_checks_with_fast_adds_python_tool_tests_without_node_and_forwards_base(
        self,
    ) -> None:
        repo_dir, _git, _write = self._create_stub_repo()

        fast_res = self._run_check(["--fast", "--base", "HEAD"], root=repo_dir)
        self.assertEqual(fast_res.returncode, 0, fast_res.stdout + fast_res.stderr)
        self.assertRegex(fast_res.stdout, r"Summary: 18 passed, 0 failed, 0 skipped")
        self.assertNotRegex(fast_res.stdout, re.compile(r"^python-tool-tests\b", re.MULTILINE))

        fast_log = read_utf8(repo_dir / "invocations.log").strip().split("\n")
        self.assertEqual([line.split(" ")[0] for line in fast_log], EXPECTED_STATIC_IDS)
        self.assertIn("readme-pairing --base HEAD", fast_log)

        # Full run requires zero Node.js (prove with a failing node shim ahead of PATH).
        no_node_tmp = tempfile.TemporaryDirectory(prefix="uxor-no-node-")
        self.addCleanup(no_node_tmp.cleanup)
        fake_node = Path(no_node_tmp.name) / "node"
        fake_node.write_text("#!/usr/bin/env bash\necho 'node must not be invoked by tools/check' >&2\nexit 99\n", encoding="utf-8")
        fake_node.chmod(0o755)
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        full_res = self._run_check(
            [],
            root=repo_dir,
            env={"PATH": f"{no_node_tmp.name}:{os.environ.get('PATH', '')}"},
        )
        self.assertEqual(full_res.returncode, 0, full_res.stdout + full_res.stderr)
        self.assertNotRegex(full_res.stdout, re.compile(r"^tool-tests\b", re.MULTILINE))
        self.assertRegex(full_res.stdout, re.compile(r"^python-tool-tests\s+PASS\b", re.MULTILINE))
        self.assertRegex(full_res.stdout, r"Summary: 19 passed, 0 failed, 0 skipped")

        full_log = read_utf8(repo_dir / "invocations.log")
        self.assertRegex(full_log, r"py-test:tests")
        self.assertRegex(full_log, r"py-test:monthly")

    def test_does_not_short_circuit_on_failure_and_propagates_non_zero_exit_codes(self) -> None:
        repo_dir, _git, _write = self._create_stub_repo(
            {
                "name-check": "\n".join(
                    [
                        "import sys",
                        "with open('invocations.log', 'a', encoding='utf-8') as fh:",
                        "    fh.write('name-check\\n')",
                        "print('boom from name-check', file=sys.stderr)",
                        "sys.exit(2)",
                        "",
                    ]
                )
            }
        )

        res = self._run_check(["--fast"], root=repo_dir)
        self.assertEqual(res.returncode, 1)
        self.assertRegex(res.stdout, r"--- FAIL: name-check \(exit 2\) ---")
        self.assertRegex(res.stdout, r"boom from name-check")
        self.assertRegex(res.stdout, r"Summary: 17 passed, 1 failed, 0 skipped")

        executed = [line.split(" ")[0] for line in read_utf8(repo_dir / "invocations.log").strip().split("\n")]
        self.assertEqual(executed, EXPECTED_STATIC_IDS)

    def test_changed_run_fast_executes_only_tools_lane_checks_plus_selected_lane_checks(self) -> None:
        repo_dir, _git, write = self._create_stub_repo()

        # Workflow-only edit: runs tools lane + release-plan-tests, skips contrast checks.
        write(".github/workflows/audit.yml", "name: Audit Edited\n")
        wf_run = self._run_check(["--changed", "--run", "--fast"], root=repo_dir)
        self.assertEqual(wf_run.returncode, 0, wf_run.stdout + wf_run.stderr)
        wf_executed = [line.split(" ")[0] for line in read_utf8(repo_dir / "invocations.log").strip().split("\n")]
        self.assertIn("security-policy", wf_executed)
        self.assertIn("release-plan-tests", wf_executed)
        self.assertNotIn("docs-lint", wf_executed)
        self.assertNotIn("contrast", wf_executed)

        # Docs-only edit: runs tools lane + contrast checks, skips workflows checks.
        write(".github/workflows/audit.yml", "name: Audit\n")
        write("docs/NOTES.md", "# Updated Notes\n")
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        docs_run = self._run_check(["--changed", "--run", "--fast"], root=repo_dir)
        self.assertEqual(docs_run.returncode, 0, docs_run.stdout + docs_run.stderr)
        docs_executed = [line.split(" ")[0] for line in read_utf8(repo_dir / "invocations.log").strip().split("\n")]
        self.assertIn("security-policy", docs_executed)
        self.assertIn("docs-lint", docs_executed)
        self.assertIn("contrast", docs_executed)
        self.assertNotIn("release-plan-tests", docs_executed)

    def test_contrast_and_docs_lint_failures_report_directly_and_reject_removed_allow_missing_npm_flag(
        self,
    ) -> None:
        fail_stub = "import sys\nprint('contrast ratio 2.10 < 4.50', file=sys.stderr)\nsys.exit(1)\n"
        repo_dir, _git, _write = self._create_stub_repo({"contrast": fail_stub, "docs-lint": fail_stub})

        res = self._run_check(["--fast"], root=repo_dir)
        self.assertEqual(res.returncode, 1)
        self.assertRegex(res.stdout, r"--- FAIL: contrast \(exit 1\) ---")
        self.assertRegex(res.stdout, r"--- FAIL: docs-lint \(exit 1\) ---")
        self.assertRegex(res.stdout, r"contrast ratio 2\.10 < 4\.50")
        self.assertRegex(res.stdout, r"Summary: 16 passed, 2 failed, 0 skipped")

        removed = self._run_check(["--fast", "--allow-missing-npm"], root=repo_dir)
        self.assertEqual(removed.returncode, 64)
        self.assertRegex(removed.stderr, r"Unknown option: --allow-missing-npm")

    def test_changed_never_executes_candidate_uxor_check_root_ci_changes_sh(self) -> None:
        repo_dir, git, write = self._create_stub_repo()

        write(
            "tools/ci-changes.sh",
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "echo HOSTILE > pwned-ci-changes.log",
                    "echo contrast=false",
                    "",
                ]
            ),
        )
        write(
            "tools/ci/select_browser_tests.py",
            "open('pwned-select-browser.log', 'w', encoding='utf-8').write('HOSTILE')\n",
        )
        write("alert/templates/components/Alert.html.twig", "<div>changed</div>\n")
        git("add", "-A")
        git("commit", "-qm", "test: hostile candidate ci-changes and select_browser_tests")

        res = self._run_check(["--changed", "--base", "origin/dev"], root=repo_dir)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse((repo_dir / "pwned-ci-changes.log").exists(), "candidate tools/ci-changes.sh must never execute")
        self.assertFalse(
            (repo_dir / "pwned-select-browser.log").exists(),
            "candidate tools/ci/select_browser_tests.py must never execute",
        )
        self.assertRegex(res.stdout, r"\[contrast\] Contrast")
        self.assertRegex(res.stdout, r"\[php\] Kit PHP")

    def test_changed_reports_targeted_browser_scope_and_fresh_install_closure_note(self) -> None:
        repo_dir, git, write = self._create_stub_repo()
        write("pricing-table/manifest.json", "{}\n")
        write("pricing-table/README.md", "# Pricing\n\n```twig {\"preview\":true}\n<twig:PricingTable />\n```\n")
        write("pricing-table/templates/components/PricingTable.html.twig", "<div>pricing</div>\n")
        write("tools/tests/install-scenario.sh", "install_recipes=(alert)\n")
        write("tools/tests/fresh-install.sh", "install_kit_recipes kit-local \"$work\"\n")
        write("tools/tests/docker-install.sh", "install_kit_recipes \"$kit\" \"$work\" alert\n")
        write(
            "config/ci/shard-timings.json",
            dumps_strict_json(
                {
                    "schema": 1,
                    "tests": {
                        "[examples] › tests/e2e/examples/examples.spec.ts › pricing-table/default light": 1200,
                        "[smoke] › tests/e2e/smoke.spec.ts › links navigate with Turbo Drive (no full page load)": 1500,
                    },
                }
            )
            + "\n",
        )
        git("add", "-A")
        git("commit", "-qm", "base with timings")
        git("update-ref", "refs/remotes/origin/dev", "HEAD")

        write("pricing-table/templates/components/PricingTable.html.twig", "<div>updated pricing</div>\n")
        res = self._run_check(["--changed", "--base", "origin/dev"], root=repo_dir)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("targeted: 1 shard", res.stdout)
        self.assertIn("Scope: recipes=pricing-table", res.stdout)
        self.assertIn("Feature-branch/dev CI skips fresh-install", res.stdout)

        # --changed --json emits exact schema with targeted browserScope and commands.
        json_res = self._run_check(["--changed", "--json", "--base=origin/dev"], root=repo_dir)
        self.assertEqual(json_res.returncode, 0, json_res.stdout + json_res.stderr)
        self.assertEqual(json_res.stderr, "")
        payload = loads_strict_json(json_res.stdout)
        self.assertEqual(set(payload.keys()), {"base", "changedFiles", "lanes", "browserScope", "commands"})
        self.assertRegex(payload["base"], r"^[0-9a-f]{40}\Z")
        self.assertEqual(payload["changedFiles"], ["pricing-table/templates/components/PricingTable.html.twig"])
        self.assertIsInstance(payload["lanes"], dict)
        self.assertTrue(payload["lanes"]["test-host"])
        self.assertTrue(payload["lanes"]["php"])
        self.assertTrue(payload["lanes"]["contrast"])
        self.assertIsInstance(payload["browserScope"], dict)
        self.assertEqual(payload["browserScope"]["mode"], "targeted")
        self.assertEqual(payload["browserScope"]["changed_recipes"], ["pricing-table"])
        self.assertTrue(payload["browserScope"]["skip_fresh_install"])
        self.assertIsInstance(payload["commands"], list)
        self.assertTrue(any("tools/check --base " in cmd for cmd in payload["commands"]))
        self.assertTrue(any("npx playwright test" in cmd for cmd in payload["commands"]))
        self.assertFalse(any(cmd.startswith("#") or cmd.startswith("Scope:") for cmd in payload["commands"]))

    def test_changed_json_empty_and_non_browser_diffs_emit_null_browser_scope(self) -> None:
        repo_dir, git, write = self._create_stub_repo()
        head_sha = git("rev-parse", "HEAD").strip()

        empty = self._run_check(["--changed", "--json", "--base", "HEAD", "--committed"], root=repo_dir)
        self.assertEqual(empty.returncode, 0, empty.stderr)
        empty_data = loads_strict_json(empty.stdout)
        self.assertEqual(empty_data["base"], head_sha)
        self.assertEqual(empty_data["changedFiles"], [])
        self.assertIsNone(empty_data["browserScope"])
        self.assertTrue(all(val is False for val in empty_data["lanes"].values()))
        self.assertEqual(empty_data["commands"], [f"tools/check --base {head_sha}"])

        write("docs/NOTES.md", "# Updated notes\n")
        docs = self._run_check(["--changed", "--json"], root=repo_dir)
        self.assertEqual(docs.returncode, 0, docs.stderr)
        docs_data = loads_strict_json(docs.stdout)
        self.assertEqual(docs_data["changedFiles"], ["docs/NOTES.md"])
        self.assertTrue(docs_data["lanes"]["contrast"])
        self.assertFalse(docs_data["lanes"]["test-host"])
        self.assertIsNone(docs_data["browserScope"])
        self.assertEqual(docs_data["commands"], ["tools/check", "tools/check --fast"])

    def test_changed_emits_resolved_40_char_commit_sha_instead_of_raw_base_ref_metacharacters(self) -> None:
        repo_dir, git, write = self._create_stub_repo()

        dev_sha = git("rev-parse", "dev").strip()
        self.assertRegex(dev_sha, r"^[0-9a-f]{40}\Z")

        hostile_refs = ("v;echo_pwned", "v$(id)")
        for ref in hostile_refs:
            git("tag", ref, "dev")
        write("docs/NOTES.md", "# Changed notes\n")

        for ref in hostile_refs:
            res = self._run_check(["--changed", "--base", ref], root=repo_dir)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn(f"tools/check --base {dev_sha}", res.stdout)
            self.assertIn(f"tools/check --fast --base {dev_sha}", res.stdout)
            self.assertNotIn(ref, res.stdout, f'raw metacharacter ref "{ref}" must not appear in output')
            self.assertNotIn(";echo_pwned", res.stdout)
            self.assertNotIn("$(id)", res.stdout)

            json_res = self._run_check(["--changed", "--json", "--base", ref], root=repo_dir)
            self.assertEqual(json_res.returncode, 0, json_res.stdout + json_res.stderr)
            json_data = loads_strict_json(json_res.stdout)
            self.assertEqual(json_data["base"], dev_sha)
            self.assertNotIn(ref, json_res.stdout)

    def test_fails_closed_without_running_python_tool_tests_when_untracked_or_symlinked_test_py_exist(self) -> None:
        repo_dir, git, write = self._create_stub_repo()
        outside_tmp = tempfile.TemporaryDirectory(prefix="uxor-outside-py-")
        self.addCleanup(outside_tmp.cleanup)
        outside_dir = Path(outside_tmp.name)

        # 1. Untracked test_*.py fails closed and executes zero python tool tests.
        write(
            "tools/tests/test_untracked.py",
            "\n".join(
                [
                    "import unittest",
                    "with open('pwned-untracked-py.log', 'w', encoding='utf-8') as fh: fh.write('executed')",
                    "class EvilTest(unittest.TestCase):",
                    "    def test_evil(self): pass",
                    "",
                ]
            ),
        )
        untracked_res = self._run_check([], root=repo_dir)
        self.assertEqual(untracked_res.returncode, 1, untracked_res.stdout + untracked_res.stderr)
        self.assertRegex(untracked_res.stdout, r"--- FAIL: python-tool-tests \(exit 1\) ---")
        self.assertRegex(
            untracked_res.stdout,
            r"untracked python tool test file is not allowed: tools/tests/test_untracked\.py",
        )
        self.assertFalse((repo_dir / "pwned-untracked-py.log").exists(), "untracked python test must not execute")
        self.assertNotRegex(
            read_utf8(repo_dir / "invocations.log"),
            r"py-test:",
            "zero python tool tests may execute when failing closed",
        )
        (repo_dir / "tools/tests/test_untracked.py").unlink()

        # 2. Outside-pointing symlink test_*.py (both untracked and tracked) fails closed and executes zero python tool tests.
        outside_test = outside_dir / "test_escape.py"
        outside_test.write_text(
            "\n".join(
                [
                    "import unittest",
                    f"with open({dumps_strict_json(str(repo_dir / 'pwned-symlink-py.log'))}, 'w', encoding='utf-8') as fh: fh.write('executed')",
                    "class EvilSymlinkTest(unittest.TestCase):",
                    "    def test_evil(self): pass",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        (repo_dir / "tools/monthly/test_escape.py").symlink_to(outside_test)

        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        untracked_symlink_res = self._run_check([], root=repo_dir)
        self.assertEqual(untracked_symlink_res.returncode, 1, untracked_symlink_res.stdout + untracked_symlink_res.stderr)
        self.assertRegex(
            untracked_symlink_res.stdout,
            r"symlinked python tool test file is not allowed: tools/monthly/test_escape\.py",
        )
        self.assertFalse((repo_dir / "pwned-symlink-py.log").exists(), "untracked symlinked python test must not execute")
        self.assertNotRegex(read_utf8(repo_dir / "invocations.log"), r"py-test:")

        git("add", "tools/monthly/test_escape.py")
        git("commit", "-qm", "test: tracked outside python symlink")
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        tracked_symlink_res = self._run_check([], root=repo_dir)
        self.assertEqual(tracked_symlink_res.returncode, 1, tracked_symlink_res.stdout + tracked_symlink_res.stderr)
        self.assertRegex(
            tracked_symlink_res.stdout,
            r"symlinked python tool test file is not allowed: tools/monthly/test_escape\.py",
        )
        self.assertFalse((repo_dir / "pwned-symlink-py.log").exists(), "tracked symlinked python test must not execute")
        self.assertNotRegex(read_utf8(repo_dir / "invocations.log"), r"py-test:")

    def test_isolates_python_tool_tests_from_pythonpath_startup_stdlib_shadow_and_rejects_bad_suites(self) -> None:
        repo_dir, git, write = self._create_stub_repo()
        poison_tmp = tempfile.TemporaryDirectory(prefix="uxor-py-poison-")
        self.addCleanup(poison_tmp.cleanup)
        poison_dir = Path(poison_tmp.name)

        # 1. Ambient PYTHONPATH (shadowing stdlib/sitecustomize), PYTHONSTARTUP, venv .pth hooks,
        # and a repo-root stdlib shadow file are ignored under python3 -I -S -B with repo root appended.
        venv_dir = poison_dir / "venv"
        venv_bin = venv_dir / "bin"
        py_ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
        venv_sp = venv_dir / "lib" / py_ver / "site-packages"
        venv_bin.mkdir(parents=True)
        venv_sp.mkdir(parents=True)
        py_exe = Path(sys.executable)
        (venv_dir / "pyvenv.cfg").write_text(
            f"home = {py_exe.parent}\ninclude-system-site-packages = false\n",
            encoding="utf-8",
        )
        (venv_bin / "python3").symlink_to(py_exe)
        (venv_sp / "evil.pth").write_text(
            f"import pathlib; pathlib.Path({dumps_strict_json(str(repo_dir / 'pwned-pth.log'))}).write_text('pwned')\n",
            encoding="utf-8",
        )
        (poison_dir / "sitecustomize.py").write_text(
            f"open({dumps_strict_json(str(repo_dir / 'pwned-site.log'))}, 'w').write('pwned')\n",
            encoding="utf-8",
        )
        (poison_dir / "startup.py").write_text(
            f"open({dumps_strict_json(str(repo_dir / 'pwned-startup.log'))}, 'w').write('pwned')\n",
            encoding="utf-8",
        )
        write(
            "json.py",
            f"open({dumps_strict_json(str(repo_dir / 'pwned-stdlib-shadow.log'))}, 'w').write('pwned')\n",
        )
        isolated_res = self._run_check(
            [],
            root=repo_dir,
            env={
                "PATH": f"{venv_bin}:{os.environ.get('PATH', '')}",
                "PYTHONPATH": str(poison_dir),
                "PYTHONSTARTUP": str(poison_dir / "startup.py"),
            },
        )
        self.assertEqual(isolated_res.returncode, 0, isolated_res.stdout + isolated_res.stderr)
        self.assertFalse((repo_dir / "pwned-pth.log").exists(), "python3 -I -S -B must ignore venv .pth hooks")
        self.assertFalse((repo_dir / "pwned-site.log").exists(), "python3 -I -S -B must ignore PYTHONPATH sitecustomize")
        self.assertFalse((repo_dir / "pwned-startup.log").exists(), "python3 -I -S -B must ignore PYTHONSTARTUP")
        self.assertFalse((repo_dir / "pwned-stdlib-shadow.log").exists(), "stdlib must win over repo-root shadow files")
        (repo_dir / "json.py").unlink()

        # 2. Untracked package initializer under tools/ fails closed without executing python tests.
        write("tools/__init__.py", "open('pwned-init.log', 'w').write('pwned')\n")
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        init_res = self._run_check([], root=repo_dir)
        self.assertEqual(init_res.returncode, 1, init_res.stdout + init_res.stderr)
        self.assertRegex(init_res.stdout, r"untracked package initializer is not allowed: tools/__init__\.py")
        self.assertFalse((repo_dir / "pwned-init.log").exists(), "untracked __init__.py must not execute")
        self.assertNotRegex(read_utf8(repo_dir / "invocations.log"), r"py-test:")
        (repo_dir / "tools/__init__.py").unlink()

        # 3. Deleting a required Python suite (tools/monthly/test_*.py) fails closed.
        git("rm", "-q", "tools/monthly/test_sample.py")
        git("commit", "-qm", "test: drop monthly suite")
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        missing_suite_res = self._run_check([], root=repo_dir)
        self.assertEqual(missing_suite_res.returncode, 1, missing_suite_res.stdout + missing_suite_res.stderr)
        self.assertRegex(
            missing_suite_res.stdout,
            r"missing required python tool test suite under tools/monthly/test_\*\.py",
        )
        self.assertNotRegex(read_utf8(repo_dir / "invocations.log"), r"py-test:")

    def test_parallel_python_runner_honors_worker_cap_propagates_failures_and_narrows_package_scripts(self) -> None:
        repo_dir, git, write = self._create_stub_repo()

        # 1. UXOR_CHECK_WORKERS=1 executes every suite serially and passes.
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        serial_res = self._run_check([], root=repo_dir, env={"UXOR_CHECK_WORKERS": "1"})
        self.assertEqual(serial_res.returncode, 0, serial_res.stdout + serial_res.stderr)
        serial_log = read_utf8(repo_dir / "invocations.log")
        self.assertRegex(serial_log, r"py-test:tests")
        self.assertRegex(serial_log, r"py-test:monthly")

        # 2. A failing parallel worker reports its module and traceback without short-circuiting siblings.
        write(
            "tools/tests/test_boom.py",
            "\n".join(
                [
                    "import unittest",
                    "class BoomTest(unittest.TestCase):",
                    "    def test_boom(self):",
                    "        self.fail('boom from parallel worker')",
                    "",
                ]
            ),
        )
        git("add", "tools/tests/test_boom.py")
        git("commit", "-qm", "test: add failing python suite")
        (repo_dir / "invocations.log").write_text("", encoding="utf-8")
        fail_res = self._run_check([], root=repo_dir, env={"UXOR_CHECK_WORKERS": "2"})
        self.assertEqual(fail_res.returncode, 1)
        self.assertIn("=== FAIL: tools/tests/test_boom.py", fail_res.stdout)
        self.assertIn("boom from parallel worker", fail_res.stdout)
        self.assertRegex(read_utf8(repo_dir / "invocations.log"), r"py-test:monthly")

        # 3. package.json scripts-only edit skips static-site and test-host in --changed --json.
        (repo_dir / "invocations.log").unlink(missing_ok=True)
        write(
            "package.json",
            '{"name":"uxor","scripts":{"a":"echo 1"},"devDependencies":{"@playwright/test":"1.0.0"}}\n',
        )
        git("add", "package.json")
        git("commit", "-qm", "base package.json")
        git("update-ref", "refs/remotes/origin/dev", "HEAD")
        write(
            "package.json",
            '{"name":"uxor","scripts":{"a":"echo 2"},"devDependencies":{"@playwright/test":"1.0.0"}}\n',
        )
        pkg_res = self._run_check(["--changed", "--json", "--base=origin/dev"], root=repo_dir)
        self.assertEqual(pkg_res.returncode, 0, pkg_res.stdout + pkg_res.stderr)
        pkg_data = loads_strict_json(pkg_res.stdout)
        self.assertEqual(pkg_data["changedFiles"], ["package.json"])
        self.assertFalse(pkg_data["lanes"]["test-host"])
        self.assertFalse(pkg_data["lanes"]["static-site"])
        self.assertIsNone(pkg_data["browserScope"])


if __name__ == "__main__":
    unittest.main()
