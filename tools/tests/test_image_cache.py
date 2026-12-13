"""Unit, CLI, and workflow contract tests for tools/ci/image_cache.py and CI runner topology optimizations.

Run: python3 -I -B -m unittest tools/tests/test_image_cache.py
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

from tools.lib.workflow_yaml import (  # noqa: E402
    MappingNode,
    ScalarNode,
    SequenceNode,
    mapping_get,
    parse_workflow_yaml,
)

SCRIPT = REPO_ROOT / "tools/ci/image_cache.py"
WORKFLOWS = REPO_ROOT / ".github/workflows"


def _load_workflow(name: str) -> tuple[str, MappingNode]:
    path = WORKFLOWS / name
    text = path.read_text(encoding="utf-8")
    doc = parse_workflow_yaml(text, file=f".github/workflows/{name}", allow_aliases=False)
    if doc.fatal or doc.root is None:
        raise AssertionError(f"Failed to parse {name}: {doc.problems}")
    jobs = mapping_get(doc.root, "jobs")
    if not isinstance(jobs, MappingNode):
        raise AssertionError(f"{name}: missing jobs mapping")
    return text, jobs


def _job_map(jobs: MappingNode, job_id: str) -> MappingNode:
    node = mapping_get(jobs, job_id)
    if not isinstance(node, MappingNode):
        raise AssertionError(f"missing job {job_id}")
    return node


def _scalar(node: MappingNode, key: str) -> str:
    val = mapping_get(node, key)
    if isinstance(val, ScalarNode):
        return val.value.strip()
    return ""


def _steps_of(job: MappingNode) -> list[MappingNode]:
    steps = mapping_get(job, "steps")
    if not isinstance(steps, SequenceNode):
        return []
    return [step for step in steps.value if isinstance(step, MappingNode)]


def _step_by_id(job: MappingNode, step_id: str) -> MappingNode | None:
    for step in _steps_of(job):
        if _scalar(step, "id") == step_id:
            return step
    return None


class ImageCacheModuleTest(unittest.TestCase):
    def _seed_repo(self, root: Path) -> None:
        (root / "test-host/frankenphp/conf.d").mkdir(parents=True)
        (root / "config/ci").mkdir(parents=True)
        (root / "test-host/Dockerfile").write_text(
            "FROM dunglas/frankenphp:1-php8.5@sha256:" + "a" * 64 + " AS frankenphp_upstream\n",
            encoding="utf-8",
        )
        (root / "test-host/compose.yaml").write_text(
            "services:\n  php:\n    build:\n      context: ..\n      dockerfile: test-host/Dockerfile\n",
            encoding="utf-8",
        )
        (root / "test-host/compose.override.yaml").write_text(
            "services:\n  php:\n    image: ${IMAGES_PREFIX:-}app-php-dev\n    build:\n      target: frankenphp_dev\n",
            encoding="utf-8",
        )
        (root / "test-host/frankenphp/Caddyfile").write_text(":80 {}\n", encoding="utf-8")
        (root / "test-host/frankenphp/docker-entrypoint.sh").write_text("#!/bin/sh\nexec \"$@\"\n", encoding="utf-8")
        (root / "test-host/frankenphp/conf.d/10-app.ini").write_text("expose_php=0\n", encoding="utf-8")
        (root / "test-host/frankenphp/conf.d/20-app.dev.ini").write_text("display_errors=1\n", encoding="utf-8")
        digest = "b" * 64
        (root / "config/ci/playwright-image.json").write_text(
            json.dumps({"image": f"mcr.microsoft.com/playwright:v1.65.1-noble@sha256:{digest}"}) + "\n",
            encoding="utf-8",
        )
        (root / "package-lock.json").write_text(
            json.dumps({"packages": {"node_modules/@playwright/test": {"version": "1.65.1"}}}) + "\n",
            encoding="utf-8",
        )

    def test_dev_image_hash_is_deterministic_sensitive_to_inputs_and_rejects_symlinks(self) -> None:
        from tools.ci.image_cache import dev_image_hash, dev_image_tag

        with tempfile.TemporaryDirectory(prefix="image-cache-hash-") as tmp:
            root = Path(tmp)
            self._seed_repo(root)

            h1 = dev_image_hash(root)
            h2 = dev_image_hash(root)
            self.assertEqual(h1, h2)
            self.assertRegex(h1, r"^[0-9a-f]{64}$")
            tag = dev_image_tag(root)
            self.assertEqual(tag, f"dev-{h1[:16]}")

            # Editing Compose files (target, Dockerfile, build args) changes the hash.
            h_before_compose = dev_image_hash(root)
            (root / "test-host/compose.yaml").write_text(
                "services:\n  php:\n    build:\n      context: ..\n      dockerfile: test-host/Dockerfile\n      args:\n        EXTRA: '1'\n",
                encoding="utf-8",
            )
            h_after_compose = dev_image_hash(root)
            self.assertNotEqual(h_after_compose, h_before_compose)
            (root / "test-host/compose.override.yaml").write_text(
                "services:\n  php:\n    image: ${IMAGES_PREFIX:-}app-php-dev\n    build:\n      target: frankenphp_base\n",
                encoding="utf-8",
            )
            self.assertNotEqual(dev_image_hash(root), h_after_compose)

            # Editing any file under test-host/frankenphp/** changes the hash.
            (root / "test-host/frankenphp/conf.d/20-app.dev.ini").write_text("display_errors=0\n", encoding="utf-8")
            self.assertNotEqual(dev_image_hash(root), h1)

            # Adding a file under test-host/frankenphp/** changes the hash.
            h_edited = dev_image_hash(root)
            (root / "test-host/frankenphp/conf.d/99-extra.ini").write_text("memory_limit=512M\n", encoding="utf-8")
            self.assertNotEqual(dev_image_hash(root), h_edited)

            # Unrelated app code does NOT change the dev image hash.
            h_extra = dev_image_hash(root)
            (root / "test-host/src").mkdir(parents=True)
            (root / "test-host/src/Kernel.php").write_text("<?php\n", encoding="utf-8")
            self.assertEqual(dev_image_hash(root), h_extra)

            # Symlinks inside test-host/frankenphp/ fail closed.
            (root / "test-host/frankenphp/link.ini").symlink_to(root / "package-lock.json")
            with self.assertRaises(ValueError):
                dev_image_hash(root)

    def test_dev_image_hash_matches_real_repository_with_isolated_python(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(SCRIPT), "dev-tag", "--root", str(REPO_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertRegex(proc.stdout.strip(), r"^dev-[0-9a-f]{16}$")

    def test_pull_dev_tags_image_on_hit_and_falls_back_cleanly_on_miss_or_wrong_arch(self) -> None:
        from tools.ci.image_cache import dev_image_tag, pull_dev_image

        with tempfile.TemporaryDirectory(prefix="image-cache-pull-dev-") as tmp:
            root = Path(tmp)
            self._seed_repo(root)
            expected_tag = dev_image_tag(root)
            cache_image = "ghcr.io/minspec/uxor-cache"
            expected_ref = f"{cache_image}:{expected_tag}"

            # 1. Hit with matching linux/amd64 arch -> tags app-php-dev and writes hit=true.
            calls: list[list[str]] = []

            def run_hit(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                if cmd[:2] == ["docker", "pull"]:
                    return subprocess.CompletedProcess(cmd, 0, "Pulled\n", "")
                if cmd[:3] == ["docker", "image", "inspect"]:
                    return subprocess.CompletedProcess(cmd, 0, "linux/amd64\n", "")
                if cmd[:2] == ["docker", "tag"]:
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                raise AssertionError(f"unexpected cmd: {cmd}")

            gh_out = root / "gh-out-hit"
            result = pull_dev_image(
                root,
                cache_image=cache_image,
                target_tag="app-php-dev",
                platform="linux/amd64",
                github_output=gh_out,
                runner=run_hit,
            )
            self.assertTrue(result["hit"])
            self.assertEqual(result["tag"], expected_tag)
            self.assertEqual(result["ref"], expected_ref)
            self.assertEqual(
                calls,
                [
                    ["docker", "pull", "--platform", "linux/amd64", expected_ref],
                    ["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", expected_ref],
                    ["docker", "tag", expected_ref, "app-php-dev"],
                ],
            )
            out_pairs = dict(line.split("=", 1) for line in gh_out.read_text(encoding="utf-8").splitlines())
            self.assertEqual(out_pairs["hit"], "true")
            self.assertEqual(out_pairs["tag"], expected_tag)

            # 2. Miss -> hit=false, never runs docker tag.
            miss_calls: list[list[str]] = []

            def run_miss(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                miss_calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 1, "", "manifest unknown")

            gh_out_miss = root / "gh-out-miss"
            miss = pull_dev_image(
                root,
                cache_image=cache_image,
                target_tag="app-php-dev",
                platform="linux/amd64",
                github_output=gh_out_miss,
                runner=run_miss,
            )
            self.assertFalse(miss["hit"])
            self.assertEqual(len(miss_calls), 1)
            miss_pairs = dict(line.split("=", 1) for line in gh_out_miss.read_text(encoding="utf-8").splitlines())
            self.assertEqual(miss_pairs["hit"], "false")

            # 3. Wrong architecture on pulled image -> treated as miss (no docker tag!).
            def run_wrong_arch(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                if cmd[:2] == ["docker", "pull"]:
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                if cmd[:3] == ["docker", "image", "inspect"]:
                    return subprocess.CompletedProcess(cmd, 0, "linux/arm64\n", "")
                raise AssertionError(f"must not tag wrong arch: {cmd}")

            wrong = pull_dev_image(
                root,
                cache_image=cache_image,
                target_tag="app-php-dev",
                platform="linux/amd64",
                runner=run_wrong_arch,
            )
            self.assertFalse(wrong["hit"])

    def test_mirror_and_pull_playwright_enforce_digest_pin_with_fallback_and_retries(self) -> None:
        from tools.ci.image_cache import (
            mirror_playwright_image,
            pull_playwright_image,
            read_pinned_playwright,
            resolve_playwright_image,
        )

        with tempfile.TemporaryDirectory(prefix="image-cache-pw-") as tmp:
            root = Path(tmp)
            self._seed_repo(root)
            pinned = read_pinned_playwright(root)
            digest = "sha256:" + "b" * 64
            short = "b" * 12
            cache_image = "ghcr.io/minspec/uxor-cache"
            mirror_tag = f"{cache_image}:playwright-{short}"
            mirror_ref = f"{mirror_tag}@{digest}"
            upstream_ref = f"mcr.microsoft.com/playwright:v1.65.1-noble@{digest}"

            self.assertEqual(pinned["image"], upstream_ref)
            self.assertEqual(pinned["short_sha"], short)

            # 1. Mirror skips imagetools create when mirror already carries exact digest.
            inspect_only: list[list[str]] = []

            def run_already_mirrored(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                inspect_only.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, f"{digest}\n", "")

            mirror_playwright_image(root, cache_image=cache_image, runner=run_already_mirrored)
            self.assertEqual(len(inspect_only), 1)
            self.assertEqual(inspect_only[0][:4], ["docker", "buildx", "imagetools", "inspect"])

            # 2. Mirror copies via imagetools create --prefer-index=false and verifies digest.
            mirror_calls: list[list[str]] = []

            def run_mirror_create(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                mirror_calls.append(cmd)
                if len(mirror_calls) == 1:
                    return subprocess.CompletedProcess(cmd, 1, "", "not found")
                if cmd[:4] == ["docker", "buildx", "imagetools", "create"]:
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                if len(mirror_calls) == 3:
                    return subprocess.CompletedProcess(cmd, 0, f"{digest}\n", "")
                raise AssertionError(f"unexpected cmd: {cmd}")

            mirror_playwright_image(root, cache_image=cache_image, runner=run_mirror_create)
            self.assertEqual(
                mirror_calls[1],
                ["docker", "buildx", "imagetools", "create", "--prefer-index=false", "--tag", mirror_tag, upstream_ref],
            )

            # 3. Mirror fails closed if copied manifest digest mismatches pinned digest.
            def run_mirror_bad_digest(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                if cmd[:4] == ["docker", "buildx", "imagetools", "create"]:
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                if len(cmd) > 4 and cmd[3] == "inspect":
                    return subprocess.CompletedProcess(cmd, 0, f"sha256:{'c' * 64}\n", "")
                return subprocess.CompletedProcess(cmd, 1, "", "")

            with self.assertRaisesRegex(RuntimeError, r"digest mismatch"):
                mirror_playwright_image(root, cache_image=cache_image, runner=run_mirror_bad_digest)

            # 4. Pull hits GHCR mirror with full digest pin and skips upstream.
            pull_calls: list[list[str]] = []

            def run_mirror_hit(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                pull_calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "ok\n", "")

            pulled = pull_playwright_image(root, cache_image=cache_image, runner=run_mirror_hit, sleeper=lambda _: None)
            self.assertEqual(pulled, mirror_ref)
            self.assertEqual(pull_calls, [["docker", "pull", mirror_ref]])

            # 5. Pull misses mirror, fails attempt 1 on MCR, succeeds on attempt 2 with retry sleep.
            retry_calls: list[list[str]] = []
            sleeps: list[float] = []

            def run_fallback_retry(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                retry_calls.append(cmd)
                if len(retry_calls) < 3:
                    return subprocess.CompletedProcess(cmd, 1, "", "transient")
                return subprocess.CompletedProcess(cmd, 0, "ok\n", "")

            pulled_fb = pull_playwright_image(
                root,
                cache_image=cache_image,
                retries=2,
                retry_delay=5.0,
                runner=run_fallback_retry,
                sleeper=sleeps.append,
            )
            self.assertEqual(pulled_fb, upstream_ref)
            self.assertEqual(
                retry_calls,
                [
                    ["docker", "pull", mirror_ref],
                    ["docker", "pull", upstream_ref],
                    ["docker", "pull", upstream_ref],
                ],
            )
            self.assertEqual(sleeps, [5.0])

            # 5b. When mirror and all upstream retries fail, pull fails closed.
            def run_all_fail(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                return subprocess.CompletedProcess(cmd, 1, "", "registry down")

            with self.assertRaisesRegex(RuntimeError, r"after 2 attempts"):
                pull_playwright_image(
                    root,
                    cache_image=cache_image,
                    retries=2,
                    retry_delay=0.0,
                    runner=run_all_fail,
                    sleeper=lambda _: None,
                )

            # 6. Resolve prefers local digest-pinned mirror, falls back to upstream pinned ref.
            def inspect_mirror_present(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                return subprocess.CompletedProcess(cmd, 0 if cmd[-1] == mirror_ref else 1, "", "")

            self.assertEqual(
                resolve_playwright_image(root, cache_image=cache_image, runner=inspect_mirror_present),
                mirror_ref,
            )

            def inspect_none(cmd: list[str]) -> subprocess.CompletedProcess[str]:
                return subprocess.CompletedProcess(cmd, 1, "", "")

            self.assertEqual(
                resolve_playwright_image(root, cache_image=cache_image, runner=inspect_none),
                upstream_ref,
            )

            # 7. Version mismatch between package-lock.json and config/ci/playwright-image.json fails closed.
            (root / "package-lock.json").write_text(
                json.dumps({"packages": {"node_modules/@playwright/test": {"version": "1.99.0"}}}) + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, r"1\.99\.0"):
                read_pinned_playwright(root)


class WorkflowRunnerTopologyTest(unittest.TestCase):
    def test_zero_npx_playwright_run_server_across_all_workflows(self) -> None:
        compose_override = (REPO_ROOT / "test-host/compose.override.yaml").read_text(encoding="utf-8")
        self.assertRegex(
            compose_override,
            re.compile(r"^\s+image:\s*\$\{IMAGES_PREFIX:-\}app-php-dev\s*$", re.MULTILINE),
            "compose.override.yaml uses app-php-dev so tagging the prebuilt image avoids any compose rebuild",
        )
        self.assertRegex(
            compose_override,
            re.compile(r"^\s+target:\s*frankenphp_dev\s*$", re.MULTILINE),
            "compose.override.yaml builds the frankenphp_dev target",
        )
        self.assertRegex(
            compose_override,
            re.compile(r"""^\s+-\s*['"]?\.\./:/app['"]?\s*$""", re.MULTILINE),
            "compose.override.yaml bind-mounts the repository at /app",
        )
        self.assertRegex(
            compose_override,
            re.compile(r"^\s+working_dir:\s*/app/test-host\s*$", re.MULTILINE),
            "compose.override.yaml sets working_dir to /app/test-host",
        )
        self.assertRegex(
            compose_override,
            re.compile(r"""^\s+SERVER_ROOT:\s*['"]?/app/test-host/public['"]?\s*$""", re.MULTILINE),
            "compose.override.yaml sets SERVER_ROOT to /app/test-host/public",
        )
        for name in ("ci.yml", "monthly.yml", "release-checks.yml"):
            text = (WORKFLOWS / name).read_text(encoding="utf-8")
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
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(
                text,
                r"npx\s+-y\s+[\"']?playwright@",
                f"{path.name} must not download playwright at runtime via npx -y",
            )

    def test_all_browser_jobs_use_readonly_node_modules_bind_mount_and_image_cache(self) -> None:
        targets = (
            ("ci.yml", "test-host"),
            ("release-checks.yml", "checks"),
            ("release-checks.yml", "engines"),
            ("monthly.yml", "browsers"),
        )
        for wf_name, job_id in targets:
            with self.subTest(workflow=wf_name, job=job_id):
                _, jobs = _load_workflow(wf_name)
                job = _job_map(jobs, job_id)

                # Prebuilt dev image pull is used on ci.yml (non-release refs) and monthly.yml;
                # release-checks.yml always builds frankenphp_dev locally rather than pulling a mutable tag.
                dev_step = _step_by_id(job, "dev-image")
                if wf_name == "release-checks.yml":
                    self.assertIsNone(dev_step, f"{wf_name}/{job_id} must build frankenphp_dev locally, not pull mutable dev tag")
                    for local_id in ("buildx", "image"):
                        step = _step_by_id(job, local_id)
                        self.assertIsNotNone(step, f"{wf_name}/{job_id} retains unconditional {local_id} step")
                        assert step is not None
                        self.assertEqual(_scalar(step, "if"), "", f"{wf_name}/{job_id} {local_id} must not be gated on dev-image")
                else:
                    self.assertIsNotNone(dev_step, f"{wf_name}/{job_id} pulls prebuilt dev image")
                    assert dev_step is not None
                    dev_run = _scalar(dev_step, "run")
                    self.assertIn("image_cache.py", dev_run)
                    self.assertIn("pull-dev", dev_run)
                    self.assertIn("--target-tag app-php-dev", dev_run)
                    self.assertIn("-I -S -B", dev_run)
                    if wf_name == "ci.yml":
                        dev_if = _scalar(dev_step, "if")
                        self.assertIn("refs/heads/main", dev_if)
                        self.assertIn("refs/heads/release/", dev_if)
                        self.assertIn("github.base_ref != 'main'", dev_if)
                    elif wf_name == "monthly.yml":
                        dev_if = _scalar(dev_step, "if")
                        self.assertIn("github.base_ref != 'main'", dev_if)

                    for fallback_id in ("buildx", "image"):
                        fb = _step_by_id(job, fallback_id)
                        self.assertIsNotNone(fb, f"{wf_name}/{job_id} retains {fallback_id} fallback step")
                        assert fb is not None
                        self.assertIn("steps.dev-image.outputs.hit != 'true'", _scalar(fb, "if"))

                start_step = _step_by_id(job, "start")
                self.assertIsNotNone(start_step, f"{wf_name}/{job_id} starts compose host")
                assert start_step is not None
                self.assertIn("docker compose up --wait --no-build", _scalar(start_step, "run"))

                # Background Playwright pull via background.py + image_cache.py.
                pull_step = _step_by_id(job, "pull")
                self.assertIsNotNone(pull_step, f"{wf_name}/{job_id} starts background Playwright pull")
                assert pull_step is not None
                pull_run = _scalar(pull_step, "run")
                self.assertIn("background.py", pull_run)
                self.assertIn("image_cache.py", pull_run)
                self.assertIn("pull-playwright", pull_run)
                self.assertIn("-I -S -B", pull_run)

                # Install step waits for background pull and falls back via image_cache.py.
                install_step = _step_by_id(job, "install")
                self.assertIsNotNone(install_step)
                assert install_step is not None
                install_run = _scalar(install_step, "run")
                self.assertIn("background.py", install_run)
                self.assertIn("wait playwright-image", install_run)
                self.assertIn("pull-playwright", install_run)

                # Browser server bind-mounts host node_modules readonly and runs local CLI.
                server_step = _step_by_id(job, "browser-server")
                self.assertIsNotNone(server_step, f"{wf_name}/{job_id} starts bind-mounted browser server")
                assert server_step is not None
                server_run = _scalar(server_step, "run")
                self.assertIn("resolve-playwright", server_run)
                self.assertIn("target=/opt/browser/node_modules,readonly", server_run)
                self.assertIn("node /opt/browser/node_modules/playwright/cli.js run-server", server_run)
                self.assertNotIn("npx -y", server_run)

    def test_ci_cache_job_publishes_dev_image_and_mirrors_playwright(self) -> None:
        _, jobs = _load_workflow("ci.yml")
        cache_job = _job_map(jobs, "cache")
        self.assertEqual(_scalar(cache_job, "runs-on"), "ubuntu-24.04", "cache must build linux/amd64 images")

        steps = _steps_of(cache_job)
        idx_by_id = {_scalar(step, "id"): idx for idx, step in enumerate(steps) if _scalar(step, "id")}

        dev_step = _step_by_id(cache_job, "dev-image")
        self.assertIsNotNone(dev_step)
        assert dev_step is not None
        self.assertIn("image_cache.py", _scalar(dev_step, "run"))
        self.assertIn("dev-tag", _scalar(dev_step, "run"))

        # Bake evaluates repository Compose files BEFORE docker login ghcr.io so the packages: write token
        # never sits in ~/.docker/config.json while Compose files or Dockerfile RUN layers execute.
        build_step = _step_by_id(cache_job, "build")
        self.assertIsNotNone(build_step, "cache job has pre-login build step")
        assert build_step is not None
        self.assertTrue(_scalar(build_step, "uses").startswith("docker/bake-action@"))
        build_with = mapping_get(build_step, "with")
        self.assertIsInstance(build_with, MappingNode)
        assert isinstance(build_with, MappingNode)
        self.assertEqual(_scalar(build_with, "targets"), "php")
        build_set = _scalar(build_with, "set")
        self.assertIn("php.platform=linux/amd64", build_set)
        self.assertIn("php.output=type=cacheonly", build_set)
        self.assertIn("php.cache-from=type=registry,ref=${{ steps.cache.outputs.image }}:${{ github.ref_name }}", build_set)
        self.assertNotIn("cache-to=", build_set)
        self.assertNotIn("type=registry\n", f"{build_set}\n")

        registry_step = _step_by_id(cache_job, "registry")
        self.assertIsNotNone(registry_step, "cache job logs into ghcr.io after build")
        assert registry_step is not None
        self.assertIn("docker login ghcr.io", _scalar(registry_step, "run"))
        self.assertLess(
            idx_by_id["build"],
            idx_by_id["registry"],
            "Bake must evaluate test-host/compose*.yaml before docker login ghcr.io",
        )

        # Post-login push runs docker buildx build directly against test-host/Dockerfile (no Compose files, no secrets/ssh).
        push_step = _step_by_id(cache_job, "push")
        self.assertIsNotNone(push_step, "cache job has post-login push step")
        assert push_step is not None
        self.assertEqual(_scalar(push_step, "uses"), "", "post-login push does not invoke bake-action")
        self.assertLess(idx_by_id["registry"], idx_by_id["push"], "push runs after registry login")
        push_env = mapping_get(push_step, "env")
        self.assertIsInstance(push_env, MappingNode)
        assert isinstance(push_env, MappingNode)
        self.assertEqual(_scalar(push_env, "CACHE_IMAGE"), "${{ steps.cache.outputs.image }}")
        self.assertEqual(_scalar(push_env, "DEV_TAG"), "${{ steps.dev-image.outputs.tag }}")
        self.assertEqual(_scalar(push_env, "REF_NAME"), "${{ github.ref_name }}")
        push_run = _scalar(push_step, "run")
        self.assertIn("docker buildx build", push_run)
        self.assertIn("--platform linux/amd64", push_run)
        self.assertIn("--file test-host/Dockerfile", push_run)
        self.assertIn("--target frankenphp_dev", push_run)
        self.assertIn('--tag "${CACHE_IMAGE}:${DEV_TAG}"', push_run)
        self.assertIn("--output type=registry", push_run)
        self.assertIn('"--cache-to=type=registry,ref=${CACHE_IMAGE}:${REF_NAME},mode=max,image-manifest=true,oci-mediatypes=true,ignore-error=true"', push_run)
        for forbidden in ("compose.yaml", "compose.override.yaml", "--secret", "--ssh", "--build-context"):
            self.assertNotIn(forbidden, push_run, f"post-login push must not reference {forbidden}")

        mirror_step = _step_by_id(cache_job, "mirror-playwright")
        self.assertIsNotNone(mirror_step)
        assert mirror_step is not None
        self.assertLess(idx_by_id["registry"], idx_by_id["mirror-playwright"])
        mirror_run = _scalar(mirror_step, "run")
        self.assertIn("image_cache.py", mirror_run)
        self.assertIn("mirror-playwright", mirror_run)
        self.assertIn("-I -S -B", mirror_run)

        logout_idx = next((idx for idx, step in enumerate(steps) if "docker logout ghcr.io" in _scalar(step, "run")), -1)
        self.assertGreater(logout_idx, idx_by_id["push"], "cache job logs out after push")
        self.assertGreater(logout_idx, idx_by_id["mirror-playwright"], "cache job logs out after mirror-playwright")
        self.assertEqual(_scalar(steps[logout_idx], "if"), "always()", "logout runs even on failure")

    def test_with_playwright_browser_uses_image_cache_with_isolated_python(self) -> None:
        script = (REPO_ROOT / "tools/ci/with-playwright-browser.sh").read_text(encoding="utf-8")
        self.assertIn("python3 -I -S -B", script)
        self.assertIn("tools/ci/image_cache.py", script)
        self.assertIn("pull-playwright", script)
        self.assertIn("resolve-playwright", script)
        self.assertIn("target=/opt/browser/node_modules,readonly", script)

    def test_lint_kit_consolidated_onto_one_runner_with_isolated_dirs_and_independent_failures(self) -> None:
        _, jobs = _load_workflow("ci.yml")
        lint_job = _job_map(jobs, "lint-kit")
        self.assertIsNone(mapping_get(lint_job, "strategy"), "lint-kit runs locked + minimum on 1 runner without a matrix")

        steps_by_id = {_scalar(s, "id"): s for s in _steps_of(lint_job) if _scalar(s, "id")}
        for required_id in ("locked-install", "locked-lint", "minimum-install", "minimum-lint"):
            self.assertIn(required_id, steps_by_id, f"lint-kit has step {required_id}")

        self.assertIn("toolkit-locked", _scalar(steps_by_id["locked-install"], "run"))
        self.assertIn("toolkit-minimum", _scalar(steps_by_id["minimum-install"], "run"))
        self.assertIn("!cancelled()", _scalar(steps_by_id["minimum-install"], "if"))
        self.assertIn("!cancelled()", _scalar(steps_by_id["minimum-lint"], "if"))
        self.assertNotIn("locked-lint", _scalar(steps_by_id["minimum-install"], "if"))

    def test_php_and_runtime_export_consolidated_onto_one_runner(self) -> None:
        _, jobs = _load_workflow("ci.yml")
        self.assertIsNone(mapping_get(jobs, "runtime-export"), "separate runtime-export job removed")
        php_job = _job_map(jobs, "php")
        php_if = _scalar(php_job, "if")
        self.assertIn("needs.changes.outputs.php == 'run'", php_if)
        self.assertIn("needs.changes.outputs.runtime-export == 'run'", php_if)

        outputs = mapping_get(php_job, "outputs")
        self.assertIsInstance(outputs, MappingNode)
        assert isinstance(outputs, MappingNode)
        self.assertEqual(_scalar(outputs, "php"), "${{ steps.summary.outputs.php }}")
        self.assertEqual(_scalar(outputs, "runtime-export"), "${{ steps.summary.outputs.runtime-export }}")

        result_job = _job_map(jobs, "result")
        result_needs = mapping_get(result_job, "needs")
        self.assertIsInstance(result_needs, SequenceNode)
        assert isinstance(result_needs, SequenceNode)
        needed_ids = [item.value for item in result_needs.value if isinstance(item, ScalarNode)]
        self.assertIn("php", needed_ids)
        self.assertNotIn("runtime-export", needed_ids)

    def test_arm64_runner_assignments_preserve_x86_64_for_architecture_sensitive_jobs(self) -> None:
        expected_runners: dict[str, dict[str, str]] = {
            "ci.yml": {
                "start": "ubuntu-24.04-arm",
                "changes": "ubuntu-24.04-arm",
                "quick": "ubuntu-24.04",
                "lint-kit": "ubuntu-24.04-arm",
                "importmap": "ubuntu-24.04-arm",
                "php": "ubuntu-24.04-arm",
                "static-site": "ubuntu-24.04",
                "fresh-install": "ubuntu-24.04-arm",
                "docker-install": "ubuntu-24.04",
                "cache": "ubuntu-24.04",
                "test-host": "ubuntu-24.04",
                "result": "ubuntu-24.04-arm",
                "engines-issue": "ubuntu-24.04-arm",
            },
            "release-checks.yml": {
                "start": "ubuntu-24.04-arm",
                "changed": "ubuntu-24.04-arm",
                "release-plan": "ubuntu-24.04-arm",
                "checks": "ubuntu-24.04",
                "engines": "ubuntu-24.04",
                "complete": "ubuntu-24.04-arm",
                "verdict": "ubuntu-24.04-arm",
                "issue": "ubuntu-24.04-arm",
            },
            "monthly.yml": {
                "start": "ubuntu-24.04-arm",
                "eligible": "ubuntu-24.04-arm",
                "php": "ubuntu-24.04-arm",
                "browsers": "ubuntu-24.04",
                "report": "ubuntu-24.04-arm",
            },
            "audit.yml": {
                "start": "ubuntu-24.04-arm",
                "npm-audit": "ubuntu-24.04-arm",
                "composer-audit": "ubuntu-24.04-arm",
                "importmap-audit": "ubuntu-24.04-arm",
            },
            "release.yml": {
                "check": "ubuntu-24.04",
                "release": "ubuntu-24.04-arm",
                "sync-dev": "ubuntu-24.04-arm",
            },
            "metadata.yml": {
                "mentions": "ubuntu-24.04-arm",
            },
        }
        for wf_name, mapping in expected_runners.items():
            _, jobs = _load_workflow(wf_name)
            for job_id, expected_runner in mapping.items():
                job = _job_map(jobs, job_id)
                self.assertEqual(
                    _scalar(job, "runs-on"),
                    expected_runner,
                    f"{wf_name}/{job_id}: expected runs-on={expected_runner}",
                )

    def test_all_python_invocations_of_image_cache_and_background_use_isolated_flags(self) -> None:
        for wf_name in ("ci.yml", "release-checks.yml", "monthly.yml"):
            text = (WORKFLOWS / wf_name).read_text(encoding="utf-8")
            for line_no, line in enumerate(text.splitlines(), 1):
                for script_name in ("image_cache.py", "background.py"):
                    if script_name in line and ("python3" in line or "$py_bin" in line):
                        self.assertIn(
                            "-I -S -B",
                            line,
                            f".github/workflows/{wf_name}:{line_no} invokes {script_name} without -I -S -B: {line.strip()}",
                        )


if __name__ == "__main__":
    unittest.main()
