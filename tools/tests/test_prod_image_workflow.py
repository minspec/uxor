"""The test host's production image (test-host/Dockerfile, target frankenphp_prod) is built and started by CI.

Verifies the CI and release-checks lanes, build inputs, platform, repository-root context, dockerignore allow-list,
development override, and three-way parity between Dockerfile.dockerignore, prod-image.sh, and ci-changes.sh.
Run: python3 -B -m unittest tools/tests/test_prod_image_workflow.py
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import step_in  # noqa: E402

WORKFLOWS_DIR = ".github/workflows"
WEBSITE_INPUTS = [
    "INSTALL.md",
    "llms.txt",
    "docs/GUIDE.md",
    "website/src/Renderer.php",
    "website/templates/recipe.html.twig",
    "website/resources/guides.json",
]

TRIGGERS = [
    "test-host/Dockerfile",
    "test-host/Dockerfile.dockerignore",
    "test-host/compose.yaml",
    "test-host/compose.override.yaml",
    "test-host/frankenphp/Caddyfile",
    "test-host/frankenphp/docker-entrypoint.sh",
    "test-host/composer.json",
    "test-host/composer.lock",
    "tools/sync-test-host",
    "test-host/config/packages/twig.yaml",
    "test-host/config/services.yaml",
    "alert/manifest.json",
    "manifest.json",
    "kit.css",
    "kit.js",
    "tools/kit/KitReader.php",
    "brand-new-dir/notes.txt",
    "NEW-ROOT-FILE.md",
    # the test host is the app the image runs, and its files behave differently in prod (no dev packages, no Toolkit bundle):
    # every entry the image admits; the lane's own harness (which parses test-host/.gitignore); a new directory whatever the file's name
    "tools/tests/prod-image.sh",
    "test-host/.gitignore",
    "test-host/src/Controller/HomeController.php",
    "test-host/templates/base.html.twig",
    "test-host/.env",
    "test-host/importmap.php",
    "test-host/symfony.lock",
    "test-host/public/index.php",
    "test-host/bin/console",
    "brand-new-dir/README.md",
    # the lane's definition in CI (release-checks.yml runs on the release pull request, daily on dev and by hand)
    ".github/workflows/ci.yml",
    # an existing recipe's files of every kind the image holds: it copies, syncs and renders them without development
    # packages (a recipe's binary files reaching the installation page was a production-only failure)
    "alert/templates/components/Alert.html.twig",
    "alert/assets/controllers/uxor_alert_controller.js",
    "alert/README.md",
    "editor/src/UXor/Editor/EditorExtension.php",
    "oauth/config/uxor_oauth.example.yaml",
]

UNRELATED = [
    *WEBSITE_INPUTS,
    "tests/e2e/smoke.spec.ts",
    "alert/tests/alert.spec.ts",
    "alert/tests/screenshots/with-list-dark.png",
    "docs/TESTING.md",
    "tools/docs_lint.py",
]


def _load_workflows() -> list[dict[str, str]]:
    workflows_root = REPO_ROOT / WORKFLOWS_DIR
    with os.scandir(workflows_root) as entries:
        yaml_entries = sorted(
            (entry for entry in entries if entry.is_file(follow_symlinks=False) and re.search(r"\.ya?ml\Z", entry.name)),
            key=lambda entry: entry.name,
        )
    return [
        {"path": f"{WORKFLOWS_DIR}/{entry.name}", "text": Path(entry.path).read_text(encoding="utf-8")}
        for entry in yaml_entries
    ]


WORKFLOWS = _load_workflows()


def _code(text: str) -> str:
    return "\n".join(
        re.sub(r"\s+#.*$", "", line)
        for line in text.split("\n")
        if not re.match(r"^\s*#", line)
    )


def _jobs(workflow: dict[str, str]) -> list[dict[str, Any]]:
    """The jobs of a workflow (jobs at 4 spaces), their comment lines left out."""
    at = workflow["text"].find("\njobs:\n")
    if at < 0:
        return []
    body = workflow["text"][at:]
    return [
        {"workflow": workflow, "id": match.group(1), "text": _code(match.group(2))}
        for match in re.finditer(
            r"^ {4}([a-z][a-z0-9_-]*):\n([\s\S]*?)(?=^ {4}[a-z][a-z0-9_-]*:\n|\Z)",
            body,
            re.MULTILINE,
        )
    ]


def _builds_prod(job: dict[str, Any]) -> bool:
    """Whether a job builds the frankenphp_prod target, named in the job, with no development Compose override."""
    text = job["text"]
    return (
        re.search(r"frankenphp_prod\b(?!_)", text) is not None
        and re.search(
            r"\b(?:docker\s+(?:buildx\s+)?(?:build|bake)|docker/(?:bake|build-push)-action@|compose\s.*\bbuild\b|prod-image\.sh)",
            text,
        )
        is not None
        and re.search(r"compose\.override\.yaml", text) is None
    )


def _starts_it(job: dict[str, Any]) -> bool:
    """Whether a job starts a container from the image it built: docker run, compose up on named files, or the harness."""
    text = job["text"]
    if re.search(r"\bdocker\s+(?:container\s+)?run\b", text) or re.search(r"\btools/tests/prod-image\.sh\b", text):
        return True
    ups = [line for line in text.split("\n") if re.search(r"\bdocker\s+compose\b.*\bup\b", line)]
    return any(re.search(r"\s(?:-f|--file)[\s=]", line) for line in ups) or (
        bool(ups) and re.search(r"\bCOMPOSE_FILE:", text) is not None
    )


def _prod_lanes() -> list[dict[str, Any]]:
    return [job for wf in WORKFLOWS for job in _jobs(wf) if _builds_prod(job) and _starts_it(job)]


def _label(job: dict[str, Any]) -> str:
    return f"{job['workflow']['path']} {job['id']}"


def _selected(paths: list[str]) -> set[str]:
    """The ci.yml jobs tools/ci-changes.sh selects for these changed paths."""
    result = subprocess.run(
        ["bash", "tools/ci-changes.sh"],
        cwd=REPO_ROOT,
        input="\n".join(paths) + "\n",
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return {line[: -len("=true")] for line in result.stdout.split("\n") if line.endswith("=true")}


def _glob_matches(pattern: str, path: str) -> bool:
    """Whether a pull_request path pattern (`*` within a directory, `**` across them) matches a path."""
    regex = "^" + ".*".join(
        "[^/]*".join(re.escape(piece) for piece in part.split("*"))
        for part in pattern.split("**")
    ) + r"\Z"
    return re.match(regex, path) is not None


def _filtered_to_image_changes(job: dict[str, Any]) -> bool:
    """Whether a lane runs for a change to each of TRIGGERS and for none of UNRELATED."""
    paths_match = re.search(
        r"^ {4}pull_request:\n(?: {8}.*\n)*? {8}paths:\n((?: {12}- .*\n)+)",
        job["workflow"]["text"],
        re.MULTILINE,
    )
    if paths_match:
        listed = [
            re.sub(r"""^['"]|['"]\Z""", "", re.sub(r"^- ", "", line.strip()))
            for line in paths_match.group(1).split("\n")
        ]
        runs = lambda path: any(pattern and _glob_matches(pattern, path) for pattern in listed)
        return all(runs(p) for p in TRIGGERS) and not any(runs(p) for p in UNRELATED)
    gate_match = re.search(r"^ {8}if:.*\bneeds\.changes\.outputs\.([a-z0-9_-]+)\b", job["text"], re.MULTILINE)
    if job["workflow"]["path"] != f"{WORKFLOWS_DIR}/ci.yml" or not gate_match:
        return False
    gate = gate_match.group(1)
    return all(gate in _selected([p]) for p in TRIGGERS) and all(gate not in _selected([p]) for p in UNRELATED)


