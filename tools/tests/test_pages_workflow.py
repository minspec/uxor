"""Execute pages.yml's shell where it decides which release the site shows.

Tests the release it resolves, the tag the build checks out, and the deploy's check that the release is still the
latest. GitHub's API is a stub answering from fixtures through jq, as gh's --jq would; Git is real.
Run: python3 -B -m unittest tools/tests/test_pages_workflow.py
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import step_in  # noqa: E402

WORKFLOW = (REPO_ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")


def _sha(ch: str) -> str:
    return ch * 40


def _shell(script: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        cwd=cwd,
        text=True,
        capture_output=True,
        env={
            "PATH": f"{cwd / 'bin'}:{os.environ.get('PATH', '')}",
            "REPO": "example/project",
            "GH_TOKEN": "x",
            **env,
        },
        check=False,
    )


def _api(
    directory: Path,
    *,
    latest: str = "0.4.0",
    releases: dict[str, dict[str, Any] | None] | None = None,
    commits: dict[str, str] | None = None,
) -> str:
    """The API as GitHub answers it: the latest Release, each Release by tag, each tag's commit."""
    answers: dict[str, str] = {}
    if latest:
        answers["repos/example/project/releases/latest"] = json.dumps({"tag_name": latest}, allow_nan=False)
    merged_releases: dict[str, dict[str, Any] | None] = {"0.4.0": {}, "0.3.0": {}, **(releases or {})}
    for tag, release in merged_releases.items():
        if release is not None:
            answers[f"repos/example/project/releases/tags/{tag}"] = json.dumps(
                {"tag_name": tag, "draft": False, "prerelease": False, **release},
                allow_nan=False,
            )
    merged_commits: dict[str, str] = {"0.4.0": _sha("a"), "0.3.0": _sha("b"), **(commits or {})}
    for tag, commit in merged_commits.items():
        answers[f"repos/example/project/commits/{tag}"] = json.dumps({"sha": commit}, allow_nan=False)
    api_file = directory / "api.json"
    api_file.write_text(json.dumps(answers, allow_nan=False), encoding="utf-8")
    return str(api_file)


def _live_site(overrides: dict[str, str | None] | None = None) -> dict[str, str | None]:
    url = "https://example.github.io/project"
    page = lambda path: f'<html><head><link rel="canonical" href="{url}/{path}"></head></html>'
    files: dict[str, str | None] = {
        "release.json": json.dumps(
            {"version": "0.4.0", "commit": _sha("a"), "repository": "https://github.com/example/project"},
            allow_nan=False,
        ),
        "index.html": page(""),
        "r/button/": page("r/button/"),
        "install/": page("install/"),
        "docs/": page("docs/"),
        "application-testing/": page("application-testing/"),
        "changelog/": page("changelog/"),
        "contributing/": page("contributing/"),
        "ci/": page("ci/"),
        "testing/": page("testing/"),
        "agent-assurance/": page("agent-assurance/"),
        "preview/button/default/light/": '<meta name="robots" content="noindex">',
        "sitemap.xml": f"<urlset><url><loc>{url}/</loc></url><url><loc>{url}/r/button/</loc></url></urlset>",
        "robots.txt": f"User-agent: *\nAllow: /\nDisallow: /project/preview/\n\nSitemap: {url}/sitemap.xml\n",
        "llms.txt": f"# Project\n\n- [button]({url}/r/button.md): a button\n",
        "llms-full.txt": f"# Project — Full Documentation\n\n- Website: {url}/\n",
        "recipes.json": json.dumps(
            {
                "name": "Project",
                "entryPoints": {
                    "home": f"{url}/",
                    "install": f"{url}/install/",
                    "docs": f"{url}/docs/",
                    "changelog": f"{url}/changelog/",
                    "llms": f"{url}/llms.txt",
                },
                "guides": [{"slug": "install"}, {"slug": "docs"}, {"slug": "changelog"}],
                "recipes": [{"name": "button", "url": f"{url}/r/button/"}],
            },
            allow_nan=False,
        ),
        "r/button.md": "# Button\n\nA button.\n",
    }
    if overrides:
        files.update(overrides)
    return files


