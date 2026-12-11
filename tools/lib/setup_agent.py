#!/usr/bin/env python3
"""Opt-in local MCP & Serena setup for UXor contributors.

Generates gitignored local MCP client configs (preserving existing sibling servers)
wiring:
  - Serena at the repository root (pinned commit SHA via uvx, read_only: true by default,
    mago-lsp for PHP with Symfony container wiring pointing to test-host/var/cache/dev,
    plus Python and TypeScript/JavaScript).
  - Symfony AI Mate via an integrity-checked launcher in the Git directory
    ($(git rev-parse --git-path uxor-agent/mate-serve)) that verifies SHA-256 digests of
    tools/dev and tools/lib/dev.py before executing ./tools/dev mate serve.

Usage:
  ./tools/setup-agent --client=claude|codex|agy|cursor|custom [--dry-run] [--mate-only] [--serena-only] [--serena-writable] [--print]
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
import copy
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, loads_strict_json  # noqa: E402

CLIENTS: tuple[str, ...] = ("claude", "codex", "agy", "cursor", "custom")
DEFAULT_SERENA_SERVER_NAME = "uxor-serena"
DEFAULT_MATE_SERVER_NAME = "uxor-mate"
DEFAULT_SERENA_COMMIT_SHA = "46f5dca7a0847be965bee988b4efa3ca14cedb3b"
DEFAULT_SERENA_GIT_REF = f"git+https://github.com/oraios/serena.git@{DEFAULT_SERENA_COMMIT_SHA}"
SERENA_PROJECT_REL = ".serena/project.yml"
AGY_PLUGIN_NAME = "uxor-local"
AGY_PLUGIN_MANIFEST_REL = f".agents/plugins/{AGY_PLUGIN_NAME}/plugin.json"
AGY_MCP_CONFIG_REL = f".agents/plugins/{AGY_PLUGIN_NAME}/mcp_config.json"
MATE_PINNED_FILES: tuple[str, ...] = ("tools/dev", "tools/lib/dev.py")
MATE_WRAPPER_GIT_REL = "uxor-agent/mate-serve"
MATE_WRAPPER_MODE = 0o755

GENERATED_PATHS: tuple[str, ...] = (
    ".mcp.json",
    ".serena/project.yml",
    ".codex/config.toml",
    ".cursor/mcp.json",
    AGY_PLUGIN_MANIFEST_REL,
    AGY_MCP_CONFIG_REL,
)

_TOML_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+\Z")
_TOML_HEADER_RE = re.compile(r"^\s*\[(\[)?\s*(.+?)\s*(\])?\]\s*(?:#.*)?\Z")
_PINNED_GIT_VCS_RE = re.compile(r"^git\+(?:https://[^\s@#]+|ssh://(?:[^\s@#/]+@)?[^\s@#]+)@[0-9a-fA-F]{40}\Z")
_DISALLOWED_VCS_OR_URL_RE = re.compile(r"(?:^|\s)(?:hg|svn|bzr)\+|(?:https?|git)://", re.IGNORECASE)
_MAX_CONFIG_BYTES = 1024 * 1024


class SetupError(RuntimeError):
    """Raised when an existing config cannot be safely parsed or merged."""


@dataclass(frozen=True)
class ClientSpec:
    name: str
    mcp_file: str | None
    mcp_format: str  # "json", "toml", or "both"
    serena_context: str
    plugin_manifest: str | None = None


CLIENT_SPECS: dict[str, ClientSpec] = {
    "claude": ClientSpec(
        name="claude",
        mcp_file=".mcp.json",
        mcp_format="json",
        serena_context="claude-code",
    ),
    "codex": ClientSpec(
        name="codex",
        mcp_file=".codex/config.toml",
        mcp_format="toml",
        serena_context="codex",
    ),
    "agy": ClientSpec(
        name="agy",
        mcp_file=AGY_MCP_CONFIG_REL,
        mcp_format="json",
        serena_context="antigravity",
        plugin_manifest=AGY_PLUGIN_MANIFEST_REL,
    ),
    "cursor": ClientSpec(
        name="cursor",
        mcp_file=".cursor/mcp.json",
        mcp_format="json",
        serena_context="ide",
    ),
    "custom": ClientSpec(
        name="custom",
        mcp_file=None,
        mcp_format="both",
        serena_context="agent",
    ),
}


@dataclass
class MergeResult:
    content: str
    action: str  # "create", "update", "unchanged", "preserve"
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    preserved: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class PlannedFile:
    rel_path: str
    action: str  # "create", "update", "unchanged", "preserve"
    content: str
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    preserved: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    target_path: Path | None = None
    mode: int | None = None


@dataclass
class SetupPlan:
    client: str
    repo_root: Path
    include_serena: bool
    include_mate: bool
    files: list[PlannedFile] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _format_json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _toml_key(segment: str) -> str:
    if _TOML_BARE_KEY_RE.match(segment):
        return segment
    return json.dumps(segment, ensure_ascii=False)


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, Mapping):
        inner = ", ".join(f"{_toml_key(str(k))} = {_toml_value(v)}" for k, v in value.items())
        return "{ " + inner + " }" if inner else "{}"
    raise SetupError(f"Unsupported TOML value type: {type(value).__name__}")


def render_toml_server_block(name: str, server: Mapping[str, Any]) -> str:
    """Render one `[mcp_servers.<name>]` TOML table block and validate it with tomllib."""
    lines = [f"[mcp_servers.{_toml_key(name)}]"]
    for key, value in server.items():
        lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")
    block = "\n".join(lines) + "\n"
    try:
        parsed = tomllib.loads(block)
    except tomllib.TOMLDecodeError as exc:
        raise SetupError(f"Generated invalid TOML for MCP server {name!r}: {exc}") from exc
    if parsed.get("mcp_servers", {}).get(name) != dict(server):
        raise SetupError(f"TOML round-trip mismatch for MCP server {name!r}")
    return block


def resolve_serena_launcher(serena_command: str | None) -> tuple[str, list[str]]:
    """Return `(command, prefix_args)` for Serena, rejecting unpinned VCS URLs."""
    if serena_command is None:
        return ("uvx", ["--from", DEFAULT_SERENA_GIT_REF, "serena"])
    if (
        not serena_command
        or serena_command.strip() != serena_command
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in serena_command)
    ):
        raise SetupError(
            "Invalid --serena-command value: provide a local executable name/path or a 40-hex commit-pinned git+ reference."
        )
    if "git+" in serena_command.lower():
        if not _PINNED_GIT_VCS_RE.match(serena_command):
            raise SetupError(
                "Refusing unpinned or invalid git+ VCS reference for --serena-command: "
                "pin to a full 40-character commit SHA (git+https://...@<40hex>) or pass a local executable name/path."
            )
        return ("uvx", ["--from", serena_command, "serena"])
    if _DISALLOWED_VCS_OR_URL_RE.search(serena_command):
        raise SetupError(
            "Refusing URL or unpinned VCS reference for --serena-command: "
            "pass a local executable name/path or a 40-character commit-pinned git+https://...@<40hex> reference."
        )
    return (serena_command, [])


def verify_and_hash_mate_files(repo_root: Path) -> dict[str, str]:
    """Fail-closed check and SHA-256 digest computation for tools/dev and tools/lib/dev.py."""
    root_resolved = repo_root.resolve()
    digests: dict[str, str] = {}
    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    for rel in MATE_PINNED_FILES:
        target = _ensure_safe_target(root_resolved, rel)
        try:
            lst = os.lstat(target)
        except FileNotFoundError as exc:
            raise SetupError(
                f"Mate MCP requires {rel} at {root_resolved}, but it is missing. "
                "Pass --serena-only to configure Serena without Mate, or --print to preview snippets."
            ) from exc
        if stat.S_ISLNK(lst.st_mode) or not stat.S_ISREG(lst.st_mode):
            raise SetupError(f"Mate MCP requires a regular non-symlink file at {rel}.")
        try:
            fd = os.open(target, open_flags)
        except OSError as exc:
            raise SetupError(f"Refusing unreadable or symlinked Mate launcher file {rel}: {exc}") from exc
        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                raise SetupError(f"Mate MCP requires a regular non-symlink file at {rel}.")
            if rel == "tools/dev" and (not (fst.st_mode & 0o111) or not os.access(target, os.X_OK)):
                raise SetupError(f"Mate MCP requires {rel} to be executable (+x).")
            hasher = hashlib.sha256()
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                hasher.update(chunk)
            digests[rel] = hasher.hexdigest()
        finally:
            os.close(fd)
    return digests


def mate_files_status(repo_root: Path) -> str | None:
    """Return None when Mate launcher files are valid, or a diagnostic message otherwise."""
    try:
        verify_and_hash_mate_files(repo_root)
    except SetupError as exc:
        return str(exc)
    return None


def resolve_mate_wrapper_path(repo_root: Path) -> Path:
    """Resolve `$(git rev-parse --git-path uxor-agent/mate-serve)` safely inside the repo's Git directory."""
    root_resolved = repo_root.resolve()
    if (root_resolved / ".git").is_symlink():
        raise SetupError(f"Refusing symlinked .git entry at {root_resolved / '.git'}.")

    top_proc = subprocess.run(
        ["git", "-C", str(root_resolved), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if top_proc.returncode != 0 or not top_proc.stdout.strip():
        raise SetupError(
            f"Mate MCP setup requires a Git checkout at {root_resolved} so the integrity-checked launcher "
            "can be stored inside the Git directory (pass --print to preview snippets without writing files)."
        )
    toplevel = Path(top_proc.stdout.strip()).resolve()
    if toplevel != root_resolved:
        raise SetupError(
            f"Repository root {root_resolved} does not match Git top-level {toplevel}; "
            "run setup-agent against the Git checkout root."
        )

    git_dir_proc = subprocess.run(
        ["git", "-C", str(root_resolved), "rev-parse", "--git-dir"],
        capture_output=True,
        text=True,
        check=False,
    )
    if git_dir_proc.returncode != 0 or not git_dir_proc.stdout.strip():
        raise SetupError(f"Could not determine Git directory for {root_resolved}.")
    raw_git_dir = Path(git_dir_proc.stdout.strip())
    git_dir_unres = raw_git_dir if raw_git_dir.is_absolute() else (root_resolved / raw_git_dir)
    if git_dir_unres.is_symlink():
        raise SetupError(f"Refusing symlinked Git directory: {git_dir_unres}")
    git_dir = git_dir_unres.resolve()
    if not git_dir.is_dir():
        raise SetupError(f"Git directory does not exist: {git_dir}")

    wrapper_proc = subprocess.run(
        ["git", "-C", str(root_resolved), "rev-parse", "--git-path", MATE_WRAPPER_GIT_REL],
        capture_output=True,
        text=True,
        check=False,
    )
    if wrapper_proc.returncode != 0 or not wrapper_proc.stdout.strip():
        raise SetupError(f"Could not resolve Git path {MATE_WRAPPER_GIT_REL} for {root_resolved}.")
    raw_wrapper = Path(wrapper_proc.stdout.strip())
    wrapper_candidate = raw_wrapper if raw_wrapper.is_absolute() else (root_resolved / raw_wrapper)
    expected_parts = Path(MATE_WRAPPER_GIT_REL).parts
    if (
        wrapper_candidate.parent.name != expected_parts[0]
        or wrapper_candidate.name != expected_parts[1]
        or wrapper_candidate.parent.parent.resolve() != git_dir
    ):
        raise SetupError(f"Resolved Mate wrapper path does not stay within Git directory: {wrapper_candidate}")

    current = git_dir
    for idx, segment in enumerate(expected_parts):
        current = current / segment
        if current.is_symlink():
            raise SetupError(f"Refusing to traverse or overwrite symlink inside Git directory: {current}")
        if idx < len(expected_parts) - 1 and current.exists() and not current.is_dir():
            raise SetupError(f"Expected directory inside Git directory: {current}")
    resolved = current.resolve()
    if git_dir not in resolved.parents:
        raise SetupError(f"Resolved Mate wrapper path escapes Git directory: {resolved}")
    return current


def render_mate_wrapper(repo_root: Path, digests: Mapping[str, str]) -> str:
    """Render an out-of-worktree integrity-checking wrapper for `./tools/dev mate serve`."""
    root_json = json.dumps(str(repo_root.resolve()), ensure_ascii=False)
    pinned_json = json.dumps([[rel, digests[rel]] for rel in MATE_PINNED_FILES], ensure_ascii=False)
    py_body = f"""import hashlib, hmac, os, stat, sys

REPO_ROOT = {root_json}
PINNED = {pinned_json}


def fail(message: str) -> None:
    sys.stderr.write(f"uxor-mate: {{message}}\\n")
    raise SystemExit(1)


repo_real = os.path.realpath(REPO_ROOT)
if repo_real != REPO_ROOT or not os.path.isdir(repo_real):
    fail(f"repository root is unavailable or symlinked: {{REPO_ROOT}}")

for rel, expected in PINNED:
    cur = repo_real
    for segment in rel.split("/"):
        cur = os.path.join(cur, segment)
        try:
            st = os.lstat(cur)
        except OSError:
            fail(
                f"required file {{rel}} is missing; inspect the checkout and re-run ./tools/setup-agent."
            )
        if stat.S_ISLNK(st.st_mode):
            fail(
                f"refusing to execute symlinked path {{rel}}; inspect the checkout and re-run ./tools/setup-agent."
            )
    if not stat.S_ISREG(st.st_mode):
        fail(f"refusing to execute non-regular file {{rel}}.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(cur, flags)
    except OSError as exc:
        fail(f"cannot open {{rel}}: {{exc}}")
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            fail(f"refusing to execute non-regular file {{rel}}.")
        if os.path.realpath(cur) != os.path.normpath(os.path.join(repo_real, rel)):
            fail(f"refusing to execute path outside repository root: {{rel}}")
        hasher = hashlib.sha256()
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            hasher.update(chunk)
        actual = hasher.hexdigest()
    finally:
        os.close(fd)
    if not hmac.compare_digest(actual, expected):
        fail(
            f"integrity check failed for {{rel}} (expected {{expected[:12]}}..., got {{actual[:12]}}...). "
            "Refusing to run modified repository tooling; review git diff -- tools/dev tools/lib/dev.py "
            "and re-run ./tools/setup-agent to refresh this launcher."
        )

dev_path = os.path.join(repo_real, "tools", "dev")
try:
    os.execv(dev_path, [dev_path, "mate", "serve", *sys.argv[1:]])
except OSError as exc:
    fail(f"failed to execute {{dev_path}}: {{exc}}")
"""
    return (
        "#!/usr/bin/env bash\n"
        "# Generated by ./tools/setup-agent (integrity-checked Symfony AI Mate MCP launcher).\n"
        "# Stored inside the Git directory so checking out an untrusted branch cannot overwrite it.\n"
        "set -euo pipefail\n"
        f'exec python3 -I -S -B -c {shlex.quote(py_body)} "$@"\n'
    )


def build_mate_server(
    repo_root: Path,
    *,
    include_cwd: bool = False,
    wrapper_path: Path | None = None,
) -> dict[str, Any]:
    """Build the stdio MCP server config for Symfony AI Mate.

    When `wrapper_path` is provided (all written configs), points at the out-of-worktree
    integrity-checking launcher inside the Git directory (`args: []`).
    When omitted (`--print` / `--client=custom` preview snippets), points at `<repo>/tools/dev mate serve`.
    """
    root = str(repo_root)
    if wrapper_path is not None:
        server: dict[str, Any] = {
            "command": str(wrapper_path),
            "args": [],
        }
    else:
        server = {
            "command": str(repo_root / "tools" / "dev"),
            "args": ["mate", "serve"],
        }
    if include_cwd:
        server["cwd"] = root
    return server


def build_serena_server(
    repo_root: Path,
    *,
    context: str,
    include_cwd: bool = False,
    serena_command: str | None = None,
) -> dict[str, Any]:
    """Build the stdio MCP server config for Serena at the repository root."""
    root = str(repo_root)
    base_args = [
        "start-mcp-server",
        "--context",
        context,
        "--project",
        root,
        "--enable-web-dashboard",
        "false",
        "--open-web-dashboard",
        "false",
    ]
    command, prefix_args = resolve_serena_launcher(serena_command)
    args = [*prefix_args, *base_args]

    cache_dir = repo_root / "test-host" / "var" / "cache" / "dev"
    server: dict[str, Any] = {
        "command": command,
        "args": args,
    }
    if include_cwd:
        server["cwd"] = root
    server["env"] = {
        "MAGO_EXPERIMENTAL_SERVER": "1",
        "SYMFONY_CONTAINER_CACHE_DIR": str(cache_dir),
        "SYMFONY_CONTAINER_XML_PATH": str(cache_dir / "App_KernelDevDebugContainer.xml"),
    }
    return server


def build_servers(
    repo_root: Path,
    *,
    client: str,
    include_serena: bool = True,
    include_mate: bool = True,
    include_cwd: bool = False,
    serena_command: str | None = None,
    mate_wrapper_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Build the requested UXor MCP server map for a target client."""
    spec = CLIENT_SPECS[client]
    servers: dict[str, dict[str, Any]] = {}
    if include_serena:
        servers[DEFAULT_SERENA_SERVER_NAME] = build_serena_server(
            repo_root,
            context=spec.serena_context,
            include_cwd=include_cwd,
            serena_command=serena_command,
        )
    if include_mate:
        servers[DEFAULT_MATE_SERVER_NAME] = build_mate_server(
            repo_root,
            include_cwd=include_cwd,
            wrapper_path=mate_wrapper_path,
        )
    return servers


def render_serena_project_yml(*, read_only: bool = True) -> str:
    """Render `.serena/project.yml` for UXor's root workspace (mago-lsp + Python + JS/TS)."""
    read_only_value = "true" if read_only else "false"
    return f"""# Generated locally by ./tools/setup-agent (gitignored).
# Edit locally or re-run ./tools/setup-agent --force to refresh.
project_name: "uxor"
language_backend: LSP
language_servers:
  # PHP via mago-lsp (requires the serena-mago adapter and mago binary;
  # switch to php_phpactor or php when using stock Serena without mago-lsp).
  - mago
  - python
  - typescript
encoding: "utf-8"
ignore_all_files_in_gitignore: true
ignored_paths:
  - "test-host/vendor/**"
  - "test-host/var/**"
  - "test-host/public/assets/**"
  - "test-host/assets/vendor/**"
  - "test-host/src/UXor/**"
  - "website/vendor/**"
  - "node_modules/**"
  - "test-results/**"
  - "playwright-report/**"
  - "playwright-results/**"
  - "blob-report/**"
  - "coverage/**"
  - ".serena/**"
  - ".phpunit.cache/**"
ls_workspace_folders:
  - "."
ls_specific_settings:
  mago:
    # Root mago.toml covers recipe src/, test-host/, and tools/kit/ against test-host/vendor.
    # website/ uses website/mago.toml separately to avoid dual-vendor collisions.
    config_path: "mago.toml"
    symfony_container_cache_dir: "test-host/var/cache/dev"
    symfony_container_xml_path: "test-host/var/cache/dev/App_KernelDevDebugContainer.xml"
# Defaults to read-only symbol navigation/search; pass --serena-writable --force to enable Serena edits.
read_only: {read_only_value}
"""


def render_agy_plugin_manifest() -> str:
    """Render the Antigravity workspace plugin manifest for `.agents/plugins/uxor-local/plugin.json`."""
    return _format_json({"name": AGY_PLUGIN_NAME})


def merge_json_mcp(
    existing_text: str | None,
    desired_servers: Mapping[str, Mapping[str, Any]],
    *,
    force: bool = False,
) -> MergeResult:
    """Collision-safe merge into a JSON MCP config (`{"mcpServers": {...}}`).

    Preserves all unrelated top-level keys and all sibling entries under `mcpServers`.
    Existing entries with the same UXor server name are preserved unless `force=True`.
    """
    if existing_text is None or not existing_text.strip():
        payload = {"mcpServers": {name: copy.deepcopy(dict(cfg)) for name, cfg in desired_servers.items()}}
        return MergeResult(
            content=_format_json(payload),
            action="create",
            added=list(desired_servers.keys()),
        )

    try:
        parsed = loads_strict_json(existing_text)
    except Exception as exc:
        raise SetupError(f"Existing JSON MCP config is not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise SetupError("Existing JSON MCP config must have a top-level JSON object.")

    existing_servers = parsed.get("mcpServers")
    if existing_servers is not None and not isinstance(existing_servers, dict):
        raise SetupError('Existing JSON MCP config must map "mcpServers" to a JSON object.')

    merged_doc = copy.deepcopy(parsed)
    servers_map: dict[str, Any] = merged_doc.setdefault("mcpServers", {})

    added: list[str] = []
    updated: list[str] = []
    unchanged: list[str] = []
    preserved: list[str] = []
    notes: list[str] = []

    for name, cfg in desired_servers.items():
        desired = copy.deepcopy(dict(cfg))
        if name not in servers_map:
            servers_map[name] = desired
            added.append(name)
        elif servers_map[name] == desired:
            unchanged.append(name)
        elif force:
            servers_map[name] = desired
            updated.append(name)
        else:
            preserved.append(name)
            notes.append(
                f"Preserved existing MCP server {name!r} (differs from generated config; pass --force to replace it)."
            )

    if not added and not updated:
        action = "preserve" if preserved else "unchanged"
        return MergeResult(
            content=existing_text,
            action=action,
            unchanged=unchanged,
            preserved=preserved,
            notes=notes,
        )

    return MergeResult(
        content=_format_json(merged_doc),
        action="update",
        added=added,
        updated=updated,
        unchanged=unchanged,
        preserved=preserved,
        notes=notes,
    )


def _parse_toml_header_parts(header_body: str) -> list[str] | None:
    """Parse a TOML table header body using tomllib to avoid ad-hoc key-splitting regexes."""
    try:
        parsed = tomllib.loads(f"[{header_body}]\n")
    except tomllib.TOMLDecodeError:
        return None
    parts: list[str] = []
    node: Any = parsed
    while isinstance(node, dict) and len(node) == 1:
        key, nxt = next(iter(node.items()))
        parts.append(key)
        node = nxt
    return parts if parts else None


def _strip_toml_server_sections(source: str, server_name: str) -> tuple[str, bool]:
    """Remove `[mcp_servers.<server_name>]` (and subtables) from TOML source, respecting multiline strings and brackets."""
    lines = source.splitlines(keepends=True)
    kept: list[str] = []
    in_multiline: str | None = None  # '"""' or "'''"
    bracket_depth = 0
    skipping = False
    removed_any = False

    def _scan_line(line_text: str, state: str | None, depth: int, *, is_header: bool) -> tuple[str | None, int]:
        if is_header:
            return None, 0
        i = 0
        n = len(line_text)
        while i < n:
            if state is not None:
                if state == '"""' and line_text[i] == "\\":
                    i += 2
                    continue
                if line_text.startswith(state, i):
                    state = None
                    i += 3
                    continue
                i += 1
                continue
            ch = line_text[i]
            if ch == "#":
                break
            if line_text.startswith('"""', i):
                state = '"""'
                i += 3
                continue
            if line_text.startswith("'''", i):
                state = "'''"
                i += 3
                continue
            if ch == '"':
                i += 1
                while i < n and line_text[i] != '"':
                    if line_text[i] == "\\":
                        i += 2
                    else:
                        i += 1
                i += 1
                continue
            if ch == "'":
                i += 1
                while i < n and line_text[i] != "'":
                    i += 1
                i += 1
                continue
            if ch in "[{":
                depth += 1
            elif ch in "]}" and depth > 0:
                depth -= 1
            i += 1
        return state, depth

    for line in lines:
        is_header = False
        if in_multiline is None and bracket_depth == 0:
            match = _TOML_HEADER_RE.match(line.rstrip("\r\n"))
            if match is not None:
                is_header = True
                is_array = match.group(1) == "[" and match.group(3) == "]"
                if not is_array and match.group(1) is None and match.group(3) is None:
                    parts = _parse_toml_header_parts(match.group(2))
                else:
                    parts = None
                if parts is not None and len(parts) >= 2 and parts[0] == "mcp_servers" and parts[1] == server_name:
                    skipping = True
                    removed_any = True
                else:
                    skipping = False
        if not skipping:
            kept.append(line)
        in_multiline, bracket_depth = _scan_line(line, in_multiline, bracket_depth, is_header=is_header)

    return "".join(kept), removed_any


def merge_toml_mcp(
    existing_text: str | None,
    desired_servers: Mapping[str, Mapping[str, Any]],
    *,
    force: bool = False,
) -> MergeResult:
    """Collision-safe merge into a Codex-style TOML MCP config (`[mcp_servers.<name>]`).

    Parses existing TOML with Python's stdlib `tomllib`, preserves all unrelated tables,
    comments, and sibling `[mcp_servers.*]` entries, and validates the merged result via
    `tomllib` round-trip verification.
    """
    if existing_text is None or not existing_text.strip():
        blocks = [render_toml_server_block(name, cfg) for name, cfg in desired_servers.items()]
        content = "\n\n".join(block.rstrip("\n") for block in blocks) + "\n"
        tomllib.loads(content)
        return MergeResult(
            content=content,
            action="create",
            added=list(desired_servers.keys()),
        )

    try:
        existing_data = tomllib.loads(existing_text)
    except tomllib.TOMLDecodeError as exc:
        raise SetupError(f"Existing TOML MCP config is not valid TOML: {exc}") from exc

    raw_existing_servers = existing_data.get("mcp_servers")
    if raw_existing_servers is not None and not isinstance(raw_existing_servers, dict):
        raise SetupError('Existing TOML MCP config must define "mcp_servers" as a table.')
    existing_servers: dict[str, Any] = dict(raw_existing_servers or {})

    added: list[str] = []
    updated: list[str] = []
    unchanged: list[str] = []
    preserved: list[str] = []
    notes: list[str] = []

    working = existing_text
    blocks_to_append: list[str] = []

    for name, cfg in desired_servers.items():
        desired = copy.deepcopy(dict(cfg))
        if name not in existing_servers:
            blocks_to_append.append(render_toml_server_block(name, desired))
            added.append(name)
        elif existing_servers[name] == desired:
            unchanged.append(name)
        elif force:
            stripped, removed = _strip_toml_server_sections(working, name)
            if not removed:
                raise SetupError(
                    f"Existing TOML entry mcp_servers.{name} uses inline/dotted syntax that cannot be safely replaced; edit it manually."
                )
            working = stripped
            blocks_to_append.append(render_toml_server_block(name, desired))
            updated.append(name)
        else:
            preserved.append(name)
            notes.append(
                f"Preserved existing MCP server {name!r} (differs from generated config; pass --force to replace it)."
            )

    if not added and not updated:
        action = "preserve" if preserved else "unchanged"
        return MergeResult(
            content=existing_text,
            action=action,
            unchanged=unchanged,
            preserved=preserved,
            notes=notes,
        )

    base = working.rstrip("\n")
    joined_blocks = "\n\n".join(block.rstrip("\n") for block in blocks_to_append)
    candidate = (f"{base}\n\n{joined_blocks}\n") if base else (f"{joined_blocks}\n")

    try:
        merged_data = tomllib.loads(candidate)
    except tomllib.TOMLDecodeError as exc:
        raise SetupError(
            "Cannot append [mcp_servers.*] tables to existing TOML config (for example, `mcp_servers` may be an inline table): "
            f"{exc}"
        ) from exc

    expected_data = copy.deepcopy(existing_data)
    expected_servers = expected_data.setdefault("mcp_servers", {})
    for name in (*added, *updated):
        expected_servers[name] = copy.deepcopy(dict(desired_servers[name]))

    if merged_data != expected_data:
        raise SetupError(
            "Merged TOML config failed round-trip preservation check; refusing to modify existing file."
        )

    return MergeResult(
        content=candidate,
        action="update",
        added=added,
        updated=updated,
        unchanged=unchanged,
        preserved=preserved,
        notes=notes,
    )


def _ensure_safe_target(repo_root: Path, rel_path: str) -> Path:
    """Resolve a repo-relative path without traversing symlinks or escaping repo_root."""
    root_real = repo_root.resolve()
    parts = Path(rel_path).parts
    if not parts or Path(rel_path).is_absolute() or any(part in ("", ".", "..") for part in parts):
        raise SetupError(f"Unsafe relative target path: {rel_path}")
    current = root_real
    for segment in parts:
        current = current / segment
        if current.is_symlink():
            raise SetupError(f"Refusing to traverse or overwrite symlink: {rel_path}")
    resolved = current.resolve()
    if resolved != root_real and root_real not in resolved.parents:
        raise SetupError(f"Target path escapes repository root: {rel_path}")
    return current


def _read_existing_text(path: Path, rel_path: str) -> str | None:
    if not path.exists():
        return None
    if not path.is_file():
        raise SetupError(f"Expected a regular file at {rel_path}.")
    size = path.stat().st_size
    if size > _MAX_CONFIG_BYTES:
        raise SetupError(f"Refusing to read oversized config file (> 1 MiB): {rel_path}")
    return path.read_text(encoding="utf-8")


def _plan_exact_file(repo_root: Path, rel_path: str, desired_content: str, *, force: bool) -> PlannedFile:
    target = _ensure_safe_target(repo_root, rel_path)
    existing = _read_existing_text(target, rel_path)
    if existing is None:
        return PlannedFile(rel_path=rel_path, action="create", content=desired_content)
    if existing == desired_content:
        return PlannedFile(rel_path=rel_path, action="unchanged", content=existing)
    if force:
        return PlannedFile(rel_path=rel_path, action="update", content=desired_content)
    return PlannedFile(
        rel_path=rel_path,
        action="preserve",
        content=existing,
        notes=[f"Preserved existing {rel_path} (differs from generated config; pass --force to replace it)."],
    )


def _plan_wrapper_file(repo_root: Path, wrapper_path: Path, desired_content: str) -> PlannedFile:
    try:
        display_path = str(wrapper_path.relative_to(repo_root))
    except ValueError:
        display_path = str(wrapper_path)
    existing = _read_existing_text(wrapper_path, display_path)
    if existing is None:
        return PlannedFile(
            rel_path=display_path,
            action="create",
            content=desired_content,
            target_path=wrapper_path,
            mode=MATE_WRAPPER_MODE,
        )
    mode_ok = (wrapper_path.stat().st_mode & 0o777) == MATE_WRAPPER_MODE
    if existing == desired_content and mode_ok:
        return PlannedFile(
            rel_path=display_path,
            action="unchanged",
            content=existing,
            target_path=wrapper_path,
            mode=MATE_WRAPPER_MODE,
        )
    return PlannedFile(
        rel_path=display_path,
        action="update",
        content=desired_content,
        target_path=wrapper_path,
        mode=MATE_WRAPPER_MODE,
    )


def plan_setup(
    repo_root: Path,
    *,
    client: str,
    include_serena: bool = True,
    include_mate: bool = True,
    force: bool = False,
    serena_command: str | None = None,
    serena_writable: bool = False,
) -> SetupPlan:
    """Compute a dry-run/apply plan without modifying any files on disk."""
    if client not in CLIENT_SPECS:
        raise SetupError(f"Unsupported client {client!r}. Choose one of: {', '.join(CLIENTS)}.")
    if not include_serena and not include_mate:
        raise SetupError("Nothing to configure: --mate-only and --serena-only cannot be combined.")

    root_resolved = repo_root.resolve()
    spec = CLIENT_SPECS[client]
    plan = SetupPlan(
        client=client,
        repo_root=root_resolved,
        include_serena=include_serena,
        include_mate=include_mate,
    )

    if client == "custom":
        return plan

    if include_serena:
        # Validate --serena-command up front before planning any file.
        resolve_serena_launcher(serena_command)

    mate_wrapper_path: Path | None = None
    if include_mate:
        mate_digests = verify_and_hash_mate_files(root_resolved)
        mate_wrapper_path = resolve_mate_wrapper_path(root_resolved)
        wrapper_content = render_mate_wrapper(root_resolved, mate_digests)
        plan.files.append(_plan_wrapper_file(root_resolved, mate_wrapper_path, wrapper_content))

    if include_serena:
        serena_plan = _plan_exact_file(
            root_resolved,
            SERENA_PROJECT_REL,
            render_serena_project_yml(read_only=not serena_writable),
            force=force,
        )
        plan.files.append(serena_plan)
        plan.notes.extend(serena_plan.notes)

    if spec.plugin_manifest is not None:
        manifest_plan = _plan_exact_file(
            root_resolved, spec.plugin_manifest, render_agy_plugin_manifest(), force=force
        )
        plan.files.append(manifest_plan)
        plan.notes.extend(manifest_plan.notes)

    assert spec.mcp_file is not None
    mcp_target = _ensure_safe_target(root_resolved, spec.mcp_file)
    existing_mcp = _read_existing_text(mcp_target, spec.mcp_file)
    servers = build_servers(
        root_resolved,
        client=client,
        include_serena=include_serena,
        include_mate=include_mate,
        include_cwd=(spec.mcp_format == "toml"),
        serena_command=serena_command,
        mate_wrapper_path=mate_wrapper_path,
    )

    if spec.mcp_format == "json":
        merged = merge_json_mcp(existing_mcp, servers, force=force)
    elif spec.mcp_format == "toml":
        merged = merge_toml_mcp(existing_mcp, servers, force=force)
    else:
        raise SetupError(f"Unsupported MCP format: {spec.mcp_format}")

    plan.files.append(
        PlannedFile(
            rel_path=spec.mcp_file,
            action=merged.action,
            content=merged.content,
            added=merged.added,
            updated=merged.updated,
            unchanged=merged.unchanged,
            preserved=merged.preserved,
            notes=merged.notes,
        )
    )
    plan.notes.extend(merged.notes)
    return plan


def _atomic_write_utf8(path: Path, content: str, *, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def apply_plan(plan: SetupPlan) -> list[PlannedFile]:
    """Write planned `create` and `update` files atomically."""
    written: list[PlannedFile] = []
    for item in plan.files:
        if item.action not in ("create", "update"):
            continue
        if item.target_path is not None:
            resolved_wrapper = resolve_mate_wrapper_path(plan.repo_root)
            if resolved_wrapper != item.target_path:
                raise SetupError(
                    f"Mate wrapper target changed between plan and apply ({item.target_path} -> {resolved_wrapper})."
                )
            _atomic_write_utf8(resolved_wrapper, item.content, mode=item.mode)
        else:
            target = _ensure_safe_target(plan.repo_root, item.rel_path)
            _atomic_write_utf8(target, item.content, mode=item.mode)
        written.append(item)
    return written


def render_snippets(
    repo_root: Path,
    *,
    client: str,
    include_serena: bool = True,
    include_mate: bool = True,
    serena_command: str | None = None,
    serena_writable: bool = False,
) -> str:
    """Render copy-paste JSON/TOML (and `.serena/project.yml`) snippets without writing files."""
    if client not in CLIENT_SPECS:
        raise SetupError(f"Unsupported client {client!r}. Choose one of: {', '.join(CLIENTS)}.")
    if not include_serena and not include_mate:
        raise SetupError("Nothing to configure: --mate-only and --serena-only cannot be combined.")

    root_resolved = repo_root.resolve()
    spec = CLIENT_SPECS[client]
    sections: list[str] = []

    if spec.plugin_manifest is not None:
        sections.append(f"# {spec.plugin_manifest}\n{render_agy_plugin_manifest().rstrip()}")

    if spec.mcp_format in ("json", "both"):
        json_servers = build_servers(
            root_resolved,
            client=client,
            include_serena=include_serena,
            include_mate=include_mate,
            include_cwd=False,
            serena_command=serena_command,
        )
        json_label = spec.mcp_file or "JSON MCP config (e.g. .mcp.json or .cursor/mcp.json)"
        sections.append(f"# {json_label}\n{_format_json({'mcpServers': json_servers}).rstrip()}")

    if spec.mcp_format in ("toml", "both"):
        toml_servers = build_servers(
            root_resolved,
            client=client,
            include_serena=include_serena,
            include_mate=include_mate,
            include_cwd=True,
            serena_command=serena_command,
        )
        toml_blocks = "\n\n".join(
            render_toml_server_block(name, cfg).rstrip("\n") for name, cfg in toml_servers.items()
        )
        toml_label = spec.mcp_file or "TOML MCP config (e.g. .codex/config.toml)"
        sections.append(f"# {toml_label}\n{toml_blocks}")

    if include_serena:
        sections.append(f"# {SERENA_PROJECT_REL}\n{render_serena_project_yml(read_only=not serena_writable).rstrip()}")

    return "\n\n".join(sections) + "\n"


def _environment_hints(
    repo_root: Path,
    *,
    include_serena: bool,
    include_mate: bool,
    serena_command: str | None,
) -> list[str]:
    del repo_root, include_mate
    hints: list[str] = []
    if include_serena:
        launcher, _ = resolve_serena_launcher(serena_command)
        if shutil.which(launcher) is None:
            hints.append(f"Note: {launcher!r} was not found on PATH; install it before starting Serena.")
        if shutil.which("mago") is None:
            hints.append(
                "Note: `mago` was not found on PATH; install Mago for mago-lsp (or switch language_servers in .serena/project.yml to php_phpactor/php)."
            )
    return hints


def format_plan_summary(plan: SetupPlan, *, dry_run: bool, hints: list[str] | None = None) -> str:
    mode = "Dry run (no files written)" if dry_run else "Applied"
    lines = [f"setup-agent ({plan.client}): {mode}"]
    for item in plan.files:
        details: list[str] = []
        if item.added:
            details.append("added: " + ", ".join(item.added))
        if item.updated:
            details.append("updated: " + ", ".join(item.updated))
        if item.unchanged:
            details.append("unchanged: " + ", ".join(item.unchanged))
        if item.preserved:
            details.append("preserved: " + ", ".join(item.preserved))
        suffix = f" ({'; '.join(details)})" if details else ""
        lines.append(f"  {item.action:9s}  {item.rel_path}{suffix}")
    for note in plan.notes:
        lines.append(f"  note: {note}")
    for hint in hints or []:
        lines.append(f"  {hint}")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools/setup-agent",
        description="Opt-in local MCP and Serena configuration for UXor contributors (gitignored).",
    )
    parser.add_argument(
        "--client",
        required=True,
        choices=CLIENTS,
        help="Target MCP client config format/path (use `custom` to print JSON and TOML snippets without writing files).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned file changes without writing anything.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--mate-only",
        action="store_true",
        help="Configure only Symfony AI Mate (skip Serena MCP and .serena/project.yml).",
    )
    group.add_argument(
        "--serena-only",
        action="store_true",
        help="Configure only Serena (skip Symfony AI Mate MCP).",
    )
    parser.add_argument(
        "--print",
        dest="print_snippets",
        action="store_true",
        help="Print copy-paste configuration snippets to stdout without writing files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Update existing UXor server entries and .serena/project.yml while still preserving sibling servers.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory (defaults to this UXor checkout).",
    )
    parser.add_argument(
        "--serena-command",
        default=None,
        help=(
            "Override Serena executable (local executable name/path or 40-hex commit-pinned git+ reference; "
            f"defaults to `uvx --from {DEFAULT_SERENA_GIT_REF} serena`)."
        ),
    )
    parser.add_argument(
        "--serena-writable",
        action="store_true",
        help="Set `read_only: false` in .serena/project.yml (default is `read_only: true` for LSP navigation/search).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    repo_root: Path = args.root
    if not repo_root.is_dir():
        print(f"setup-agent: repository root is not a directory: {repo_root}", file=sys.stderr)
        return 1

    include_serena = not args.mate_only
    include_mate = not args.serena_only

    try:
        if args.client == "custom" or args.print_snippets:
            snippets = render_snippets(
                repo_root,
                client=args.client,
                include_serena=include_serena,
                include_mate=include_mate,
                serena_command=args.serena_command,
                serena_writable=args.serena_writable,
            )
            if include_mate:
                mate_problem = mate_files_status(repo_root)
                if mate_problem is not None:
                    print(f"setup-agent: warning: {mate_problem}", file=sys.stderr)
            sys.stdout.write(snippets)
            return 0

        plan = plan_setup(
            repo_root,
            client=args.client,
            include_serena=include_serena,
            include_mate=include_mate,
            force=args.force,
            serena_command=args.serena_command,
            serena_writable=args.serena_writable,
        )
        if not args.dry_run:
            apply_plan(plan)
        hints = _environment_hints(
            plan.repo_root,
            include_serena=include_serena,
            include_mate=include_mate,
            serena_command=args.serena_command,
        )
        sys.stdout.write(format_plan_summary(plan, dry_run=args.dry_run, hints=hints))
        return 0
    except SetupError as exc:
        print(f"setup-agent: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
