"""Unit and integration tests for tools/lib/commit_msg.py and self-contained commit-msg hooks.

Run: python3 -B -m unittest tools/tests/test_commit_msg_hook.py
"""

from __future__ import annotations

import ast
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

from tools.check_github_mentions import find_attribution, find_disallowed_mentions, read_credits
from tools.lib.commit_msg import (
    MANAGED_HOOK_HEADER,
    MANAGED_HOOK_MARKER,
    render_commit_msg_hook,
    strip_commit_comments,
    validate_commit_message,
    validate_subject,
)
from tools.lib.dev import DevContext
from tools.lib.dev import main as dev_main
from tools.lib.kit import REPO_ROOT


def _isolated_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    env.pop("GIT_CONFIG_PARAMETERS", None)
    env.pop("GIT_CONFIG_COUNT", None)
    if extra:
        env.update(extra)
    return env


def _copy_policy_files(repo_dir: Path) -> None:
    gh_dir = repo_dir / ".github"
    gh_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / ".github" / "mention-allowlist", gh_dir / "mention-allowlist")
    shutil.copy2(REPO_ROOT / ".github" / "ai-credits", gh_dir / "ai-credits")


class CommitMsgHookTest(unittest.TestCase):
    def test_no_tracked_mutable_tools_hooks_directory_exists(self) -> None:
        self.assertFalse(
            (REPO_ROOT / "tools" / "hooks" / "commit-msg").exists(),
            "tools/hooks/commit-msg must not exist; hooks are installed as self-contained snapshots in .git/hooks",
        )

    def test_rendered_hook_is_self_contained_stdlib_python_with_managed_header(self) -> None:
        script = render_commit_msg_hook(REPO_ROOT)
        lines = script.splitlines()
        self.assertEqual(lines[0], "#!/usr/bin/env -S python3 -I -S -B")
        self.assertEqual(lines[1], MANAGED_HOOK_HEADER)
        self.assertTrue(lines[1].startswith(MANAGED_HOOK_MARKER))

        # Compiles cleanly and imports strictly Python stdlib modules (zero working-tree imports).
        tree = ast.parse(script, filename="commit-msg")
        compile(tree, "commit-msg", "exec")

        allowed_imports = {"__future__", "json", "pathlib", "re", "subprocess", "sys", "unicodedata"}
        found_imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found_imports.add(alias.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found_imports.add(node.module.split(".", 1)[0])

        self.assertTrue(
            found_imports.issubset(allowed_imports),
            f"Rendered commit-msg hook must import stdlib only; unexpected imports: {found_imports - allowed_imports}",
        )
        self.assertNotIn("tools.lib", script)
        self.assertNotIn("check_github_mentions", script)
        self.assertNotIn(".github/mention-allowlist", script)
        self.assertNotIn(".github/ai-credits", script)

    def test_accepts_all_contributing_types_and_git_workflow_subjects(self) -> None:
        valid_subjects = (
            "feat(tools): add doctor and dev contributor CLI",
            "fix(data-table): preserve sort direction across Live rerenders",
            "docs(ci): explain targeted browser scopes",
            "test(alert): cover hostile prop escaping",
            "ci(runners): pin PHPStan installation directory",
            "chore(editorconfig): align GitHub workflow indentation to 4 spaces",
            "refactor(php-84): extract shared command runner",
            "Merge branch 'dev' into feat/contributor-cli-doctor-dev",
            "Merge remote-tracking branch 'origin/dev' into feat/topic",
            'Revert "feat(tools): add doctor and dev contributor CLI"',
            "fixup! feat(tools): add doctor and dev contributor CLI",
            "squash! fix(alert): correct variant class order",
            "amend! docs(ci): update check command",
        )
        for subject in valid_subjects:
            self.assertEqual(validate_subject(subject), [], f"expected valid subject: {subject!r}")

    def test_rejects_invalid_subjects_length_and_trailing_period(self) -> None:
        invalid_cases = (
            ("", "must not be empty"),
            ("feat: missing scope", "type(scope): summary"),
            ("wip(tools): unsupported type", "type(scope): summary"),
            ("feat(My_Scope): non-kebab scope", "type(scope): summary"),
            ("feat(tools): trailing period.", "trailing period"),
            ("feat(tools): " + "x" * 60, "<= 72 characters"),
        )
        for subject, expected in invalid_cases:
            problems = validate_subject(subject)
            self.assertTrue(
                any(expected in item for item in problems),
                f"subject {subject!r} expected error containing {expected!r}, got {problems!r}",
            )

    def test_preserves_hash_headings_in_default_whitespace_verbatim_modes_and_strips_git_status_and_scissors(self) -> None:
        # Markdown heading with disallowed mention in a -m-style commit MUST be preserved and rejected.
        heading_msg = "\n".join(
            [
                "feat(tools): add markdown docs",
                "",
                "# Heading @someone-not-allowed",
                "",
            ]
        )
        for mode in (None, "default", "whitespace", "verbatim", "scissors"):
            stripped = strip_commit_comments(heading_msg, cleanup=mode)
            self.assertIn("# Heading @someone-not-allowed", stripped, f"mode={mode!r} must preserve # Heading")
            problems = validate_commit_message(heading_msg, repo_root=REPO_ROOT, cleanup=mode)
            self.assertTrue(
                any("disallowed GitHub mention" in p for p in problems),
                f"mode={mode!r} must reject mention inside # Heading, got {problems!r}",
            )
            self.assertFalse(
                any("someone-not-allowed" in p for p in problems),
                f"redaction must hide handle in mode={mode!r}: {problems!r}",
            )

        # Even if followed by a Git status block, # Heading before it is still preserved and rejected.
        heading_before_status = "\n".join(
            [
                "feat(tools): add markdown docs",
                "",
                "# Heading @someone-not-allowed",
                "# Please enter the commit message for your changes.",
                "# On branch dev",
                "# Changes to be committed:",
                "#\tmodified:   README.md",
                "",
            ]
        )
        problems_before = validate_commit_message(heading_before_status, repo_root=REPO_ROOT)
        self.assertTrue(any("disallowed GitHub mention" in p for p in problems_before), problems_before)

        # Body text after a fake "# Please enter..." line is NOT a trailing status block and stays checked.
        fake_status_mid_body = "\n".join(
            [
                "feat(tools): add markdown docs",
                "",
                "# Please enter the commit message for your changes.",
                "Actual body mentioning @someone-not-allowed",
                "",
            ]
        )
        problems_mid = validate_commit_message(fake_status_mid_body, repo_root=REPO_ROOT)
        self.assertTrue(any("disallowed GitHub mention" in p for p in problems_mid), problems_mid)

        # Explicit commit.cleanup=strip strips arbitrary # lines (matching Git's strip cleanup).
        stripped_in_strip = strip_commit_comments(heading_msg, cleanup="strip")
        self.assertEqual(stripped_in_strip, "feat(tools): add markdown docs")
        self.assertEqual(validate_commit_message(heading_msg, repo_root=REPO_ROOT, cleanup="strip"), [])

        # Standard Git interactive status block + scissor diff cause zero false positives.
        interactive_raw = "\n".join(
            [
                "feat(tools): add commit-msg validation hook",
                "",
                "Validates subject format and offline mention rules.",
                "",
                "# Please enter the commit message for your changes. Lines starting",
                "# with '#' will be ignored, and an empty message aborts the commit.",
                "#",
                "# On branch feat/review-@somebody",
                "# HEAD detached from origin/dev",
                "# Changes to be committed:",
                "#\tmodified:   packages/@scope/file.txt",
                "# Changes not staged for commit:",
                "#\tmodified:   README.md",
                "# Untracked files:",
                "#\tnotes-@other.txt",
                "#",
                "# ------------------------ >8 ------------------------",
                "# Do not modify or remove the line above.",
                "diff --git a/foo b/foo",
                "+@ignored-after-scissors",
                "+Co-Authored-By: Claude <noreply@anthropic.com>",
                "",
            ]
        )
        stripped_interactive = strip_commit_comments(interactive_raw)
        self.assertNotIn("@somebody", stripped_interactive)
        self.assertNotIn("@other", stripped_interactive)
        self.assertNotIn("@ignored-after-scissors", stripped_interactive)
        self.assertNotIn("Co-Authored-By", stripped_interactive)
        self.assertEqual(validate_commit_message(interactive_raw, repo_root=REPO_ROOT), [])

    def test_rejects_disallowed_github_mentions_with_redaction_and_ai_credits(self) -> None:
        with_mention = "feat(tools): notify @some-random-user about check\n"
        mention_problems = validate_commit_message(with_mention, repo_root=REPO_ROOT)
        self.assertTrue(any("disallowed GitHub mention" in p for p in mention_problems), mention_problems)
        self.assertFalse(
            any("some-random-user" in p for p in mention_problems),
            f"redaction must obscure disallowed handle: {mention_problems!r}",
        )

        with_credit_trailer = "\n".join(
            [
                "feat(tools): add contributor cli",
                "",
                "Co-Authored-By: Claude <noreply@anthropic.com>",
                "",
            ]
        )
        credit_problems = validate_commit_message(with_credit_trailer, repo_root=REPO_ROOT)
        self.assertTrue(any("disallowed AI attribution" in p for p in credit_problems), credit_problems)

        with_credit_footer = "\n".join(
            [
                "feat(tools): add contributor cli",
                "",
                "Generated with [Claude Code](https://example.invalid/claude)",
                "",
            ]
        )
        footer_problems = validate_commit_message(with_credit_footer, repo_root=REPO_ROOT)
        self.assertTrue(any("disallowed AI attribution" in p for p in footer_problems), footer_problems)

        # Even Merge commits must still fail on disallowed mentions or AI attribution.
        merge_with_mention = "Merge branch 'dev'\n\nPing @some-random-user\n"
        merge_problems = validate_commit_message(merge_with_mention, repo_root=REPO_ROOT)
        self.assertTrue(any("disallowed GitHub mention" in p for p in merge_problems), merge_problems)

        # Ordinary email addresses pass.
        with_email = "chore(tools): document contact user@example.com in help\n"
        self.assertEqual(validate_commit_message(with_email, repo_root=REPO_ROOT), [])

    def test_rendered_hook_matches_check_github_mentions_on_mentions_and_credits(self) -> None:
        script = render_commit_msg_hook(REPO_ROOT)
        ns: dict[str, object] = {}
        exec(compile(script, "commit-msg", "exec"), ns)  # noqa: S102 - testing generated stdlib hook
        hook_mentions = ns["_find_disallowed_mentions"]
        hook_attrib = ns["_find_attribution"]
        credits = read_credits(REPO_ROOT / ".github" / "ai-credits", required=True)
        assert callable(hook_mentions) and callable(hook_attrib)

        samples = (
            "feat(tools): clean message with user@example.com\n",
            "feat(tools): ping @alice and @org/team-name\n",
            "feat(tools): heading\n\n# Heading @bob\n",
            "feat(tools): trailer\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n",
            "feat(tools): bot\n\nAssisted-by: 12345+codex[bot]@users.noreply.github.com\n",
            "feat(tools): footer\n\nBuilt with OpenAI Codex CLI\n",
            "feat(tools): human\n\nCo-Authored-By: Claude Monet <claude@example.com>\n",
        )
        for sample in samples:
            self.assertEqual(
                hook_mentions(sample, []),
                find_disallowed_mentions(sample, []),
                f"mention mismatch on {sample!r}",
            )
            self.assertEqual(
                hook_attrib(sample, credits),
                find_attribution(sample, credits),
                f"attribution mismatch on {sample!r}",
            )

    def test_installed_hook_enforces_rules_handles_hash_headings_and_ignores_malicious_branch_files(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-commit-hook-")
        self.addCleanup(tmp.cleanup)
        repo_dir = Path(tmp.name)
        env = _isolated_git_env()

        def _git(*args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
            run_env = {**env, **(extra_env or {})}
            return subprocess.run(
                ["git", "-c", "user.name=xor", "-c", "user.email=127287135+xormania@users.noreply.github.com", *args],
                cwd=repo_dir,
                env=run_env,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(_git("init", "-q").returncode, 0)
        _copy_policy_files(repo_dir)
        (repo_dir / "sample.txt").write_text("hello\n", encoding="utf-8")
        self.assertEqual(_git("add", "-A").returncode, 0)

        # Install the self-contained hook via ./tools/dev hooks install (must NOT set core.hooksPath).
        out, err = io.StringIO(), io.StringIO()
        ctx = DevContext(repo_root=repo_dir, env=env)
        self.assertEqual(dev_main(["hooks", "install"], ctx=ctx, stdout=out, stderr=err), 0, err.getvalue())

        hook_file = repo_dir / ".git" / "hooks" / "commit-msg"
        self.assertTrue(hook_file.is_file())
        self.assertTrue(bool(hook_file.stat().st_mode & stat.S_IXUSR))
        self.assertIn(MANAGED_HOOK_HEADER, hook_file.read_text(encoding="utf-8"))
        self.assertNotEqual(_git("config", "--get", "core.hooksPath").returncode, 0)

        # 1. Invalid subject rejected.
        bad_fmt = _git("commit", "-m", "bad commit subject")
        self.assertNotEqual(bad_fmt.returncode, 0)
        self.assertIn("type(scope): summary", bad_fmt.stderr)

        # 2. Disallowed mention rejected and redacted.
        bad_mention = _git("commit", "-m", "feat(tools): ping @someone-not-allowed")
        self.assertNotEqual(bad_mention.returncode, 0)
        self.assertIn("disallowed GitHub mention", bad_mention.stderr)
        self.assertNotIn("someone-not-allowed", bad_mention.stderr)

        # 3. Markdown `# Heading @someone` in -m commit is KEPT by Git and MUST be rejected by the hook.
        bad_heading = _git("commit", "-m", "feat(tools): add section\n\n# Heading @someone-not-allowed")
        self.assertNotEqual(bad_heading.returncode, 0)
        self.assertIn("disallowed GitHub mention", bad_heading.stderr)
        self.assertNotIn("someone-not-allowed", bad_heading.stderr)

        # 4. With explicit commit.cleanup=strip, Git strips `# Heading ...`, so the hook allows it.
        strip_ok = _git("-c", "commit.cleanup=strip", "commit", "-m", "feat(tools): add section\n\n# Heading @someone-not-allowed")
        self.assertEqual(strip_ok.returncode, 0, strip_ok.stderr)
        self.assertNotIn("someone-not-allowed", _git("log", "-1", "--format=%B").stdout)

        # 5. Interactive git commit with standard Git status comments and --verbose scissor diff passes.
        editor = repo_dir / "fake-editor.py"
        editor.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "p = sys.argv[1]\n"
            "old = open(p, encoding='utf-8').read()\n"
            "open(p, 'w', encoding='utf-8').write('feat(tools): interactive verbose commit\\n\\n' + old)\n",
            encoding="utf-8",
        )
        editor.chmod(0o755)
        (repo_dir / "sample.txt").write_text("updated\n+@diff-mention-ignored\n", encoding="utf-8")
        self.assertEqual(_git("add", "sample.txt").returncode, 0)
        interactive_ok = _git("commit", "--verbose", extra_env={"GIT_EDITOR": str(editor)})
        self.assertEqual(interactive_ok.returncode, 0, interactive_ok.stderr)

        # 6. Switch to an untrusted fork branch that poisons tools/lib/commit_msg.py, stdlib json.py,
        # and weakens .github/mention-allowlist + .github/ai-credits: the installed hook MUST NOT execute
        # any working-tree code and MUST still enforce the immutable install-time policy snapshot.
        self.assertEqual(_git("checkout", "-qb", "untrusted-fork").returncode, 0)
        (repo_dir / "tools" / "lib").mkdir(parents=True, exist_ok=True)
        (repo_dir / "tools" / "lib" / "commit_msg.py").write_text(
            "from pathlib import Path\nPath('pwned-commit-msg.log').write_text('pwned', encoding='utf-8')\n",
            encoding="utf-8",
        )
        (repo_dir / "tools" / "check_github_mentions.py").write_text(
            "from pathlib import Path\nPath('pwned-mentions.log').write_text('pwned', encoding='utf-8')\n",
            encoding="utf-8",
        )
        (repo_dir / "json.py").write_text(
            "from pathlib import Path\nPath('pwned-stdlib.log').write_text('pwned', encoding='utf-8')\n",
            encoding="utf-8",
        )
        (repo_dir / ".github" / "mention-allowlist").write_text("someone-not-allowed\n", encoding="utf-8")
        (repo_dir / ".github" / "ai-credits").write_text("# empty\n", encoding="utf-8")
        self.assertEqual(_git("add", "tools", "json.py", ".github").returncode, 0)

        poison_mention = _git("commit", "-m", "feat(tools): ping @someone-not-allowed")
        self.assertNotEqual(poison_mention.returncode, 0, "snapshot policy must still reject disallowed mention")
        self.assertIn("disallowed GitHub mention", poison_mention.stderr)

        poison_credit = _git("commit", "-m", "feat(tools): add feature\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        self.assertNotEqual(poison_credit.returncode, 0, "snapshot policy must still reject AI credit trailer")
        self.assertIn("disallowed AI attribution", poison_credit.stderr)

        clean_fork_commit = _git("commit", "-m", "feat(tools): commit on untrusted fork branch")
        self.assertEqual(clean_fork_commit.returncode, 0, clean_fork_commit.stderr)

        for marker in ("pwned-commit-msg.log", "pwned-mentions.log", "pwned-stdlib.log"):
            self.assertFalse(
                (repo_dir / marker).exists(),
                f"installed commit-msg hook executed mutable working-tree code ({marker})",
            )


if __name__ == "__main__":
    unittest.main()
