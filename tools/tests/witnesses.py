"""Reusable witness and fault-calibration harness for UXor repository checks.

Models UXor's 5-way fault-calibration verdict taxonomy so tests prove a gate detects the
intended defect with the expected diagnostic while leaving healthy baselines and unaffected
controls green. Pure Python 3.12 stdlib.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class WitnessVerdict(StrEnum):
    DETECTED = "detected"
    SURVIVED = "survived"
    NO_SELECTED_TEST = "no_selected_test"
    UNRELATED_FAILURE = "unrelated_failure"
    SETUP_FAILURE = "setup_failure"


class WitnessSetupError(ValueError):
    """Raised when a witness fixture clone or mutation fails before verification runs."""


@dataclass(frozen=True, slots=True)
class CheckOutcome:
    ok: bool
    output: str = ""
    ran: int = 1
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""


RunResult = CheckOutcome | subprocess.CompletedProcess[str]


@dataclass(frozen=True, slots=True)
class WitnessCase:
    name: str
    description: str
    expected_diagnostic: str | Callable[[str], bool]
    run_healthy: Callable[[], RunResult]
    run_defective: Callable[[], RunResult]
    run_control: Callable[[], RunResult] | None = None


@dataclass(frozen=True, slots=True)
class WitnessResult:
    name: str
    verdict: WitnessVerdict
    baseline_ok: bool
    defective_ok: bool
    control_ok: bool | None
    matched_diagnostic: bool
    detail: str


def _coerce_outcome(raw: RunResult) -> CheckOutcome:
    if isinstance(raw, CheckOutcome):
        return raw
    if isinstance(raw, subprocess.CompletedProcess):
        stdout, stderr = raw.stdout or "", raw.stderr or ""
        return CheckOutcome(raw.returncode == 0, stdout + stderr, 1, raw.returncode, stdout, stderr)
    raise TypeError(f"Unsupported witness check outcome: {type(raw).__name__}")


def _matches_diagnostic(expected: str | Callable[[str], bool], output: str) -> bool:
    return bool(expected(output)) if callable(expected) else expected in output


def _summary(text: str) -> str:
    return text.strip() or "(no output)"


def evaluate_witness(case: WitnessCase) -> WitnessResult:
    """Evaluate one witness case into the 5-way structured fault-calibration verdict."""

    def _res(
        verdict: WitnessVerdict,
        detail: str,
        *,
        baseline_ok: bool = False,
        defective_ok: bool = False,
        control_ok: bool | None = None,
        matched: bool = False,
    ) -> WitnessResult:
        return WitnessResult(case.name, verdict, baseline_ok, defective_ok, control_ok, matched, detail)

    try:
        baseline = _coerce_outcome(case.run_healthy())
    except Exception as exc:
        return _res(WitnessVerdict.SETUP_FAILURE, f"healthy baseline raised {type(exc).__name__}: {exc}")
    if not baseline.ok:
        return _res(WitnessVerdict.SETUP_FAILURE, f"healthy baseline failed: {_summary(baseline.output)}")
    if baseline.ran <= 0:
        return _res(WitnessVerdict.NO_SELECTED_TEST, f"healthy baseline executed 0 checks: {_summary(baseline.output)}", baseline_ok=True)

    try:
        defective = _coerce_outcome(case.run_defective())
    except WitnessSetupError as exc:
        return _res(WitnessVerdict.SETUP_FAILURE, f"defective setup failed: {exc}", baseline_ok=True)
    except Exception as exc:
        return _res(WitnessVerdict.UNRELATED_FAILURE, f"defective run raised {type(exc).__name__}: {exc}", baseline_ok=True)
    if defective.ran <= 0:
        return _res(WitnessVerdict.NO_SELECTED_TEST, f"defective run executed 0 checks: {_summary(defective.output)}", baseline_ok=True, defective_ok=defective.ok)
    if defective.ok:
        return _res(WitnessVerdict.SURVIVED, f"defective case passed unexpectedly: {_summary(defective.output)}", baseline_ok=True, defective_ok=True)
    if not _matches_diagnostic(case.expected_diagnostic, defective.output):
        return _res(
            WitnessVerdict.UNRELATED_FAILURE,
            f"defective failure did not match expected diagnostic {case.expected_diagnostic!r}; got: {_summary(defective.output)}",
            baseline_ok=True,
        )

    control_ok: bool | None = None
    if case.run_control is not None:
        try:
            control = _coerce_outcome(case.run_control())
        except WitnessSetupError as exc:
            return _res(WitnessVerdict.SETUP_FAILURE, f"control setup failed: {exc}", baseline_ok=True, control_ok=False, matched=True)
        except Exception as exc:
            return _res(WitnessVerdict.UNRELATED_FAILURE, f"unaffected control raised {type(exc).__name__}: {exc}", baseline_ok=True, control_ok=False, matched=True)
        if control.ran <= 0:
            return _res(WitnessVerdict.NO_SELECTED_TEST, f"unaffected control executed 0 checks: {_summary(control.output)}", baseline_ok=True, control_ok=control.ok, matched=True)
        if not control.ok:
            return _res(WitnessVerdict.UNRELATED_FAILURE, f"unaffected control failed: {_summary(control.output)}", baseline_ok=True, control_ok=False, matched=True)
        control_ok = True

    return _res(
        WitnessVerdict.DETECTED,
        "defective case failed with expected diagnostic",
        baseline_ok=True,
        control_ok=control_ok,
        matched=True,
    )


def assert_witnesses_detected(testcase: unittest.TestCase, cases: Iterable[WitnessCase]) -> list[WitnessResult]:
    """Evaluate every witness case and fail with per-witness diagnostics on any non-DETECTED verdict."""
    case_list = list(cases)
    if not case_list:
        testcase.fail("assert_witnesses_detected requires at least one witness case")
    results = [evaluate_witness(case) for case in case_list]
    failures = [result for result in results if result.verdict is not WitnessVerdict.DETECTED]
    if failures:
        lines = [f"Witness calibration failed ({len(failures)}/{len(results)} non-detected):"]
        for r in failures:
            lines.append(
                f"  - {r.name}: verdict={r.verdict.value} "
                f"(baseline_ok={r.baseline_ok}, defective_ok={r.defective_ok}, "
                f"control_ok={r.control_ok}, matched_diagnostic={r.matched_diagnostic}) -- {r.detail}"
            )
        testcase.fail("\n".join(lines))
    return results


def _sync_tracked_working_tree(repo_root: Path, clone_root: Path) -> None:
    """Mirror tracked working-tree modifications, staged additions, and deletions into clone_root."""
    diff = subprocess.run(
        ["git", "diff", "--name-only", "-z", "--no-renames", "HEAD"],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if diff.returncode != 0:
        return
    repo_real = repo_root.resolve()
    changed = [path for path in diff.stdout.decode("utf-8", errors="surrogateescape").split("\0") if path]
    added: list[str] = []
    removed: list[str] = []
    for rel in changed:
        src, dst = repo_root / rel, clone_root / rel
        if src.is_symlink():
            continue
        if src.is_file() and src.resolve().is_relative_to(repo_real):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            added.append(rel)
        elif not src.exists():
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            removed.append(rel)
    if added:
        subprocess.run(["git", "add", "--", *added], cwd=clone_root, capture_output=True, check=True)
    if removed:
        subprocess.run(["git", "rm", "-qf", "--ignore-unmatch", "--", *removed], cwd=clone_root, capture_output=True, check=True)


def run_in_scratch_clone(
    repo_root: str | os.PathLike[str],
    edits: Sequence[tuple[str, str, str]],
    cmd: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: float = 30.0,
) -> CheckOutcome:
    """Clone repo_root cleanly, verify each (path, search, replace) mutates file hash, and run cmd."""
    source_root = Path(repo_root).resolve()
    with tempfile.TemporaryDirectory(prefix="uxor-witness-") as tmp:
        clone_root = Path(tmp) / "checkout"
        if (source_root / ".git").exists():
            clone = subprocess.run(
                ["git", "clone", "--quiet", "--no-hardlinks", "--", str(source_root), str(clone_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            if clone.returncode != 0:
                raise WitnessSetupError(f"git clone failed: {clone.stderr.strip() or clone.stdout.strip()}")
            _sync_tracked_working_tree(source_root, clone_root)
        else:
            shutil.copytree(source_root, clone_root, symlinks=True)

        clone_real = clone_root.resolve()
        for rel_path, search, replace in edits:
            if os.path.isabs(rel_path):
                raise WitnessSetupError(f"Mutation path must be relative: {rel_path}")
            target = clone_root / rel_path
            if target.is_symlink() or not target.resolve().is_relative_to(clone_real) or not target.is_file():
                raise WitnessSetupError(f"Invalid mutation target in scratch clone: {rel_path}")
            before_bytes = target.read_bytes()
            search_bytes, replace_bytes = search.encode("utf-8"), replace.encode("utf-8")
            occurrences = before_bytes.count(search_bytes)
            if occurrences != 1:
                raise WitnessSetupError(f"Expected exactly 1 match for mutation in {rel_path}, found {occurrences}")
            after_bytes = before_bytes.replace(search_bytes, replace_bytes, 1)
            before_hash = hashlib.sha256(before_bytes).hexdigest()
            after_hash = hashlib.sha256(after_bytes).hexdigest()
            if after_hash == before_hash:
                raise WitnessSetupError(f"Mutation in {rel_path} did not change file SHA-256 ({before_hash})")
            target.write_bytes(after_bytes)

        proc = subprocess.run(
            list(cmd),
            cwd=clone_root,
            env=dict(env) if env is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CheckOutcome(proc.returncode == 0, proc.stdout + proc.stderr, 1, proc.returncode, proc.stdout, proc.stderr)
