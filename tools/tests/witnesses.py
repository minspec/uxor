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
import re
import shutil
import subprocess
import tempfile
import unittest

_UNITTEST_RAN_RE = re.compile(r"^Ran (\d+) tests?(?:[ \t]+in[ \t]+[0-9.]+s)?[ \t]*\r?$", re.MULTILINE)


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
    count_extractor: Callable[[str, str], int | None] | None = None


@dataclass(frozen=True, slots=True)
class WitnessResult:
    name: str
    verdict: WitnessVerdict
    baseline_ok: bool
    defective_ok: bool
    control_ok: bool | None
    matched_diagnostic: bool
    detail: str


def extract_unittest_count(stdout: str, stderr: str) -> int | None:
    """Parse the executed test count from Python unittest output ('Ran N test(s)...'), or None."""
    for stream in (stderr, stdout):
        matches = _UNITTEST_RAN_RE.findall(stream)
        if matches:
            return int(matches[-1])
    return None


def _extract_ran_count(
    stdout: str,
    stderr: str,
    *,
    ok: bool,
    count_extractor: Callable[[str, str], int | None] | None,
) -> int:
    if count_extractor is None:
        return 1
    extracted = count_extractor(stdout, stderr)
    if extracted is None:
        return 0 if ok else 1
    if isinstance(extracted, bool) or not isinstance(extracted, int) or extracted < 0:
        raise WitnessSetupError(f"count_extractor must return a non-negative int or None, got {extracted!r}")
    return extracted


def _coerce_outcome(
    raw: RunResult,
    count_extractor: Callable[[str, str], int | None] | None = None,
) -> CheckOutcome:
    if isinstance(raw, CheckOutcome):
        return raw
    if isinstance(raw, subprocess.CompletedProcess):
        stdout, stderr = raw.stdout or "", raw.stderr or ""
        ok = raw.returncode == 0
        ran = _extract_ran_count(stdout, stderr, ok=ok, count_extractor=count_extractor)
        return CheckOutcome(ok, stdout + stderr, ran, raw.returncode, stdout, stderr)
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
        baseline = _coerce_outcome(case.run_healthy(), case.count_extractor)
    except Exception as exc:
        return _res(WitnessVerdict.SETUP_FAILURE, f"healthy baseline raised {type(exc).__name__}: {exc}")
    if baseline.ran <= 0:
        return _res(
            WitnessVerdict.NO_SELECTED_TEST,
            f"healthy baseline executed 0 checks: {_summary(baseline.output)}",
            baseline_ok=baseline.ok,
        )
    if not baseline.ok:
        return _res(WitnessVerdict.SETUP_FAILURE, f"healthy baseline failed: {_summary(baseline.output)}")

    try:
        defective = _coerce_outcome(case.run_defective(), case.count_extractor)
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
            control = _coerce_outcome(case.run_control(), case.count_extractor)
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


def _safe_clone_target(clone_root: Path, clone_real: Path, rel_path: str) -> Path:
    if not rel_path or os.path.isabs(rel_path) or rel_path.endswith(("/", "\\")):
        raise WitnessSetupError(f"Mutation path must be a relative file path: {rel_path}")
    normalized = Path(os.path.normpath(os.path.join(os.fspath(clone_real), rel_path)))
    if normalized == clone_real or not normalized.is_relative_to(clone_real):
        raise WitnessSetupError(f"Mutation path escapes scratch clone: {rel_path}")
    cursor = clone_root
    for part in normalized.relative_to(clone_real).parts[:-1]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise WitnessSetupError(f"Mutation path traverses symlink in scratch clone: {rel_path}")
    return clone_root / normalized.relative_to(clone_real)


def run_in_scratch_clone(
    repo_root: str | os.PathLike[str],
    edits: Sequence[tuple[str, str, str]],
    cmd: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: float = 30.0,
    count_extractor: Callable[[str, str], int | None] | None = None,
    create_files: Mapping[str, str] | None = None,
    delete_files: Sequence[str] = (),
) -> CheckOutcome:
    """Clone repo_root cleanly, apply verified mutations/creations/deletions, and run cmd."""
    source_root = Path(repo_root).resolve()
    with tempfile.TemporaryDirectory(prefix="uxor-witness-") as tmp:
        clone_root = Path(tmp) / "checkout"
        has_git = (source_root / ".git").exists()
        if has_git:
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
            target = _safe_clone_target(clone_root, clone_real, rel_path)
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

        created_rel_paths: list[str] = []
        for rel_path, content in (create_files or {}).items():
            target = _safe_clone_target(clone_root, clone_real, rel_path)
            if target.exists() or target.is_symlink():
                raise WitnessSetupError(f"Creation target already exists in scratch clone: {rel_path}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode("utf-8"))
            if not target.resolve().is_relative_to(clone_real):
                raise WitnessSetupError(f"Created file escaped scratch clone: {rel_path}")
            created_rel_paths.append(target.relative_to(clone_root).as_posix())
        if created_rel_paths and has_git:
            add = subprocess.run(
                ["git", "add", "--", *created_rel_paths],
                cwd=clone_root,
                capture_output=True,
                text=True,
                check=False,
            )
            if add.returncode != 0:
                raise WitnessSetupError(f"git add failed: {add.stderr.strip() or add.stdout.strip()}")

        deleted_rel_paths: list[str] = []
        for rel_path in delete_files:
            target = _safe_clone_target(clone_root, clone_real, rel_path)
            if target.is_symlink() or not target.resolve().is_relative_to(clone_real) or not target.is_file():
                raise WitnessSetupError(f"Invalid deletion target in scratch clone: {rel_path}")
            rel_posix = target.relative_to(clone_root).as_posix()
            if has_git:
                deleted_rel_paths.append(rel_posix)
            else:
                target.unlink()
        if deleted_rel_paths and has_git:
            rm = subprocess.run(
                ["git", "rm", "-q", "--", *deleted_rel_paths],
                cwd=clone_root,
                capture_output=True,
                text=True,
                check=False,
            )
            if rm.returncode != 0:
                raise WitnessSetupError(f"git rm failed: {rm.stderr.strip() or rm.stdout.strip()}")

        proc = subprocess.run(
            list(cmd),
            cwd=clone_root,
            env=dict(env) if env is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        ok = proc.returncode == 0
        ran = _extract_ran_count(proc.stdout, proc.stderr, ok=ok, count_extractor=count_extractor)
        return CheckOutcome(ok, proc.stdout + proc.stderr, ran, proc.returncode, proc.stdout, proc.stderr)
