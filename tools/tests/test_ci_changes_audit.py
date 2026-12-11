"""Regression guard for tools/ci-changes.sh: non-runtime repository metadata, docs, and offline
tools must not silently fall through to the kit catch-all and launch the 8-shard Chromium browser
job (``test-host=true``).

Run: python3 -B -m unittest tools/tests/test_ci_changes_audit.py
"""

import re
import subprocess
import unittest
from typing import Any

from tools.lib.kit import REPO_ROOT, dumps_strict_json, read_utf8

ALLOWED_TEST_HOST_NON_RECIPE_PATHS: frozenset[str] = frozenset(
    {
        ".github/workflows/ci.yml",
        "kit.css",
        "kit.js",
        "manifest.json",
        "package.json",
        "package-lock.json",
        "playwright.config.ts",
        "tests/shard-timings.json",
        "tools/ci-changes.sh",
        "tools/ci/background.py",
        "tools/ci/browser-checkout.patterns",
        "tools/ci/firefox-override.json",
        "tools/ci/firefox-override.sh",
        "tools/ci/plan_lanes.py",
        "tools/ci/playwright_summary.py",
        "tools/ci/run_provenance.py",
        "tools/ci/shard_plan.py",
        "tools/ci/wait_for_job.py",
        "tools/test-host-php",
        "tools/playwright-image.json",
        "tools/playwright-image.mjs",
        "tools/prepare-tests.mjs",
        "tools/sync-test-host",
        "tools/tests/ci-changes.sh",
        "tools/tests/prod-image.sh",
        "tools/tests/sync-test-host.sh",
    }
)

ALLOWED_TEST_HOST_PREFIXES: tuple[str, ...] = (
    "test-host/",
    "tests/e2e/",
    "tools/kit/",
    "tools/tests/fixtures/sync-test-host/",
)

RECIPE_CODE_RE = re.compile(
    r"^[a-z0-9-]+/(?:templates|assets|src|config|tests)/|^[a-z0-9-]+/(?:manifest\.json|README\.md)\Z"
)
TEST_HOST_TRUE_RE = re.compile(r"^test-host=true$", re.MULTILINE)


class CiChangesAuditTest(unittest.TestCase):
    def test_tracked_non_runtime_files_skip_test_host_browser_shards_unless_allowlisted(self) -> None:
        ls_files = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        tracked = [path for path in ls_files.split("\0") if path]

        candidates = [
            path
            for path in tracked
            if path not in ALLOWED_TEST_HOST_NON_RECIPE_PATHS
            and not any(path.startswith(prefix) for prefix in ALLOWED_TEST_HOST_PREFIXES)
            and RECIPE_CODE_RE.match(path) is None
        ]

        batch_out = subprocess.run(
            ["bash", "tools/ci-changes.sh"],
            cwd=REPO_ROOT,
            input="\n".join(candidates) + "\n",
            capture_output=True,
            text=True,
            check=True,
        ).stdout

        unexpected: list[str] = []
        if TEST_HOST_TRUE_RE.search(batch_out) is not None:
            for path in candidates:
                out = subprocess.run(
                    ["bash", "tools/ci-changes.sh"],
                    cwd=REPO_ROOT,
                    input=f"{path}\n",
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                if TEST_HOST_TRUE_RE.search(out) is not None:
                    unexpected.append(path)

        self.assertEqual(
            unexpected,
            [],
            "Unexpected non-runtime paths select test-host=true (8 Chromium browser shards) in tools/ci-changes.sh; "
            "classify them explicitly in tools/ci-changes.sh (or allowlist in tools/tests/test_ci_changes_audit.py "
            f"if they truly affect browser tests): {', '.join(unexpected)}",
        )

    def test_ci_yml_comparison_base_resolution_walks_verified_green_runs_with_fail_closed_checks(self) -> None:
        ci = read_utf8(REPO_ROOT / ".github/workflows/ci.yml")
        self.assertRegex(ci, r'-f event=push -f "branch=\$target" -f status=success -f per_page=20')
        self.assertRegex(ci, r'git merge-base --is-ancestor "\$sha" "\$common"')
        self.assertRegex(ci, r'git merge-base --is-ancestor "\$base" "\$sha"')
        self.assertRegex(ci, r'select\(\.name == "CI result"\)')

        filter_match = re.search(
            r"""target=\$\(jq -rs --arg repo "\$REPO" --arg head "\$\{REF#refs/heads/\}" '\n([\s\S]*?)' <<< "\$pulls"\)""",
            ci,
        )
        self.assertIsNotNone(filter_match, "extracts the jq target-branch filter from ci.yml")
        assert filter_match is not None
        jq_filter = filter_match.group(1)
        repo = "xormania/uxor"

        def _pr(head: str, base: str, association: str = "OWNER", head_repo: str = repo) -> dict[str, Any]:
            return {
                "head": {"ref": head, "repo": {"full_name": head_repo}},
                "base": {"ref": base, "repo": {"full_name": repo}},
                "author_association": association,
            }

        def _resolve(head: str, prs: list[dict[str, Any]]) -> str:
            return subprocess.run(
                ["jq", "-rs", "--arg", "repo", repo, "--arg", "head", head, jq_filter],
                input=dumps_strict_json(prs),
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()

        active_work = [
            _pr("work/ux-css", "dev", "OWNER"),
            _pr("work/ux-css--tokens", "work/ux-css", "OWNER"),
            _pr("feat/normal", "dev", "CONTRIBUTOR"),
        ]
        self.assertEqual(
            _resolve("work/ux-css--tokens", active_work),
            "work/ux-css",
            "slice PR diffs against its work/* parent",
        )
        self.assertEqual(
            _resolve("work/ux-css--blocks", active_work),
            "work/ux-css",
            "unopened slice branch resolves its active work/* parent",
        )
        self.assertEqual(
            _resolve("work/ux-css", active_work),
            "dev",
            "work/* integration branch diffs against dev",
        )
        self.assertEqual(
            _resolve("feat/normal", active_work),
            "dev",
            "ordinary feature branch diffs against dev",
        )

        untrusted_work = [
            _pr("work/untrusted", "dev", "NONE"),
            _pr("work/untrusted--slice", "work/untrusted", "NONE"),
        ]
        self.assertEqual(
            _resolve("work/untrusted--slice", untrusted_work),
            "",
            "non-maintainer work/* branch is not trusted as a comparison base",
        )

        hotfix = [
            _pr("release/0.4.1", "main", "OWNER"),
            _pr("fix/urgent", "release/0.4.1", "OWNER"),
        ]
        self.assertEqual(
            _resolve("fix/urgent", hotfix),
            "release/0.4.1",
            "hotfix PR diffs against its active release/X.Y.Z branch",
        )


if __name__ == "__main__":
    unittest.main()
