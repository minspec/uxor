"""Process-integration tests for .github/workflows/metadata.yml and redacted CLI diagnostics.

Run: python3 -B -m unittest tools/tests/test_metadata_diagnostics.py
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.check_github_mentions import find_disallowed_mentions
from tools.tests.workflow_step import step_in

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECKER = REPO_ROOT / "tools" / "check_github_mentions.py"
METADATA = (REPO_ROOT / ".github" / "workflows" / "metadata.yml").read_text(encoding="utf-8")
AT = chr(0x40)


class MetadataDiagnosticsTest(unittest.TestCase):
    def test_metadata_workflow_does_not_setup_node(self) -> None:
        self.assertNotIn("setup-node", METADATA)

    def test_redacted_cli_diagnostics_preserve_rejection_locations_and_json(self) -> None:
        text = f"first line\nnotify {AT}Release and {AT}Example/release-team\n"
        for extra in ([], ["--json"]):
            run = subprocess.run(
                [sys.executable, "-B", str(CHECKER), "--redact", "--surface", f"surface {AT}unexpected", *extra],
                input=text,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run.returncode, 1, run.stderr)
            output = run.stdout + run.stderr
            self.assertEqual(find_disallowed_mentions(output), [])
            self.assertIn("[redacted mention]", output)
            if extra:
                findings = [json.loads(line) for line in run.stdout.strip().split("\n")]
                self.assertEqual(
                    [{"line": item["line"], "column": item["column"]} for item in findings],
                    [{"line": 2, "column": 8}, {"line": 2, "column": 21}],
                )
                self.assertTrue(all(item["token"] == "[redacted mention]" for item in findings))
            else:
                self.assertIn("<stdin>:2:8: disallowed GitHub mention", output)
                self.assertIn("<stdin>:2:21: disallowed GitHub mention", output)

        allowed = subprocess.run(
            [sys.executable, "-B", str(CHECKER), "--redact", "--allow", "release"],
            input=f"approved {AT}Release",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertEqual(allowed.stdout + allowed.stderr, "")

    def test_actual_metadata_steps_emit_redacted_diagnostics_preserving_verdict(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-metadata-redaction-") as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "tools").mkdir(parents=True)
            shutil.copy2(CHECKER, tmp_dir / "tools" / "check_github_mentions.py")
            (tmp_dir / ".github").mkdir(parents=True)
            (tmp_dir / ".github" / "mention-allowlist").write_text("", encoding="utf-8")
            (tmp_dir / ".github" / "ai-credits").write_text("", encoding="utf-8")
            (tmp_dir / "bin").mkdir()
            git_stub = tmp_dir / "bin" / "git"
            git_stub.write_text(
                '#!/bin/sh\ncase "$1" in\n  rev-list) printf "abc123\\n" ;;\n  log) printf "%s\\n" "$COMMIT_MESSAGE" ;;\n  *) exit 64 ;;\nesac\n',
                encoding="utf-8",
            )
            git_stub.chmod(0o755)

            for step_id in ("title", "commits"):
                step = step_in(METADATA, "mentions", step_id)
                self.assertIsNotNone(step, f"the actual {step_id} step exists")
                assert step is not None
                self.assertTrue(step["run"], f"the actual {step_id} step has a run script")
                env = {
                    **os.environ,
                    "PATH": f"{tmp_dir / 'bin'}:{os.environ.get('PATH', '')}",
                    "RUNNER_TEMP": str(tmp_dir),
                    "TITLE": f"notify {AT}Release",
                    "BODY": f"ask {AT}Example/release-team",
                    "COMMIT_MESSAGE": f"fix: reject {AT}Unexpected",
                    "BASE": "base",
                    "HEAD": "head",
                }
                run = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", str(step["run"])],
                    cwd=tmp_dir,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(run.returncode, 1, run.stderr)
                output = run.stdout + run.stderr
                self.assertIn("disallowed GitHub mention [redacted mention]", output)
                self.assertRegex(output, r"on (pull-request-title|commit abc123)")
                self.assertEqual(find_disallowed_mentions(output), [])

    def test_release_commit_exemptions_require_verified_merged_dependency_evidence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-metadata-dependencies-") as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "tools").mkdir()
            shutil.copy2(CHECKER, tmp_dir / "tools" / "check_github_mentions.py")
            (tmp_dir / ".github").mkdir()
            (tmp_dir / ".github" / "mention-allowlist").write_text("", encoding="utf-8")
            (tmp_dir / ".github" / "ai-credits").write_text("", encoding="utf-8")
            (tmp_dir / "bin").mkdir()

            def write_executable(name: str, source: str) -> None:
                path = tmp_dir / "bin" / name
                path.write_text(f"#!/bin/sh\n{source}\n", encoding="utf-8")
                path.chmod(0o755)

            write_executable(
                "git",
                """[ "$GIT_FAILURE" != "$1" ] || exit 2