class PagesWorkflowTest(unittest.TestCase):
    def _scratch(self) -> Path:
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="pages-workflow-")))
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        # gh api <path> --jq <filter>: the fixture for the path, or an error as gh gives for a missing resource
        gh = bin_dir / "gh"
        gh.write_text(
            """#!/usr/bin/env bash
path=$2
payload=$(jq -r --arg path "$path" '.[$path] // empty' "$API")
[ -n "$payload" ] || { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
printf '%s' "$payload" | jq -r "$4"
""",
            encoding="utf-8",
        )
        os.chmod(gh, 0o755)
        return directory

    def _resolve(self, fixtures: dict[str, Any] | None = None) -> tuple[int, str, dict[str, str]]:
        directory = self._scratch()
        output = directory / "output"
        output.write_text("", encoding="utf-8")
        step = step_in(WORKFLOW, "resolve", "release")
        self.assertIsNotNone(step)
        assert step is not None and isinstance(step["run"], str)
        run = _shell(step["run"], directory, {"API": _api(directory, **(fixtures or {})), "GITHUB_OUTPUT": str(output)})
        values = dict(
            line.split("=", 1)
            for line in output.read_text(encoding="utf-8").strip().split("\n")
            if line
        )
        return run.returncode, run.stdout + run.stderr, values

    def _deployed_site(self, files: dict[str, str | None]) -> tuple[Path, Path]:
        directory = self._scratch()
        site = directory / "site"
        for rel_path, body in files.items():
            if body is None:
                continue
            target = site / (f"{rel_path}index.html" if rel_path.endswith("/") else rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        curl = directory / "bin/curl"
        curl.write_text(
            """#!/usr/bin/env bash
url=${!#}
path=${url#https://example.github.io/project/}
[ -z "$path" ] || [ "${path%/}" != "$path" ] && path="${path}index.html"
if [ "$path" = release.json ]; then
    count=$(( $(cat "$SITE_DIR/../count" 2>/dev/null || echo 0) + 1 )); echo "$count" > "$SITE_DIR/../count"
    [ "$count" -ge "${READY_AFTER:-1}" ] || exit 22
fi
[ -f "$SITE_DIR/$path" ] || exit 22
cat "$SITE_DIR/$path"
""",
            encoding="utf-8",
        )
        os.chmod(curl, 0o755)
        return directory, site

    def _live_check(self, files: dict[str, str | None], extra_env: dict[str, str] | None = None) -> tuple[int, str]:
        directory, site = self._deployed_site(files)
        step = step_in(WORKFLOW, "deploy", "live")
        self.assertIsNotNone(step)
        assert step is not None and isinstance(step["run"], str)
        result = _shell(
            step["run"],
            directory,
            {
                "SITE_DIR": str(site),
                "PAGE_URL": "https://example.github.io/project/",
                "VERSION": "0.4.0",
                "COMMIT": _sha("a"),
                "ATTEMPTS": "1",
                "WAIT": "0",
                **(extra_env or {}),
            },
        )
        return result.returncode, result.stdout + result.stderr

    def test_site_resolves_latest_published_release_to_tagged_commit(self) -> None:
        status, log, values = self._resolve()
        self.assertEqual(status, 0, log)
        self.assertEqual(values, {"version": "0.4.0", "commit": _sha("a")})

    def test_no_draft_prerelease_malformed_or_missing_release_is_published(self) -> None:
        cases: list[tuple[str, dict[str, Any], str]] = [
            ("a draft", {"releases": {"0.4.0": {"draft": True}}}, r"not a published release"),
            ("a prerelease", {"releases": {"0.4.0": {"prerelease": True}}}, r"not a published release"),
            ("a latest tag that is not a version", {"latest": "dev"}, r"'dev' is not a version"),
            ("no published release at all", {"latest": ""}, r"No published release"),
            ("a tag GitHub resolves to no commit", {"commits": {"0.4.0": "not-a-commit"}}, r"no commit for its tag"),
        ]
        for name, fixtures, message in cases:
            status, log, values = self._resolve(fixtures)
            self.assertEqual(status, 1, f"{name}: {log}")
            self.assertRegex(log, message, name)
            self.assertEqual(values, {}, f"{name}: no release is handed to the build")

    def test_build_uses_published_release_commit_and_rejects_different_requested_version(self) -> None:
        # no input reaches the step whose outputs choose the checkout (CodeQL: cache poisoning)
        release = WORKFLOW[WORKFLOW.index("            - id: release") : WORKFLOW.index("            - id: expected")]
        self.assertNotRegex(release, r"inputs\.")
        self.assertRegex(WORKFLOW, re.compile(r"^\s+ref: \$\{\{ needs\.resolve\.outputs\.commit \}\}$", re.MULTILINE))
        expected = step_in(WORKFLOW, "resolve", "expected")
        self.assertIsNotNone(expected)
        assert expected is not None and isinstance(expected["run"], str)
        for given, status in (("0.4.0", 0), ("0.3.0", 1), ("dev", 1)):
            run = _shell(expected["run"], self._scratch(), {"EXPECTED": given, "VERSION": "0.4.0"})
            self.assertEqual(run.returncode, status, f"{given}: {run.stdout}{run.stderr}")
            if status:
                self.assertRegex(run.stdout + run.stderr, r"is not the latest release \(0\.4\.0\)")

    def test_build_stops_unless_checkout_and_release_tag_are_resolved_commit(self) -> None:
        directory = self._scratch()

        def git(*args: str) -> str:
            run = subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Local proof",
                    "-c",
                    "user.email=proof@example.invalid",
                    "-c",
                    "commit.gpgSign=false",
                    "-c",
                    "tag.gpgSign=false",
                    *args,
                ],
                cwd=directory,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            return run.stdout.strip()

        git("init", "-q", "--initial-branch=main")
        git("commit", "-q", "--allow-empty", "-m", "test: the release")
        released = git("rev-parse", "HEAD")
        git("tag", "-a", "0.4.0", "-m", "release 0.4.0")  # annotated, as release.yml tags
        git("commit", "-q", "--allow-empty", "-m", "test: after the release")
        later = git("rev-parse", "HEAD")

        check = step_in(WORKFLOW, "build", "tag")
        self.assertIsNotNone(check)
        assert check is not None and isinstance(check["run"], str)
        for name, checkout, commit, expected_status in (
            ("the tag commit", released, released, 0),
            ("a later commit than the tag", later, later, 1),
            ("a checkout other than the resolved commit", later, released, 1),
        ):
            git("checkout", "-q", "--detach", checkout)
            run = _shell(check["run"], directory, {"VERSION": "0.4.0", "COMMIT": commit})
            self.assertEqual(run.returncode, expected_status, f"{name}: {run.stdout}{run.stderr}")

    def test_deploy_stops_when_newer_release_appears_or_tag_moves_after_build(self) -> None:
        fresh = step_in(WORKFLOW, "deploy", "fresh")
        self.assertIsNotNone(fresh)
        assert fresh is not None and isinstance(fresh["run"], str)
        cases: list[tuple[str, dict[str, Any], int]] = [
            ("still the latest, at the same commit", {}, 0),
            ("a newer release is out", {"latest": "0.5.0", "releases": {"0.5.0": {}}, "commits": {"0.5.0": _sha("c")}}, 1),
            ("the tag now points elsewhere", {"commits": {"0.4.0": _sha("d")}}, 1),
            ("the Releases cannot be read", {"latest": ""}, 1),
        ]
        for name, fixtures, expected_status in cases:
            directory = self._scratch()
            run = _shell(fresh["run"], directory, {"API": _api(directory, **fixtures), "VERSION": "0.4.0", "COMMIT": _sha("a")})
            self.assertEqual(run.returncode, expected_status, f"{name}: {run.stdout}{run.stderr}")
            if expected_status:
                self.assertRegex(run.stdout + run.stderr, r"Not deploying", name)

    def test_release_yml_hands_pages_version_it_released_never_ci_commit(self) -> None:
        release = (REPO_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        start = release.index("uses: ./.github/workflows/pages.yml")
        next_match = re.search(r"\n {4}[a-z-]+:\n", release[start + 1 :])
        call = release[start : start + 1 + next_match.start()] if next_match else release[start:]
        self.assertRegex(call, re.compile(r"^\s+release: \$\{\{ needs\.check\.outputs\.newest \}\}$", re.MULTILINE))
        self.assertNotRegex(call, re.compile(r"^\s+ref:", re.MULTILINE))
        # a manual run deploys only from main, and builds a release, never the branch it was started on
        self.assertRegex(
            WORKFLOW,
            re.compile(r"^\s+if: github\.event_name != 'workflow_dispatch' \|\| github\.ref == 'refs/heads/main'$", re.MULTILINE),
        )
        self.assertNotRegex(WORKFLOW, r"github\.ref_name|github\.sha")

    def test_no_local_action_runs_where_release_is_checked_out(self) -> None:
        def job(name: str) -> str:
            start = WORKFLOW.index(f"\n    {name}:\n")
            next_match = re.search(r"\n {4}[a-z-]+:\n", WORKFLOW[start + 1 :])
            return WORKFLOW[start : start + 1 + next_match.start()] if next_match else WORKFLOW[start:]

        # the build checks out a commit chosen at run time, in the default branch's context: no local action there
        # (CodeQL: cache poisoning)
        self.assertNotRegex(job("build"), r"uses: \./")

    def test_deploy_checks_live_site_release_pages_sitemap_llms_and_markdown(self) -> None:
        ok_status, ok_log = self._live_check(_live_site())
        self.assertEqual(ok_status, 0, ok_log)
        self.assertRegex(ok_log, r"shows release 0\.4\.0")

        cases: list[tuple[str, dict[str, str | None], str]] = [
            (
                "an older release still served",
                _live_site({"release.json": json.dumps({"version": "0.3.0", "commit": _sha("b")}, allow_nan=False)}),
                r"release\.json is .*0\.3\.0.*not 0\.4\.0",
            ),
            (
                "a page naming another host as canonical",
                _live_site({"r/button/": '<link rel="canonical" href="https://elsewhere.example/r/button/">'}),
                r"/r/button/ does not name https://example\.github\.io/project/r/button/ as its canonical URL",
            ),
            ("a guide missing", _live_site({"docs/": None}), r"/docs/ does not answer"),
            ("application-testing guide missing", _live_site({"application-testing/": None}), r"/application-testing/ does not answer"),
            ("changelog missing", _live_site({"changelog/": None}), r"/changelog/ does not answer"),
            ("contributing guide missing", _live_site({"contributing/": None}), r"/contributing/ does not answer"),
            ("ci guide missing", _live_site({"ci/": None}), r"/ci/ does not answer"),
            ("testing guide missing", _live_site({"testing/": None}), r"/testing/ does not answer"),
            ("agent-assurance guide missing", _live_site({"agent-assurance/": None}), r"/agent-assurance/ does not answer"),
            (
                "a preview falling back to the site homepage",
                _live_site({"preview/button/default/light/": "<h1>UXor</h1>"}),
                r"does not serve a runtime preview",
            ),
            (
                "a sitemap under another base path",
                _live_site({"sitemap.xml": "<loc>https://example.github.io/r/button/</loc>"}),
                r"sitemap\.xml does not list",
            ),
            (
                "robots.txt naming another sitemap",
                _live_site({"robots.txt": "Sitemap: https://example.github.io/sitemap.xml\n"}),
                r"robots\.txt does not link",
            ),
            (
                "llms.txt linking the repository's README",
                _live_site({"llms.txt": "- [button](https://raw.githubusercontent.com/example/project/0.4.0/button/README.md)"}),
                r"llms\.txt does not link",
            ),
            (
                "llms-full.txt naming another site URL",
                _live_site({"llms-full.txt": "# Project\n\n- Website: https://elsewhere.example/\n"}),
                r"llms-full\.txt does not name",
            ),
            (
                "recipes.json missing button entry",
                _live_site({"recipes.json": json.dumps({"name": "Project", "recipes": []}, allow_nan=False)}),
                r"recipes\.json does not list button",
            ),
            ("a recipe's Markdown missing", _live_site({"r/button.md": None}), r"r/button\.md does not answer"),
        ]
        for name, site, message in cases:
            filtered = {path: body for path, body in site.items() if body is not None}
            fail_status, fail_log = self._live_check(filtered)
            self.assertEqual(fail_status, 1, f"{name}: {fail_log}")
            self.assertRegex(fail_log, message, name)
            self.assertRegex(fail_log, r"::error::The deployed site at https://example\.github\.io/project:", name)

        # a deployment Pages is still propagating: asked again, it passes once it answers
        late_status, late_log = self._live_check(_live_site(), {"ATTEMPTS": "3", "READY_AFTER": "3"})
        self.assertEqual(late_status, 0, late_log)
        self.assertRegex(late_log, r"Attempt 1: release\.json does not answer[\s\S]*Attempt 2:")

    def test_live_probe_checks_every_registered_guide(self) -> None:
        guides = json.loads((REPO_ROOT / "website/resources/guides.json").read_text(encoding="utf-8"))
        probe = step_in(WORKFLOW, "deploy", "live")["run"]
        for slug in guides:
            self.assertIn(f" {slug}/", probe, f"pages.yml live probe omits registered guide {slug!r}")


if __name__ == "__main__":
    unittest.main()
