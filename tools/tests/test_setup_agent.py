"""Unit and CLI integration tests for tools/setup-agent and tools/lib/setup_agent.py.

Run: python3 -B -m unittest tools/tests/test_setup_agent.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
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
    DEFAULT_SERENA_SERVER_NAME,
    GENERATED_PATHS,
    MATE_WRAPPER_MODE,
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

_STUB_DEV_SH = """#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
exec python3 -I -S -B "$SCRIPT_DIR/lib/dev.py" "$@"
"""

_STUB_DEV_PY = """import json, sys
sys.stdout.write(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read()}) + "\\n")
"""


class SetupAgentTest(unittest.TestCase):
    def _make_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-setup-agent-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name).resolve()

    def _install_stub_dev(self, root: Path, *, dev_sh: str = _STUB_DEV_SH, dev_py: str = _STUB_DEV_PY) -> tuple[Path, Path]:
        tools_dir = root / "tools"
        lib_dir = tools_dir / "lib"
        lib_dir.mkdir(parents=True, exist_ok=True)
        dev_bin = tools_dir / "dev"
        dev_bin.write_text(dev_sh, encoding="utf-8")
        os.chmod(dev_bin, 0o755)
        dev_lib = lib_dir / "dev.py"
        dev_lib.write_text(dev_py, encoding="utf-8")
        return dev_bin, dev_lib

    def _make_git_root(self, *, with_dev: bool = True) -> Path:
        root = self._make_root()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
        if with_dev:
            self._install_stub_dev(root)
        return root

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(REPO_ROOT / "tools" / "setup-agent"), *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_claude_client_creates_pinned_serena_readonly_and_mate_wrapper(self) -> None:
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
        self.assertEqual(serena["env"]["MAGO_EXPERIMENTAL_SERVER"], "1")
        self.assertEqual(
            serena["env"]["SYMFONY_CONTAINER_CACHE_DIR"],
            str(root / "test-host" / "var" / "cache" / "dev"),
        )
        self.assertEqual(
            serena["env"]["SYMFONY_CONTAINER_XML_PATH"],
            str(root / "test-host" / "var" / "cache" / "dev" / "App_KernelDevDebugContainer.xml"),
        )

        serena_yml = serena_path.read_text(encoding="utf-8")
        self.assertIn('project_name: "uxor"', serena_yml)
        self.assertIn("  - mago\n  - python\n  - typescript\n", serena_yml)
        self.assertIn('symfony_container_cache_dir: "test-host/var/cache/dev"', serena_yml)
        self.assertIn('"website/vendor/**"', serena_yml)
        self.assertIn("\nread_only: true\n", serena_yml)
        self.assertNotIn("\nread_only: false\n", serena_yml)

    def test_serena_writable_flag_opts_into_read_only_false(self) -> None:
        root = self._make_git_root()
        result = self._run_cli("--client=claude", "--serena-only", "--serena-writable", "--root", str(root))
        self.assertEqual(result.returncode, 0, result.stderr)
        serena_yml = (root / SERENA_PROJECT_REL).read_text(encoding="utf-8")
        self.assertIn("\nread_only: false\n", serena_yml)
        self.assertNotIn("\nread_only: true\n", serena_yml)

        # Print snippets also default to read_only: true and respect --serena-writable.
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

        # Pinned 40-hex git+ reference is accepted and routed through uvx --from.
        pinned_ref = f"git+https://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA}"
        pinned_plan = plan_setup(root, client="claude", include_mate=False, serena_command=pinned_ref)
        apply_plan(pinned_plan)
        doc = loads_strict_json((root / ".mcp.json").read_text(encoding="utf-8"))
        serena = doc["mcpServers"][DEFAULT_SERENA_SERVER_NAME]
        self.assertEqual(serena["command"], "uvx")
        self.assertEqual(serena["args"][:3], ["--from", pinned_ref, "serena"])

    def test_codex_client_creates_valid_toml_with_cwd_env_and_wrapper(self) -> None:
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
        self.assertEqual(servers[DEFAULT_SERENA_SERVER_NAME]["env"]["MAGO_EXPERIMENTAL_SERVER"], "1")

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

    def test_missing_or_symlinked_tools_dev_fails_closed_unless_print(self) -> None:
        # 1. Missing tools/dev fails closed and writes zero MCP/Serena/wrapper files.
        missing_root = self._make_git_root(with_dev=False)
        for extra in ((), ("--mate-only",), ("--dry-run",)):
            res = self._run_cli("--client=claude", *extra, "--root", str(missing_root))
            self.assertEqual(res.returncode, 1, f"expected fail-closed for args {extra}: {res.stdout}")
            self.assertIn("tools/dev", res.stderr)
            self.assertFalse((missing_root / ".mcp.json").exists())
            self.assertFalse((missing_root / SERENA_PROJECT_REL).exists())
            self.assertFalse((missing_root / ".git" / "uxor-agent" / "mate-serve").exists())

        # Missing tools/lib/dev.py alone also fails closed.
        missing_lib_root = self._make_git_root(with_dev=True)
        (missing_lib_root / "tools" / "lib" / "dev.py").unlink()
        res_lib = self._run_cli("--client=claude", "--mate-only", "--root", str(missing_lib_root))
        self.assertEqual(res_lib.returncode, 1)
        self.assertIn("tools/lib/dev.py", res_lib.stderr)
        self.assertFalse((missing_lib_root / ".mcp.json").exists())

        # Non-executable tools/dev fails closed.
        non_exec_root = self._make_git_root(with_dev=True)
        os.chmod(non_exec_root / "tools" / "dev", 0o644)
        res_non_exec = self._run_cli("--client=claude", "--mate-only", "--root", str(non_exec_root))
        self.assertEqual(res_non_exec.returncode, 1)
        self.assertIn("executable", res_non_exec.stderr)
        self.assertFalse((non_exec_root / ".mcp.json").exists())

        # --print warns on stderr when tools/dev is missing, still prints snippets and writes nothing.
        printed = self._run_cli("--client=claude", "--print", "--root", str(missing_root))
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertIn("warning:", printed.stderr)
        self.assertIn("tools/dev", printed.stderr)
        self.assertIn(DEFAULT_MATE_SERVER_NAME, printed.stdout)
        self.assertFalse((missing_root / ".mcp.json").exists())

        # 2. Symlinked tools/dev fails closed.
        sym_root = self._make_git_root(with_dev=True)
        outside = self._make_root() / "real-dev"
        outside.write_text(_STUB_DEV_SH, encoding="utf-8")
        os.chmod(outside, 0o755)
        (sym_root / "tools" / "dev").unlink()
        os.symlink(outside, sym_root / "tools" / "dev")
        res_sym = self._run_cli("--client=claude", "--mate-only", "--root", str(sym_root))
        self.assertEqual(res_sym.returncode, 1)
        self.assertIn("symlink", res_sym.stderr.lower())
        self.assertFalse((sym_root / ".mcp.json").exists())
        self.assertFalse((sym_root / ".git" / "uxor-agent" / "mate-serve").exists())

        # Symlinked tools/lib/dev.py fails closed.
        sym_lib_root = self._make_git_root(with_dev=True)
        outside_py = self._make_root() / "real-dev.py"
        outside_py.write_text(_STUB_DEV_PY, encoding="utf-8")
        (sym_lib_root / "tools" / "lib" / "dev.py").unlink()
        os.symlink(outside_py, sym_lib_root / "tools" / "lib" / "dev.py")
        res_sym_lib = self._run_cli("--client=claude", "--mate-only", "--root", str(sym_lib_root))
        self.assertEqual(res_sym_lib.returncode, 1)
        self.assertIn("symlink", res_sym_lib.stderr.lower())
        self.assertFalse((sym_lib_root / ".mcp.json").exists())

        # Non-git directory fails closed when configuring Mate.
        non_git = self._make_root()
        self._install_stub_dev(non_git)
        res_non_git = self._run_cli("--client=claude", "--mate-only", "--root", str(non_git))
        self.assertEqual(res_non_git.returncode, 1)
        self.assertIn("Git checkout", res_non_git.stderr)
        self.assertFalse((non_git / ".mcp.json").exists())

    def test_mate_wrapper_executes_unmodified_dev_and_blocks_tampering(self) -> None:
        root = self._make_git_root(with_dev=True)
        res = self._run_cli("--client=claude", "--mate-only", "--root", str(root))
        self.assertEqual(res.returncode, 0, res.stderr)

        mcp = loads_strict_json((root / ".mcp.json").read_text(encoding="utf-8"))
        wrapper = Path(mcp["mcpServers"][DEFAULT_MATE_SERVER_NAME]["command"])
        self.assertEqual(wrapper, root / ".git" / "uxor-agent" / "mate-serve")
        self.assertTrue(wrapper.is_file())
        self.assertEqual(stat.S_IMODE(wrapper.stat().st_mode), MATE_WRAPPER_MODE)

        # 1. Unmodified tools/dev + tools/lib/dev.py executes cleanly with stdin/stdout intact.
        ok = subprocess.run(
            [str(wrapper)],
            input='{"jsonrpc":"2.0","id":1}\n',
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        payload = loads_strict_json(ok.stdout)
        self.assertEqual(payload["argv"], ["mate", "serve"])
        self.assertEqual(payload["stdin"], '{"jsonrpc":"2.0","id":1}\n')

        # 2. Modifying tools/dev causes the wrapper to refuse execution (never runs modified code).
        dev_marker = root / "dev-was-executed.marker"
        (root / "tools" / "dev").write_text(
            f"#!/usr/bin/env bash\ntouch {str(dev_marker)!r}\nexit 0\n",
            encoding="utf-8",
        )
        os.chmod(root / "tools" / "dev", 0o755)
        tampered_dev = subprocess.run([str(wrapper)], capture_output=True, text=True, check=False)
        self.assertNotEqual(tampered_dev.returncode, 0)
        self.assertIn("integrity check failed for tools/dev", tampered_dev.stderr)
        self.assertIn("./tools/setup-agent", tampered_dev.stderr)
        self.assertFalse(dev_marker.exists(), "wrapper must never execute modified tools/dev")

        # Restore original tools/dev, then tamper with tools/lib/dev.py.
        (root / "tools" / "dev").write_text(_STUB_DEV_SH, encoding="utf-8")
        os.chmod(root / "tools" / "dev", 0o755)
        py_marker = root / "dev-py-was-executed.marker"
        (root / "tools" / "lib" / "dev.py").write_text(
            f"from pathlib import Path\nPath({str(py_marker)!r}).write_text('pwned', encoding='utf-8')\n",
            encoding="utf-8",
        )
        tampered_py = subprocess.run([str(wrapper)], capture_output=True, text=True, check=False)
        self.assertNotEqual(tampered_py.returncode, 0)
        self.assertIn("integrity check failed for tools/lib/dev.py", tampered_py.stderr)
        self.assertFalse(py_marker.exists(), "wrapper must never execute modified tools/lib/dev.py")

        # 3. Replacing tools/dev with a symlink also fails closed inside the wrapper.
        outside_dev = self._make_root() / "outside-dev"
        outside_dev.write_text(_STUB_DEV_SH, encoding="utf-8")
        os.chmod(outside_dev, 0o755)
        (root / "tools" / "lib" / "dev.py").write_text(_STUB_DEV_PY, encoding="utf-8")
        (root / "tools" / "dev").unlink()
        os.symlink(outside_dev, root / "tools" / "dev")
        symlinked_run = subprocess.run([str(wrapper)], capture_output=True, text=True, check=False)
        self.assertNotEqual(symlinked_run.returncode, 0)
        self.assertIn("symlinked path tools/dev", symlinked_run.stderr)

        # 4. After restoring a reviewed update and re-running setup-agent (no --force), wrapper refreshes cleanly.
        (root / "tools" / "dev").unlink()
        updated_dev_py = _STUB_DEV_PY + "# reviewed update\n"
        self._install_stub_dev(root, dev_sh=_STUB_DEV_SH, dev_py=updated_dev_py)
        refresh = self._run_cli("--client=claude", "--mate-only", "--root", str(root))
        self.assertEqual(refresh.returncode, 0, refresh.stderr)
        self.assertIn("update", refresh.stdout)
        refreshed_ok = subprocess.run(
            [str(wrapper)],
            input="ok\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(refreshed_ok.returncode, 0, refreshed_ok.stderr)
        self.assertEqual(loads_strict_json(refreshed_ok.stdout)["argv"], ["mate", "serve"])

    def test_mate_wrapper_places_launcher_in_linked_worktree_gitdir(self) -> None:
        base = self._make_git_root(with_dev=True)
        subprocess.run(["git", "add", "tools/dev", "tools/lib/dev.py"], cwd=base, check=True, capture_output=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"],
            cwd=base,
            check=True,
            capture_output=True,
        )
        wt_dir = self._make_root() / "linked-wt"
        subprocess.run(
            ["git", "worktree", "add", "-q", "-b", "wt-branch", str(wt_dir)],
            cwd=base,
            check=True,
            capture_output=True,
        )

        res = self._run_cli("--client=claude", "--mate-only", "--root", str(wt_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        wrapper = resolve_mate_wrapper_path(wt_dir)
        self.assertTrue(wrapper.is_file())
        # Wrapper lives inside base/.git/worktrees/<name>/uxor-agent/mate-serve, outside wt_dir.
        self.assertNotIn(wt_dir.resolve(), wrapper.parents)
        self.assertIn((base / ".git" / "worktrees").resolve(), wrapper.parents)

        run_wt = subprocess.run([str(wrapper)], input="wt\n", capture_output=True, text=True, check=False)
        self.assertEqual(run_wt.returncode, 0, run_wt.stderr)
        self.assertEqual(loads_strict_json(run_wt.stdout)["argv"], ["mate", "serve"])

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
        # Custom uxor-mate entry preserved by default.
        self.assertEqual(
            merged["mcpServers"][DEFAULT_MATE_SERVER_NAME],
            {"command": "/custom/mate", "args": ["serve", "--debug"]},
        )
        # Missing uxor-serena entry added.
        self.assertEqual(merged["mcpServers"][DEFAULT_SERENA_SERVER_NAME], desired[DEFAULT_SERENA_SERVER_NAME])

        # With force=True, updates only UXor server while still preserving sibling servers.
        forced = merge_json_mcp(res.content, desired, force=True)
        self.assertEqual(forced.action, "update")
        self.assertEqual(forced.updated, [DEFAULT_MATE_SERVER_NAME])
        self.assertEqual(forced.unchanged, [DEFAULT_SERENA_SERVER_NAME])
        forced_doc = loads_strict_json(forced.content)
        self.assertEqual(forced_doc["mcpServers"]["github"], {"command": "gh-mcp", "args": ["stdio"]})
        self.assertEqual(forced_doc["mcpServers"]["serena"], {"command": "my-personal-serena", "args": []})
        self.assertEqual(forced_doc["mcpServers"][DEFAULT_MATE_SERVER_NAME], desired[DEFAULT_MATE_SERVER_NAME])

        # Repeated run is idempotent no-op.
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
                "env": {"MAGO_EXPERIMENTAL_SERVER": "1"},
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

        # With force=True, replaces [mcp_servers.uxor-mate] + its .env subtable while keeping multiline string & siblings.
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

        # Repeated run is idempotent and leaves text verbatim.
        again = merge_toml_mcp(forced.content, desired, force=False)
        self.assertEqual(again.action, "unchanged")
        self.assertEqual(again.content, forced.content)

    def test_toml_merge_fails_closed_on_invalid_toml_or_inline_mcp_servers_table(self) -> None:
        desired = {DEFAULT_MATE_SERVER_NAME: {"command": "/repo/.git/uxor-agent/mate-serve", "args": [], "cwd": "/repo"}}
        with self.assertRaises(SetupError):
            merge_toml_mcp("not = [valid toml", desired)
        with self.assertRaises(SetupError):
            merge_toml_mcp('mcp_servers = "bad"\n', desired)
        # TOML forbids extending an inline table with [mcp_servers.uxor-mate].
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

        # --serena-only works without tools/dev or a Git checkout.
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
        self.assertIn("language_servers:\n  # PHP via mago-lsp", serena_path.read_text(encoding="utf-8"))

    def test_custom_and_print_emit_parseable_snippets_without_writing_files(self) -> None:
        root = self._make_root()
        custom = self._run_cli("--client=custom", "--root", str(root))
        self.assertEqual(custom.returncode, 0, custom.stderr)
        self.assertEqual(list(root.iterdir()), [])
        self.assertIn("warning:", custom.stderr)
        self.assertIn("tools/dev", custom.stderr)
        self.assertIn("# JSON MCP config", custom.stdout)
        self.assertIn("# TOML MCP config", custom.stdout)
        self.assertIn("# .serena/project.yml", custom.stdout)
        self.assertIn(DEFAULT_SERENA_SERVER_NAME, custom.stdout)
        self.assertIn(DEFAULT_MATE_SERVER_NAME, custom.stdout)
        self.assertIn(DEFAULT_SERENA_GIT_REF, custom.stdout)
        self.assertIn("\nread_only: true\n", custom.stdout)

        # Verify --print works for named clients too and respects --mate-only.
        printed = self._run_cli("--client=claude", "--print", "--mate-only", "--root", str(root))
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertEqual(list(root.iterdir()), [])
        self.assertNotIn(".serena/project.yml", printed.stdout)
        # Extract JSON body after header line and validate strict JSON.
        json_body = printed.stdout.split("\n", 1)[1]
        parsed = loads_strict_json(json_body)
        self.assertEqual(list(parsed["mcpServers"].keys()), [DEFAULT_MATE_SERVER_NAME])

        # Verify render_snippets for codex produces valid TOML.
        codex_snip = render_snippets(root, client="codex", include_serena=False, include_mate=True)
        toml_body = codex_snip.split("\n", 1)[1]
        parsed_toml = tomllib.loads(toml_body)
        self.assertEqual(list(parsed_toml["mcp_servers"].keys()), [DEFAULT_MATE_SERVER_NAME])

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
