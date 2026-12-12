"""The cases of tools/ci/image_refresh.py: Playwright image digest pin discovery, validation and PR proposal.

Run: python3 -m unittest tools/tests/test_image_refresh.py
"""

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.ci.image_refresh import apply, discover, refresher  # noqa: E402

SCRIPT = REPO_ROOT / "tools/ci/image_refresh.py"


def _digest(char: str) -> str:
    return "sha256:" + char * 64


def _browser(version: str) -> str:
    return f"mcr.microsoft.com/playwright:v{version}-noble"


KNOWN_PLATFORMS = {"linux/amd64", "linux/arm64"}


def _simulated_inspection(reference: str) -> dict:
    return {
        "digest": _digest("a") if reference.endswith("@" + _digest("a")) else _digest("b"),
        "platforms": set(KNOWN_PLATFORMS),
    }


class ImageRefreshTest(unittest.TestCase):
    def scratch(self) -> tuple[Path, callable, callable]:
        directory = Path(os.path.realpath(tempfile.mkdtemp(prefix="uxor-image-refresh-")))
        self.addCleanup(shutil.rmtree, directory, True)

        def git(*args: str) -> str:
            proc = subprocess.run(
                ["git", *args],
                cwd=directory,
                capture_output=True,
                text=True,
                check=True,
            )
            return proc.stdout.strip()

        def put(rel_path: str, value: str | dict, mode: int = 0o644) -> None:
            file_path = directory / rel_path
            file_path.parent.mkdir(parents=True, exist_ok=True)
            content = value if isinstance(value, str) else json.dumps(value) + "\n"
            file_path.write_text(content, encoding="utf-8")
            os.chmod(file_path, mode)

        git("init", "--quiet")
        put("package-lock.json", {"packages": {"node_modules/@playwright/test": {"version": "1.58.2"}}})
        put(
            "config/ci/playwright-image.json",
            json.dumps({"image": _browser("1.58.2") + "@" + _digest("a")}, indent=4) + "\n",
        )
        git("add", "-A")
        git(
            "-c",
            "user.name=xor",
            "-c",
            "user.email=127287135+xormania@users.noreply.github.com",
            "commit",
            "--quiet",
            "-m",
            "fixture",
        )
        return directory, git, put

    def fake_github(self, fixture: tuple, *, old: str = "", foreign: bool = False) -> dict:
        directory, git, put = fixture
        base = git("rev-parse", "HEAD")
        tree = "c" * 40
        commit = "d" * 40
        mock_gh = f"""#!{sys.executable}
import json, os, sys
argv = sys.argv[1:]
payload = json.loads(sys.stdin.read()) if '--input' in argv else None
with open(os.environ['MOCK_GH_CALLS'], 'a', encoding='utf-8') as fh:
    fh.write(json.dumps({{'argv': argv, 'input': payload}}) + '\\n')
old = os.environ['MOCK_GH_OLD']
member = 'uxor-image-refresh[bot]'
base = os.environ['MOCK_GH_BASE']
path = next(item for item in argv if item.startswith('repos/'))
if path.endswith('/git/ref/heads/dev'):
    output = {{'object': {{'sha': base}}}}
elif path.endswith('/git/matching-refs/heads/maintenance/image-pins'):
    output = [{{'ref': 'refs/heads/maintenance/image-pins', 'object': {{'sha': old}}}}] if old else []
elif '/commits/' in path and '/git/' not in path:
    output = {{'author': {{'login': 'unrelated' if os.environ['MOCK_GH_FOREIGN'] else member}}}}
elif path.endswith('/pulls') and payload is None:
    output = [{{'state': 'open', 'user': {{'login': member}}, 'base': {{'ref': 'dev'}}, 'head': {{'sha': old}}, 'html_url': 'https://github.com/example/repo/pull/10'}}] if old else []
elif path.endswith('/git/trees'):
    output = {{'sha': '{tree}'}}
elif '/git/commits/' in path:
    output = {{'tree': {{'sha': 'e' * 40}}}}
elif path.endswith('/git/commits'):
    output = {{'sha': '{commit}'}}
elif '/git/refs' in path:
    output = {{'object': {{'sha': '{commit}'}}}}
elif path.endswith('/pulls') and payload is not None:
    output = {{'html_url': 'https://github.com/example/repo/pull/10'}}
else:
    raise RuntimeError('Unexpected mock call: ' + ' '.join(argv))
print(json.dumps(output))
"""
        put("bin/gh", mock_gh, 0o755)
        put("plan.json", discover(str(directory), inspect=_simulated_inspection))
        call_log = directory / "calls.jsonl"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "propose", "--root", str(directory), "--plan", str(directory / "plan.json")],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "PATH": f"{directory / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
                "GITHUB_REPOSITORY": "example/repo",
                "IMAGE_REFRESH_APP_SLUG": "uxor-image-refresh",
                "MOCK_GH_CALLS": str(call_log),
                "MOCK_GH_BASE": base,
                "MOCK_GH_OLD": old,
                "MOCK_GH_FOREIGN": "1" if foreign else "",
            },
            check=False,
        )
        writes = [
            entry
            for line in call_log.read_text(encoding="utf-8").strip().split("\n")
            if line and (entry := json.loads(line))["input"] is not None
        ]
        return {"result": result, "writes": writes, "base": base, "tree": tree, "commit": commit}

    def test_refuses_lost_prior_platforms_invalid_digests_and_option_like_image_names(self) -> None:
        refresh = refresher(
            lambda reference: (
                {"digest": _digest("a"), "platforms": set(KNOWN_PLATFORMS)}
                if "@" in reference
                else {"digest": _digest("b"), "platforms": {"linux/amd64"}}
            )
        )
        with self.assertRaisesRegex(ValueError, r"loses an existing or required platform"):
            refresh("php:8.5-cli-bookworm", _digest("a"))
        with self.assertRaisesRegex(ValueError, r"Unsupported"):
            refresh("--metadata", _digest("a"))
        with self.assertRaisesRegex(ValueError, r"Unsupported"):
            refresh("php:8.5-cli-bookworm", "invalid")

    def test_candidate_refreshes_root_playwright_digest_pin_and_keeps_package_lock_untouched(self) -> None:
        directory, git, _ = self.scratch()
        plan = discover(str(directory), inspect=_simulated_inspection)
        self.assertEqual(git("status", "--porcelain"), "")
        self.assertEqual([item["path"] for item in plan["files"]], ["config/ci/playwright-image.json"])
        self.assertRegex(plan["files"][0]["after"], r":v1\.58\.2-noble@sha256:b{64}")
        self.assertEqual(apply(str(directory), plan), ["config/ci/playwright-image.json"])
        self.assertNotRegex(git("status", "--porcelain"), r"(?m)^ M package-lock\.json")

    def test_rejects_stale_out_of_scope_and_mismatched_version_edits_before_writing_any_file(self) -> None:
        directory, git, put = self.scratch()
        plan = discover(str(directory), inspect=_simulated_inspection)
        altered = copy.deepcopy(plan)
        altered["files"][0]["after"] = (
            json.dumps({"image": _browser("1.59.0") + "@" + _digest("b")}, indent=4) + "\n"
        )
        with self.assertRaisesRegex(ValueError, r"does not match its locked browser client"):
            apply(str(directory), altered)
        with self.assertRaisesRegex(ValueError, r"Invalid or stale"):
            apply(
                str(directory),
                {**plan, "files": [{"path": "../outside", "before": plan["files"][0]["before"], "after": "x"}]},
            )
        with self.assertRaisesRegex(ValueError, r"exact candidate commit"):
            apply(str(directory), {**plan, "files": [*plan["files"], {"path": "../outside", "after": "x"}]})
        self.assertEqual(git("status", "--porcelain"), "")
        put(
            "config/ci/playwright-image.json",
            json.dumps({"image": _browser("1.58.2") + "@" + _digest("c")}, indent=4) + "\n",
        )
        with self.assertRaisesRegex(ValueError, r"Invalid or stale"):
            apply(str(directory), plan)
        self.assertRegex((directory / "config/ci/playwright-image.json").read_text(encoding="utf-8"), _digest("c"))

    def test_first_automated_proposal_creates_branch_and_reviewable_pr(self) -> None:
        outcome = self.fake_github(self.scratch())
        self.assertEqual(outcome["result"].returncode, 0, outcome["result"].stderr)
        writes = outcome["writes"]
        self.assertEqual(
            [item["argv"][3] for item in writes],
            [
                "repos/example/repo/git/trees",
                "repos/example/repo/git/commits",
                "repos/example/repo/git/refs",
                "repos/example/repo/pulls",
            ],
        )
        self.assertEqual(writes[1]["input"]["parents"], [outcome["base"]])
        self.assertEqual(writes[1]["input"]["tree"], outcome["tree"])
        self.assertEqual(
            writes[2]["input"],
            {"ref": "refs/heads/maintenance/image-pins", "sha": outcome["commit"]},
        )
        self.assertEqual(writes[3]["input"]["base"], "dev")
        self.assertEqual(writes[3]["input"]["head"], "maintenance/image-pins")

    def test_updates_existing_pr_as_fast_forward_and_refuses_foreign_branch(self) -> None:
        old = "f" * 40
        outcome = self.fake_github(self.scratch(), old=old)
        self.assertEqual(outcome["result"].returncode, 0, outcome["result"].stderr)
        writes = outcome["writes"]
        self.assertEqual(len(writes), 3)
        self.assertEqual(writes[1]["input"]["parents"], [old, outcome["base"]])
        self.assertEqual(writes[2]["input"], {"sha": outcome["commit"], "force": False})
        self.assertEqual(writes[2]["argv"][3], "repos/example/repo/git/refs/heads/maintenance/image-pins")

        unrelated = self.fake_github(self.scratch(), old=old, foreign=True)
        self.assertEqual(unrelated["result"].returncode, 1)
        self.assertRegex(unrelated["result"].stderr, r"non-automation head")
        self.assertEqual(unrelated["writes"], [])

    def test_refresh_images_workflow_uses_python_without_setup_node(self) -> None:
        workflow = (REPO_ROOT / ".github/workflows/refresh-images.yml").read_text(encoding="utf-8")
        self.assertRegex(workflow, r"python3 -I -S -B image-updater/tools/ci/image_refresh\.py plan")
        self.assertRegex(workflow, r"python3 -I -S -B image-updater/tools/ci/image_refresh\.py propose")
        self.assertNotRegex(workflow, r"actions/setup-node", "refresh-images.yml needs no Node.js setup")


if __name__ == "__main__":
    unittest.main()
