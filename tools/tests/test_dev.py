"""Unit and CLI tests for ./tools/dev and tools/lib/dev.py.

Run: python3 -B -m unittest tools/tests/test_dev.py
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

from tools.lib.commit_msg import MANAGED_HOOK_HEADER
from tools.lib.dev import CommandSpec, DevContext, main
from tools.lib.doctor import CommandResult
from tools.lib.kit import REPO_ROOT, read_utf8

DEV_SCRIPT = REPO_ROOT / "tools" / "dev"


def _isolated_git_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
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
    gh = repo_dir / ".github"
    gh.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / ".github" / "mention-allowlist", gh / "mention-allowlist")
    shutil.copy2(REPO_ROOT / ".github" / "ai-credits", gh / "ai-credits")


def _make_dev_context(
    *,
    repo_root: Path = Path("/virtual-repo"),
    present_bins: set[str] | None = None,
    existing_files: set[str] | None = None,
    existing_dirs: set[str] | None = None,
    recipes: list[str] | None = None,
    tracked_by_pattern: Mapping[tuple[str, ...], list[str]] | None = None,
    docker_running: bool = False,
    capture_map: Mapping[tuple[str, ...], CommandResult] | None = None,
    file_texts: Mapping[str, str] | None = None,
    run_exit_codes: Mapping[tuple[str, ...], int] | None = None,
) -> tuple[DevContext, list[CommandSpec]]:
    executed: list[CommandSpec] = []
    bins = set(present_bins) if present_bins is not None else {"php", "composer", "docker", "npm", "npx", "mago"}
    files = set(existing_files) if existing_files is not None else {
        "mago.toml",
        "website/mago.toml",
        "website/vendor/bin/phpunit",
        "test-host/vendor/autoload.php",
        "test-host/vendor/bin/mate",
        "tools/ci/phpstan/vendor/bin/phpstan",
        "tools/sync-test-host",
        "tools/tests/sync-test-host.sh",
        "node_modules/@playwright/test/package.json",
    }
    dirs = set(existing_dirs) if existing_dirs is not None else {
        "alert/templates",
        "attributes/src",
        "data-table/src",
        "data-table/templates",
    }
    recipe_list = list(recipes) if recipes is not None else ["alert", "attributes", "data-table"]
    tracked = dict(tracked_by_pattern) if tracked_by_pattern is not None else {
        ("*.php", ":(exclude)website/**", "test-host/bin/console", "test-host/bin/phpunit", "tools/sync-test-host"): [
            "attributes/src/UXor/Attributes/SafeAttributesExtension.php",
            "tools/sync-test-host",
        ],
        ("website/*.php", "website/bin/build"): ["website/bin/build", "website/src/Site.php"],
    }
    captures = dict(capture_map) if capture_map is not None else {}
    texts = dict(file_texts) if file_texts is not None else {"mago.toml": 'version = "1.61.0"\n'}
    exit_codes = dict(run_exit_codes) if run_exit_codes is not None else {}

    def _rel(path: Path) -> str | None:
        try:
            return path.relative_to(repo_root).as_posix()
        except ValueError:
            return None

    def _run(spec: CommandSpec, _env: Mapping[str, str]) -> int:
        executed.append(spec)
        return exit_codes.get(spec.argv, 0)

    def _capture(argv: Sequence[str], _cwd: Path | None = None, _timeout: float = 5.0) -> CommandResult:
        return captures.get(tuple(argv), CommandResult(1, "", ""))

    ctx = DevContext(
        repo_root=repo_root,
        env={},
        which=lambda name: f"/usr/bin/{name}" if name in bins else None,
        is_file=lambda p: (_rel(p) in files) if _rel(p) is not None else False,
        is_dir=lambda p: (_rel(p) in dirs) if _rel(p) is not None else False,
        read_text=lambda p: texts.get(_rel(p) or ""),
        list_recipes=lambda _r: list(recipe_list),
        list_tracked_files=lambda _r, pats: list(tracked.get(tuple(pats), [])),
        is_docker_php_running=lambda _r: docker_running,
        run_command=_run,
        capture_cmd=_capture,
    )
    return ctx, executed


class DevCliTest(unittest.TestCase):
    def test_entrypoint_is_executable_with_isolated_python_shebang(self) -> None:
        first_line = read_utf8(DEV_SCRIPT).split("\n", 1)[0]
        self.assertEqual(first_line, "#!/usr/bin/env -S python3 -I -S -B")
        mode = DEV_SCRIPT.stat().st_mode
        self.assertTrue(bool(mode & stat.S_IXUSR), "tools/dev must be executable")

    def test_help_and_usage_errors(self) -> None:
        for args in (["--help"], ["-h"], ["help"]):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(main(args, stdout=out, stderr=err), 0)
            self.assertIn("Usage: tools/dev", out.getvalue())

        for bad_args, expected in (
            ([], "Missing subcommand"),
            (["no-such-cmd"], "Unknown subcommand 'no-such-cmd'"),
            (["bootstrap", "--for=bogus"], "Invalid --for track 'bogus'"),
            (["hooks", "bogus"], "Unknown hooks action 'bogus'"),
            (["hooks", "uninstall", "--force"], "--force is only supported with 'hooks install'"),
            (["hooks", "status", "--force"], "--force is only supported with 'hooks install'"),
        ):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(main(bad_args, stdout=out, stderr=err), 64)
            self.assertIn(expected, err.getvalue())

    def test_bootstrap_plans_exact_track_dependencies(self) -> None:
        ctx, executed = _make_dev_context()

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["--dry-run", "bootstrap", "--for=docs"], ctx=ctx, stdout=out, stderr=err), 0)
        self.assertEqual(
            out.getvalue().strip().splitlines(),
            ["composer install --working-dir=website --no-interaction --no-progress"],
        )
        self.assertEqual(executed, [])

        out = io.StringIO()
        self.assertEqual(main(["bootstrap", "--for=recipe", "--print"], ctx=ctx, stdout=out, stderr=err), 0)
        self.assertEqual(
            out.getvalue().strip().splitlines(),
            [
                "composer install --working-dir=website --no-interaction --no-progress",
                "php tools/sync-test-host",
                "composer install --working-dir=test-host --no-interaction --no-progress",
                "(cd test-host && php bin/console tailwind:build)",
            ],
        )

        out = io.StringIO()
        self.assertEqual(main(["--dry-run", "bootstrap", "--for=php"], ctx=ctx, stdout=out, stderr=err), 0)
        lines = out.getvalue().strip().splitlines()
        self.assertIn(
            "composer install --working-dir=tools/ci/phpstan --no-interaction --no-progress --no-plugins --no-scripts",
            lines,
        )
        self.assertIn("(cd test-host && php bin/console cache:warmup --env=test)", lines)
        self.assertNotIn("npm ci", lines)

        out = io.StringIO()
        self.assertEqual(main(["--dry-run", "bootstrap", "--for=e2e"], ctx=ctx, stdout=out, stderr=err), 0)
        self.assertEqual(out.getvalue().strip().splitlines(), ["npm ci"])

        out = io.StringIO()
        self.assertEqual(main(["--dry-run", "bootstrap"], ctx=ctx, stdout=out, stderr=err), 0)
        all_lines = out.getvalue().strip().splitlines()
        self.assertIn("npm ci", all_lines)
        self.assertIn("(cd test-host && php bin/console tailwind:build)", all_lines)
        self.assertIn(
            "composer install --working-dir=tools/ci/phpstan --no-interaction --no-progress --no-plugins --no-scripts",
            all_lines,
        )

    def test_up_and_down_wrap_test_host_compose_stack(self) -> None:
        ctx, executed = _make_dev_context()
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["up", "--build"], ctx=ctx, stdout=out, stderr=err), 0)
        self.assertEqual(
            [(spec.cwd.name if spec.cwd else "", spec.argv) for spec in executed],
            [
                ("test-host", ("docker", "compose", "up", "--wait", "--build")),
                ("test-host", ("docker", "compose", "exec", "-T", "php", "php", "../tools/sync-test-host")),
                ("test-host", ("docker", "compose", "exec", "-T", "php", "bin/console", "tailwind:build")),
            ],
        )

        executed.clear()
        self.assertEqual(main(["down", "-v"], ctx=ctx, stdout=out, stderr=err), 0)
        self.assertEqual(
            [(spec.cwd.name if spec.cwd else "", spec.argv) for spec in executed],
            [("test-host", ("docker", "compose", "down", "-v"))],
        )

    def test_php_and_phpstan_run_full_suite_and_guard_missing_deps(self) -> None:
        ctx, executed = _make_dev_context()
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["php"], ctx=ctx, stdout=out, stderr=err), 0)
        argvs = [spec.argv for spec in executed]
        self.assertIn(("composer", "validate", "--no-check-publish", "--strict"), argvs)
        self.assertIn(("php", "tools/sync-test-host"), argvs)
        self.assertIn(("php", "bin/console", "tailwind:build"), argvs)
        self.assertIn(("bash", "tools/tests/sync-test-host.sh"), argvs)
        self.assertIn(("php", "-l", "-f", "attributes/src/UXor/Attributes/SafeAttributesExtension.php"), argvs)
        self.assertIn(("php", "bin/console", "lint:twig", "templates", "../alert/templates", "../data-table/templates"), argvs)
        self.assertIn(("php", "bin/phpunit"), argvs)
        phpunit_spec = next(spec for spec in executed if spec.argv == ("php", "bin/phpunit"))
        self.assertEqual(phpunit_spec.env_overrides.get("CREATE_SNAPSHOTS"), "false")
        phpstan_spec = next(spec for spec in executed if spec.argv[0].endswith("phpstan"))
        self.assertIn("--", phpstan_spec.argv)
        dash_idx = phpstan_spec.argv.index("--")
        self.assertEqual(
            phpstan_spec.argv[dash_idx + 1 :],
            ("attributes/src", "data-table/src", "test-host/src/DataTable", "test-host/tests"),
        )

        # Missing PHPStan produces clear bootstrap hint.
        ctx_no_stan, _ = _make_dev_context(existing_files={"test-host/vendor/autoload.php"})
        err_stan = io.StringIO()
        self.assertEqual(main(["phpstan"], ctx=ctx_no_stan, stdout=io.StringIO(), stderr=err_stan), 1)
        self.assertIn("./tools/dev bootstrap --for=php", err_stan.getvalue())

    def test_mago_supports_root_website_custom_args_and_missing_binary_hint(self) -> None:
        ctx, executed = _make_dev_context()
        self.assertEqual(main(["mago"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertEqual(
            [(spec.cwd, spec.argv) for spec in executed],
            [
                (Path("/virtual-repo"), ("mago", "lint")),
                (Path("/virtual-repo"), ("mago", "analyze")),
            ],
        )

        executed.clear()
        self.assertEqual(main(["mago", "website"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertEqual(
            [(spec.cwd, spec.argv) for spec in executed],
            [
                (Path("/virtual-repo/website"), ("mago", "lint")),
                (Path("/virtual-repo/website"), ("mago", "analyze")),
            ],
        )

        executed.clear()
        self.assertEqual(main(["mago", "--", "lint", "--fix"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertEqual([(spec.cwd, spec.argv) for spec in executed], [(Path("/virtual-repo"), ("mago", "lint", "--fix"))])

        executed.clear()
        self.assertEqual(
            main(["mago", "website", "--", "--reporting-format=short"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()),
            0,
        )
        self.assertEqual(
            [(spec.cwd, spec.argv) for spec in executed],
            [
                (Path("/virtual-repo/website"), ("mago", "lint", "--reporting-format=short")),
                (Path("/virtual-repo/website"), ("mago", "analyze", "--reporting-format=short")),
            ],
        )

        # Missing mago binary prints clear install hint citing mago.toml version.
        ctx_no_mago, _ = _make_dev_context(present_bins={"php"})
        err_out = io.StringIO()
        self.assertEqual(main(["mago"], ctx=ctx_no_mago, stdout=io.StringIO(), stderr=err_out), 1)
        self.assertIn("1.61.0", err_out.getvalue())
        self.assertIn("https://mago.carthage.software", err_out.getvalue())

    def test_mate_auto_routes_docker_without_tty_and_falls_back_to_native(self) -> None:
        # Container running: routes via docker compose exec -T (never -t) and prints zero stdout preamble.
        ctx_docker, exec_docker = _make_dev_context(docker_running=True)
        out_docker, err_docker = io.StringIO(), io.StringIO()
        self.assertEqual(main(["mate", "serve"], ctx=ctx_docker, stdout=out_docker, stderr=err_docker), 0)
        self.assertEqual(out_docker.getvalue(), "", "mate serve must not emit stray stdout preamble")
        self.assertEqual(err_docker.getvalue(), "")
        self.assertEqual(len(exec_docker), 1)
        self.assertEqual(exec_docker[0].cwd, Path("/virtual-repo/test-host"))
        self.assertEqual(exec_docker[0].argv, ("docker", "compose", "exec", "-T", "php", "vendor/bin/mate", "serve"))
        self.assertNotIn("-t", exec_docker[0].argv)

        # Container not running: falls back cleanly to native php vendor/bin/mate in test-host/.
        ctx_native, exec_native = _make_dev_context(docker_running=False)
        out_native = io.StringIO()
        self.assertEqual(main(["mate", "tools:list"], ctx=ctx_native, stdout=out_native, stderr=io.StringIO()), 0)
        self.assertEqual(out_native.getvalue(), "")
        self.assertEqual(exec_native[0].cwd, Path("/virtual-repo/test-host"))
        self.assertEqual(exec_native[0].argv, ("php", "vendor/bin/mate", "tools:list"))

        # Neither container nor native mate installed: fails with clear hint.
        ctx_missing, _ = _make_dev_context(docker_running=False, existing_files=set())
        err_missing = io.StringIO()
        self.assertEqual(main(["mate", "tools:list"], ctx=ctx_missing, stdout=io.StringIO(), stderr=err_missing), 1)
        self.assertIn("./tools/dev up", err_missing.getvalue())

    def test_lint_kit_site_and_e2e_commands(self) -> None:
        ctx, executed = _make_dev_context()

        self.assertEqual(main(["lint-kit", "--fast"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertEqual(executed[-1].argv, ("./tools/check", "--fast"))

        executed.clear()
        self.assertEqual(main(["site", "--out", "/tmp/custom-site"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertIn(("php", "-l", "-f", "website/bin/build"), [spec.argv for spec in executed])
        self.assertIn(("vendor/bin/phpunit",), [spec.argv for spec in executed])
        self.assertIn(
            ("bash", "tools/build-static.sh", "/tmp/custom-site", "--website-only", "--base-path=/uxor"),
            [spec.argv for spec in executed],
        )

        executed.clear()
        self.assertEqual(main(["e2e", "--project=smoke", "--workers=2"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertEqual(executed[-1].argv, ("npx", "--no-install", "playwright", "test", "--project=smoke", "--workers=2"))

        ctx_no_nm, _ = _make_dev_context(existing_files=set())
        err_nm = io.StringIO()
        self.assertEqual(main(["e2e"], ctx=ctx_no_nm, stdout=io.StringIO(), stderr=err_nm), 1)
        self.assertIn("./tools/dev bootstrap --for=e2e", err_nm.getvalue())

    def test_direct_loading_compatibility_omits_retired_sync_test_host_when_absent(self) -> None:
        files_without_sync = {
            "mago.toml",
            "website/mago.toml",
            "website/vendor/bin/phpunit",
            "test-host/vendor/autoload.php",
            "test-host/vendor/bin/mate",
            "tools/ci/phpstan/vendor/bin/phpstan",
            "node_modules/@playwright/test/package.json",
        }
        tracked = {
            ("*.php", ":(exclude)website/**", "test-host/bin/console", "test-host/bin/phpunit"): [
                "attributes/src/UXor/Attributes/SafeAttributesExtension.php",
                "test-host/bin/console",
            ],
        }
        ctx, executed = _make_dev_context(existing_files=files_without_sync, tracked_by_pattern=tracked)

        # bootstrap omits tools/sync-test-host
        out = io.StringIO()
        self.assertEqual(main(["--dry-run", "bootstrap", "--for=recipe"], ctx=ctx, stdout=out, stderr=io.StringIO()), 0)
        self.assertNotIn("sync-test-host", out.getvalue())

        # up omits docker compose exec php ../tools/sync-test-host
        self.assertEqual(main(["up"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        self.assertEqual(
            [spec.argv for spec in executed],
            [
                ("docker", "compose", "up", "--wait"),
                ("docker", "compose", "exec", "-T", "php", "bin/console", "tailwind:build"),
            ],
        )

        # php omits tools/sync-test-host and tools/tests/sync-test-host.sh and excludes sync-test-host from php -l
        executed.clear()
        self.assertEqual(main(["php"], ctx=ctx, stdout=io.StringIO(), stderr=io.StringIO()), 0)
        argvs = [spec.argv for spec in executed]
        self.assertFalse(any("sync-test-host" in " ".join(argv) for argv in argvs), argvs)
        self.assertIn(("php", "bin/console", "tailwind:build"), argvs)
        self.assertIn(("php", "-l", "-f", "attributes/src/UXor/Attributes/SafeAttributesExtension.php"), argvs)
        self.assertIn(("php", "bin/phpunit"), argvs)

    def test_repo_mago_configs_exist_for_root_and_website(self) -> None:
        root_cfg = REPO_ROOT / "mago.toml"
        web_cfg = REPO_ROOT / "website" / "mago.toml"
        self.assertTrue(root_cfg.is_file(), "root mago.toml must exist")
        self.assertTrue(web_cfg.is_file(), "website/mago.toml must exist for ./tools/dev mago website")
        if tomllib is not None:
            root_data = tomllib.loads(read_utf8(root_cfg))
            web_data = tomllib.loads(read_utf8(web_cfg))
            self.assertEqual(root_data["version"], "1.61.0")
            self.assertIn("tools/kit", root_data["source"]["paths"])
            self.assertEqual(web_data["version"], "1.61.0")
            self.assertEqual(web_data["php-version"], "8.4")
            self.assertEqual(web_data["source"]["paths"], ["bin/build", "src", "tests"])
            self.assertEqual(web_data["source"]["includes"], ["vendor", "../tools/kit"])
            self.assertEqual(web_data["source"]["excludes"], ["vendor/composer/**"])

    def test_hooks_install_status_and_uninstall_in_real_temp_git_repo(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-dev-hooks-")
        self.addCleanup(tmp.cleanup)
        repo_dir = Path(tmp.name)
        env = _isolated_git_env()
        subprocess.run(["git", "init", "-q"], cwd=repo_dir, env=env, check=True)
        _copy_policy_files(repo_dir)

        real_ctx = DevContext(repo_root=repo_dir, env=env)
        hook_file = repo_dir / ".git" / "hooks" / "commit-msg"

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "status"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertIn("not installed", out.getvalue())

        # Dry-run install must not create the hook file.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "install", "--dry-run"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertFalse(hook_file.exists())

        # Install writes a self-contained executable hook into .git/hooks/commit-msg and never sets core.hooksPath.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "install"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertTrue(hook_file.is_file())
        self.assertEqual(stat.S_IMODE(hook_file.stat().st_mode), 0o755)
        self.assertIn(MANAGED_HOOK_HEADER, hook_file.read_text(encoding="utf-8"))
        cfg = subprocess.run(
            ["git", "config", "--get", "core.hooksPath"],
            cwd=repo_dir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(cfg.returncode, 0, "hooks install must never set core.hooksPath")

        # Status reports installed uxor-managed-hook.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertIn("installed", out.getvalue())
        self.assertIn("uxor-managed-hook: commit-msg v1", out.getvalue())

        # Re-installing over an existing UXor-managed hook succeeds idempotently without --force.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "install"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertTrue(hook_file.is_file())

        # Uninstall removes only the UXor-managed hook.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "uninstall"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertIn("Uninstalled", out.getvalue())
        self.assertFalse(hook_file.exists())

        # Idempotent uninstall when already absent.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "uninstall"], ctx=real_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertIn("not installed", out.getvalue())

    def test_hooks_refuse_and_preserve_custom_local_and_global_hooks_path_and_unrelated_hooks(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-dev-hooks-guard-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)

        # 1. Local core.hooksPath is refused on install, install --force, and uninstall (left completely untouched).
        local_repo = base / "local-repo"
        local_repo.mkdir()
        custom_dir = base / "local-custom-hooks"
        custom_dir.mkdir()
        custom_hook = custom_dir / "commit-msg"
        custom_hook.write_text("#!/bin/sh\necho local-custom\n", encoding="utf-8")
        custom_hook.chmod(0o755)
        env = _isolated_git_env()
        subprocess.run(["git", "init", "-q"], cwd=local_repo, env=env, check=True)
        subprocess.run(["git", "config", "core.hooksPath", str(custom_dir)], cwd=local_repo, env=env, check=True)
        _copy_policy_files(local_repo)
        local_ctx = DevContext(repo_root=local_repo, env=env)

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "status"], ctx=local_ctx, stdout=out, stderr=err), 0)
        self.assertIn("core.hooksPath", out.getvalue())

        for cmd in (["hooks", "install"], ["hooks", "install", "--force"], ["hooks", "uninstall"]):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(main(cmd, ctx=local_ctx, stdout=out, stderr=err), 1, f"{cmd} must refuse custom core.hooksPath")
            self.assertIn("core.hooksPath", err.getvalue())
            self.assertEqual(custom_hook.read_text(encoding="utf-8"), "#!/bin/sh\necho local-custom\n")
            cfg_val = subprocess.run(
                ["git", "config", "--get", "core.hooksPath"],
                cwd=local_repo,
                env=env,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            self.assertEqual(cfg_val, str(custom_dir))

        # 2. Inherited global core.hooksPath is refused on install, install --force, and uninstall.
        global_repo = base / "global-repo"
        global_repo.mkdir()
        global_hooks_dir = base / "global-custom-hooks"
        global_hooks_dir.mkdir()
        global_hook = global_hooks_dir / "commit-msg"
        global_hook.write_text("#!/bin/sh\necho global-custom\n", encoding="utf-8")
        global_hook.chmod(0o755)
        global_gitconfig = base / "global.gitconfig"
        global_gitconfig.write_text(f"[core]\n\thooksPath = {global_hooks_dir}\n", encoding="utf-8")
        global_env = _isolated_git_env({"GIT_CONFIG_GLOBAL": str(global_gitconfig)})
        subprocess.run(["git", "init", "-q"], cwd=global_repo, env=global_env, check=True)
        _copy_policy_files(global_repo)
        global_ctx = DevContext(repo_root=global_repo, env=global_env)

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "status"], ctx=global_ctx, stdout=out, stderr=err), 0)
        self.assertIn("core.hooksPath", out.getvalue())

        for cmd in (["hooks", "install"], ["hooks", "install", "--force"], ["hooks", "uninstall"]):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(main(cmd, ctx=global_ctx, stdout=out, stderr=err), 1, f"{cmd} must refuse global core.hooksPath")
            self.assertIn("core.hooksPath", err.getvalue())
            self.assertEqual(global_hook.read_text(encoding="utf-8"), "#!/bin/sh\necho global-custom\n")
            self.assertFalse((global_repo / ".git" / "hooks" / "commit-msg").exists())

        # 3. Existing non-UXor .git/hooks/commit-msg is refused on install (without --force) and uninstall.
        unrelated_repo = base / "unrelated-repo"
        unrelated_repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=unrelated_repo, env=env, check=True)
        _copy_policy_files(unrelated_repo)
        unrelated_hook = unrelated_repo / ".git" / "hooks" / "commit-msg"
        unrelated_body = "#!/bin/sh\necho third-party-hook\n"
        unrelated_hook.write_text(unrelated_body, encoding="utf-8")
        unrelated_hook.chmod(0o755)
        unrelated_ctx = DevContext(repo_root=unrelated_repo, env=env)

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "status"], ctx=unrelated_ctx, stdout=out, stderr=err), 0)
        self.assertIn("unrelated hook", out.getvalue())

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "install"], ctx=unrelated_ctx, stdout=out, stderr=err), 1)
        self.assertIn("--force", err.getvalue())
        self.assertEqual(unrelated_hook.read_text(encoding="utf-8"), unrelated_body)

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "uninstall"], ctx=unrelated_ctx, stdout=out, stderr=err), 1)
        self.assertIn("refusing to remove non-UXor hook", err.getvalue())
        self.assertEqual(unrelated_hook.read_text(encoding="utf-8"), unrelated_body)

        # --force replaces an unrelated hooks/commit-msg when core.hooksPath is not set.
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "install", "--force"], ctx=unrelated_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertIn(MANAGED_HOOK_HEADER, unrelated_hook.read_text(encoding="utf-8"))
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["hooks", "uninstall"], ctx=unrelated_ctx, stdout=out, stderr=err), 0, err.getvalue())
        self.assertFalse(unrelated_hook.exists())

    def test_subprocess_entrypoint_runs_dry_run_in_isolated_mode(self) -> None:
        env = {**os.environ, "PYTHONPATH": "/nonexistent-poison-dir"}
        proc = subprocess.run(
            [str(DEV_SCRIPT), "--dry-run", "bootstrap", "--for=docs"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            proc.stdout.strip(),
            "composer install --working-dir=website --no-interaction --no-progress",
        )


if __name__ == "__main__":
    unittest.main()
