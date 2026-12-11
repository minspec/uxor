"""Unit and scratch-clone calibration tests for tools/tests/witnesses.py.

Run: python3 -B -m unittest tools/tests/test_witnesses.py
"""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.tests.witnesses import (
    CheckOutcome,
    WitnessCase,
    WitnessSetupError,
    WitnessVerdict,
    assert_witnesses_detected,
    evaluate_witness,
    extract_unittest_count,
    run_in_scratch_clone,
)


class WitnessesTest(unittest.TestCase):
    def test_verdict_detected_for_substring_predicate_and_control(self) -> None:
        case = WitnessCase(
            name="exact-match",
            description="Healthy passes, defective fails with expected diagnostic, control passes",
            expected_diagnostic="forbidden token",
            run_healthy=lambda: CheckOutcome(ok=True, output="ok"),
            run_defective=lambda: CheckOutcome(ok=False, output="file.py:3: forbidden token found"),
            run_control=lambda: CheckOutcome(ok=True, output="control ok"),
        )
        result = evaluate_witness(case)
        self.assertEqual(result.verdict, WitnessVerdict.DETECTED)
        self.assertTrue(result.baseline_ok)
        self.assertFalse(result.defective_ok)
        self.assertTrue(result.control_ok)
        self.assertTrue(result.matched_diagnostic)

        predicate_case = WitnessCase(
            name="predicate-match",
            description="Supports callable expected_diagnostic and CompletedProcess outcomes",
            expected_diagnostic=lambda out: "line 7" in out and "rejected" in out,
            run_healthy=lambda: subprocess.CompletedProcess(["check"], 0, stdout="ok\n", stderr=""),
            run_defective=lambda: subprocess.CompletedProcess(["check"], 1, stdout="", stderr="rejected at line 7\n"),
        )
        pred_result = evaluate_witness(predicate_case)
        self.assertEqual(pred_result.verdict, WitnessVerdict.DETECTED)
        self.assertIsNone(pred_result.control_ok)
        assert_witnesses_detected(self, [case, predicate_case])

    def test_verdict_survived_when_defective_case_passes(self) -> None:
        case = WitnessCase(
            name="silent-pass",
            description="Defective mutation passes the gate",
            expected_diagnostic="expected error",
            run_healthy=lambda: CheckOutcome(ok=True, output="ok"),
            run_defective=lambda: CheckOutcome(ok=True, output="still ok"),
        )
        result = evaluate_witness(case)
        self.assertEqual(result.verdict, WitnessVerdict.SURVIVED)
        self.assertTrue(result.baseline_ok)
        self.assertTrue(result.defective_ok)
        self.assertFalse(result.matched_diagnostic)

    def test_verdict_no_selected_test_when_zero_checks_run(self) -> None:
        case = WitnessCase(
            name="empty-selection",
            description="Defective run selected zero checks",
            expected_diagnostic="expected error",
            run_healthy=lambda: CheckOutcome(ok=True, output="ok", ran=3),
            run_defective=lambda: CheckOutcome(ok=False, output="0 tests collected", ran=0),
        )
        result = evaluate_witness(case)
        self.assertEqual(result.verdict, WitnessVerdict.NO_SELECTED_TEST)
        self.assertTrue(result.baseline_ok)
        self.assertFalse(result.matched_diagnostic)

        empty_baseline = WitnessCase(
            name="empty-baseline",
            description="Baseline selected zero checks",
            expected_diagnostic="expected error",
            run_healthy=lambda: CheckOutcome(ok=True, output="0 tests collected", ran=0),
            run_defective=lambda: CheckOutcome(ok=False, output="expected error", ran=1),
        )
        self.assertEqual(evaluate_witness(empty_baseline).verdict, WitnessVerdict.NO_SELECTED_TEST)

    def test_verdict_unrelated_failure_for_wrong_diagnostic_and_failed_control(self) -> None:
        wrong_diag = WitnessCase(
            name="wrong-diagnostic",
            description="Defective run fails for an unrelated reason",
            expected_diagnostic="missing header",
            run_healthy=lambda: CheckOutcome(ok=True, output="ok"),
            run_defective=lambda: CheckOutcome(ok=False, output="SyntaxError: invalid token"),
        )
        wrong_result = evaluate_witness(wrong_diag)
        self.assertEqual(wrong_result.verdict, WitnessVerdict.UNRELATED_FAILURE)
        self.assertTrue(wrong_result.baseline_ok)
        self.assertFalse(wrong_result.defective_ok)
        self.assertFalse(wrong_result.matched_diagnostic)
        self.assertIn("SyntaxError", wrong_result.detail)

        failed_control = WitnessCase(
            name="failed-control",
            description="Defective run matches expected diagnostic, but unaffected control fails",
            expected_diagnostic="forbidden token",
            run_healthy=lambda: CheckOutcome(ok=True, output="ok"),
            run_defective=lambda: CheckOutcome(ok=False, output="forbidden token"),
            run_control=lambda: CheckOutcome(ok=False, output="false positive on clean file"),
        )
        control_result = evaluate_witness(failed_control)
        self.assertEqual(control_result.verdict, WitnessVerdict.UNRELATED_FAILURE)
        self.assertTrue(control_result.baseline_ok)
        self.assertFalse(control_result.defective_ok)
        self.assertFalse(control_result.control_ok)
        self.assertTrue(control_result.matched_diagnostic)
        self.assertIn("unaffected control failed", control_result.detail)

    def test_verdict_setup_failure_when_baseline_fails_or_raises(self) -> None:
        failing_baseline = WitnessCase(
            name="broken-baseline",
            description="Healthy baseline fails before defect is tested",
            expected_diagnostic="expected error",
            run_healthy=lambda: CheckOutcome(ok=False, output="fixture missing"),
            run_defective=lambda: self.fail("defective must not execute when baseline fails"),
        )
        result = evaluate_witness(failing_baseline)
        self.assertEqual(result.verdict, WitnessVerdict.SETUP_FAILURE)
        self.assertFalse(result.baseline_ok)
        self.assertIn("fixture missing", result.detail)

        raising_baseline = WitnessCase(
            name="raising-baseline",
            description="Healthy baseline raises exception",
            expected_diagnostic="expected error",
            run_healthy=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
            run_defective=lambda: self.fail("defective must not execute when baseline raises"),
        )
        raised = evaluate_witness(raising_baseline)
        self.assertEqual(raised.verdict, WitnessVerdict.SETUP_FAILURE)
        self.assertIn("RuntimeError: boom", raised.detail)

    def test_assert_witnesses_detected_reports_all_non_detected_verdicts_and_rejects_empty(self) -> None:
        with self.assertRaisesRegex(AssertionError, r"requires at least one witness case"):
            assert_witnesses_detected(self, [])

        cases = [
            WitnessCase(
                name="good",
                description="passes",
                expected_diagnostic="bad",
                run_healthy=lambda: CheckOutcome(ok=True),
                run_defective=lambda: CheckOutcome(ok=False, output="bad"),
            ),
            WitnessCase(
                name="survived-one",
                description="survives",
                expected_diagnostic="bad",
                run_healthy=lambda: CheckOutcome(ok=True),
                run_defective=lambda: CheckOutcome(ok=True, output="passed"),
            ),
            WitnessCase(
                name="unrelated-one",
                description="wrong diagnostic",
                expected_diagnostic="bad",
                run_healthy=lambda: CheckOutcome(ok=True),
                run_defective=lambda: CheckOutcome(ok=False, output="other"),
            ),
        ]
        with self.assertRaises(AssertionError) as ctx:
            assert_witnesses_detected(self, cases)
        msg = str(ctx.exception)
        self.assertIn("2/3 non-detected", msg)
        self.assertIn("survived-one: verdict=survived", msg)
        self.assertIn("unrelated-one: verdict=unrelated_failure", msg)
        self.assertNotIn("- good:", msg)

    def test_run_in_scratch_clone_mutates_isolated_clone_verifies_hash_and_syncs_staged_edits(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-witness-repo-") as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (repo / "policy.py").write_text(
                "import pathlib, sys\n"
                "text = pathlib.Path('config.txt').read_text(encoding='utf-8')\n"
                "if 'ALLOW=1' not in text:\n"
                "    sys.stderr.write('config.txt: missing ALLOW=1\\n')\n"
                "    raise SystemExit(1)\n",
                encoding="utf-8",
            )
            (repo / "config.txt").write_text("ALLOW=1\nMODE=safe\n", encoding="utf-8")
            (repo / "empty.txt").write_text("", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], cwd=repo, check=True)

            # Uncommitted tracked edit must be mirrored into the scratch clone while source stays untouched.
            (repo / "config.txt").write_text("ALLOW=1\nMODE=strict\n", encoding="utf-8")
            cmd = [sys.executable, "-I", "-S", "-B", "policy.py"]

            case = WitnessCase(
                name="scratch-clone-policy",
                description="Disabling ALLOW=1 fails policy.py while editing MODE stays green",
                expected_diagnostic="config.txt: missing ALLOW=1",
                run_healthy=lambda: run_in_scratch_clone(repo, [], cmd),
                run_defective=lambda: run_in_scratch_clone(repo, [("config.txt", "ALLOW=1", "ALLOW=0")], cmd),
                run_control=lambda: run_in_scratch_clone(repo, [("config.txt", "MODE=strict", "MODE=relaxed")], cmd),
            )
            assert_witnesses_detected(self, [case])
            self.assertEqual((repo / "config.txt").read_text(encoding="utf-8"), "ALLOW=1\nMODE=strict\n")

            # Empty file can be mutated with search="" -> non-empty replacement.
            empty_check = run_in_scratch_clone(
                repo,
                [("empty.txt", "", "payload\n")],
                [sys.executable, "-I", "-S", "-B", "-c", "import pathlib; assert pathlib.Path('empty.txt').read_text() == 'payload\\n'"],
            )
            self.assertTrue(empty_check.ok, empty_check.output)

            # No-op mutation (identical hash), missing match, and path escape fail with WitnessSetupError (SETUP_FAILURE).
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [("config.txt", "ALLOW=1", "ALLOW=1")], cmd)
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [("config.txt", "NO_SUCH_TOKEN", "X")], cmd)
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [("../escape.txt", "a", "b")], cmd)

            bad_setup = WitnessCase(
                name="bad-mutation-setup",
                description="Unmatched mutation yields SETUP_FAILURE",
                expected_diagnostic="missing ALLOW=1",
                run_healthy=lambda: run_in_scratch_clone(repo, [], cmd),
                run_defective=lambda: run_in_scratch_clone(repo, [("config.txt", "ABSENT", "X")], cmd),
            )
            self.assertEqual(evaluate_witness(bad_setup).verdict, WitnessVerdict.SETUP_FAILURE)

            # create_files and delete_files apply tracked additions/removals and reject invalid paths.
            created = run_in_scratch_clone(
                repo,
                [],
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-B",
                    "-c",
                    "import pathlib, subprocess; assert pathlib.Path('extra.txt').read_text() == 'hello\\n'; "
                    "tracked = subprocess.check_output(['git', 'ls-files'], text=True).splitlines(); "
                    "assert 'extra.txt' in tracked and 'empty.txt' not in tracked",
                ],
                create_files={"extra.txt": "hello\n"},
                delete_files=("empty.txt",),
            )
            self.assertTrue(created.ok, created.output)
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [], cmd, create_files={"config.txt": "dup"})
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [], cmd, create_files={"../escape.txt": "bad"})
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [], cmd, delete_files=("missing.txt",))
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [], cmd, delete_files=("../escape.txt",))

    def test_extract_unittest_count_parses_unittest_summaries(self) -> None:
        self.assertEqual(
            extract_unittest_count("", "\n----------------------------------------------------------------------\nRan 0 tests in 0.000s\n\nNO TESTS RAN\n"),
            0,
        )
        self.assertEqual(extract_unittest_count("", "Ran 1 test in 0.002s\n\nOK\n"), 1)
        self.assertEqual(extract_unittest_count("Ran 17 tests in 0.415s\n", ""), 17)
        self.assertEqual(extract_unittest_count("", "Ran 0 tests\n"), 0)
        self.assertEqual(extract_unittest_count("Ran 9 tests in 0.100s\n", "Ran 0 tests in 0.000s\n"), 0)
        self.assertIsNone(extract_unittest_count("ok\n", ""))
        self.assertIsNone(extract_unittest_count("note: Ran 3 tests in log\n", ""))

    def test_zero_discovery_subprocess_reports_no_selected_test(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-witness-zero-") as tmp:
            repo = Path(tmp) / "repo"
            (repo / "tests").mkdir(parents=True)
            (repo / "empty_tests").mkdir(parents=True)
            (repo / "config.txt").write_text("ALLOW=1\n", encoding="utf-8")
            (repo / "empty_tests" / ".keep").write_text("", encoding="utf-8")
            (repo / "tests" / "test_policy.py").write_text(
                "import pathlib, unittest\n"
                "class PolicyTest(unittest.TestCase):\n"
                "    def test_allow(self):\n"
                "        self.assertIn('ALLOW=1', pathlib.Path('config.txt').read_text(encoding='utf-8'), 'missing ALLOW=1')\n",
                encoding="utf-8",
            )
            (repo / "zero_exit_ok.py").write_text(
                "import sys\n"
                "sys.stderr.write('\\n----------------------------------------------------------------------\\n"
                "Ran 0 tests in 0.000s\\n\\nOK\\n')\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"],
                cwd=repo,
                check=True,
            )

            real_cmd = [sys.executable, "-I", "-S", "-B", "-m", "unittest", "discover", "-s", "tests"]
            empty_cmd = [sys.executable, "-I", "-S", "-B", "-m", "unittest", "discover", "-s", "empty_tests"]
            zero_ok_cmd = [sys.executable, "-I", "-S", "-B", "zero_exit_ok.py"]

            # Sanity: real unittest discovery runs 1 test and detects the defective mutation.
            healthy_outcome = run_in_scratch_clone(repo, [], real_cmd, count_extractor=extract_unittest_count)
            self.assertTrue(healthy_outcome.ok, healthy_outcome.output)
            self.assertEqual(healthy_outcome.ran, 1)
            assert_witnesses_detected(
                self,
                [
                    WitnessCase(
                        name="real-unittest-detected",
                        description="Real unittest discovery runs 1 test and detects missing ALLOW=1",
                        expected_diagnostic="missing ALLOW=1",
                        run_healthy=lambda: run_in_scratch_clone(
                            repo, [], real_cmd, count_extractor=extract_unittest_count
                        ),
                        run_defective=lambda: run_in_scratch_clone(
                            repo, [("config.txt", "ALLOW=1", "ALLOW=0")], real_cmd, count_extractor=extract_unittest_count
                        ),
                    )
                ],
            )

            # Real subprocess returning 'Ran 0 tests in 0.000s' (unittest discover on empty directory) on baseline.
            empty_outcome = run_in_scratch_clone(repo, [], empty_cmd, count_extractor=extract_unittest_count)
            self.assertEqual(empty_outcome.ran, 0)
            self.assertIn("Ran 0 tests", empty_outcome.output)
            zero_baseline = evaluate_witness(
                WitnessCase(
                    name="zero-discovery-baseline",
                    description="Real unittest discover finding 0 tests on baseline yields NO_SELECTED_TEST",
                    expected_diagnostic="missing ALLOW=1",
                    run_healthy=lambda: run_in_scratch_clone(
                        repo, [], empty_cmd, count_extractor=extract_unittest_count
                    ),
                    run_defective=lambda: self.fail("defective must not run when baseline selected 0 tests"),
                )
            )
            self.assertEqual(zero_baseline.verdict, WitnessVerdict.NO_SELECTED_TEST)

            # Real subprocess discovering 0 tests on defective run (even with exit code 5 or exit code 0).
            zero_defective = evaluate_witness(
                WitnessCase(
                    name="zero-discovery-defective",
                    description="Real unittest discover finding 0 tests on defective run yields NO_SELECTED_TEST",
                    expected_diagnostic="missing ALLOW=1",
                    run_healthy=lambda: run_in_scratch_clone(
                        repo, [], real_cmd, count_extractor=extract_unittest_count
                    ),
                    run_defective=lambda: run_in_scratch_clone(
                        repo, [("config.txt", "ALLOW=1", "ALLOW=0")], empty_cmd, count_extractor=extract_unittest_count
                    ),
                )
            )
            self.assertEqual(zero_defective.verdict, WitnessVerdict.NO_SELECTED_TEST)

            zero_exit_0 = evaluate_witness(
                WitnessCase(
                    name="zero-tests-exit-zero",
                    description="Subprocess reporting 'Ran 0 tests' with exit 0 yields NO_SELECTED_TEST rather than SURVIVED",
                    expected_diagnostic="missing ALLOW=1",
                    run_healthy=lambda: run_in_scratch_clone(
                        repo, [], real_cmd, count_extractor=extract_unittest_count
                    ),
                    run_defective=lambda: run_in_scratch_clone(
                        repo, [("config.txt", "ALLOW=1", "ALLOW=0")], zero_ok_cmd, count_extractor=extract_unittest_count
                    ),
                )
            )
            self.assertEqual(zero_exit_0.verdict, WitnessVerdict.NO_SELECTED_TEST)

            # Custom count_extractor returning 0 and CompletedProcess with WitnessCase.count_extractor.
            custom_zero = evaluate_witness(
                WitnessCase(
                    name="custom-extractor-zero",
                    description="Custom count_extractor returning 0 yields NO_SELECTED_TEST",
                    expected_diagnostic="missing ALLOW=1",
                    run_healthy=lambda: run_in_scratch_clone(
                        repo, [], real_cmd, count_extractor=lambda _o, _e: 1
                    ),
                    run_defective=lambda: run_in_scratch_clone(
                        repo, [], zero_ok_cmd, count_extractor=lambda _o, _e: 0
                    ),
                )
            )
            self.assertEqual(custom_zero.verdict, WitnessVerdict.NO_SELECTED_TEST)

            silent_ok = evaluate_witness(
                WitnessCase(
                    name="missing-count-on-exit-zero",
                    description="Exit 0 with count_extractor returning None fails closed as NO_SELECTED_TEST",
                    expected_diagnostic="missing ALLOW=1",
                    run_healthy=lambda: run_in_scratch_clone(
                        repo, [], real_cmd, count_extractor=extract_unittest_count
                    ),
                    run_defective=lambda: run_in_scratch_clone(
                        repo, [], [sys.executable, "-I", "-S", "-B", "-c", "pass"], count_extractor=extract_unittest_count
                    ),
                )
            )
            self.assertEqual(silent_ok.verdict, WitnessVerdict.NO_SELECTED_TEST)

            direct_proc = evaluate_witness(
                WitnessCase(
                    name="direct-completed-process-zero",
                    description="CompletedProcess with WitnessCase.count_extractor yields NO_SELECTED_TEST on Ran 0 tests",
                    expected_diagnostic="missing ALLOW=1",
                    count_extractor=extract_unittest_count,
                    run_healthy=lambda: subprocess.run(real_cmd, cwd=repo, capture_output=True, text=True, check=False),
                    run_defective=lambda: subprocess.run(empty_cmd, cwd=repo, capture_output=True, text=True, check=False),
                )
            )
            self.assertEqual(direct_proc.verdict, WitnessVerdict.NO_SELECTED_TEST)

            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [], real_cmd, count_extractor=lambda _o, _e: -1)
            with self.assertRaises(WitnessSetupError):
                run_in_scratch_clone(repo, [], real_cmd, count_extractor=lambda _o, _e: True)  # type: ignore[arg-type,return-value]


if __name__ == "__main__":
    unittest.main()
