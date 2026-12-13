"""Unit and CLI integration tests for tools/setup-agent and tools/lib/setup_agent.py.

Run: python3 -I -S -B -m unittest discover -s tools/tests -t . -p 'test_setup_agent.py'
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest

from tools.lib.kit import REPO_ROOT, loads_strict_json
from tools.lib.setup_agent import (
    AGY_MCP_CONFIG_REL,
    AGY_PLUGIN_MANIFEST_REL,
    DEFAULT_MATE_SERVER_NAME,
    DEFAULT_SERENA_COMMIT_SHA,
    DEFAULT_SERENA_GIT_REF,
    DEFAULT_SERENA_PHP_BACKEND,
    DEFAULT_SERENA_SERVER_NAME,
    GENERATED_PATHS,
    MATE_PINNED_FILES,
    MATE_WRAPPER_MODE,
    MATE_WRAPPER_PLACEHOLDER,
    SERENA_PROJECT_REL,
    SetupError,
    apply_plan,
    main,
    merge_json_mcp,
    merge_toml_mcp,
    plan_setup,
    render_snippets,
    resolve_mate_wrapper_path,
)
from tools.security_policy import generated_path_problems

_STUB_MATE_FILES: dict[str, str] = {
    "test-host/compose.yaml": "services:\n  php:\n    image: stub\n",
    "test-host/compose.override.yaml": "services:\n  php:\n    tty: true\n",
    "test-host/.env": "APP_ENV=dev\n",
    "test-host/composer.json": '{"name":"uxor/test-host"}\n',
    "test-host/composer.lock": '{"packages":[]}\n',
    "test-host/mate/config.php": "<?php return static function (): void {};\n",
    "test-host/mate/extensions.php": "<?php return [];\n",
}

_STUB_PHP_SH = """#!/usr/bin/env bash
set -euo pipefail
if [[ -n "${STUB_MARKER:-}" ]]; then
    printf 'executed\\n' > "$STUB_MARKER"
fi
exec python3 -I -S -B -c 'import json, os, sys; sys.stdout.write(json.dumps({"runtime": "php", "cwd": os.getcwd(), "argv": sys.argv[1:], "stdin": sys.stdin.read()}) + "\\n")' "$@"
"""

_STUB_DOCKER_RUNNING_SH = """#!/usr/bin/env bash
set -euo pipefail
if [[ -n "${STUB_MARKER:-}" ]]; then
    printf 'executed\\n' > "$STUB_MARKER"
fi
for arg in "$@"; do
    if [[ "$arg" == "ps" ]]; then
        printf 'php\\n'
        exit 0
    fi