case "$1" in
    rev-list) printf 'abc123\\n' ;;
    log) printf '%s\\n' "$COMMIT_MESSAGE" ;;
    *) exit 64 ;;
esac""",
            )
            write_executable(
                "gh",
                """printf '%s\\n' "$3" >> "$API_CALLS"
case "$3" in
    */commits/abc123/pulls?*)
        [ "$FAIL_API" != associations ] || exit 1
        payload="$API_PULLS" ;;
    */pulls/159/commits?*)
        [ "$FAIL_API" != members ] || exit 1
        payload="$API_COMMITS" ;;
    *) exit 64 ;;
esac
printf '%s' "$payload" | jq -r "$5" """,
            )

            bot = {"login": "dependabot[bot]", "id": 49699333, "type": "Bot"}
            commit_step = step_in(METADATA, "mentions", "commits")
            title_step = step_in(METADATA, "mentions", "title")
            assert commit_step is not None and commit_step["run"]
            assert title_step is not None and title_step["run"]
            self.assertIn("GH_TOKEN: ${{ github.token }}", METADATA)
            self.assertIn("REPO: ${{ github.repository }}", METADATA)
            self.assertIn("pull-requests: read", METADATA)

            def mut_merge(pr: dict, _member: dict, _extra: dict) -> None:
                pr["merge_commit_sha"] = "abc123"

            def mut_noop(_pr: dict, _member: dict, _extra: dict) -> None:
                return None

            def mut_human_pr(pr: dict, _member: dict, _extra: dict) -> None:
                pr["user"] = {**bot, "id": 12, "login": "owner", "type": "User"}

            def mut_unmerged(pr: dict, _member: dict, _extra: dict) -> None:
                pr["merged_at"] = None

            def mut_foreign(pr: dict, _member: dict, _extra: dict) -> None:
                pr["base"]["repo"]["full_name"] = "other/project"

            def mut_forged_bot_id(pr: dict, _member: dict, _extra: dict) -> None:
                pr["user"]["id"] = 12

            def mut_wrong_type(pr: dict, _member: dict, _extra: dict) -> None:
                pr["user"]["type"] = "User"

            def mut_human_member(_pr: dict, member: dict, _extra: dict) -> None:
                member["author"] = {"id": 12, "login": "owner", "type": "User"}

            def mut_forged_member_id(_pr: dict, member: dict, _extra: dict) -> None:
                member["author"]["id"] = 12

            def mut_unrelated_sha(_pr: dict, member: dict, _extra: dict) -> None:
                member["sha"] = "unrelated"

            def mut_no_pr(_pr: dict, _member: dict, extra: dict) -> None:
                extra["API_PULLS"] = "[]"

            def mut_fail_assoc(_pr: dict, _member: dict, extra: dict) -> None:
                extra["FAIL_API"] = "associations"

            def mut_fail_members(_pr: dict, _member: dict, extra: dict) -> None:
                extra["FAIL_API"] = "members"

            def mut_invalid_json(_pr: dict, _member: dict, extra: dict) -> None:
                extra["API_PULLS"] = "{"

            def mut_clean_human(_pr: dict, _member: dict, extra: dict) -> None:
                extra["COMMIT_MESSAGE"] = "fix: clean"
                extra["FAIL_API"] = "associations"

            def mut_git_rev_list(_pr: dict, _member: dict, extra: dict) -> None:
                extra["GIT_FAILURE"] = "rev-list"

            def mut_git_log(_pr: dict, _member: dict, extra: dict) -> None:
                extra["GIT_FAILURE"] = "log"

            cases = [
                ("merge commit of a merged bot PR", mut_merge, 0),
                ("bot member predating the final head", mut_noop, 0),
                ("human PR with a dependency-update subject", mut_human_pr, 1),
                ("unmerged bot PR", mut_unmerged, 1),
                ("foreign repository", mut_foreign, 1),
                ("forged bot login with another numeric identity", mut_forged_bot_id, 1),
                ("bot identity with a different account type", mut_wrong_type, 1),
                ("human commit added to the bot PR", mut_human_member, 1),
                ("forged member login", mut_forged_member_id, 1),
                ("commit not in the bot PR", mut_unrelated_sha, 1),
                ("no associated PR", mut_no_pr, 1),
                ("association API unavailable", mut_fail_assoc, 1),
                ("membership API unavailable", mut_fail_members, 1),
                ("invalid API response", mut_invalid_json, 1),
                ("clean human message needs no API", mut_clean_human, 0),
                ("Git range failure cannot pass", mut_git_rev_list, 1),
                ("Git message failure cannot pass", mut_git_log, 1),
            ]

            for name, mutate, expected in cases:
                with self.subTest(case=name):
                    pr = {
                        "number": 159,
                        "user": {**bot},
                        "merged_at": "2026-10-19T22:42:53Z",
                        "base": {"repo": {"full_name": "example/project"}},
                        "merge_commit_sha": "merge-sha",
                        "head": {"sha": "later-head"},
                    }
                    member = {"sha": "abc123", "author": {**bot}}
                    extra: dict[str, str] = {}
                    mutate(pr, member, extra)

                    calls = tmp_dir / "calls"
                    calls.write_text("", encoding="utf-8")
                    env = {
                        **os.environ,
                        "PATH": f"{tmp_dir / 'bin'}:{os.environ.get('PATH', '')}",
                        "RUNNER_TEMP": str(tmp_dir),
                        "REPO": "example/project",
                        "BASE": "base",
                        "HEAD": "head",
                        "API_CALLS": str(calls),
                        "COMMIT_MESSAGE": f"chore: bump {AT}scope/package",
                        "API_PULLS": json.dumps([pr]),
                        "API_COMMITS": json.dumps([member]),
                        **extra,
                    }
                    run = subprocess.run(
                        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", str(commit_step["run"])],
                        cwd=tmp_dir,
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
                    self.assertEqual(find_disallowed_mentions(run.stdout + run.stderr), [])
                    if name == "clean human message needs no API":
                        self.assertEqual(calls.read_text(encoding="utf-8"), "")
                    if expected == 0 and "COMMIT_MESSAGE" not in extra:
                        self.assertIn("the existing bot exemption applies", run.stdout)
                        title = subprocess.run(
                            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", str(title_step["run"])],
                            cwd=tmp_dir,
                            env={**env, "TITLE": f"notify {AT}Unexpected", "BODY": "release"},
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(title.returncode, 1, title.stdout + title.stderr)
                        self.assertEqual(find_disallowed_mentions(title.stdout + title.stderr), [])

    def test_metadata_steps_isolate_python_from_shadow_modules(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-metadata-shadow-") as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "tools").mkdir()
            shutil.copy2(CHECKER, tmp_dir / "tools" / "check_github_mentions.py")
            # A PR-controlled tools/json.py must never shadow stdlib json and short-circuit mention checks.
            (tmp_dir / "tools" / "json.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
            (tmp_dir / ".github").mkdir()
            (tmp_dir / ".github" / "mention-allowlist").write_text("", encoding="utf-8")
            (tmp_dir / ".github" / "ai-credits").write_text("", encoding="utf-8")
            (tmp_dir / "bin").mkdir()
            git_stub = tmp_dir / "bin" / "git"
            git_stub.write_text(
                '#!/bin/sh\ncase "$1" in\n  rev-list) printf "abc123\\n" ;;\n  log) printf "%s\\n" "$COMMIT_MESSAGE" ;;\n  *) exit 64 ;;\nesac\n',
                encoding="utf-8",
            )
            git_stub.chmod(0o755)

            for step_id in ("title", "commits"):
                step = step_in(METADATA, "mentions", step_id)
                self.assertIsNotNone(step, f"the actual {step_id} step exists")
                assert step is not None and step["run"]
                self.assertIn("python3 -I -S -B tools/check_github_mentions.py", str(step["run"]))
                env = {
                    **os.environ,
                    "PATH": f"{tmp_dir / 'bin'}:{os.environ.get('PATH', '')}",
                    "RUNNER_TEMP": str(tmp_dir),
                    "TITLE": f"notify {AT}Release",
                    "BODY": "ok",
                    "COMMIT_MESSAGE": f"fix: reject {AT}Unexpected",
                    "BASE": "base",
                    "HEAD": "head",
                }
                run = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", str(step["run"])],
                    cwd=tmp_dir,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
                self.assertIn("disallowed GitHub mention [redacted mention]", run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
