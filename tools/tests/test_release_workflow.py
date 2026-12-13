"""Exercise .github/workflows/release.yml's check, release, and sync-dev jobs on a scratch repository.

Runs step by step on a scratch repository whose main merges release pull requests from dev, with `gh`, `git push`
and tools/tests/docker-install.sh stubbed. Each job gets its own RUNNER_TEMP and runs bash --noprofile --norc -eo pipefail.
Run: python3 -B -m unittest tools/tests/test_release_workflow.py
"""

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
from typing import Any, Callable
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = (REPO_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
REAL_GIT = shutil.which("git")
if REAL_GIT is None:
    raise AssertionError("git executable is required")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _unquote(value: str) -> str:
    text = value.strip()
    match = re.fullmatch(r"""(['"])(.*)\1""", text)
    return match.group(2) if match else text


def _steps(text: str, job: str) -> list[dict[str, Any]]:
    """The steps of a job: name, id, if, env, continue-on-error, uses and run."""
    lines = text.split("\n")
    target = f"    {job}:"
    if target not in lines:
        raise AssertionError(f"no job {job}")
    start = lines.index(target)
    head = next((i for i in range(start + 1, len(lines)) if re.fullmatch(r" {8}steps:\s*", lines[i])), -1)
    if head < 0:
        raise AssertionError(f"no steps in job {job}")
    result: list[dict[str, Any]] = []
    step: dict[str, Any] | None = None
    i = head + 1
    while i < len(lines):
        line = lines[i]
        if line.strip() and _indent(line) <= 8:
            break
        if line.startswith("            - "):
            step = {"env": {}, "with": {}}
            result.append(step)
        key = re.match(r"^ {12}(?:- | {2})([a-z-]+):\s?(.*)$", line)
        if not key or step is None:
            i += 1
            continue
        name, value = key.group(1), key.group(2)
        if name == "run" and value.startswith("|"):
            block: list[str] = []
            while i + 1 < len(lines) and (not lines[i + 1].strip() or _indent(lines[i + 1]) > 14):
                i += 1
                block.append(lines[i])
            depths = [_indent(ln) for ln in block if ln.strip()]
            depth = min(depths) if depths else 0
            step["run"] = re.sub(r"\n+\Z", "\n", "\n".join(ln[depth:] for ln in block))
        elif name in ("env", "with"):
            while i + 1 < len(lines) and (not lines[i + 1].strip() or _indent(lines[i + 1]) > 14):
                i += 1
                entry = re.match(r"^\s+([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", lines[i])
                if entry:
                    step[name][entry.group(1)] = _unquote(re.sub(r"\s+#.*$", "", entry.group(2)))
        else:
            step[name] = _unquote(re.sub(r"\s+#.*$", "", value))
        i += 1
    return result


def _job_outputs(text: str, job: str) -> dict[str, str]:
    """A job's `outputs:` mapping: name -> `steps.<id>.outputs.<name>` or `needs.<job>.outputs.<name>`."""
    lines = text.split("\n")
    start = lines.index(f"    {job}:")
    head = next((i for i in range(start + 1, len(lines)) if re.fullmatch(r" {8}outputs:\s*", lines[i])), -1)
    if head < 0:
        return {}
    mapping: dict[str, str] = {}
    i = head + 1
    while i < len(lines) and _indent(lines[i]) > 8:
        entry = re.match(r"^\s+([a-z-]+):\s*\$\{\{\s*(.*?)\s*\}\}", lines[i])
        if entry:
            mapping[entry.group(1)] = entry.group(2)
        i += 1
    return mapping


def _expand(
    value: str,
    outputs: dict[str, dict[str, str]],
    needs: dict[str, str],
    release_commit: str,
    *,
    event_name: str = "workflow_run",
    repository: str = "minspec/uxor",
) -> str:
    """Expand `${{ steps.<id>.outputs.<name> }}`, `${{ needs.check.outputs.<name> }}`, from outputs so far."""

    def replace(match: re.Match[str]) -> str:
        expression = match.group(1)
        if expression == "github.token":
            return "token"
        if expression == "github.event_name":
            return event_name
        if expression == "github.repository":
            return repository
        if expression == "github.event.workflow_run.head_sha || github.sha":
            return release_commit
        need = re.fullmatch(r"needs\.check\.outputs\.([a-z0-9_-]+)", expression)
        if need:
            return needs.get(need.group(1), "")
        output = re.fullmatch(r"steps\.([a-z0-9_-]+)\.outputs\.([a-z0-9_-]+)", expression)
        if not output:
            raise AssertionError(f"unknown expression {expression}")
        return outputs.get(output.group(1), {}).get(output.group(2), "")

    return re.sub(r"\$\{\{\s*(.*?)\s*\}\}", replace, value)


def _holds(condition: str | None, outputs: dict[str, dict[str, str]], failed: bool) -> bool:
    """A step's `if:`, the subset this job uses: success(), failure(), always(), !cancelled(), an output compared."""
    if condition is None:
        return not failed
    terms = re.split(r"\s*&&\s*", re.sub(r"^\$\{\{\s*|\s*\}\}\Z", "", condition))
    status: bool | None = None
    values: list[bool] = []
    for term in terms:
        if term == "failure()":
            status = failed
            values.append(status)
        elif term == "success()":
            status = not failed
            values.append(status)
        elif term in ("always()", "!cancelled()"):
            status = True
            values.append(status)
        else:
            compare = re.fullmatch(r"steps\.([a-z0-9_-]+)\.outputs\.([a-z0-9_-]+)\s*(==|!=)\s*'(.*)'", term)
            if not compare:
                raise AssertionError(f"unknown condition {term}")
            val = outputs.get(compare.group(1), {}).get(compare.group(2), "")
            values.append(val == compare.group(4) if compare.group(3) == "==" else val != compare.group(4))
    return (not failed if status is None else True) and all(values)


def _git(cwd: Path, *args: str) -> str:
    assert REAL_GIT is not None
    run = subprocess.run(
        [
            REAL_GIT,
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "-c",
            "tag.gpgSign=false",
            "-c",
            "commit.gpgSign=false",
            *args,
        ],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if run.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {run.stderr}")
    return run.stdout.strip()


def _creates(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("gh release create ")]


def _installs(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("docker-install ")]


def _pull_json(
    *,
    sha: str,
    url: str = "https://github.com/minspec/uxor/pull/999",
    owner: str = "minspec",
    repo: str = "uxor",
    branch: str = "sync/0.2.0",
    base: str = "dev",
) -> str:
    return json.dumps(
        [
            {
                "state": "open",
                "html_url": url,
                "base": {"ref": base},
                "head": {
                    "ref": branch,
                    "sha": sha,
                    "repo": {"full_name": f"{owner}/{repo}", "name": repo, "owner": {"login": owner}},
                },
            }
        ],
        allow_nan=False,
    )


class ReleaseWorkflowTest(unittest.TestCase):
    def _fixture(self) -> dict[str, Any]:
        """Scratch repo like main after 0.2.0 release: 0.1.0 and 0.2.0 release PRs merged (newest first in CHANGELOG.md)."""
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="release-workflow-")))
        repo = directory / "repo"
        (repo / "tools/tests").mkdir(parents=True)
        shutil.copy2(REPO_ROOT / "tools/release-plan.sh", repo / "tools/release-plan.sh")
        # today's install check fails on what it cannot install (DOCKER_FAIL: refs), like the recipes 0.1.0 lacks
        docker_install = repo / "tools/tests/docker-install.sh"
        docker_install.write_text(
            """#!/usr/bin/env bash
set -euo pipefail
echo "docker-install $KIT_REF" >> "$CALLS"
for ref in ${DOCKER_FAIL:-}; do
    if [ "$ref" = "$KIT_REF" ]; then echo "install of $KIT_REF failed: no recipe data-table" >&2; exit 1; fi
done
""",
            encoding="utf-8",
        )
        os.chmod(docker_install, 0o755)
        (repo / "manifest.json").write_text('{ "name": "UXor" }\n', encoding="utf-8")

        def changelog(body: str) -> None:
            (repo / "CHANGELOG.md").write_text(f"# Changelog\n\n## [Unreleased]\n{body}", encoding="utf-8")

        _git(directory, "init", "-q", "-b", "main", str(repo))
        changelog("\n### Added\n\n- first\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "start")
        _git(repo, "checkout", "-qb", "dev")
        changelog("\n## [0.1.0] - 2026-10-01\n\n### Added\n\n- first\n")
        _git(repo, "commit", "-qam", "chore: release 0.1.0")
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "-q", "--no-ff", "dev", "-m", "Merge pull request #1: release 0.1.0")
        rel1 = _git(repo, "rev-parse", "HEAD")
        _git(repo, "checkout", "-q", "dev")
        _git(repo, "merge", "-q", "main")
        changelog(
            "\n## [0.2.0] - 2026-10-11\n\n### Added\n\n- second\n\n## [0.1.0] - 2026-10-01\n\n### Added\n\n- first\n"
        )
        _git(repo, "commit", "-qam", "chore: release 0.2.0")
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "-q", "--no-ff", "dev", "-m", "Merge pull request #2: release 0.2.0")
        rel2 = _git(repo, "rev-parse", "HEAD")

        # gh: `release view` finds the versions of GH_RELEASED; `release create` logs its arguments, fails for GH_FAIL
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        gh_stub = bin_dir / "gh"
        gh_stub.write_text(
            """#!/usr/bin/env bash
set -euo pipefail
if [ "$1" = api ] && [[ "$*" == *"actions/workflows/ci.yml/runs"* ]]; then
    echo "gh $*" >> "$CALLS"
    default_runs='{"workflow_runs":[]}'
    printf '%s\n' "${GH_CI_RUNS_JSON:-$default_runs}"
    exit 0
fi
case "$1 $2" in
    'release view') for v in ${GH_RELEASED:-} ${GH_RELEASED_LATE:-}; do [ "$v" = "$3" ] && exit 0; done; echo 'release not found' >&2; exit 1 ;;
    'release create')
        shift 2
        echo "gh release create $*" >> "$CALLS"
        for v in ${GH_FAIL:-}; do [ "$v" = "$1" ] && { echo "HTTP 422: $1 failed" >&2; exit 1; }; done
        exit 0 ;;
esac
echo "gh: unexpected $*" >&2; exit 2
""",
            encoding="utf-8",
        )
        assert REAL_GIT is not None
        git_stub = bin_dir / "git"
        git_stub.write_text(
            f"""#!/usr/bin/env bash
if [ "$1" = push ]; then echo "git $*" >> "$CALLS"; exit 0; fi
exec {shlex.quote(REAL_GIT)} "$@"
""",
            encoding="utf-8",
        )
        os.chmod(gh_stub, 0o755)
        os.chmod(git_stub, 0o755)
        return {"dir": directory, "repo": repo, "bin": bin_dir, "rel1": rel1, "rel2": rel2}

    def _run_steps(
        self,
        fx: dict[str, Any],
        job: str,
        env: dict[str, str],
        calls: Path,
        release_commit: str,
        needs: dict[str, str] | None = None,
        *,
        event_name: str = "workflow_run",
    ) -> dict[str, Any]:
        """One job's run steps in order, as GitHub runs them on a fresh runner: its failure, its outputs, the log."""
        temp = Path(tempfile.mkdtemp(prefix=f"{job}-temp-", dir=fx["dir"]))
        outputs: dict[str, dict[str, str]] = {}
        resolved_needs = needs or {}
        failed = False
        log = ""
        for index, step in enumerate(_steps(WORKFLOW, job)):
            if not _holds(step.get("if"), outputs, failed):
                continue
            if step.get("uses"):
                if str(step["uses"]).startswith("actions/checkout@") and "ref" in step["with"]:
                    target_ref = _expand(
                        step["with"]["ref"], outputs, resolved_needs, release_commit, event_name=event_name
                    )
                    _git(fx["repo"], "checkout", "-q", target_ref)
                continue
            if not step.get("run"):
                continue
            script = temp / f"step-{index}.sh"
            output = temp / f"output-{index}"
            script.write_text(step["run"], encoding="utf-8")
            output.write_text("", encoding="utf-8")
            step_env = {
                k: _expand(v, outputs, resolved_needs, release_commit, event_name=event_name)
                for k, v in step["env"].items()
            }
            run = subprocess.run(
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
                cwd=fx["repo"],
                text=True,
                capture_output=True,
                env={
                    "PATH": f"{fx['bin']}:{os.environ.get('PATH', '')}",
                    "HOME": str(fx["dir"]),
                    "RUNNER_TEMP": str(temp),
                    "GITHUB_OUTPUT": str(output),
                    "CALLS": str(calls),
                    **env,
                    **step_env,
                },
                check=False,
            )
            log += f"--- {job}: {step.get('name')} (exit {run.returncode})\n{run.stdout}{run.stderr}"
            step_id = step.get("id")
            if step_id:
                outputs[step_id] = {
                    line[: line.index("=")]: line[line.index("=") + 1 :]
                    for line in output.read_text(encoding="utf-8").split("\n")
                    if line
                }
            if run.returncode != 0 and step.get("continue-on-error") != "true":
                failed = True
        mapped = {
            name: _expand(f"${{{{ {expression} }}}}", outputs, resolved_needs, release_commit, event_name=event_name)
            for name, expression in _job_outputs(WORKFLOW, job).items()
        }
        return {"failed": failed, "outputs": mapped, "log": log, "temp": temp}

    def _run_job(
        self,
        fx: dict[str, Any],
        env: dict[str, str] | None = None,
        between: Callable[[], None] | None = None,
        *,
        event_name: str = "workflow_run",
    ) -> dict[str, Any]:
        calls = fx["dir"] / "calls"
        calls.write_text("", encoding="utf-8")
        run_env = env if env is not None else {}
        release_commit = _git(fx["repo"], "rev-parse", "main")
        check = self._run_steps(fx, "check", run_env, calls, release_commit, event_name=event_name)
        log = check["log"]
        failed = check["failed"]
        release: dict[str, Any] | None = None
        if not check["failed"] and check["outputs"].get("versions", "") != "":
            if between is not None:
                between()
            release = self._run_steps(
                fx, "release", run_env, calls, release_commit, check["outputs"], event_name=event_name
            )
            log += release["log"]
            failed = release["failed"]
        versions = check["outputs"].get("versions", "")

        def notes(version: str) -> str | None:
            if release is None:
                return None
            note_file = release["temp"] / "notes" / f"{version}.md"
            return note_file.read_text(encoding="utf-8") if note_file.exists() else None

        return {
            "failed": failed,
            # pages: needs: release, if: needs.release.outputs.versions != ''
            "pages": not failed and release is not None and versions != "",
            "versions": versions,
            "calls": [line for line in calls.read_text(encoding="utf-8").split("\n") if line],
            "log": log,
            "notes": notes,
        }

    def _with_bare_origin(self, fx: dict[str, Any]) -> Path:
        origin = fx["dir"] / "origin.git"
        _git(fx["dir"], "init", "-q", "--bare", str(origin))
        _git(fx["repo"], "remote", "add", "origin", str(origin))
        _git(fx["repo"], "push", "-q", "origin", "main", "dev")
        return origin

    def _diverge_dev(self, fx: dict[str, Any]) -> str:
        _git(fx["repo"], "checkout", "-q", "dev")
        (fx["repo"] / "next-work.txt").write_text("concurrent work on dev\n", encoding="utf-8")
        _git(fx["repo"], "add", "next-work.txt")
        _git(fx["repo"], "commit", "-qm", "feat: concurrent work on dev")
        diverged = _git(fx["repo"], "rev-parse", "HEAD")
        _git(fx["repo"], "checkout", "-q", "main")
        return diverged

    def _run_sync_dev(
        self,
        fx: dict[str, Any],
        *,
        origin: Path,
        gh_state: dict[str, str] | None = None,
        git_push_fail_msg: str = "",
    ) -> dict[str, Any]:
        sync_step = next((step for step in _steps(WORKFLOW, "sync-dev") if step.get("id") == "sync"), None)
        self.assertIsNotNone(sync_step, "sync-dev has a sync step")
        assert sync_step is not None and isinstance(sync_step.get("run"), str)
        temp = Path(tempfile.mkdtemp(prefix="sync-temp-", dir=fx["dir"]))
        calls = temp / "gh-calls"
        summary = temp / "summary.md"
        calls.write_text("", encoding="utf-8")
        summary.write_text("", encoding="utf-8")
        bin_dir = temp / "bin"
        bin_dir.mkdir()
        assert REAL_GIT is not None
        quoted_git = shlex.quote(REAL_GIT)
        gh_stub = bin_dir / "gh"
        gh_stub.write_text(
            f"""#!/usr/bin/env bash
set -euo pipefail
echo "gh $*" >> "$GH_CALLS"
if [ "$1" = api ] && [[ "$*" == *"repos/"*"/pulls"* ]]; then
    if [ "${{GH_OPEN_PR_TRACK_ORIGIN:-}}" = 1 ]; then
        head_sha=$({quoted_git} --git-dir "$ORIGIN_GIT" rev-parse --verify "refs/heads/sync/$VERSION" 2>/dev/null || true)
        if [ -n "$head_sha" ]; then
            printf '[{{"state":"open","html_url":"https://github.com/minspec/uxor/pull/999","base":{{"ref":"dev"}},"head":{{"ref":"sync/%s","sha":"%s","repo":{{"full_name":"minspec/uxor","name":"uxor","owner":{{"login":"minspec"}}}}}}}}]\\n' "$VERSION" "$head_sha"
        else
            echo '[]'
        fi
        exit 0
    fi
    printf '%s\\n' "${{GH_PULLS_JSON:-[]}}"
    exit 0
fi
case "$1 $2" in
    'pr create')
        echo "https://github.com/minspec/uxor/pull/999"
        exit 0 ;;
    'api users/'*)
        echo "123456"
        exit 0 ;;
esac
echo "gh: unexpected $*" >&2; exit 2
""",
            encoding="utf-8",
        )
        os.chmod(gh_stub, 0o755)
        if git_push_fail_msg:
            git_stub = bin_dir / "git"
            git_stub.write_text(
                f"""#!/usr/bin/env bash
if [ "$1" = push ]; then
    printf '%s\\n' "$GIT_PUSH_FAIL_MSG" >&2
    exit 1
fi
exec {quoted_git} "$@"
""",
                encoding="utf-8",
            )
            os.chmod(git_stub, 0o755)

        script = temp / "sync.sh"
        script.write_text(sync_step["run"], encoding="utf-8")
        run = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            cwd=fx["repo"],
            text=True,
            capture_output=True,
            env={
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "HOME": str(fx["dir"]),
                "RUNNER_TEMP": str(temp),
                "GITHUB_STEP_SUMMARY": str(summary),
                "GH_CALLS": str(calls),
                "ORIGIN_GIT": str(origin),
                "GIT_PUSH_FAIL_MSG": git_push_fail_msg,
                "GH_TOKEN": "app-token",
                "APP_SLUG": "uxor-release-sync",
                "COMMIT": fx["rel2"],
                "VERSION": "0.2.0",
                "REPO": "minspec/uxor",
                "REPO_OWNER": "minspec",
                **(gh_state or {}),
            },
            check=False,
        )

        def has_origin_ref(ref: str) -> bool:
            assert REAL_GIT is not None
            return subprocess.run([REAL_GIT, "rev-parse", "--verify", ref], cwd=origin, capture_output=True, check=False).returncode == 0

        return {
            "status": run.returncode,
            "log": run.stdout + run.stderr,
            "summary": summary.read_text(encoding="utf-8"),
            "gh_calls": [line for line in calls.read_text(encoding="utf-8").split("\n") if line],
            "origin_ref": lambda ref: _git(origin, "rev-parse", "--verify", ref),
            "has_origin_ref": has_origin_ref,
        }

    def test_newest_tagged_and_latest_while_older_tagged_published_not_latest_and_website_follows(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        job = self._run_job(fx, {"DOCKER_FAIL": f"0.1.0 {fx['rel1']}"})
        self.assertEqual(job["versions"], "0.2.0 0.1.0", job["log"])
        self.assertEqual(_installs(job["calls"]), [f"docker-install {fx['rel2']}"], job["log"])
        self.assertEqual([c for c in job["calls"] if c.startswith("git push")], ["git push origin refs/tags/0.2.0"], job["log"])
        made = _creates(job["calls"])
        self.assertEqual(len(made), 2, job["log"])
        self.assertRegex(made[0], r"^gh release create 0\.2\.0 ", "the newest version first")
        self.assertNotRegex(made[0], r"--latest=false")
        self.assertRegex(made[1], r"^gh release create 0\.1\.0 .*--verify-tag")
        self.assertRegex(made[1], r"--latest=false", 'an older version never takes "Latest" from 0.2.0')
        note_010 = job["notes"]("0.1.0")
        self.assertIsNotNone(note_010)
        assert note_010 is not None
        self.assertRegex(note_010, re.compile(r"^- first$", re.MULTILINE))
        self.assertFalse(job["failed"], job["log"])
        self.assertTrue(job["pages"])
        self.assertEqual(_git(fx["repo"], "rev-parse", "0.2.0^{commit}"), fx["rel2"])

    def test_older_version_release_failure_warns_without_blocking_newest_or_website(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        job = self._run_job(fx, {"GH_FAIL": "0.1.0"})
        self.assertRegex(_creates(job["calls"])[0], r"^gh release create 0\.2\.0 ", job["log"])
        self.assertRegex(job["log"], r"::warning::.*0\.1\.0")
        self.assertFalse(job["failed"], job["log"])
        self.assertTrue(job["pages"])

    def test_older_version_without_tag_gets_no_install_check_or_tag_and_warns_how_to_tag(self) -> None:
        fx = self._fixture()
        job = self._run_job(fx, {"DOCKER_FAIL": fx["rel1"]})
        self.assertEqual(_installs(job["calls"]), [f"docker-install {fx['rel2']}"], job["log"])
        self.assertEqual([c for c in job["calls"] if c.startswith("git push")], ["git push origin refs/tags/0.2.0"], job["log"])
        self.assertEqual([c.split(" ")[3] for c in _creates(job["calls"])], ["0.2.0"], job["log"])
        self.assertRegex(job["log"], rf"::warning::.*0\.1\.0.*{re.escape(fx['rel1'])}")
        self.assertFalse(job["failed"], job["log"])
        self.assertTrue(job["pages"])

    def test_new_version_failing_install_check_pushes_no_tag_no_release_fails_and_blocks_website(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        job = self._run_job(fx, {"DOCKER_FAIL": fx["rel2"]})
        self.assertEqual(_installs(job["calls"]), [f"docker-install {fx['rel2']}"], job["log"])
        self.assertEqual([c for c in job["calls"] if c.startswith("git push")], [], job["log"])
        self.assertEqual(_creates(job["calls"]), [], job["log"])
        self.assertTrue(job["failed"])
        self.assertFalse(job["pages"])

    def test_rerun_after_tag_pushed_and_before_release_publishes_latest_without_second_install(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        _git(fx["repo"], "tag", "-a", "0.2.0", fx["rel2"], "-m", "UXor 0.2.0")
        job = self._run_job(fx, {"GH_RELEASED": "0.1.0"})
        self.assertEqual(job["versions"], "0.2.0", job["log"])
        self.assertEqual(_installs(job["calls"]), [], job["log"])
        self.assertEqual([c for c in job["calls"] if c.startswith("git push")], [], job["log"])
        made = _creates(job["calls"])
        self.assertEqual(len(made), 1, job["log"])
        self.assertRegex(made[0], r"^gh release create 0\.2\.0 .*--verify-tag")
        self.assertNotRegex(made[0], r"--latest=false")
        self.assertFalse(job["failed"], job["log"])
        self.assertTrue(job["pages"])

    def test_every_version_released_runs_nothing_and_no_website(self) -> None:
        fx = self._fixture()
        job = self._run_job(fx, {"GH_RELEASED": "0.1.0 0.2.0"})
        self.assertEqual(job["versions"], "")
        self.assertEqual(job["calls"], [])
        self.assertFalse(job["failed"], job["log"])
        self.assertFalse(job["pages"])

    def test_tag_disappears_between_check_and_release_fails_without_unverified_tag(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        _git(fx["repo"], "tag", "-a", "0.2.0", fx["rel2"], "-m", "UXor 0.2.0")
        job = self._run_job(fx, {"GH_RELEASED": "0.1.0"}, lambda: _git(fx["repo"], "tag", "-d", "0.2.0"))
        self.assertEqual(_installs(job["calls"]), [], job["log"])
        self.assertEqual([c for c in job["calls"] if c.startswith("git push")], [], job["log"])
        self.assertEqual(_creates(job["calls"]), [], job["log"])
        self.assertRegex(job["log"], r"::error::0\.2\.0: the install of [0-9a-f]+ was not checked")
        self.assertTrue(job["failed"])
        self.assertFalse(job["pages"])

    def test_release_job_runs_no_install_check_and_keeps_no_git_credentials_and_check_is_read_only(self) -> None:
        release_steps = _steps(WORKFLOW, "release")
        self.assertTrue(
            all(re.search(r"docker-install", step.get("run", "")) is None for step in release_steps),
            "the release job runs no install check",
        )

        def job_text(job: str) -> str:
            lines = WORKFLOW.split("\n")
            start = lines.index(f"    {job}:")
            end = start + 1
            while end < len(lines) and not re.fullmatch(r" {4}[a-z-]+:\s*", lines[end]):
                end += 1
            return "\n".join(lines[start:end])

        self.assertRegex(job_text("check"), r"permissions:\s*\n\s+contents: read\s*\n\s+actions: read")
        self.assertNotRegex(job_text("check"), r": write")
        for job in ("check", "release", "sync-dev"):
            checkouts = [s for s in _steps(WORKFLOW, job) if str(s.get("uses", "")).startswith("actions/checkout@")]
            self.assertTrue(checkouts, f"{job}: declares at least one checkout")
            for co in checkouts:
                self.assertEqual(
                    co["with"].get("persist-credentials"),
                    "false",
                    f"{job}: every checkout keeps no credentials",
                )
            self.assertEqual(checkouts[0]["with"].get("ref"), "main", f"{job}: verifies ancestry against main first")

        check_steps = _steps(WORKFLOW, "check")
        commit_idx = next(i for i, s in enumerate(check_steps) if s.get("id") == "commit")
        check_plan_idx = next(i for i, s in enumerate(check_steps) if s.get("id") == "plan")
        pinned_check = [
            i
            for i, s in enumerate(check_steps)
            if str(s.get("uses", "")).startswith("actions/checkout@")
            and s["with"].get("ref") == "${{ steps.commit.outputs.commit }}"
        ]
        self.assertEqual(len(pinned_check), 1, "check checks out exact immutable steps.commit.outputs.commit")
        self.assertTrue(commit_idx < pinned_check[0] < check_plan_idx, "check pins checkout before release-plan.sh")
        self.assertIn('[ "$(git rev-parse HEAD)" = "$COMMIT" ]', check_steps[check_plan_idx].get("run", ""))

        verify_idx = next(i for i, s in enumerate(release_steps) if s.get("id") == "verify-commit")
        rel_plan_idx = next(i for i, s in enumerate(release_steps) if s.get("id") == "plan")
        pinned_release = [
            i
            for i, s in enumerate(release_steps)
            if str(s.get("uses", "")).startswith("actions/checkout@")
            and s["with"].get("ref") == "${{ needs.check.outputs.commit }}"
        ]
        self.assertEqual(len(pinned_release), 1, "release checks out exact immutable needs.check.outputs.commit")
        self.assertTrue(verify_idx < pinned_release[0] < rel_plan_idx, "release pins checkout before release-plan.sh")
        self.assertIn('[ "$(git rev-parse HEAD)" = "$COMMIT" ]', release_steps[rel_plan_idx].get("run", ""))
        sync_dev = job_text("sync-dev")
        self.assertRegex(sync_dev, r"environment: release-sync", "sync-dev runs only in the release-sync environment")
        self.assertRegex(sync_dev, r"permissions:\s*\n\s+contents: read", "sync-dev holds no GITHUB_TOKEN write scope")
        self.assertRegex(sync_dev, r"always\(\)", "sync-dev can still run when release is skipped on a retry")
        self.assertRegex(sync_dev, r"!cancelled\(\)", "sync-dev does not run on cancelled workflows")
        self.assertRegex(sync_dev, r"needs\.check\.result == 'success'", "sync-dev requires check to succeed")
        self.assertRegex(
            sync_dev,
            r"needs\.release\.result == 'success' \|\| needs\.release\.result == 'skipped'",
            "sync-dev runs after release succeeds or is skipped",
        )
        self.assertRegex(sync_dev, r"needs\.check\.outputs\.newest != ''", "sync-dev requires a newest version from check")
        self.assertRegex(
            sync_dev,
            r"vars\.UXOR_RELEASE_SYNC_APP_CLIENT_ID != ''",
            "sync-dev skips cleanly when the App is not configured",
        )
        self.assertRegex(
            sync_dev,
            r"uses: actions/create-github-app-token@[a-f0-9]{40}",
            "sync-dev uses a pinned GitHub App token action",
        )
        self.assertNotRegex(sync_dev, r"permission-workflows", "sync-dev intentionally omits workflows: write")

    def test_release_published_by_overlapping_run_while_waiting_creates_nothing_and_continues(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        env = {"GH_RELEASED": "0.1.0"}

        def overlapping_release() -> None:
            _git(fx["repo"], "tag", "-a", "0.2.0", fx["rel2"], "-m", "UXor 0.2.0")
            env["GH_RELEASED_LATE"] = "0.2.0"

        job = self._run_job(fx, env, overlapping_release)
        self.assertEqual(_creates(job["calls"]), [], job["log"])
        self.assertRegex(job["log"], r"0\.2\.0: already released")
        self.assertFalse(job["failed"], job["log"])
        self.assertTrue(job["pages"])

    def test_check_and_release_execute_release_plan_from_verified_commit_when_main_moves_ahead(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")
        # Advance main past rel2 with a broken tools/release-plan.sh to prove both jobs check out rel2, not moving main.
        (fx["repo"] / "tools/release-plan.sh").write_text("#!/usr/bin/env bash\necho 'RAN MOVING MAIN' >&2\nexit 1\n", encoding="utf-8")
        _git(fx["repo"], "commit", "-qam", "chore: later commit on main")

        calls = fx["dir"] / "calls-immutable"
        calls.write_text("", encoding="utf-8")
        check = self._run_steps(fx, "check", {"GH_RELEASED": "0.1.0"}, calls, fx["rel2"])
        self.assertFalse(check["failed"], check["log"])
        self.assertEqual(check["outputs"]["commit"], fx["rel2"])
        self.assertEqual(check["outputs"]["versions"], "0.2.0")
        self.assertNotIn("RAN MOVING MAIN", check["log"])

        release = self._run_steps(fx, "release", {"GH_RELEASED": "0.1.0"}, calls, fx["rel2"], check["outputs"])
        self.assertFalse(release["failed"], release["log"])
        self.assertNotIn("RAN MOVING MAIN", release["log"])
        self.assertEqual(_git(fx["repo"], "rev-parse", "0.2.0^{commit}"), fx["rel2"])

    def test_workflow_dispatch_requires_completed_successful_same_repo_ci_push_run_on_main(self) -> None:
        fx = self._fixture()
        _git(fx["repo"], "tag", "-a", "0.1.0", fx["rel1"], "-m", "UXor 0.1.0")

        valid_run = {
            "repository": {"full_name": "minspec/uxor"},
            "head_repository": {"full_name": "minspec/uxor"},
            "path": ".github/workflows/ci.yml",
            "event": "push",
            "head_branch": "main",
            "head_sha": fx["rel2"],
            "status": "completed",
            "conclusion": "success",
        }

        rejected_cases = (
            ("no runs", []),
            ("failed CI run", [{**valid_run, "conclusion": "failure"}]),
            ("in-progress CI run", [{**valid_run, "status": "in_progress"}]),
            ("non-push event", [{**valid_run, "event": "workflow_dispatch"}]),
            ("non-main branch", [{**valid_run, "head_branch": "dev"}]),
            ("fork head repository", [{**valid_run, "head_repository": {"full_name": "attacker/uxor"}}]),
            ("different commit SHA", [{**valid_run, "head_sha": fx["rel1"]}]),
            ("different workflow path", [{**valid_run, "path": ".github/workflows/other.yml"}]),
        )
        for label, runs in rejected_cases:
            with self.subTest(case=label):
                job = self._run_job(
                    fx,
                    {"GH_RELEASED": "0.1.0", "GH_CI_RUNS_JSON": json.dumps({"workflow_runs": runs})},
                    event_name="workflow_dispatch",
                )
                self.assertTrue(job["failed"], f"{label} must fail check:\n{job['log']}")
                self.assertRegex(job["log"], r"::error::No completed successful CI push run on main for [0-9a-f]{40}")
                self.assertEqual(_installs(job["calls"]), [], f"{label} must not run docker-install")
                self.assertEqual([c for c in job["calls"] if c.startswith("git push")], [], f"{label} must not push tag")
                self.assertEqual(_creates(job["calls"]), [], f"{label} must not create release")
                self.assertFalse(job["pages"], f"{label} must not publish pages")

        # Valid completed + successful same-repo CI push run on main for exact commit proceeds cleanly.
        ok = self._run_job(
            fx,
            {"GH_RELEASED": "0.1.0", "GH_CI_RUNS_JSON": json.dumps({"workflow_runs": [valid_run]})},
            event_name="workflow_dispatch",
        )
        self.assertFalse(ok["failed"], ok["log"])
        self.assertTrue(
            any(
                c.startswith("gh api -X GET repos/minspec/uxor/actions/workflows/ci.yml/runs")
                and f"head_sha={fx['rel2']}" in c
                for c in ok["calls"]
            ),
            ok["calls"],
        )
        self.assertEqual(_installs(ok["calls"]), [f"docker-install {fx['rel2']}"], ok["log"])
        self.assertEqual([c for c in ok["calls"] if c.startswith("git push")], ["git push origin refs/tags/0.2.0"], ok["log"])
        self.assertEqual(len(_creates(ok["calls"])), 1, ok["log"])
        self.assertTrue(ok["pages"])

    def test_sync_dev_fast_forwards_dev_to_tagged_main_merge_commit_without_pr(self) -> None:
        fx = self._fixture()
        origin = self._with_bare_origin(fx)
        before_dev = _git(origin, "rev-parse", "refs/heads/dev")
        self.assertNotEqual(before_dev, fx["rel2"])
        res = self._run_sync_dev(fx, origin=origin)
        self.assertEqual(res["status"], 0, res["log"])
        self.assertEqual(res["origin_ref"]("refs/heads/dev"), fx["rel2"], "origin/dev fast-forwarded to main merge commit")
        self.assertEqual(res["gh_calls"], [], "no pull request created on clean fast-forward")
        self.assertRegex(res["summary"], r"Fast-forwarded dev")

        # Re-running after dev is already synced is a clean no-op
        rerun = self._run_sync_dev(fx, origin=origin)
        self.assertEqual(rerun["status"], 0, rerun["log"])
        self.assertEqual(rerun["gh_calls"], [])
        self.assertRegex(rerun["summary"], r"already contains 0\.2\.0")

    def test_sync_dev_is_retryable_after_release_succeeded_and_exits_cleanly_once_synced(self) -> None:
        fx = self._fixture()
        calls = fx["dir"] / "retry-calls"
        calls.write_text("", encoding="utf-8")
        release_commit = _git(fx["repo"], "rev-parse", "main")
        check = self._run_steps(fx, "check", {"GH_RELEASED": "0.1.0 0.2.0"}, calls, release_commit)
        self.assertFalse(check["failed"], check["log"])
        self.assertEqual(check["outputs"]["versions"], "", "release job is skipped when all versions are already published")
        self.assertEqual(check["outputs"]["newest"], "0.2.0", "check still exposes newest version for sync-dev")
        self.assertEqual(check["outputs"]["commit"], fx["rel2"], "check exposes main commit for sync-dev")

        origin = self._with_bare_origin(fx)
        res = self._run_sync_dev(
            fx,
            origin=origin,
            gh_state={"COMMIT": check["outputs"]["commit"], "VERSION": check["outputs"]["newest"]},
        )
        self.assertEqual(res["status"], 0, res["log"])
        self.assertEqual(res["origin_ref"]("refs/heads/dev"), fx["rel2"], "retryable sync-dev fast-forwards dev when release was skipped")
        self.assertRegex(res["summary"], r"Fast-forwarded dev")

        noop = self._run_sync_dev(
            fx,
            origin=origin,
            gh_state={"COMMIT": check["outputs"]["commit"], "VERSION": check["outputs"]["newest"]},
        )
        self.assertEqual(noop["status"], 0, noop["log"])
        self.assertRegex(noop["summary"], r"already contains 0\.2\.0")

    def test_sync_dev_falls_back_to_sync_pr_when_dev_diverged_and_reuses_verified_same_repo_pr(self) -> None:
        fx = self._fixture()
        diverged_dev = self._diverge_dev(fx)
        origin = self._with_bare_origin(fx)

        res = self._run_sync_dev(fx, origin=origin)
        self.assertEqual(res["status"], 0, res["log"])
        self.assertEqual(res["origin_ref"]("refs/heads/dev"), diverged_dev, "diverged dev is never force-pushed")
        sync_head = res["origin_ref"]("refs/heads/sync/0.2.0")
        self.assertEqual(_git(origin, "merge-base", "--is-ancestor", fx["rel2"], sync_head), "")
        self.assertEqual(_git(origin, "merge-base", "--is-ancestor", diverged_dev, sync_head), "")
        self.assertTrue(
            any("repos/minspec/uxor/pulls" in c and "head=minspec:sync/0.2.0" in c for c in res["gh_calls"]),
            "\n".join(res["gh_calls"]),
        )
        self.assertTrue(
            any(c.startswith("gh pr create ") and "--base dev" in c and "--head sync/0.2.0" in c for c in res["gh_calls"]),
            "\n".join(res["gh_calls"]),
        )
        self.assertRegex(res["summary"], r"Opened sync pull request for 0\.2\.0")

        # If the verified same-repo sync PR is already open at the exact pushed head, do not push again or open a duplicate PR
        rerun = self._run_sync_dev(fx, origin=origin, gh_state={"GH_PULLS_JSON": _pull_json(sha=sync_head)})
        self.assertEqual(rerun["status"], 0, rerun["log"])
        self.assertEqual(rerun["origin_ref"]("refs/heads/sync/0.2.0"), sync_head, "existing verified sync branch is not rewritten")
        self.assertFalse(any(c.startswith("gh pr create ") for c in rerun["gh_calls"]), "no duplicate sync PR")
        self.assertRegex(rerun["summary"], r"Sync pull request already open")

    def test_sync_dev_ignores_fork_pr_impersonation_and_creates_same_repo_sync_pr(self) -> None:
        fx = self._fixture()
        diverged_dev = self._diverge_dev(fx)
        origin = self._with_bare_origin(fx)

        # An attacker opened a fork PR from attacker/uxor:sync/0.2.0 -> dev
        fork_pr = _pull_json(
            url="https://github.com/minspec/uxor/pull/777",
            owner="attacker",
            repo="uxor",
            sha=diverged_dev,
        )
        res = self._run_sync_dev(fx, origin=origin, gh_state={"GH_PULLS_JSON": fork_pr})
        self.assertEqual(res["status"], 0, res["log"])
        sync_head = res["origin_ref"]("refs/heads/sync/0.2.0")
        self.assertEqual(_git(origin, "merge-base", "--is-ancestor", fx["rel2"], sync_head), "")
        self.assertEqual(_git(origin, "merge-base", "--is-ancestor", diverged_dev, sync_head), "")
        self.assertTrue(
            any(c.startswith("gh pr create ") and "--base dev" in c and "--head sync/0.2.0" in c for c in res["gh_calls"]),
            "creates same-repo sync PR despite attacker fork PR",
        )
        self.assertRegex(res["summary"], r"Opened sync pull request for 0\.2\.0")

    def test_sync_dev_updates_stale_same_repo_pr_head_and_fails_closed_on_head_mismatch(self) -> None:
        fx = self._fixture()
        diverged_dev = self._diverge_dev(fx)
        origin = self._with_bare_origin(fx)

        # Pre-seed origin/sync/0.2.0 at a stale commit that does NOT contain fx.rel2
        _git(fx["repo"], "push", "-q", "origin", f"{diverged_dev}:refs/heads/sync/0.2.0")
        self.assertEqual(_git(origin, "rev-parse", "refs/heads/sync/0.2.0"), diverged_dev)

        # 1. When GitHub updates the open same-repo PR head after our push, sync-dev updates the branch and verifies the exact SHA
        updated = self._run_sync_dev(fx, origin=origin, gh_state={"GH_OPEN_PR_TRACK_ORIGIN": "1"})
        self.assertEqual(updated["status"], 0, updated["log"])
        new_head = updated["origin_ref"]("refs/heads/sync/0.2.0")
        self.assertNotEqual(new_head, diverged_dev, "stale sync branch was updated")
        self.assertEqual(_git(origin, "merge-base", "--is-ancestor", fx["rel2"], new_head), "")
        self.assertEqual(_git(origin, "merge-base", "--is-ancestor", diverged_dev, new_head), "")
        self.assertFalse(any(c.startswith("gh pr create ") for c in updated["gh_calls"]), "no duplicate PR when updating existing same-repo PR")
        self.assertRegex(updated["summary"], r"Updated sync pull request for 0\.2\.0")

        # 2. If the open same-repo PR still reports a stale SHA that does not match the pushed merge commit, fail closed
        _git(fx["repo"], "push", "-qf", "origin", f"{diverged_dev}:refs/heads/sync/0.2.0")
        stale_pr = _pull_json(sha=diverged_dev)
        mismatch = self._run_sync_dev(fx, origin=origin, gh_state={"GH_PULLS_JSON": stale_pr})
        self.assertNotEqual(mismatch["status"], 0, "fails closed when existing PR head OID does not match pushed merge commit")
        self.assertRegex(mismatch["log"], r"did not update to pushed commit")

    def test_sync_dev_refuses_workflow_touching_fallback_merges_and_reports_least_privilege_guidance(self) -> None:
        fx = self._fixture()
        # Add a workflow-modifying release commit on main (0.3.0) while dev diverged
        _git(fx["repo"], "checkout", "-qb", "release/0.3.0", "main")
        (fx["repo"] / ".github/workflows").mkdir(parents=True, exist_ok=True)
        (fx["repo"] / ".github/workflows/ci.yml").write_text("name: CI\n", encoding="utf-8")
        (fx["repo"] / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [Unreleased]\n\n## [0.3.0]\n\n### Changed\n\n- workflow\n\n## [0.2.0]\n\n### Added\n\n- second\n",
            encoding="utf-8",
        )
        _git(fx["repo"], "add", "-A")
        _git(fx["repo"], "commit", "-qm", "chore(release): 0.3.0")
        _git(fx["repo"], "checkout", "-q", "main")
        _git(fx["repo"], "merge", "-q", "--no-ff", "release/0.3.0", "-m", "Merge pull request #3: release 0.3.0")
        rel3 = _git(fx["repo"], "rev-parse", "HEAD")
        self._diverge_dev(fx)
        origin = self._with_bare_origin(fx)

        blocked = self._run_sync_dev(fx, origin=origin, gh_state={"COMMIT": rel3, "VERSION": "0.3.0"})
        self.assertNotEqual(blocked["status"], 0, "exits non-zero when fallback merge touches .github/workflows/")
        self.assertFalse(blocked["has_origin_ref"]("refs/heads/sync/0.3.0"), "does not attempt to push workflow-modifying sync branch")
        self.assertFalse(any(c.startswith("gh pr create ") for c in blocked["gh_calls"]), "does not attempt to open PR")
        self.assertRegex(blocked["log"], re.compile(r"uxor-release-sync.*lacks workflows: write", re.IGNORECASE))
        self.assertRegex(blocked["summary"], re.compile(r"uxor-release-sync.*lacks workflows: write", re.IGNORECASE))
        self.assertRegex(blocked["summary"], re.compile(r"merge origin/main into dev locally", re.IGNORECASE))

        # Also verify clear least-privilege reporting when GitHub rejects a push due to missing workflows permission
        fx2 = self._fixture()
        self._diverge_dev(fx2)
        origin2 = self._with_bare_origin(fx2)
        rejected = self._run_sync_dev(
            fx2,
            origin=origin2,
            git_push_fail_msg=(
                "remote: ! [remote rejected] sync/0.2.0 -> sync/0.2.0 "
                "(refusing to allow a GitHub App to create or update workflow `.github/workflows/release.yml` without `workflows` permission)"
            ),
        )
        self.assertNotEqual(rejected["status"], 0, "exits non-zero when GitHub rejects push for workflows permission")
        self.assertRegex(rejected["log"], r"uxor-release-sync intentionally lacks workflows: write")
        self.assertRegex(rejected["summary"], r"uxor-release-sync intentionally lacks workflows: write")
        self.assertRegex(rejected["summary"], re.compile(r"merge origin/main into dev locally", re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