done
exec python3 -I -S -B -c 'import json, os, sys; sys.stdout.write(json.dumps({"runtime": "docker", "cwd": os.getcwd(), "argv": sys.argv[1:], "stdin": sys.stdin.read()}) + "\\n")' "$@"
"""


def _extract_wrapper_python(wrapper_text: str) -> str:
    """Extract the embedded `-c` Python snippet from a generated mate-serve wrapper."""
    marker = "exec python3 -I -S -B -c "
    idx = wrapper_text.find(marker)
    if idx < 0:
        raise AssertionError("Wrapper script did not contain expected isolated python3 -I -S -B -c invocation")
    tokens = shlex.split(wrapper_text[idx:])
    c_idx = tokens.index("-c")
    return tokens[c_idx + 1]


class SetupAgentTest(unittest.TestCase):
    def _make_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-setup-agent-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name).resolve()

    def _install_stub_mate_files(self, root: Path, *, with_vendor_mate: bool = True) -> None:
        for rel, content in _STUB_MATE_FILES.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        if with_vendor_mate:
            mate_bin = root / "test-host" / "vendor" / "bin" / "mate"
            mate_bin.parent.mkdir(parents=True, exist_ok=True)
            mate_bin.write_text("#!/usr/bin/env php\n<?php\n", encoding="utf-8")
            os.chmod(mate_bin, 0o755)

    def _commit_all(self, root: Path, message: str = "init") -> str:
        subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message],
            cwd=root,
            check=True,
            capture_output=True,
        )
        proc = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip()

    def _make_git_root(
        self,
        *,
        with_mate_files: bool = True,
        with_commit: bool = True,
        with_vendor_mate: bool = True,
    ) -> Path:
        root = self._make_root()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
        if with_mate_files:
            self._install_stub_mate_files(root, with_vendor_mate=with_vendor_mate)
        if with_commit:
            if not with_mate_files:
                (root / "README.md").write_text("stub\n", encoding="utf-8")
            self._commit_all(root, "initial")
        return root

    def _make_stub_env(self, *, docker_running: bool = False, marker: Path | None = None) -> dict[str, str]:
        """Build a deterministic PATH with real bash/python3/git plus stub php (and optional stub docker)."""
        bin_dir = self._make_root() / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        for required in ("bash", "python3", "git"):
            exe = shutil.which(required)
            self.assertIsNotNone(exe, f"required host tool {required!r} not on PATH")
            os.symlink(exe, bin_dir / required)
        php_stub = bin_dir / "php"
        php_stub.write_text(_STUB_PHP_SH, encoding="utf-8")
        os.chmod(php_stub, 0o755)
        if docker_running:
            docker_stub = bin_dir / "docker"
            docker_stub.write_text(_STUB_DOCKER_RUNNING_SH, encoding="utf-8")
            os.chmod(docker_stub, 0o755)
        env = {"PATH": str(bin_dir), "HOME": os.environ.get("HOME", "/tmp")}
        if marker is not None:
            env["STUB_MARKER"] = str(marker)
        return env

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(REPO_ROOT / "tools" / "setup-agent"), *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_claude_client_defaults_to_builtin_php_serena_readonly_and_mate_wrapper(self) -> None:
        root = self._make_git_root()
        plan = plan_setup(root, client="claude")
        apply_plan(plan)

        mcp_path = root / ".mcp.json"
        serena_path = root / SERENA_PROJECT_REL
        wrapper_path = resolve_mate_wrapper_path(root)
        self.assertTrue(mcp_path.is_file())
        self.assertTrue(serena_path.is_file())
        self.assertTrue(wrapper_path.is_file())
        self.assertEqual(stat.S_IMODE(wrapper_path.stat().st_mode), MATE_WRAPPER_MODE)
        self.assertEqual(wrapper_path, root / ".git" / "uxor-agent" / "mate-serve")

        mcp = loads_strict_json(mcp_path.read_text(encoding="utf-8"))
        servers = mcp["mcpServers"]
        self.assertEqual(set(servers.keys()), {DEFAULT_SERENA_SERVER_NAME, DEFAULT_MATE_SERVER_NAME})

        mate = servers[DEFAULT_MATE_SERVER_NAME]
        self.assertEqual(mate["command"], str(wrapper_path))
        self.assertEqual(mate["args"], [])

        serena = servers[DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["command"], "uvx")
        self.assertEqual(serena["args"][:3], ["--from", DEFAULT_SERENA_GIT_REF, "serena"])
        self.assertEqual(
            DEFAULT_SERENA_GIT_REF,
            f"git+https://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA}",
        )
        self.assertEqual(len(DEFAULT_SERENA_COMMIT_SHA), 40)
        self.assertIn("--context", serena["args"])
        self.assertEqual(serena["args"][serena["args"].index("--context") + 1], "claude-code")
        self.assertEqual(serena["args"][serena["args"].index("--project") + 1], str(root))
        # Default built-in `php` backend does not emit Mago-only env vars.
        self.assertNotIn("env", serena)

        serena_yml = serena_path.read_text(encoding="utf-8")
        self.assertIn('project_name: "uxor"', serena_yml)
        self.assertEqual(DEFAULT_SERENA_PHP_BACKEND, "php")
        self.assertIn("  - php\n  - python\n  - typescript\n", serena_yml)
        self.assertNotIn("  - mago\n", serena_yml)
        self.assertNotIn("ls_specific_settings:", serena_yml)
        self.assertIn('"website/vendor/**"', serena_yml)
        self.assertNotIn('"test-host/src/UXor/**"', serena_yml)
        self.assertIn("./tools/setup-agent --client=claude --force", serena_yml)
        self.assertIn("./tools/setup-agent --client=claude", wrapper_path.read_text(encoding="utf-8"))
        self.assertIn("\nread_only: true\n", serena_yml)
        self.assertNotIn("\nread_only: false\n", serena_yml)

    def test_serena_php_backend_selection_and_mago_fail_closed_with_stock_upstream(self) -> None:
        root = self._make_root()

        # Built-in alternatives (php_phpactor, php_phpantom) work with the default stock launcher.
        for builtin_backend in ("php_phpactor", "php_phpantom"):
            sub_root = self._make_root()
            res = self._run_cli(
                "--client=claude",
                "--serena-only",
                f"--serena-php-backend={builtin_backend}",
                "--root",
                str(sub_root),
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            yml = (sub_root / SERENA_PROJECT_REL).read_text(encoding="utf-8")
            self.assertIn(f"  - {builtin_backend}\n  - python\n  - typescript\n", yml)
            self.assertNotIn("ls_specific_settings:", yml)
            doc = loads_strict_json((sub_root / ".mcp.json").read_text(encoding="utf-8"))
            self.assertNotIn("env", doc["mcpServers"][DEFAULT_SERENA_SERVER_NAME])

        # --serena-php-backend=mago MUST fail closed with default stock upstream Serena (or explicit stock ref).
        for bad_cmd in (
            None,
            DEFAULT_SERENA_GIT_REF,
            f"git+https://github.com/oraios/serena@{DEFAULT_SERENA_COMMIT_SHA}",
            f"git+https://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA.upper()}",
        ):
            with self.assertRaises(SetupError, msg=f"expected mago rejection for {bad_cmd!r}"):
                plan_setup(
                    root,
                    client="claude",
                    include_mate=False,
                    serena_command=bad_cmd,
                    serena_php_backend="mago",
                )
            with self.assertRaises(SetupError, msg=f"expected mago snippet rejection for {bad_cmd!r}"):
                render_snippets(
                    root,
                    client="claude",
                    include_mate=False,
                    serena_command=bad_cmd,
                    serena_php_backend="mago",
                )

        cli_mago_bad = self._run_cli(
            "--client=claude",
            "--serena-only",
            "--serena-php-backend=mago",
            "--root",
            str(root),
        )
        self.assertEqual(cli_mago_bad.returncode, 1)
        self.assertIn("--serena-command", cli_mago_bad.stderr)
        self.assertEqual(list(root.iterdir()), [])

        # Paired with a custom Mago-enabled --serena-command (local executable or pinned fork), mago succeeds.
        cli_mago_ok = self._run_cli(
            "--client=claude",
            "--serena-only",
            "--serena-php-backend=mago",
            "--serena-command",
            "/opt/bin/serena-mago",
            "--root",
            str(root),
        )
        self.assertEqual(cli_mago_ok.returncode, 0, cli_mago_ok.stderr)
        doc = loads_strict_json((root / ".mcp.json").read_text(encoding="utf-8"))
        serena = doc["mcpServers"][DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["command"], "/opt/bin/serena-mago")
        self.assertEqual(serena["env"]["MAGO_EXPERIMENTAL_SERVER"], "1")
        self.assertEqual(
            serena["env"]["SYMFONY_CONTAINER_CACHE_DIR"],
            str(root / "test-host" / "var" / "cache" / "dev"),
        )
        self.assertEqual(
            serena["env"]["SYMFONY_CONTAINER_XML_PATH"],
            str(root / "test-host" / "var" / "cache" / "dev" / "App_KernelDevDebugContainer.xml"),
        )
        mago_yml = (root / SERENA_PROJECT_REL).read_text(encoding="utf-8")
        self.assertIn("  - mago\n  - python\n  - typescript\n", mago_yml)
        self.assertIn('symfony_container_cache_dir: "test-host/var/cache/dev"', mago_yml)

        # Commit-pinned custom fork also works with --serena-php-backend=mago.
        fork_root = self._make_root()
        fork_ref = "git+https://github.com/example/serena-mago.git@" + ("a" * 40)
        fork_plan = plan_setup(
            fork_root,
            client="claude",
            include_mate=False,
            serena_command=fork_ref,
            serena_php_backend="mago",
        )
        apply_plan(fork_plan)
        fork_doc = loads_strict_json((fork_root / ".mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(
            fork_doc["mcpServers"][DEFAULT_SERENA_SERVER_NAME]["args"][:3],
            ["--from", fork_ref, "serena"],
        )

    def test_serena_writable_flag_opts_into_read_only_false(self) -> None:
        root = self._make_git_root()
        result = self._run_cli("--client=claude", "--serena-only", "--serena-writable", "--root", str(root))
        self.assertEqual(result.returncode, 0, result.stderr)
        serena_yml = (root / SERENA_PROJECT_REL).read_text(encoding="utf-8")
        self.assertIn("\nread_only: false\n", serena_yml)
        self.assertNotIn("\nread_only: true\n", serena_yml)

        default_snip = render_snippets(root, client="claude", include_mate=False)
        self.assertIn("\nread_only: true\n", default_snip)
        writable_snip = render_snippets(root, client="claude", include_mate=False, serena_writable=True)
        self.assertIn("\nread_only: false\n", writable_snip)

    def test_unpinned_git_serena_commands_are_rejected_and_pinned_or_local_commands_pass(self) -> None:
        root = self._make_root()
        rejected = (
            "git+https://github.com/oraios/serena",
            "git+https://github.com/oraios/serena.git",
            "git+https://github.com/oraios/serena.git@main",
            "git+https://github.com/oraios/serena.git@v0.1.0",
            "git+https://github.com/oraios/serena.git@46f5dca7",
            f"git+http://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA}",
            f"git+https://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA}#egg=serena",
            "uvx --from git+https://github.com/oraios/serena serena",
            "https://github.com/oraios/serena",
            "",
            "   ",
        )
        for bad_cmd in rejected:
            with self.assertRaises(SetupError, msg=f"expected rejection for {bad_cmd!r}"):
                plan_setup(root, client="claude", include_mate=False, serena_command=bad_cmd)
            with self.assertRaises(SetupError, msg=f"expected snippet rejection for {bad_cmd!r}"):
                render_snippets(root, client="claude", include_mate=False, serena_command=bad_cmd)

        cli_bad = self._run_cli(
            "--client=claude",
            "--serena-only",
            "--serena-command",
            "git+https://github.com/oraios/serena",
            "--root",
            str(root),
        )
        self.assertEqual(cli_bad.returncode, 1)
        self.assertIn("40-character commit SHA", cli_bad.stderr)
        self.assertEqual(list(root.iterdir()), [])

        pinned_ref = f"git+https://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA}"
        pinned_plan = plan_setup(root, client="claude", include_mate=False, serena_command=pinned_ref)
        apply_plan(pinned_plan)
        doc = loads_strict_json((root / ".mcp.json").read_text(encoding="utf-8"))
        serena = doc["mcpServers"][DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["command"], "uvx")
        self.assertEqual(serena["args"][:3], ["--from", pinned_ref, "serena"])

    def test_codex_client_creates_valid_toml_with_cwd_and_wrapper(self) -> None:
        root = self._make_git_root()
        plan = plan_setup(root, client="codex")
        apply_plan(plan)

        toml_path = root / ".codex" / "config.toml"
        wrapper_path = resolve_mate_wrapper_path(root)
        self.assertTrue(toml_path.is_file())
        self.assertTrue((root / SERENA_PROJECT_REL).is_file())
        self.assertTrue(wrapper_path.is_file())

        parsed = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        servers = parsed["mcp_servers"]
        self.assertEqual(set(servers.keys()), {DEFAULT_SERENA_SERVER_NAME, DEFAULT_MATE_SERVER_NAME})
        self.assertEqual(servers[DEFAULT_MATE_SERVER_NAME]["command"], str(wrapper_path))
        self.assertEqual(servers[DEFAULT_MATE_SERVER_NAME]["args"], [])
        self.assertEqual(servers[DEFAULT_MATE_SERVER_NAME]["cwd"], str(root))
        self.assertEqual(servers[DEFAULT_SERENA_SERVER_NAME]["cwd"], str(root))
        self.assertEqual(servers[DEFAULT_SERENA_SERVER_NAME]["args"][:3], ["--from", DEFAULT_SERENA_GIT_REF, "serena"])
        self.assertIn("codex", servers[DEFAULT_SERENA_SERVER_NAME]["args"])
        self.assertNotIn("env", servers[DEFAULT_SERENA_SERVER_NAME])

    def test_agy_client_creates_workspace_plugin_and_mcp_config(self) -> None:
        root = self._make_git_root()
        plan = plan_setup(root, client="agy")
        apply_plan(plan)

        manifest_path = root / AGY_PLUGIN_MANIFEST_REL
        mcp_path = root / AGY_MCP_CONFIG_REL
        wrapper_path = resolve_mate_wrapper_path(root)
        self.assertTrue(manifest_path.is_file())
        self.assertTrue(mcp_path.is_file())
        self.assertTrue((root / SERENA_PROJECT_REL).is_file())

        manifest = loads_strict_json(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest, {"name": "uxor-local"})

        mcp = loads_strict_json(mcp_path.read_text(encoding="utf-8"))
        serena = mcp["mcpServers"][DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["args"][serena["args"].index("--context") + 1], "antigravity")
        self.assertEqual(mcp["mcpServers"][DEFAULT_MATE_SERVER_NAME]["command"], str(wrapper_path))
        self.assertEqual(mcp["mcpServers"][DEFAULT_MATE_SERVER_NAME]["args"], [])

    def test_cursor_client_creates_cursor_mcp_json(self) -> None:
        root = self._make_git_root()
        plan = plan_setup(root, client="cursor")
        apply_plan(plan)

        mcp_path = root / ".cursor" / "mcp.json"
        wrapper_path = resolve_mate_wrapper_path(root)
        self.assertTrue(mcp_path.is_file())
        mcp = loads_strict_json(mcp_path.read_text(encoding="utf-8"))
        serena = mcp["mcpServers"][DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["args"][serena["args"].index("--context") + 1], "ide")
        self.assertEqual(mcp["mcpServers"][DEFAULT_MATE_SERVER_NAME]["command"], str(wrapper_path))
        self.assertEqual(mcp["mcpServers"][DEFAULT_MATE_SERVER_NAME]["args"], [])

    def test_missing_git_head_or_mate_config_files_fail_closed_unless_print(self) -> None:
        # 1. Missing pinned test-host Mate files fail closed and write zero files.
        missing_root = self._make_git_root(with_mate_files=False)
        for extra in ((), ("--mate-only",), ("--dry-run",)):
            res = self._run_cli("--client=claude", *extra, "--root", str(missing_root))
            self.assertEqual(res.returncode, 1, f"expected fail-closed for args {extra}: {res.stdout}")
            self.assertIn("test-host", res.stderr)
            self.assertFalse((missing_root / ".mcp.json").exists())
            self.assertFalse((missing_root / SERENA_PROJECT_REL).exists())
            self.assertFalse((missing_root / ".git" / "uxor-agent" / "mate-serve").exists())

        # Missing single pinned file (test-host/mate/config.php) also fails closed.
        missing_cfg_root = self._make_git_root()
        (missing_cfg_root / "test-host" / "mate" / "config.php").unlink()
        res_cfg = self._run_cli("--client=claude", "--mate-only", "--root", str(missing_cfg_root))
        self.assertEqual(res_cfg.returncode, 1)
        self.assertIn("test-host/mate/config.php", res_cfg.stderr)
        self.assertFalse((missing_cfg_root / ".mcp.json").exists())

        # Unborn HEAD (git init with zero commits) fails closed.
        unborn_root = self._make_git_root(with_mate_files=True, with_commit=False)
        res_unborn = self._run_cli("--client=claude", "--mate-only", "--root", str(unborn_root))
        self.assertEqual(res_unborn.returncode, 1)
        self.assertIn("committed Git HEAD", res_unborn.stderr)
        self.assertFalse((unborn_root / ".mcp.json").exists())

        # Symlinked pinned config file fails closed.
        sym_root = self._make_git_root()
        outside = self._make_root() / "outside-config.php"
        outside.write_text("<?php\n", encoding="utf-8")
        (sym_root / "test-host" / "mate" / "config.php").unlink()
        os.symlink(outside, sym_root / "test-host" / "mate" / "config.php")
        res_sym = self._run_cli("--client=claude", "--mate-only", "--root", str(sym_root))
        self.assertEqual(res_sym.returncode, 1)
        self.assertIn("symlink", res_sym.stderr.lower())
        self.assertFalse((sym_root / ".mcp.json").exists())

        # Non-git directory fails closed when configuring Mate.
        non_git = self._make_root()
        self._install_stub_mate_files(non_git)
        res_non_git = self._run_cli("--client=claude", "--mate-only", "--root", str(non_git))
        self.assertEqual(res_non_git.returncode, 1)
        self.assertIn("Git checkout", res_non_git.stderr)
        self.assertFalse((non_git / ".mcp.json").exists())

        # --print warns on stderr when Mate prerequisites fail, still emits placeholder wrapper (never tools/dev).
        printed = self._run_cli("--client=claude", "--print", "--root", str(non_git))
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertIn("warning:", printed.stderr)
        self.assertIn(MATE_WRAPPER_PLACEHOLDER, printed.stdout)
        self.assertNotIn("tools/dev", printed.stdout)
        self.assertFalse((non_git / ".mcp.json").exists())

    def test_mate_wrapper_is_self_contained_with_zero_repo_imports(self) -> None:
        root = self._make_git_root()
        res = self._run_cli("--client=claude", "--mate-only", "--root", str(root))
        self.assertEqual(res.returncode, 0, res.stderr)

        wrapper_text = resolve_mate_wrapper_path(root).read_text(encoding="utf-8")
        py_src = _extract_wrapper_python(wrapper_text)
        tree = ast.parse(py_src)
        imported: set[str] = set()
        exec_targets: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr.startswith("exec") and node.args and isinstance(node.args[0], ast.Name):
                    exec_targets.append(node.args[0].id)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "join"
                and any(isinstance(arg, ast.Constant) and arg.value == "tools" for arg in node.args)
            ):
                self.fail("Wrapper must not construct paths under tools/")
        self.assertTrue(
            imported <= {"hashlib", "hmac", "os", "shutil", "stat", "subprocess", "sys"},
            f"Wrapper must import only stdlib modules, got: {sorted(imported)}",
        )
        self.assertNotIn("tools", imported)
        self.assertEqual(set(exec_targets), {"docker_exe", "php_exe"})

    def test_mate_wrapper_routes_native_and_docker_and_blocks_head_or_config_tampering(self) -> None:
        root = self._make_git_root()
        res = self._run_cli("--client=claude", "--mate-only", "--root", str(root))
        self.assertEqual(res.returncode, 0, res.stderr)

        mcp = loads_strict_json((root / ".mcp.json").read_text(encoding="utf-8"))
        wrapper = Path(mcp["mcpServers"][DEFAULT_MATE_SERVER_NAME]["command"])
        self.assertEqual(wrapper, root / ".git" / "uxor-agent" / "mate-serve")
        self.assertTrue(wrapper.is_file())
        self.assertEqual(stat.S_IMODE(wrapper.stat().st_mode), MATE_WRAPPER_MODE)

        # 1. On approved HEAD with native PHP, runs php vendor/bin/mate serve directly (even if tools/* changes).
        (root / "tools" / "lib").mkdir(parents=True, exist_ok=True)
        (root / "tools" / "lib" / "kit.py").write_text("raise RuntimeError('must never be imported')\n", encoding="utf-8")
        native_env = self._make_stub_env(docker_running=False)
        ok_native = subprocess.run(
            [str(wrapper)],
            input='{"jsonrpc":"2.0","id":1}\n',
            env=native_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok_native.returncode, 0, ok_native.stderr)
        payload = loads_strict_json(ok_native.stdout)
        self.assertEqual(payload["runtime"], "php")
        self.assertEqual(payload["cwd"], str((root / "test-host").resolve()))
        self.assertEqual(payload["argv"], ["vendor/bin/mate", "serve"])
        self.assertEqual(payload["stdin"], '{"jsonrpc":"2.0","id":1}\n')

        # 2. When Docker Compose `php` service is running, routes to explicit `-f compose.yaml -f compose.override.yaml exec -T php`.
        docker_env = self._make_stub_env(docker_running=True)
        ok_docker = subprocess.run(
            [str(wrapper)],
            input='{"jsonrpc":"2.0","id":2}\n',
            env=docker_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok_docker.returncode, 0, ok_docker.stderr)
        docker_payload = loads_strict_json(ok_docker.stdout)
        self.assertEqual(docker_payload["runtime"], "docker")
        self.assertEqual(docker_payload["cwd"], str((root / "test-host").resolve()))
        self.assertEqual(
            docker_payload["argv"],
            [
                "compose",
                "-f",
                "compose.yaml",
                "-f",
                "compose.override.yaml",
                "exec",
                "-T",
                "php",
                "vendor/bin/mate",
                "serve",
            ],
        )
        self.assertEqual(docker_payload["stdin"], '{"jsonrpc":"2.0","id":2}\n')

        # 3. Modifying a pinned Mate/Compose config file on the SAME HEAD fails closed before running php/docker.
        marker = root / "must-not-run.marker"
        guarded_env = self._make_stub_env(docker_running=False, marker=marker)
        cfg_path = root / "test-host" / "mate" / "config.php"
        cfg_path.write_text("<?php // untrusted edit\n", encoding="utf-8")
        tampered_cfg = subprocess.run([str(wrapper)], env=guarded_env, capture_output=True, text=True, check=False)
        self.assertNotEqual(tampered_cfg.returncode, 0)
        self.assertIn("integrity check failed for test-host/mate/config.php", tampered_cfg.stderr)
        self.assertIn("./tools/setup-agent", tampered_cfg.stderr)
        self.assertFalse(marker.exists(), "wrapper must never invoke php/docker after config tampering")

        # 4. Replacing a pinned file with a symlink fails closed inside the wrapper.
        outside_cfg = self._make_root() / "outside-mate-config.php"
        outside_cfg.write_text(_STUB_MATE_FILES["test-host/mate/config.php"], encoding="utf-8")
        cfg_path.unlink()
        os.symlink(outside_cfg, cfg_path)
        sym_run = subprocess.run([str(wrapper)], env=guarded_env, capture_output=True, text=True, check=False)
        self.assertNotEqual(sym_run.returncode, 0)
        self.assertIn("symlinked path test-host/mate/config.php", sym_run.stderr)
        self.assertFalse(marker.exists())

        # Restore pinned file so only HEAD changes next.
        cfg_path.unlink()
        cfg_path.write_text(_STUB_MATE_FILES["test-host/mate/config.php"], encoding="utf-8")

        # 5. Checking out a new commit / untrusted PR (HEAD changes, even with identical Mate config!) fails closed.
        subprocess.run(["git", "checkout", "-q", "-b", "untrusted-pr"], cwd=root, check=True, capture_output=True)
        (root / "tools" / "lib" / "kit.py").write_text("# pr change outside mate config\n", encoding="utf-8")
        self._commit_all(root, "untrusted PR commit")
        head_changed = subprocess.run([str(wrapper)], env=guarded_env, capture_output=True, text=True, check=False)
        self.assertNotEqual(head_changed.returncode, 0)
        self.assertIn("repository HEAD changed", head_changed.stderr)
        self.assertIn("./tools/setup-agent", head_changed.stderr)
        self.assertFalse(marker.exists(), "wrapper must never execute on an unapproved HEAD commit")

        # 6. After reviewing the new revision and re-running setup-agent (no --force), wrapper refreshes and runs.
        refresh = self._run_cli("--client=claude", "--mate-only", "--root", str(root))
        self.assertEqual(refresh.returncode, 0, refresh.stderr)
        self.assertIn("update", refresh.stdout)
        refreshed_ok = subprocess.run(
            [str(wrapper)],
            input="ok\n",
            env=native_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(refreshed_ok.returncode, 0, refreshed_ok.stderr)
        self.assertEqual(loads_strict_json(refreshed_ok.stdout)["argv"], ["vendor/bin/mate", "serve"])

    def test_mate_wrapper_places_launcher_in_linked_worktree_gitdir_and_tracks_its_head(self) -> None:
        base = self._make_git_root()
        wt_dir = self._make_root() / "linked-wt"
        subprocess.run(
            ["git", "worktree", "add", "-q", "-b", "wt-branch", str(wt_dir)],
            cwd=base,
            check=True,
            capture_output=True,
        )
        # Re-create gitignored stub vendor/bin/mate in the linked worktree.
        mate_bin = wt_dir / "test-host" / "vendor" / "bin" / "mate"
        mate_bin.parent.mkdir(parents=True, exist_ok=True)
        mate_bin.write_text("#!/usr/bin/env php\n<?php\n", encoding="utf-8")
        os.chmod(mate_bin, 0o755)

        res = self._run_cli("--client=claude", "--mate-only", "--root", str(wt_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        wrapper = resolve_mate_wrapper_path(wt_dir)
        self.assertTrue(wrapper.is_file())
        self.assertNotIn(wt_dir.resolve(), wrapper.parents)
        self.assertIn((base / ".git" / "worktrees").resolve(), wrapper.parents)

        native_env = self._make_stub_env(docker_running=False)
        run_wt = subprocess.run([str(wrapper)], input="wt\n", env=native_env, capture_output=True, text=True, check=False)
        self.assertEqual(run_wt.returncode, 0, run_wt.stderr)
        self.assertEqual(loads_strict_json(run_wt.stdout)["argv"], ["vendor/bin/mate", "serve"])

        # Advancing the worktree HEAD blocks the wrapper until re-approved.
        (wt_dir / "README.md").write_text("new commit\n", encoding="utf-8")
        self._commit_all(wt_dir, "advance wt head")
        blocked = subprocess.run([str(wrapper)], env=native_env, capture_output=True, text=True, check=False)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("repository HEAD changed", blocked.stderr)

    def test_json_merge_preserves_sibling_servers_top_level_keys_and_custom_entries(self) -> None:
        existing = (
            json.dumps(
                {
                    "$schema": "https://example.invalid/mcp.schema.json",
                    "customTopLevel": {"keep": True},
                    "mcpServers": {
                        "github": {"command": "gh-mcp", "args": ["stdio"]},
                        "serena": {"command": "my-personal-serena", "args": []},
                        DEFAULT_MATE_SERVER_NAME: {"command": "/custom/mate", "args": ["serve", "--debug"]},
                    },
                },
                indent=2,
            )
            + "\n"
        )
        desired = {
            DEFAULT_SERENA_SERVER_NAME: {"command": "uvx", "args": ["serena"]},
            DEFAULT_MATE_SERVER_NAME: {"command": "/repo/.git/uxor-agent/mate-serve", "args": []},
        }

        res = merge_json_mcp(existing, desired, force=False)
        self.assertEqual(res.action, "update")
        self.assertEqual(res.added, [DEFAULT_SERENA_SERVER_NAME])
        self.assertEqual(res.preserved, [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(res.updated, [])
        self.assertTrue(any(DEFAULT_MATE_SERVER_NAME in n for n in res.notes))

        merged = loads_strict_json(res.content)
        self.assertEqual(merged["$schema"], "https://example.invalid/mcp.schema.json")
        self.assertEqual(merged["customTopLevel"], {"keep": True})
        self.assertEqual(merged["mcpServers"]["github"], {"command": "gh-mcp", "args": ["stdio"]})
        self.assertEqual(merged["mcpServers"]["serena"], {"command": "my-personal-serena", "args": []})
        self.assertEqual(
            merged["mcpServers"][DEFAULT_MATE_SERVER_NAME],
            {"command": "/custom/mate", "args": ["serve", "--debug"]},
        )
        self.assertEqual(merged["mcpServers"][DEFAULT_SERENA_SERVER_NAME], desired[DEFAULT_SERENA_SERVER_NAME])

        forced = merge_json_mcp(res.content, desired, force=True)
        self.assertEqual(forced.action, "update")
        self.assertEqual(forced.updated, [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(forced.unchanged, [DEFAULT_SERENA_SERVER_NAME])
        forced_doc = loads_strict_json(forced.content)
        self.assertEqual(forced_doc["mcpServers"]["github"], {"command": "gh-mcp", "args": ["stdio"]})
        self.assertEqual(forced_doc["mcpServers"]["serena"], {"command": "my-personal-serena", "args": []})
        self.assertEqual(forced_doc["mcpServers"][DEFAULT_MATE_SERVER_NAME], desired[DEFAULT_MATE_SERVER_NAME])

        again = merge_json_mcp(forced.content, desired, force=False)
        self.assertEqual(again.action, "unchanged")
        self.assertEqual(again.content, forced.content)

    def test_json_merge_rejects_malformed_or_non_object_config(self) -> None:
        desired = {DEFAULT_MATE_SERVER_NAME: {"command": "/repo/.git/uxor-agent/mate-serve", "args": []}}
        for bad in ("{broken", "[]", '{"mcpServers": "not-an-object"}', '{"mcpServers": [1, 2]}'):
            with self.assertRaises(SetupError):
                merge_json_mcp(bad, desired)

    def test_toml_merge_preserves_comments_unrelated_sections_siblings_and_custom_entries(self) -> None:
        existing = (
            "# Personal Codex config\n"
            'model = "o3"\n\n'
            "[profiles.fast]\n"
            'approval_policy = "never"\n'
            'note = """\n'
            "[mcp_servers.uxor-mate]\n"
            "this is inside a multiline string, not a real table header\n"
            '"""\n\n'
            "[mcp_servers.github]\n"
            'command = "gh-mcp"\n'
            'args = ["stdio"]\n\n'
            "[mcp_servers.uxor-mate]\n"
            'command = "/custom/mate"\n'
            'args = ["serve"]\n\n'
            "[mcp_servers.uxor-mate.env]\n"
            'CUSTOM_FLAG = "1"\n'
        )
        desired = {
            DEFAULT_SERENA_SERVER_NAME: {
                "command": "uvx",
                "args": ["serena"],
                "cwd": "/repo",
            },
            DEFAULT_MATE_SERVER_NAME: {
                "command": "/repo/.git/uxor-agent/mate-serve",
                "args": [],
                "cwd": "/repo",
            },
        }

        res = merge_toml_mcp(existing, desired, force=False)
        self.assertEqual(res.action, "update")
        self.assertEqual(res.added, [DEFAULT_SERENA_SERVER_NAME])
        self.assertEqual(res.preserved, [DEFAULT_MATE_SERVER_NAME])
        self.assertIn("# Personal Codex config", res.content)

        parsed = tomllib.loads(res.content)
        self.assertEqual(parsed["model"], "o3")
        self.assertIn("[mcp_servers.uxor-mate]", parsed["profiles"]["fast"]["note"])
        self.assertEqual(parsed["mcp_servers"]["github"], {"command": "gh-mcp", "args": ["stdio"]})
        self.assertEqual(parsed["mcp_servers"][DEFAULT_MATE_SERVER_NAME]["command"], "/custom/mate")
        self.assertEqual(parsed["mcp_servers"][DEFAULT_MATE_SERVER_NAME]["env"], {"CUSTOM_FLAG": "1"})
        self.assertEqual(parsed["mcp_servers"][DEFAULT_SERENA_SERVER_NAME], desired[DEFAULT_SERENA_SERVER_NAME])

        forced = merge_toml_mcp(res.content, desired, force=True)
        self.assertEqual(forced.action, "update")
        self.assertEqual(forced.updated, [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(forced.unchanged, [DEFAULT_SERENA_SERVER_NAME])
        forced_parsed = tomllib.loads(forced.content)
        self.assertEqual(forced_parsed["model"], "o3")
        self.assertIn("[mcp_servers.uxor-mate]", forced_parsed["profiles"]["fast"]["note"])
        self.assertEqual(forced_parsed["mcp_servers"]["github"], {"command": "gh-mcp", "args": ["stdio"]})
        self.assertEqual(forced_parsed["mcp_servers"][DEFAULT_MATE_SERVER_NAME], desired[DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(forced_parsed["mcp_servers"][DEFAULT_SERENA_SERVER_NAME], desired[DEFAULT_SERENA_SERVER_NAME])

        again = merge_toml_mcp(forced.content, desired, force=False)
        self.assertEqual(again.action, "unchanged")
        self.assertEqual(again.content, forced.content)

    def test_toml_merge_fails_closed_on_invalid_toml_or_inline_mcp_servers_table(self) -> None:
        desired = {DEFAULT_MATE_SERVER_NAME: {"command": "/repo/.git/uxor-agent/mate-serve", "args": [], "cwd": "/repo"}}
        with self.assertRaises(SetupError):
            merge_toml_mcp("not = [valid toml", desired)
        with self.assertRaises(SetupError):
            merge_toml_mcp('mcp_servers = "bad"\n', desired)
        with self.assertRaises(SetupError):
            merge_toml_mcp('mcp_servers = { other = { command = "x" } }\n', desired)

    def test_dry_run_writes_no_files(self) -> None:
        root = self._make_git_root()
        result = self._run_cli("--client=claude", "--dry-run", "--root", str(root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Dry run (no files written)", result.stdout)
        self.assertIn(".mcp.json", result.stdout)
        self.assertIn(".serena/project.yml", result.stdout)
        self.assertIn("uxor-agent/mate-serve", result.stdout)
        self.assertFalse((root / ".mcp.json").exists())
        self.assertFalse((root / SERENA_PROJECT_REL).exists())
        self.assertFalse((root / ".git" / "uxor-agent" / "mate-serve").exists())

    def test_mate_only_and_serena_only_flags_scope_generated_configs(self) -> None:
        root_mate = self._make_git_root()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--client=claude", "--mate-only", "--root", str(root_mate)])
        self.assertEqual(rc, 0)
        self.assertIn("Applied", buf.getvalue())
        self.assertFalse((root_mate / SERENA_PROJECT_REL).exists())
        mate_doc = loads_strict_json((root_mate / ".mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(list(mate_doc["mcpServers"].keys()), [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(
            mate_doc["mcpServers"][DEFAULT_MATE_SERVER_NAME]["command"],
            str(resolve_mate_wrapper_path(root_mate)),
        )

        # --serena-only works without test-host files or a Git checkout.
        root_serena = self._make_root()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--client=codex", "--serena-only", "--root", str(root_serena)])
        self.assertEqual(rc, 0)
        self.assertIn(".serena/project.yml", buf.getvalue())
        self.assertTrue((root_serena / SERENA_PROJECT_REL).is_file())
        serena_doc = tomllib.loads((root_serena / ".codex" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(list(serena_doc["mcp_servers"].keys()), [DEFAULT_SERENA_SERVER_NAME])

        # Mutually exclusive flags rejected with exit code 2 and zero writes.
        root_both = self._make_root()
        both = self._run_cli("--client=claude", "--mate-only", "--serena-only", "--root", str(root_both))
        self.assertEqual(both.returncode, 2)
        self.assertEqual(list(root_both.iterdir()), [])

    def test_serena_project_yml_is_preserved_unless_force(self) -> None:
        root = self._make_git_root()
        serena_path = root / SERENA_PROJECT_REL
        serena_path.parent.mkdir(parents=True)
        custom_yml = 'project_name: "custom-uxor"\nlanguage_servers:\n  - php_phpactor\n'
        serena_path.write_text(custom_yml, encoding="utf-8")

        plan = plan_setup(root, client="claude")
        apply_plan(plan)
        self.assertEqual(serena_path.read_text(encoding="utf-8"), custom_yml)
        self.assertTrue(any(f.rel_path == SERENA_PROJECT_REL and f.action == "preserve" for f in plan.files))

        forced_plan = plan_setup(root, client="claude", force=True)
        apply_plan(forced_plan)
        self.assertIn("  - php\n  - python\n  - typescript\n", serena_path.read_text(encoding="utf-8"))

    def test_custom_and_print_emit_parseable_snippets_pointing_at_wrapper_never_tools_dev(self) -> None:
        # 1. Inside a Git checkout: --client=custom and --print point at the real gitdir wrapper path, never tools/dev.
        git_root = self._make_git_root()
        wrapper_path = resolve_mate_wrapper_path(git_root)
        custom = self._run_cli("--client=custom", "--root", str(git_root))
        self.assertEqual(custom.returncode, 0, custom.stderr)
        self.assertIn("note:", custom.stderr)
        self.assertIn("# JSON MCP config", custom.stdout)
        self.assertIn("# TOML MCP config", custom.stdout)
        self.assertIn("# .serena/project.yml", custom.stdout)
        self.assertIn(DEFAULT_SERENA_SERVER_NAME, custom.stdout)
        self.assertIn(DEFAULT_MATE_SERVER_NAME, custom.stdout)
        self.assertIn(DEFAULT_SERENA_GIT_REF, custom.stdout)
        self.assertIn(str(wrapper_path), custom.stdout)
        self.assertNotIn("tools/dev", custom.stdout)
        self.assertIn("  - php\n  - python\n  - typescript\n", custom.stdout)
        self.assertIn("\nread_only: true\n", custom.stdout)
        self.assertFalse(wrapper_path.exists(), "--client=custom must not write files")

        # 2. Named client --print --mate-only emits valid JSON pointing at gitdir wrapper.
        printed = self._run_cli("--client=claude", "--print", "--mate-only", "--root", str(git_root))
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertNotIn(".serena/project.yml", printed.stdout)
        self.assertNotIn("tools/dev", printed.stdout)
        json_body = printed.stdout.split("\n", 1)[1]
        parsed = loads_strict_json(json_body)
        self.assertEqual(list(parsed["mcpServers"].keys()), [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(parsed["mcpServers"][DEFAULT_MATE_SERVER_NAME]["command"], str(wrapper_path))
        self.assertEqual(parsed["mcpServers"][DEFAULT_MATE_SERVER_NAME]["args"], [])

        # 3. Outside a Git checkout: render_snippets uses placeholder, never tools/dev.
        non_git = self._make_root()
        codex_snip = render_snippets(non_git, client="codex", include_serena=False, include_mate=True)
        self.assertNotIn("tools/dev", codex_snip)
        toml_body = codex_snip.split("\n", 1)[1]
        parsed_toml = tomllib.loads(toml_body)
        self.assertEqual(list(parsed_toml["mcp_servers"].keys()), [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(parsed_toml["mcp_servers"][DEFAULT_MATE_SERVER_NAME]["command"], MATE_WRAPPER_PLACEHOLDER)
        self.assertEqual(parsed_toml["mcp_servers"][DEFAULT_MATE_SERVER_NAME]["args"], [])

    def test_serena_command_override_and_symlink_refusal(self) -> None:
        root = self._make_root()
        plan = plan_setup(root, client="claude", include_mate=False, serena_command="/opt/bin/serena")
        apply_plan(plan)
        doc = loads_strict_json((root / ".mcp.json").read_text(encoding="utf-8"))
        serena = doc["mcpServers"][DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["command"], "/opt/bin/serena")
        self.assertEqual(serena["args"][0], "start-mcp-server")

        # Symlink target must be rejected fail-closed.
        root_sym = self._make_git_root()
        outside = self._make_root() / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        os.symlink(outside, root_sym / ".mcp.json")
        with self.assertRaises(SetupError):
            plan_setup(root_sym, client="claude", include_serena=False)

    def test_all_pinned_mate_files_exist_in_repository(self) -> None:
        for rel in MATE_PINNED_FILES:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file() and not path.is_symlink(), f"Expected tracked regular file at {rel}")

    def test_all_generated_paths_are_gitignored_and_forbidden_from_tracking(self) -> None:
        for rel in GENERATED_PATHS:
            check = subprocess.run(
                ["git", "check-ignore", "--quiet", "--no-index", rel],
                cwd=REPO_ROOT,
                capture_output=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, f"Generated local path {rel!r} must be matched by .gitignore")
            problems = generated_path_problems([rel])
            self.assertTrue(problems, f"Generated local path {rel!r} must be forbidden by security_policy.py")


if __name__ == "__main__":
    unittest.main()