def _is_directory(entry: str) -> bool:
    path = REPO_ROOT / "test-host" / entry
    return not path.is_symlink() and path.is_dir()


class ProdImageWorkflowTest(unittest.TestCase):
    def test_ci_lane_builds_and_starts_prod_image_when_build_inputs_change_and_only_then(self) -> None:
        lanes = _prod_lanes()
        self.assertGreater(len(lanes), 0, "a workflow job builds the frankenphp_prod target and starts it")
        ci = next((job for job in lanes if job["workflow"]["path"] == f"{WORKFLOWS_DIR}/ci.yml"), None)
        # ci.yml's lane, through tools/ci-changes.sh: the build inputs that do not select it, by name
        gate_match = (
            re.search(r"^ {8}if:.*\bneeds\.changes\.outputs\.([a-z0-9_-]+)\b", ci["text"], re.MULTILINE)
            if ci is not None
            else None
        )
        if ci is not None and gate_match is not None:
            gate = gate_match.group(1)
            self.assertEqual(
                [path for path in TRIGGERS if gate not in _selected([path])],
                [],
                f"build inputs that do not select {_label(ci)}",
            )
            self.assertEqual(
                [path for path in UNRELATED if gate in _selected([path])],
                [],
                f"unrelated changes that select {_label(ci)}",
            )
        self.assertTrue(
            any(_filtered_to_image_changes(lane) for lane in lanes),
            f"a production-image lane runs for changes to {', '.join(TRIGGERS)} and not for {', '.join(UNRELATED)}; "
            f"lanes: {', '.join(_label(lane) for lane in lanes)}",
        )

    def test_release_checks_build_and_start_production_image(self) -> None:
        lanes = [job for job in _prod_lanes() if job["workflow"]["path"] == f"{WORKFLOWS_DIR}/release-checks.yml"]
        self.assertGreater(
            len(lanes),
            0,
            f"{WORKFLOWS_DIR}/release-checks.yml has a job that builds the frankenphp_prod target and starts it",
        )

    def test_every_production_image_lane_states_linux_amd64_as_its_one_platform(self) -> None:
        lanes = _prod_lanes()
        self.assertGreater(len(lanes), 0, "a workflow job builds the frankenphp_prod target and starts it")
        for job in lanes:
            self.assertRegex(
                job["text"],
                r"""(?:platforms?[:=]\s*['"]?|--platform[\s=]+)linux/amd64\b""",
                f"{_label(job)} states its platform, linux/amd64",
            )
            platforms = sorted(set(re.findall(r"\blinux/[a-z0-9]+(?:/v\d)?\b", job["text"])))
            self.assertEqual(platforms, ["linux/amd64"], f"{_label(job)} builds for linux/amd64 only")

    def test_every_production_image_lane_builds_from_repo_root_with_test_host_dockerfile(self) -> None:
        lanes = _prod_lanes()
        self.assertGreater(len(lanes), 0, "a workflow job builds the frankenphp_prod target and starts it")
        for job in lanes:
            cli = (
                re.search(
                    r"""(?:^|\s)(?:-f|--file)[\s=]+['"]?test-host/Dockerfile['"]?(?:\s.*)?\s['"]?\./?['"]?\s*$""",
                    job["text"],
                    re.MULTILINE,
                )
                is not None
            )
            action = (
                re.search(r"""^\s+file:\s*['"]?test-host/Dockerfile['"]?\s*$""", job["text"], re.MULTILINE) is not None
                and re.search(r"""^\s+context:\s*['"]?\./?['"]?\s*$""", job["text"], re.MULTILINE) is not None
            )
            self.assertTrue(cli or action, f"{_label(job)} builds with -f test-host/Dockerfile from the repository root")
            self.assertNotRegex(
                job["text"],
                re.compile(r"""(?:^|\s)['"]?\.?/?test-host['"]?\s*$|context:\s*['"]?\.?/?test-host['"]?\s*$""", re.MULTILINE),
                f"{_label(job)} does not build from test-host/",
            )

    def test_test_host_dockerfile_dockerignore_is_an_allow_list(self) -> None:
        path = REPO_ROOT / "test-host/Dockerfile.dockerignore"
        self.assertTrue(
            path.exists(),
            "test-host/Dockerfile.dockerignore exists (BuildKit reads it for test-host/Dockerfile in place of the context's .dockerignore)",
        )
        rules = [line.strip() for line in path.read_text(encoding="utf-8").split("\n") if line.strip() and not line.strip().startswith("#")]
        self.assertIn(
            rules[0],
            ("*", "**"),
            f"it starts by excluding everything, so every file in the image is named: first rule {json.dumps(rules[0])}",
        )
        self.assertTrue(
            all(rule.startswith("!") or re.fullmatch(r"\*\*?", rule) is None for rule in rules[1:]),
            "no later rule excludes everything again",
        )

    def test_test_host_image_builds_in_workflows_take_repo_root_as_source(self) -> None:
        for name in ("ci.yml", "monthly.yml", "release-checks.yml"):
            text = _code((REPO_ROOT / WORKFLOWS_DIR / name).read_text(encoding="utf-8"))
            sources = [
                re.sub(r"""^['"]|['"]\Z""", "", match.group(1))
                for match in re.finditer(r"^\s+source:\s*(\S+)\s*$", text, re.MULTILINE)
            ]
            self.assertGreater(len(sources), 0, f"{name} builds the test host image with a bake source")
            for source in sources:
                self.assertNotRegex(source, r"(?:^|/)test-host/?\Z", f"{name}: bake source {source} is test-host/, not the repository root")
            self.assertRegex(
                text,
                re.compile(r"^\s+test-host/compose\.yaml\s*$", re.MULTILINE),
                f"{name}: the bake files name test-host/compose.yaml from the root",
            )

    def test_development_image_runs_repo_bind_mounted_app_in_app_test_host(self) -> None:
        override = _code((REPO_ROOT / "test-host/compose.override.yaml").read_text(encoding="utf-8"))
        self.assertRegex(override, re.compile(r"^\s+target:\s*frankenphp_dev\s*$", re.MULTILINE), "it builds the frankenphp_dev target")
        self.assertRegex(override, re.compile(r"""^\s+-\s*['"]?\.\./:/app['"]?\s*$""", re.MULTILINE), "the repository is mounted at /app")
        self.assertRegex(override, re.compile(r"^\s+working_dir:\s*/app/test-host\s*$", re.MULTILINE), "the working directory is /app/test-host")
        self.assertRegex(override, re.compile(r"""^\s+SERVER_ROOT:\s*['"]?/app/test-host/public['"]?\s*$""", re.MULTILINE), "SERVER_ROOT is /app/test-host/public")

    def test_release_fallback_builds_and_tests_same_prod_image_as_ci_push(self) -> None:
        def command(filename: str, step: str) -> str:
            text = (REPO_ROOT / WORKFLOWS_DIR / filename).read_text(encoding="utf-8")
            found = step_in(text, "prod-image", step)
            self.assertIsNotNone(found)
            assert found is not None and isinstance(found["run"], str)
            return re.sub(r"uxor-test-host-prod:(?:ci|release)", "uxor-test-host-prod:test", found["run"])

        for step in ("build", "prod-image"):
            self.assertEqual(command("release-checks.yml", step), command("ci.yml", step), f"production {step} contract")

    def test_image_admits_harness_expects_and_lane_runs_for_same_test_host_entries(self) -> None:
        dockerignore_lines = (REPO_ROOT / "test-host/Dockerfile.dockerignore").read_text(encoding="utf-8").split("\n")
        allowed = {
            match.group(1)
            for line in dockerignore_lines
            if (match := re.fullmatch(r"!test-host/([^/\s]+)/?", line.strip()))
        }
        harness_lines = (REPO_ROOT / "tools/tests/prod-image.sh").read_text(encoding="utf-8").split("\n")
        harness_line = next((line for line in harness_lines if "ls -A test-host | grep -vxF" in line), None)
        self.assertIsNotNone(
            harness_line,
            "tools/tests/prod-image.sh lists the entries it expects at the top of test-host/ (ls -A test-host | grep -vxF -e …)",
        )
        assert harness_line is not None
        expected = {match.group(1) for match in re.finditer(r' -e ([^\s"]+)', harness_line)}
        self.assertGreater(len(allowed), 0, "test-host/Dockerfile.dockerignore re-includes test-host entries (!test-host/<entry>)")
        self.assertEqual(
            sorted(expected),
            sorted(allowed),
            "the harness expects exactly the entries test-host/Dockerfile.dockerignore admits",
        )

        # every admitted entry runs the lane: a file under each directory, and each file itself
        probe = lambda entry: f"test-host/{entry}/a-new-file" if _is_directory(entry) else f"test-host/{entry}"
        missing = [path for path in (probe(entry) for entry in sorted(allowed)) if "prod-image" not in _selected([path])]
        self.assertEqual(missing, [], "tools/ci-changes.sh does not run the production image for these admitted test-host paths")

        # and the classifier names no test-host entry for the lane that the image does not admit, except the build's
        # own definition and harness inputs (tools/tests/prod-image.sh parses test-host/.gitignore directly)
        definition = {"Dockerfile", "Dockerfile.dockerignore", "compose.yaml", "compose.override.yaml", ".gitignore"}
        ci_changes_lines = (REPO_ROOT / "tools/ci-changes.sh").read_text(encoding="utf-8").split("\n")
        named = {
            match.group(1)
            for line in ci_changes_lines
            if re.search(r"\bprod-image\b", line) and re.match(r"^\s*test-host/", line)
            for match in re.finditer(r"test-host/([^/|\s*]+)", line.split(")")[0])
        }
        unadmitted = sorted(entry for entry in named if entry not in allowed and entry not in definition)
        self.assertEqual(
            unadmitted,
            [],
            "tools/ci-changes.sh runs the production image for test-host entries test-host/Dockerfile.dockerignore does not admit",
        )

    def test_lane_runs_for_every_kind_of_recipe_file_image_admits(self) -> None:
        dockerignore_lines = (REPO_ROOT / "test-host/Dockerfile.dockerignore").read_text(encoding="utf-8").split("\n")
        kinds = [
            match.group(1)
            for line in dockerignore_lines
            if (match := re.fullmatch(r"!\[a-z0-9\]\*/([^/\s]+)/?", line.strip()))
        ]
        self.assertGreater(len(kinds), 0, "test-host/Dockerfile.dockerignore admits recipe files by kind (![a-z0-9]*/<kind>)")
        # in an existing recipe: a file of that name, or a file under that directory
        probe = lambda kind: f"alert/{kind}" if re.search(r"\.[a-z]+\Z", kind) else f"alert/{kind}/a-new-file"
        missing = [path for path in (probe(kind) for kind in kinds) if "prod-image" not in _selected([path])]
        self.assertEqual(
            missing,
            [],
            "tools/ci-changes.sh does not run the production image for these kinds of recipe file the image admits",
        )

    def test_lane_runs_for_every_root_file_image_admits(self) -> None:
        dockerignore_lines = (REPO_ROOT / "test-host/Dockerfile.dockerignore").read_text(encoding="utf-8").split("\n")
        files = [
            match.group(1)
            for line in dockerignore_lines
            if (match := re.fullmatch(r"!([A-Za-z0-9][^/*\s]*)", line.strip()))
        ]
        self.assertIn("manifest.json", files, "test-host/Dockerfile.dockerignore admits the root files by name (!manifest.json, …)")
        missing = [path for path in files if "prod-image" not in _selected([path])]
        self.assertEqual(
            missing,
            [],
            "tools/ci-changes.sh does not run the production image for these root files the image admits",
        )


if __name__ == "__main__":
    unittest.main()
